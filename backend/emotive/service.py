"""Inglizça gaplarni oldindan ovozlaştirib boradigan xizmat.

Bir vaqtda bitta video uçun işlaydi. Xatoda boşqa ovozga özi ötmaydi: foydalanuvçi qarorini kutadi.
"""

import os
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import BrokenExecutor

from ..logger import get_logger
from ..speech_style import SpeechStyle, fit_to_window
from .audio_file import save_speech
from .job import Job, VoiceChoice
from .quality import QUALITIES, Quality
from .schedule import Line, line_key, pending_work, seconds_to_wait

logger = get_logger("emotive")

VIDEO_ID_RE = re.compile(r"^[\w-]{11}$")
LINE_ATTEMPTS = 3
# Sahifa yopilgan bölsa, protsessor behuda band bölmasin
ABANDONED_SECONDS = 120.0
IDLE_CHECK_SECONDS = 0.5
# Eski ölçovlarning har yangi gapdan keyin qoladigan uluşi
SPEED_MEMORY = 0.85
READY_BEHIND_SECONDS = 30.0
READY_AHEAD_SECONDS = 300.0
# Kutiş vaqti şu oraliqdagi gaplardan hisoblanadi: 12 soatlik video soatlab kuttirmaydi
RESERVE_SECONDS = 600.0
# Bundan uzoqdagi gaplar hali tarjima ham, ovozlaştiriş ham qilinmaydi
WORK_AHEAD_SECONDS = 1800.0
# Tez darajada suxandon şunça kutiladi, keyin gap standart ovozda aytiladi
SPEAKER_WAIT_SECONDS = 45.0
URGENT_SECONDS = 10.0

MODEL_MISSING = "Inglizça ovoz modeli topilmadi. scripts/build_english_voices.py ni işga tuşiring"
MODEL_CRASHED = "Inglizça ovoz modeli işlamay qoldi"
MODEL_STUCK = "Inglizça ovoz modeli javob bermayapti"
LINE_FAILED = "Inglizça ovoz modeli bir gapni ayta olmadi"


class EmotiveService:
    """Navbat, holat va foydalanuvçi qarori."""

    def __init__(self, audio_dir: str, filename_of: Callable[[str, SpeechStyle], str],
                 qualities: dict[str, Quality] = QUALITIES) -> None:
        self._audio_dir = audio_dir
        self._filename_of = filename_of
        self._qualities = qualities
        self._model = None
        self._model_quality = ""
        self._job: Job | None = None
        self._changed = threading.Condition(threading.RLock())
        self._speed: float | None = None
        # Sarflangan va aytilgan soniyalar yiğindisi (eskilari sekin unutiladi)
        self._spent = self._spoken = 0.0
        # Foydalanuvçi Edge ovoziga ruxsat bergan videolar va öşa paytdagi daraja
        self._edge_videos: dict[str, str] = {}

    def uses_local(self, video_id: str, lang: str, quality: str | None = None) -> bool:
        """Şu video kompyuterdagi modelda aytiladimi. Boşqa daraja tanlansa, Edge ruxsati bekor böladi."""
        if quality and self._edge_videos.get(video_id, quality) != quality:
            del self._edge_videos[video_id]
        return lang == "en" and video_id not in self._edge_videos

    def start(self, video_id: str, position: float, choice: VoiceChoice) -> None:
        """Video navbatini oçadi; takroriy çaqiruv faqat joy va ovoz tanlovini yangilaydi."""
        with self._changed:
            job = self._job
            if job and job.video_id == video_id:
                if not job.choice.same_as(choice):
                    for line in job.lines.values():
                        line.style, line.filename, line.attempts = None, "", 0
                    job.error = self._missing(choice)
                    job.moved_at = time.monotonic()
                job.choice = choice
                job.move(position)
                self._changed.notify_all()
                return
            self.stop()
            if not VIDEO_ID_RE.fullmatch(video_id):
                return
            self._job = job = Job(video_id, choice, position=position)
            job.error = self._missing(choice)
            threading.Thread(target=self._run, args=(job,), daemon=True, name="emotive").start()

    def _missing(self, choice: VoiceChoice) -> str | None:
        return None if self._qualities[choice.quality].is_available() else MODEL_MISSING

    def stop(self) -> None:
        """Navbatni töxtatadi; model keyingi video uçun yuklangan qoladi."""
        with self._changed:
            if self._job:
                self._job.stopped = True
                self._job = None
                self._changed.notify_all()

    def close(self) -> None:
        """Server yopilganda model jarayonini ham töxtatadi."""
        self.stop()
        self._drop_model()

    def expect(self, video_id: str, spans: Iterable[tuple[float, float]]) -> None:
        """Videoning hamma subtitrlari: qolgan iş hajmi şundan hisoblanadi."""
        with self._changed:
            if self._job and self._job.video_id == video_id:
                new = {line_key(start): (start, end) for start, end in spans if line_key(start) not in self._job.known}
                self._job.subtitles.update(new)
                self._job.known.update(new)

    def untranslated(self, video_id: str) -> set[float]:
        """Tomoşabin joyidan keyingi yaqin subtitrlardan tarjimasi hali kelmaganlari (kalitlari)."""
        with self._changed:
            job = self._job
            if not job or job.video_id != video_id:
                return set()
            until = job.position + WORK_AHEAD_SECONDS
            return {key for key, (start, end) in job.subtitles.items() if end > job.position and start < until}

    def has_untranslated(self, video_id: str) -> bool:
        """Video hali oçiq va tarjimasi kelmagan subtitri bormi."""
        with self._changed:
            job = self._job
            return bool(job and job.video_id == video_id and job.subtitles)

    def set_translating(self, video_id: str, is_translating: bool) -> None:
        """Kelgusi qismlar fonda tarjima qilinayotganini belgilaydi."""
        with self._changed:
            if self._job and self._job.video_id == video_id:
                self._job.is_translating = is_translating

    def mark_translated(self, video_id: str, starts: Iterable[float]) -> None:
        """Bu subtitrlar tarjimadan ötdi: endi kutilmaydi, gapi böş çiqqan bölsa ham."""
        with self._changed:
            if self._job and self._job.video_id == video_id:
                for start in starts:
                    self._job.subtitles.pop(line_key(start), None)

    def add(self, video_id: str, line: Line, replace: bool = True) -> SpeechStyle | None:
        """Gapni navbatga qöyadi.

        Args:
            video_id: Video.
            line: Yangi gap.
            replace: False bölsa, öşa vaqtdagi mavjud gap özgarmaydi.

        Returns:
            Gap allaqaçon tayyor bölsa, uning ovozi.
        """
        with self._changed:
            job = self._job
            if not job or job.video_id != video_id or not line.text.strip():
                return None
            key = line_key(line.start)
            known = job.lines.get(key)
            if known and (known.text == line.text or not replace):
                return known.style if known.is_ready else None
            job.lines[key] = line
            self._changed.notify_all()
            return None

    def decide(self, video_id: str, use_edge: bool) -> bool:
        """Xatodan keyingi qaror: Edge'ga ruxsat yoki qayta uriniş. Video boşqa bölsa False."""
        with self._changed:
            job = self._job
            if not job or job.video_id != video_id:
                return False
            if use_edge:
                self._edge_videos[video_id] = job.choice.quality
                self.stop()
                return True
            job.error = self._missing(job.choice)
            job.moved_at = time.monotonic()
            for line in job.lines.values():
                line.attempts = 0
            self._changed.notify_all()
            return True

    def status(self, video_id: str, position: float, rate: float = 1.0) -> dict:
        """Kengaytma uçun holat, kutiş vaqti va tayyor gaplar; joy ham şu yerda yangilanadi."""
        with self._changed:
            job = self._job
            if not job or job.video_id != video_id:
                return {"status": "off", "error": None, "wait": None, "lines": []}
            job.move(position)
            self._changed.notify_all()
            untranslated = list(job.subtitles.values()) if job.is_translating else []
            work = pending_work(job.lines, untranslated, position, position + RESERVE_SECONDS)
            wait = self._wait(job, work, rate)
            ready = [
                {"start": line.start, "text": line.text, "audio_url": f"/api/audio/{line.filename}"}
                for line in job.lines.values()
                if line.is_ready and position - READY_BEHIND_SECONDS <= line.end
                and line.start <= position + READY_AHEAD_SECONDS
            ]
            state = "failed" if job.error else "working" if work else "done"
            return {"status": state, "error": job.error, "wait": wait, "lines": ready}

    def _wait(self, job: Job, work: list[tuple[float, float]], rate: float) -> float | None:
        """Video boşlanişigaça qolgan soniya; tezlik hali ölçanmagan bölsa None."""
        if not work:
            return 0.0
        is_measured = self._speed is not None and self._model_quality == job.choice.quality
        wait = seconds_to_wait(work, job.position, self._speed, rate) if is_measured else None
        limit = self._qualities[job.choice.quality].max_wait
        if limit is None:
            return wait
        left = limit - job.waited()
        if left <= 0:
            return 0.0
        return None if wait is None else min(wait, left)

    def _is_urgent(self, job: Job, line: Line) -> bool:
        """Tez darajada suxandon aniqlanişini yana kutiş videoni uşlab qoladimi."""
        if self._qualities[job.choice.quality].max_wait is None:
            return False
        near = line.start - job.position < (URGENT_SECONDS if job.is_playing else RESERVE_SECONDS)
        return near and (job.is_playing or job.waited() > SPEAKER_WAIT_SECONDS)

    def _next(self, job: Job) -> tuple[Line, SpeechStyle] | None:
        if job.error or time.monotonic() - job.seen_at > ABANDONED_SECONDS:
            return None
        waiting = [line for line in job.lines.values()
                   if not line.is_ready and line.end > job.position and line.start < job.position + WORK_AHEAD_SECONDS]
        for line in sorted(waiting, key=lambda item: item.start):
            style = job.choice.style_of(line, self._is_urgent(job, line))
            if style:
                return line, fit_to_window(style, line.text, line.window)
        return None

    def _run(self, job: Job) -> None:
        while not job.stopped:
            with self._changed:
                task = self._next(job)
                if task is None:
                    # Suxandon aniqlangani haqida xabar kelmaydi, şuning uçun vaqti-vaqti bilan qaraladi
                    self._changed.wait(IDLE_CHECK_SECONDS)
                    continue
            self._make(job, *task)

    def _make(self, job: Job, line: Line, style: SpeechStyle) -> None:
        choice = job.choice
        filename = self._filename_of(line.text, style)
        path = os.path.join(self._audio_dir, filename)
        if not os.path.exists(path):
            line.attempts += 1
            failure = self._synthesize(choice.quality, line, style, path)
            if failure:
                with self._changed:
                    if line.attempts >= LINE_ATTEMPTS and not job.stopped and job.choice.same_as(choice):
                        job.error = failure
                        logger.error("[Emotive] %s stopped: %s", job.video_id, failure)
                return
        with self._changed:
            # Ovoz şu orada almaştirilgan bölsa, bu yozuv endi kerak emas
            if job.choice.same_as(choice):
                line.style, line.filename = style, filename

    def _open_model(self, quality: str) -> None:
        if self._model is not None and self._model_quality == quality:
            return
        self._drop_model()
        with self._changed:
            if self._model_quality != quality:
                self._speed, self._spent, self._spoken = None, 0.0, 0.0
            self._model_quality = quality
        self._model = self._qualities[quality].create()
        self._model.wait_ready()

    def _synthesize(self, quality: str, line: Line, style: SpeechStyle, path: str) -> str | None:
        """Gapni aytib faylga yozadi; xatoda foydalanuvçiga aytiladigan sababni qaytaradi."""
        try:
            self._open_model(quality)
            model = self._model
            voice = style.voice.partition("-")[2]
            started = time.monotonic()
            samples = model.speak(line.text, voice, style.emotion, line.attempts)
            elapsed = time.monotonic() - started
            save_speech(samples, path, model.sample_rate, 1 + max(0, style.rate) / 100)
        except TimeoutError:
            logger.warning("[Emotive] The model gave no answer, restarting it")
            self._drop_model()
            return MODEL_STUCK
        except (BrokenExecutor, RuntimeError, OSError, subprocess.SubprocessError, ValueError) as e:
            logger.warning("[Emotive] Attempt %d failed: %s: %s", line.attempts, type(e).__name__, str(e)[:200])
            if isinstance(e, BrokenExecutor):
                self._drop_model()
                return MODEL_CRASHED
            return LINE_FAILED
        self._learn(elapsed, len(samples) / model.sample_rate)
        return None

    def _learn(self, elapsed: float, seconds: float) -> None:
        # Yiğindilar nisbati: qisqa gapning doimiy sarfi butun taxminni sakratib yubormaydi
        with self._changed:
            self._spent = self._spent * SPEED_MEMORY + elapsed
            self._spoken = self._spoken * SPEED_MEMORY + seconds
            self._speed = self._spent / self._spoken
        logger.info("[Emotive] %.1f s of speech in %.1f s", seconds, elapsed)

    def _drop_model(self) -> None:
        model, self._model = self._model, None
        if model is not None:
            model.close()
