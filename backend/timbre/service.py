"""Videodagi odamlarning ovoz izini yiğib, gaplarni şu tembrga ötkazuvçi xizmat."""

import os
import re
import subprocess
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from ..diarization.audio_source import AudioSource, AudioUnavailableError
from ..logger import get_logger
from .model import SAMPLE_RATE, TimbreModel, timbre_available

logger = get_logger("timbre")

CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "cache", "timbre"))
VIDEO_ID_RE = re.compile(r"^[\w-]{11}$")
STEREO_RATE = 44100
# Bundan qisqa nutqdan olingan iz notöğri çiqadi, odam oddiy ovozda qoladi
MIN_REFERENCE_SECONDS = 5.0
MAX_REFERENCE_SECONDS = 15.0
MAX_SOURCE_SECONDS = 40.0

MODEL_MISSING = "Aktyorga öxşatiş modeli topilmadi. scripts/build_timbre_model.py ni işga tuşiring"
PRINT_FAILED = "Aktyor ovozini öqib bölmadi, oddiy ovoz işlatilmoqda"
CONVERT_FAILED = "Gapni aktyor tembriga ötkazib bölmadi, oddiy ovoz işlatilmoqda"

# (video, suxandon) -> şu odam gapirgan oraliqlar, uzunidan boşlab
SpeakerSpans = Callable[[str, int], list[tuple[float, float]]]
# Stereo 44.1 kHz audiodan musiqani olib taşlaydi
VoiceIsolator = Callable[[np.ndarray], np.ndarray]


@dataclass
class _Session:
    """Tugma yoqilgan bitta video."""

    video_id: str
    spans: SpeakerSpans
    isolate: VoiceIsolator
    prints: dict[int, np.ndarray] = field(default_factory=dict)
    busy: set[int] = field(default_factory=set)
    version: int = 0
    error: str | None = None
    stop: threading.Event = field(default_factory=threading.Event)


class TimbreService:
    """Bir vaqtda bitta video uçun işlaydi; öçiq bölsa heç narsa yuklamaydi."""

    def __init__(self, cache_dir: str = CACHE_DIR, model_factory=None, source_factory=AudioSource) -> None:
        self._cache_dir = cache_dir
        self._model_factory = model_factory or _load_model
        self._source_factory = source_factory
        self._model = None
        self._model_lock = threading.Lock()
        self._lock = threading.RLock()
        self._session: _Session | None = None
        # Edge ovozining izi: gaplar sari aniqlaşadi (iz yiğindisi, soniya)
        self._sources: dict[str, tuple[np.ndarray, float]] = {}

    def start(self, video_id: str, spans: SpeakerSpans, isolate: VoiceIsolator) -> None:
        """Şu video uçun yoqadi; takroriy çaqiruv holatni saqlaydi."""
        with self._lock:
            if self._session and self._session.video_id == video_id:
                return
            self.stop()
            if VIDEO_ID_RE.fullmatch(video_id):
                self._session = _Session(video_id, spans, isolate)

    def stop(self) -> None:
        """Tembrga ötkazişni öçiradi."""
        with self._lock:
            if self._session:
                self._session.stop.set()
                self._session = None

    def close(self) -> None:
        """Server yopilganda model jarayonini ham töxtatadi."""
        self.stop()
        with self._model_lock:
            model, self._model = self._model, None
        if model is not None and hasattr(model, "close"):
            model.close()

    def status(self, video_id: str) -> dict:
        """Yoqilganmi, neçta odam izi tayyor va oxirgi xato."""
        with self._lock:
            session = self._session
            if session is None or session.video_id != video_id:
                return {"enabled": False, "version": 0, "ready": 0, "error": None}
            return {"enabled": True, "version": session.version, "ready": len(session.prints), "error": session.error}

    def timbre_for(self, video_id: str, speaker: int) -> str:
        """Tayyor iz belgisini qaytaradi; hali yöq bölsa uni fonda oladi va böş satr qaytaradi."""
        with self._lock:
            session = self._session
            if session is None or session.video_id != video_id:
                return ""
            if speaker in session.prints:
                return f"{video_id}:{speaker}"
            if speaker in session.busy:
                return ""
            spans = _pick(session.spans(video_id, speaker))
            if not spans:
                return ""
            session.busy.add(speaker)
        threading.Thread(
            target=self._learn, args=(session, speaker, spans), daemon=True, name=f"timbre-{video_id}-{speaker}"
        ).start()
        return ""

    def convert(self, path: str, target: str, voice: str, timbre: str) -> bool:
        """Tayyor mp3 gapni `timbre` tembriga ötkazib, `target` fayliga yozadi.

        Args:
            path: Edge ovozidagi gap.
            target: Natija fayli.
            voice: Edge ovozi nomi.
            timbre: `timbre_for` bergan belgi.

        Returns:
            Ötkazilgan bölsa True; aks holda oddiy ovoz işlatilişi kerak.
        """
        video_id, _, speaker = timbre.rpartition(":")
        with self._lock:
            session = self._session
            tone = session.prints.get(int(speaker)) if session and session.video_id == video_id else None
        if session is None or tone is None:
            return False
        try:
            samples = _read_audio(path)
            model = self._get_model()
            converted = model.convert(samples, self._source_print(model, voice, samples), tone)
            _write_audio(_match_loudness(converted, samples), target)
        except Exception as e:  # tembr — qöşimça bezak: xatosi gapning özini yöqotmasligi kerak
            self._fail(session, CONVERT_FAILED, e)
            return False
        return True

    def _source_print(self, model, voice: str, samples: np.ndarray) -> np.ndarray:
        total, seconds = self._sources.get(voice, (0.0, 0.0))
        if seconds < MAX_SOURCE_SECONDS:
            length = len(samples) / SAMPLE_RATE
            total, seconds = total + model.voice_print(samples) * length, seconds + length
            self._sources[voice] = (total, seconds)
        return (total / seconds).astype(np.float32)

    def _learn(self, session: _Session, speaker: int, spans: list[tuple[float, float]]) -> None:
        try:
            tone = self._load_print(session.video_id, speaker)
            if tone is None:
                tone = self._get_model().voice_print(self._reference(session, spans))
                self._save_print(session.video_id, speaker, tone)
        except FileNotFoundError as e:
            self._fail(session, MODEL_MISSING, e)
        except AudioUnavailableError as e:
            self._fail(session, PRINT_FAILED, e)
            # Tarmoq xatosi: keyingi söralganda qayta uriniladi
            with self._lock:
                session.busy.discard(speaker)
        except Exception as e:  # fon oqimi çegarasi: xato dublyajni töxtatmasligi kerak
            self._fail(session, PRINT_FAILED, e)
        else:
            with self._lock:
                session.prints[speaker] = tone
                session.version += 1
            logger.info("[Timbre] %s speaker %d is ready", session.video_id, speaker)

    def _reference(self, session: _Session, spans: list[tuple[float, float]]) -> np.ndarray:
        with tempfile.TemporaryDirectory(prefix="yt_timbre_", ignore_cleanup_errors=True) as folder:
            source = self._source_factory(session.video_id, folder, session.stop)
            stereo = np.concatenate([source.read(a, b - a, STEREO_RATE, 2) for a, b in spans], axis=1)
        mono = session.isolate(stereo).mean(axis=0)
        even = mono[: len(mono) // 2 * 2]
        return even.reshape(-1, 2).mean(axis=1).astype(np.float32)

    def _get_model(self):
        with self._model_lock:
            if self._model is None:
                self._model = self._model_factory()
            return self._model

    def _fail(self, session: _Session, message: str, cause: Exception) -> None:
        if not session.stop.is_set():
            logger.warning("[Timbre] %s: %s: %s", session.video_id, type(cause).__name__, cause)
            session.error = message

    def _print_path(self, video_id: str, speaker: int) -> str:
        return os.path.join(self._cache_dir, f"{video_id}_{speaker}.npy")

    def _load_print(self, video_id: str, speaker: int) -> np.ndarray | None:
        path = self._print_path(video_id, speaker)
        if not os.path.exists(path):
            return None
        try:
            return np.load(path, allow_pickle=False)
        except (OSError, ValueError) as e:
            logger.warning("[Timbre] Ignoring broken print %s: %s", path, e)
            return None

    def _save_print(self, video_id: str, speaker: int, tone: np.ndarray) -> None:
        os.makedirs(self._cache_dir, exist_ok=True)
        np.save(self._print_path(video_id, speaker), tone, allow_pickle=False)


def _pick(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Öng uzun oraliqlardan keragiça oladi; nutq yetarli bölmasa böş röyxat."""
    picked, total = [], 0.0
    for start, end in sorted(spans, key=lambda s: s[0] - s[1]):
        length = min(end - start, MAX_REFERENCE_SECONDS - total)
        if length < 0.5:
            break
        picked.append((start, start + length))
        total += length
    return picked if total >= MIN_REFERENCE_SECONDS else []


def _match_loudness(samples: np.ndarray, original: np.ndarray) -> np.ndarray:
    level = float(np.sqrt(np.mean(samples**2)))
    gain = float(np.sqrt(np.mean(original**2))) / max(level, 1e-4)
    peak = float(np.abs(samples).max()) * gain
    return samples * (gain if peak <= 0.98 else gain * 0.98 / peak)


def _read_audio(path: str) -> np.ndarray:
    command = ["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1"]
    result = subprocess.run(command, capture_output=True, check=True, timeout=15)
    return np.frombuffer(result.stdout, "<f4").copy()


def _write_audio(samples: np.ndarray, path: str) -> None:
    temporary = f"{path}.{threading.get_ident()}.tmp"
    command = ["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0",
               "-b:a", "96k", "-f", "mp3", temporary]
    subprocess.run(command, input=samples.astype("<f4").tobytes(), capture_output=True, check=True, timeout=15)
    os.replace(temporary, path)


def _load_model() -> TimbreModel:
    if not timbre_available():
        raise FileNotFoundError("timbre model is missing, run scripts/build_timbre_model.py")
    return TimbreModel()


timbre_service = TimbreService()
