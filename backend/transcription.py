"""Subtitri yöq videolar uçun nutqni lokal Whisper bilan matnga aylantiriş (bepul, API kalitsiz)."""

import os
import tempfile
import threading
from dataclasses import dataclass, field

from .diarization.audio_source import AudioSource, AudioUnavailableError, read_chunk
from .logger import get_logger

logger = get_logger("transcription")

MODEL_NAME = "base"
MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models", "whisper"))
CHUNK_SECONDS = 60
CPU_THREADS = 4
# Qöşiqdan "tanilgan" ma'nosiz sözlarda −1.3, tiniq nutqda −0.25…−0.45 çiqadi
MIN_CONFIDENCE = -1.0

AUDIO_FAILED = "Videoda subtitr yöq va audiosini ham olib bölmadi"
RECOGNITION_FAILED = "Videoda subtitr yöq, nutqni tanib ham bölmadi"
NO_SPEECH = "Videoda subtitr ham, nutq ham topilmadi"


@dataclass
class Transcript:
    """Nutqni taniş holati: tayyor gaplar va matnga aylangan oxirgi soniya."""

    video_id: str
    snippets: list[dict] = field(default_factory=list)
    ready_until: float = 0.0
    complete: bool = False
    error: str | None = None
    stop: threading.Event = field(default_factory=threading.Event)


class WhisperRecognizer:
    """faster-whisper modeli; birinçi işlatilganda ~145 MB yuklab olinadi."""

    def __init__(self) -> None:
        from faster_whisper import WhisperModel

        self._model = WhisperModel(
            MODEL_NAME, device="cpu", compute_type="int8", cpu_threads=CPU_THREADS, download_root=MODEL_DIR
        )

    def recognize(self, samples, language: str | None) -> tuple[list[tuple[float, float, str]], str]:
        """Audio böligidagi işonçli tanilgan gaplarni va aniqlangan tilni qaytaradi."""
        segments, info = self._model.transcribe(samples, language=language, vad_filter=True, beam_size=1)
        return [(s.start, s.end, s.text.strip()) for s in segments if s.avg_logprob >= MIN_CONFIDENCE], info.language


class TranscriptionService:
    """Bir vaqtda bitta video matnini fonda, boşidan ketma-ket tayyorlaydi."""

    def __init__(self, recognizer_factory=WhisperRecognizer, downloader=AudioSource, decoder=read_chunk) -> None:
        self._recognizer_factory = recognizer_factory
        self._downloader = downloader
        self._decoder = decoder
        self._recognizer = None
        self._recognizer_lock = threading.Lock()
        self._lock = threading.Lock()
        self._job: Transcript | None = None

    def get(self, video_id: str) -> Transcript | None:
        """Şu video uçun boşlangan işni qaytaradi."""
        with self._lock:
            return self._job if self._job and self._job.video_id == video_id else None

    def start(self, video_id: str) -> Transcript:
        """Tanişni boşlaydi; boşqa video işi töxtatiladi."""
        with self._lock:
            if self._job and self._job.video_id == video_id:
                return self._job
            if self._job:
                self._job.stop.set()
            job = self._job = Transcript(video_id)
        threading.Thread(target=self._run, args=(job,), daemon=True, name=f"whisper-{video_id}").start()
        return job

    def stop_other(self, video_id: str) -> None:
        """Boşqa video oçilganda eski işni töxtatadi."""
        with self._lock:
            if self._job and self._job.video_id != video_id:
                self._job.stop.set()
                self._job = None

    def _run(self, job: Transcript) -> None:
        try:
            with tempfile.TemporaryDirectory(prefix="yt_whisper_", ignore_cleanup_errors=True) as folder:
                source = self._downloader(job.video_id, folder, job.stop)
                self._recognize_chunks(job, source)
        except AudioUnavailableError as e:
            logger.warning("[Whisper] %s: %s", job.video_id, e)
            job.error = AUDIO_FAILED
        except Exception:  # fon oqimi çegarasi: sabab logda, foydalanuvçiga tuşunarli xabar
            logger.exception("[Whisper] Recognition failed for %s", job.video_id)
            job.error = RECOGNITION_FAILED

    def _recognize_chunks(self, job: Transcript, source) -> None:
        with self._recognizer_lock:
            if self._recognizer is None:
                self._recognizer = self._recognizer_factory()
        language, offset = None, 0.0
        while not job.stop.is_set():
            samples = self._decoder(source, offset, CHUNK_SECONDS)
            if len(samples) == 0:
                break
            found, detected = self._recognizer.recognize(samples, language)
            if found:
                language = language or detected
            for start, end, text in found:
                job.snippets.append({"start": round(offset + start, 2), "duration": round(end - start, 2),
                                     "text": text, "source_lang": language})
            offset += CHUNK_SECONDS
            job.ready_until = offset
        if not job.stop.is_set():
            job.error = None if job.snippets else NO_SPEECH
            job.complete = True


transcription_service = TranscriptionService()
