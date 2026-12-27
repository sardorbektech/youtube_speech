"""Suxandonlarni fonda, körilayotgan joydan boşlab aniqlovçi xizmat."""

import json
import os
import re
import tempfile
import threading
from dataclasses import dataclass, field

from ..logger import get_logger
from .audio_source import AudioSource, AudioUnavailableError, read_chunk
from .models import models_available
from .speaker_map import CHUNK_SECONDS, SegmentVoice, SpeakerMap
from .worker import ProcessAnalyzer

logger = get_logger("speakers")

CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "cache", "speakers", "v3"))
# Papkadagi versiya tahlil usuli özgarsa oşiriladi, eski natijalar işlatilmaydi
VIDEO_ID_RE = re.compile(r"^[\w-]{11}$")

MODEL_MISSING = "Ovoz ajratiş modeli topilmadi. install.py ni işga tuşiring"
AUDIO_FAILED = "Video audiosini olib bölmadi, bitta ovoz işlatilmoqda"
ANALYSIS_FAILED = "Suxandonlarni ajratib bölmadi, bitta ovoz işlatilmoqda"


# Tarmoq uzilsa, tahlil butunlay töxtamay, şunça soniyadan keyin qayta uriniladi
RETRY_SECONDS = (5, 20, 60)


# Tomoşabindan bunça oldinga ketgaç, tahlil kutadi: uzun videoda protsessor ovozlaştirişga kerak
AHEAD_SECONDS = 1800
AHEAD_CHECK_SECONDS = 2.0


@dataclass
class _Job:
    video_id: str
    position: float = 0.0
    status: str = "running"
    error: str | None = None
    version: int = 0
    result: SpeakerMap = field(default_factory=SpeakerMap)
    stop: threading.Event = field(default_factory=threading.Event)


class SpeakerService:
    """Bir vaqtda bitta video uçun işlaydi: yangi video avvalgisini töxtatadi."""

    def __init__(self, cache_dir: str = CACHE_DIR, analyzer_factory=None, downloader=AudioSource,
                 decoder=read_chunk) -> None:
        self._cache_dir = cache_dir
        self._analyzer_factory = analyzer_factory or _load_analyzer
        self._downloader = downloader
        self._decoder = decoder
        self._analyzer = None
        self._analyzer_lock = threading.Lock()
        self._lock = threading.RLock()
        self._job: _Job | None = None

    def start(self, video_id: str, position: float) -> None:
        """Video tahlilini boşlaydi yoki davom etayotgan bölsa faqat joyini yangilaydi."""
        with self._lock:
            if self._job and self._job.video_id == video_id:
                self._job.position = position
                return
            self.stop()
            job = self._job = _Job(video_id, position)
            if not VIDEO_ID_RE.fullmatch(video_id):
                job.status, job.error = "failed", AUDIO_FAILED
                return
            cached = self._load(video_id)
            if cached:
                job.result = cached
                job.version = 1
                if cached.complete:
                    job.status = "done"
                    return
        threading.Thread(target=self._run, args=(job,), daemon=True, name=f"speakers-{video_id}").start()

    def stop(self) -> None:
        """Joriy tahlilni töxtatadi."""
        with self._lock:
            if self._job:
                self._job.stop.set()
                self._job = None

    def close(self) -> None:
        """Server yopilganda tahlilni va uning jarayonini darhol töxtatadi."""
        self.stop()
        with self._analyzer_lock:
            analyzer, self._analyzer = self._analyzer, None
        if analyzer is not None and hasattr(analyzer, "close"):
            analyzer.close()

    def status(self, video_id: str) -> dict:
        """Popup va kengaytma uçun holat: running, done, failed yoki off."""
        with self._lock:
            job = self._job
            if not job or job.video_id != video_id:
                return {"status": "off", "error": None, "version": 0, "speakers": 0}
            return {"status": job.status, "error": job.error, "version": job.version,
                    "speakers": len(job.result.speakers)}

    def is_pending(self, video_id: str, start: float, end: float) -> bool:
        """Şu gapning suxandoni hali aniqlanayotganmi."""
        with self._lock:
            job = self._job
            if not job or job.video_id != video_id or job.status != "running":
                return False
            return not job.result.covers(start, end)

    def speech_spans(self, video_id: str, start: float, end: float) -> list[tuple[float, float]] | None:
        """Oraliqdagi nutq joylari; hali tahlil qilinayotgan bölsa None, tahlil yöq bölsa butun oraliq."""
        with self._lock:
            if self.is_pending(video_id, start, end):
                return None
            job = self._job
            if not job or job.video_id != video_id or not job.result.covers(start, end):
                return [(start, end)]
            return [(t.start, t.end) for t in job.result.turns if t.end > start and t.start < end]

    def voice_for(self, video_id: str, start: float, end: float) -> SegmentVoice | None:
        """Gapni aytgan odamni qaytaradi; aniqlanmagan bölsa None."""
        with self._lock:
            job = self._job
            if not job or job.video_id != video_id or not job.result.covers(start, end):
                return None
            return job.result.voice_for(start, end)

    def speaker_spans(self, video_id: str, speaker: int) -> list[tuple[float, float]]:
        """Şu odam gapirgan hamma oraliqlar."""
        with self._lock:
            job = self._job
            if not job or job.video_id != video_id:
                return []
            return [(t.start, t.end) for t in job.result.turns if t.speaker == speaker]

    def _run(self, job: _Job) -> None:
        for pause in (*RETRY_SECONDS, None):
            try:
                self._analyze(job)
                return
            except AudioUnavailableError as e:
                if pause is None or job.stop.is_set():
                    self._fail(job, AUDIO_FAILED, e)
                    return
                logger.warning("[Speakers] %s: %s, retrying in %d s", job.video_id, e, pause)
                job.stop.wait(pause)

    def _analyze(self, job: _Job) -> None:
        try:
            with tempfile.TemporaryDirectory(prefix="yt_speaker_", ignore_cleanup_errors=True) as folder:
                analyzer = self._get_analyzer()
                source = self._downloader(job.video_id, folder, job.stop)
                self._process_chunks(job, analyzer, source)
        except AudioUnavailableError:
            raise
        except FileNotFoundError as e:
            self._fail(job, MODEL_MISSING, e)
        except Exception as e:  # fon oqimi çegarasi: xato dublyajni töxtatmasligi kerak
            if job.stop.is_set():
                return
            logger.exception("[Speakers] Analysis crashed for %s", job.video_id)
            with self._analyzer_lock:
                self._analyzer = None
            self._fail(job, ANALYSIS_FAILED, e)

    def _process_chunks(self, job: _Job, analyzer, source) -> None:
        last_chunk: int | None = None
        while not job.stop.is_set():
            index = _next_chunk(job, last_chunk)
            if index is None:
                break
            if index * CHUNK_SECONDS > job.position + AHEAD_SECONDS:
                job.stop.wait(AHEAD_CHECK_SECONDS)
                continue
            samples = self._decoder(source, index * CHUNK_SECONDS, CHUNK_SECONDS)
            if len(samples) == 0:
                last_chunk = index if last_chunk is None else min(last_chunk, index)
                continue
            # Oğir hisob nusxada bajariladi, öqiyotganlar yarim natijani körmaydi
            with self._lock:
                draft = SpeakerMap.from_dict(job.result.to_dict())
            analyzer.process(samples, index * CHUNK_SECONDS, draft)
            draft.chunks.append(index)
            with self._lock:
                job.result = draft
                job.version += 1
            self._save(job)
        if not job.stop.is_set():
            with self._lock:
                job.result.complete = True
            self._save(job)
            with self._lock:
                job.status = "done"
                job.version += 1
            logger.info("[Speakers] %s done: %d speakers", job.video_id, len(job.result.speakers))

    def _get_analyzer(self):
        with self._analyzer_lock:
            if self._analyzer is None:
                self._analyzer = self._analyzer_factory()
            return self._analyzer

    def _fail(self, job: _Job, message: str, cause: Exception) -> None:
        if job.stop.is_set():
            return
        logger.warning("[Speakers] %s: %s", job.video_id, cause)
        with self._lock:
            job.status, job.error = "failed", message
            job.version += 1

    def _load(self, video_id: str) -> SpeakerMap | None:
        path = os.path.join(self._cache_dir, f"{video_id}.json")
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as f:
                return SpeakerMap.from_dict(json.load(f))
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.warning("[Speakers] Ignoring broken cache %s: %s", path, e)
            return None

    def _save(self, job: _Job) -> None:
        os.makedirs(self._cache_dir, exist_ok=True)
        path = os.path.join(self._cache_dir, f"{job.video_id}.json")
        temporary = f"{path}.{threading.get_ident()}.tmp"
        with self._lock:
            data = job.result.to_dict()
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(temporary, path)


def _next_chunk(job: _Job, last_chunk: int | None) -> int | None:
    """Tomoşabin turgan joydan keyingi, keyin esa video boşidagi böş bölikni tanlaydi."""
    done = set(job.result.chunks)
    index = int(job.position // CHUNK_SECONDS)
    while index in done:
        index += 1
    if last_chunk is None or index < last_chunk:
        return index
    return next((i for i in range(last_chunk) if i not in done), None)


def _load_analyzer():
    if not models_available():
        raise FileNotFoundError("speaker models are missing, run install.py")
    return ProcessAnalyzer()


speaker_service = SpeakerService()
