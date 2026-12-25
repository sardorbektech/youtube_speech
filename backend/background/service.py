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
AUDIO_FORMAT = "bestaudio[abr<=140]/bestaudio/best"

MODEL_MISSING = "Fonni ajratiş modeli topilmadi. install.py ni işga tuşiring"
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
    stop: threading.Event = field(default_factory=threading.Event)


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
        ready = [i for i in _wanted(job) if os.path.exists(self.chunk_path(video_id, i))]
        return {"chunk_seconds": CHUNK_SECONDS, "ready": ready, "error": job.error}

    def chunk_path(self, video_id: str, index: int) -> str:
        """Tekşirilgan video identifikatori uçun bölik fayli yöli."""
        return os.path.join(self._cache_dir, f"{video_id}_{index}.mp3")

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
                    self._make_chunk(job, separator, source, *task)
        except FileNotFoundError as e:
            self._fail(job, MODEL_MISSING, e)
        except AudioUnavailableError as e:
            self._fail(job, SEPARATION_FAILED, e)
        except Exception as e:  # fon oqimi çegarasi: xato dublyajni töxtatmasligi kerak
            if job.stop.is_set():
                return
            logger.exception("[Background] Separation crashed for %s", job.video_id)
            with self._separator_lock:
                self._separator = None
            self._fail(job, SEPARATION_FAILED, e)

    def _next_chunk(self, job: _Job) -> tuple[int, list[tuple[float, float]]] | None:
        for index in _wanted(job):
            if os.path.exists(self.chunk_path(job.video_id, index)):
                continue
            spans = job.speech_spans(job.video_id, index * CHUNK_SECONDS, (index + 1) * CHUNK_SECONDS)
            # Suxandonlar aniqlanmagan: nutq qayerdaligini bilmay kulgini saqlab bölmaydi
            return None if spans is None else (index, spans)
        return None

    def _make_chunk(self, job: _Job, separator, source, index: int, spans: list[tuple[float, float]]) -> None:
        started = time.monotonic()
        offset = index * CHUNK_SECONDS
        samples = source.read(offset, CHUNK_SECONDS, SEPARATION_RATE, 2)
        if samples.shape[1] == 0:
            job.last_index = index - 1
            return
        vocals, background = separator.separate(samples)
        mixed = mix_background(vocals, background, speech_gain(samples.shape[1], SEPARATION_RATE, offset, spans))
        if not job.stop.is_set():
            _write_mp3(mixed, self.chunk_path(job.video_id, index))
            logger.info("[Background] %s chunk %d ready in %.1f s", job.video_id, index, time.monotonic() - started)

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
    return AudioSource(video_id, folder, stop, AUDIO_FORMAT)


background_service = BackgroundService()
