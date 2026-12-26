"""Körilayotgan joy atrofidagi nutqsiz fonni tayyorlovçi xizmat."""

import os
import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from ..diarization.audio_source import AudioSource, AudioUnavailableError
from ..logger import get_logger
from .mixer import mix_background, speech_gain
from .separator import SEPARATION_RATE, Separator, separator_available

logger = get_logger("background")

CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "cache", "background", "v2"))
# Papkadagi versiya bölik tarkibi özgarsa oşiriladi, eski böliklar işlatilmaydi
VIDEO_ID_RE = re.compile(r"^[\w-]{11}$")
CHUNK_SECONDS = 60
CHUNKS_AHEAD = 2
MAX_CACHE_BYTES = 500 * 1024 * 1024
IDLE_SECONDS = 0.5
# Tomoşabin bölikka şunça yaqinlaşsa, suxandonlar tahlili kutilmaydi
URGENT_SECONDS = 20
# Tarmoq uzilsa, musiqa butunlay yöqolmasligi uçun şunça soniyadan keyin qayta uriniladi
RETRY_SECONDS = (3, 10, 30)

MODEL_MISSING = "Fonni ajratiş modeli topilmadi. install.py ni işga tuşiring"
AUDIO_FAILED = "YouTube audiosi kelmadi, musiqa uçun qayta urinilmoqda"
SEPARATION_FAILED = "Fon tovuşini ajratib bölmadi, faqat dublyaj ovozi eşitiladi"

# (video, boşlaniş, tugaş) -> nutq oraliqlari; None — hali aniqlanmoqda
SpeechSpans = Callable[[str, float, float], list[tuple[float, float]] | None]


@dataclass
class _Job:
    video_id: str
    speech_spans: SpeechSpans
    position: float = 0.0
    error: str | None = None
    last_index: int | None = None
    made: list[int] = field(default_factory=list)
    stop: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class _Task:
    index: int
    spans: list[tuple[float, float]]
    path: str


class BackgroundService:
    """Bir vaqtda bitta video uçun işlaydi; faqat yaqin böliklarni tayyorlaydi."""

    def __init__(self, cache_dir: str = CACHE_DIR, separator_factory=None, source_factory=None) -> None:
        self._cache_dir = cache_dir
        self._separator_factory = separator_factory or _load_separator
        self._source_factory = source_factory or _open_source
        self._separator = None
        self._separator_lock = threading.Lock()
        self._lock = threading.RLock()
        self._job: _Job | None = None

    def request(self, video_id: str, position: float, speech_spans: SpeechSpans) -> dict:
        """Tomoşabin joyini yangilaydi va tayyor böliklarni qaytaradi.

        Args:
            video_id: YouTube video identifikatori.
            position: Hozirgi vaqt (soniya).
            speech_spans: Oraliqdagi nutq joylarini beruvçi funksiya.

        Returns:
            Bölik uzunligi, tayyor bölik raqamlari va xato matni.
        """
        if not VIDEO_ID_RE.fullmatch(video_id):
            return {"chunk_seconds": CHUNK_SECONDS, "ready": [], "error": SEPARATION_FAILED}
        with self._lock:
            if self._job is None or self._job.video_id != video_id:
                self.stop()
                self._job = _Job(video_id, speech_spans, position)
                threading.Thread(
                    target=self._run, args=(self._job,), daemon=True, name=f"background-{video_id}"
                ).start()
            job = self._job
            job.position = position
        ready = [i for i in _wanted(job) if os.path.exists(self.playable_path(video_id, i))]
        return {"chunk_seconds": CHUNK_SECONDS, "ready": ready, "error": job.error}

    def chunk_path(self, video_id: str, index: int) -> str:
        """Tekşirilgan video identifikatori uçun bölik fayli yöli."""
        return os.path.join(self._cache_dir, f"{video_id}_{index}.mp3")

    def playable_path(self, video_id: str, index: int) -> str:
        """Aniq bölik, u hali yöq bölsa — suxandonlar tahlilisiz tayyorlangan tezkor nusxasi."""
        final = self.chunk_path(video_id, index)
        return final if os.path.exists(final) else self._quick_path(video_id, index)

    def _quick_path(self, video_id: str, index: int) -> str:
        return os.path.join(self._cache_dir, f"{video_id}_{index}.quick.mp3")

    def isolate_voice(self, samples: np.ndarray) -> np.ndarray:
        """44.1 kHz stereo audiodan musiqani olib taşlab, faqat ovozni qaytaradi."""
        return self._get_separator().separate(samples)[0]

    def stop(self) -> None:
        """Joriy işni töxtatadi."""
        with self._lock:
            if self._job:
                self._job.stop.set()
                self._job = None

    def close(self) -> None:
        """Server yopilganda ajratiş jarayonini ham töxtatadi."""
        self.stop()
        with self._separator_lock:
            separator, self._separator = self._separator, None
        if separator is not None and hasattr(separator, "close"):
            separator.close()

    def _run(self, job: _Job) -> None:
        failures = 0
        while not job.stop.is_set():
            made = len(job.made)
            try:
                self._make_chunks(job)
                return
            except AudioUnavailableError as e:
                failures = 1 if len(job.made) > made else failures + 1
                pause = RETRY_SECONDS[min(failures, len(RETRY_SECONDS)) - 1]
                if not job.stop.is_set():
                    logger.warning("[Background] %s: %s, retrying in %d s", job.video_id, e, pause)
                    job.error = AUDIO_FAILED
                job.stop.wait(pause)

    def _make_chunks(self, job: _Job) -> None:
        try:
            os.makedirs(self._cache_dir, exist_ok=True)
            self._trim_cache()
            separator = self._get_separator()
            with tempfile.TemporaryDirectory(prefix="yt_background_", ignore_cleanup_errors=True) as folder:
                source = None
                while not job.stop.is_set():
                    task = self._next_chunk(job)
                    if task is None:
                        job.stop.wait(IDLE_SECONDS)
                        continue
                    source = source or self._source_factory(job.video_id, folder, job.stop)
                    self._make_chunk(job, separator, source, task)
        except FileNotFoundError as e:
            self._fail(job, MODEL_MISSING, e)
        except AudioUnavailableError:
            raise
        except Exception as e:  # fon oqimi çegarasi: xato dublyajni töxtatmasligi kerak
            if job.stop.is_set():
                return
            logger.exception("[Background] Separation crashed for %s", job.video_id)
            with self._separator_lock:
                self._separator = None
            self._fail(job, SEPARATION_FAILED, e)

    def _next_chunk(self, job: _Job) -> _Task | None:
        """Avval heç nusxasi yöq bölikni, keyin tezkor nusxasi borini tanlaydi."""
        missing = [i for i in _wanted(job) if not os.path.exists(self.chunk_path(job.video_id, i))]
        missing.sort(key=lambda i: os.path.exists(self._quick_path(job.video_id, i)))
        for index in missing:
            start, end = index * CHUNK_SECONDS, (index + 1) * CHUNK_SECONDS
            spans = job.speech_spans(job.video_id, start, end)
            if spans is not None:
                return _Task(index, spans, self.chunk_path(job.video_id, index))
            quick = self._quick_path(job.video_id, index)
            if start - job.position < URGENT_SECONDS and not os.path.exists(quick):
                # Suxandonlar tahlili bir daqiqaça çözilişi mumkin: ungaça hamma ovozni olib taşlab,
                # faqat musiqa va muhitni beramiz, kulgi aniq nusxada qaytadi
                return _Task(index, [(start, end)], quick)
        return None

    def _make_chunk(self, job: _Job, separator, source, task: _Task) -> None:
        started = time.monotonic()
        index = task.index
        offset = index * CHUNK_SECONDS
        samples = source.read(offset, CHUNK_SECONDS, SEPARATION_RATE, 2)
        if samples.shape[1] == 0:
            job.last_index = index - 1
            return
        vocals, background = separator.separate(samples)
        mixed = mix_background(vocals, background, speech_gain(samples.shape[1], SEPARATION_RATE, offset, task.spans))
        if not job.stop.is_set():
            _write_mp3(mixed, task.path)
            job.made.append(index)
            job.error = None
            logger.info("[Background] %s %s ready in %.1f s", job.video_id, os.path.basename(task.path), time.monotonic() - started)

    def _get_separator(self):
        with self._separator_lock:
            if self._separator is None:
                self._separator = self._separator_factory()
            return self._separator

    def _fail(self, job: _Job, message: str, cause: Exception) -> None:
        if not job.stop.is_set():
            logger.warning("[Background] %s: %s", job.video_id, cause)
            job.error = message

    def _trim_cache(self) -> None:
        files = [os.path.join(self._cache_dir, name) for name in os.listdir(self._cache_dir)]
        files.sort(key=os.path.getmtime, reverse=True)
        total = 0
        for path in files:
            total += os.path.getsize(path)
            if total > MAX_CACHE_BYTES:
                os.remove(path)


def _wanted(job: _Job) -> list[int]:
    first = int(max(0.0, job.position) // CHUNK_SECONDS)
    last = first + CHUNKS_AHEAD
    if job.last_index is not None:
        last = min(last, job.last_index)
    return list(range(first, last + 1))


def _write_mp3(samples: np.ndarray, path: str) -> None:
    temporary = f"{path}.{threading.get_ident()}.tmp"
    command = ["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SEPARATION_RATE), "-ac", "2", "-i", "pipe:0",
               "-b:a", "128k", "-f", "mp3", temporary]
    subprocess.run(command, input=samples.T.astype("<f4").tobytes(), check=True, timeout=60, capture_output=True)
    os.replace(temporary, path)


def _load_separator() -> Separator:
    if not separator_available():
        raise FileNotFoundError("separation models are missing, run install.py")
    return Separator()


def _open_source(video_id: str, folder: str, stop: threading.Event) -> AudioSource:
    return AudioSource(video_id, folder, stop)


background_service = BackgroundService()
