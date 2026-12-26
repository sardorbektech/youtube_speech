"""Kelgusi gaplarni oldindan aktyor tembriga ötkazuvçi navbat.

Pleyerga faqat tayyor fayl manzili beriladi: ötkaziş ulgurmasa, gap oddiy ovozda aytiladi.
"""

import asyncio
import os
import time
from dataclasses import dataclass

from .logger import get_logger
from .speech_style import SpeechStyle
from .tts_engine import AUDIO_CACHE_DIR, MIN_AUDIO_BYTES, tts_engine

logger = get_logger("timbre_queue")

# Gapga şunça vaqt qolganda ötkazişni boşlaş foydasiz: u oddiy ovozda aytilib böladi
MIN_LEAD_SECONDS = 6.0


@dataclass(frozen=True)
class TimbreLine:
    """Tembrga ötkazilişi kerak bölgan gap."""

    start: float
    text: str
    style: SpeechStyle


class TimbreQueue:
    """Tomoşabinga öng yaqin, lekin hali ulgurişi mumkin bölgan gapni birinçi bajaradi."""

    def __init__(self, engine=tts_engine) -> None:
        self._engine = engine
        self._video_id: str | None = None
        self._lines: dict[float, TimbreLine] = {}
        self._failed: set[str] = set()
        self._task: asyncio.Task | None = None
        self.position = 0.0
        self.version = 0

    def move(self, video_id: str, position: float) -> None:
        """Tomoşabin joyini yangilaydi; boşqa video bölsa navbatni tozalaydi."""
        if video_id != self._video_id:
            self._video_id = video_id
            self._lines.clear()
            self._failed.clear()
        self.position = position

    def ready_style(self, line: TimbreLine, plain: SpeechStyle) -> SpeechStyle:
        """Ötkazilgan fayl bor bölsa uning uslubini, aks holda oddiysini qaytarib, gapni navbatga qöyadi."""
        if self.is_ready(line):
            return line.style
        if self._engine.get_audio_filename(line.text, line.style) not in self._failed:
            self._lines[line.start] = line
            self._ensure_worker()
        return plain

    def is_ready(self, line: TimbreLine) -> bool:
        """Gapning ötkazilgan fayli keşda bormi."""
        path = os.path.join(AUDIO_CACHE_DIR, self._engine.get_audio_filename(line.text, line.style))
        return os.path.exists(path) and os.path.getsize(path) > MIN_AUDIO_BYTES

    def _ensure_worker(self) -> None:
        if self._task is None or self._task.done():
            try:
                self._task = asyncio.get_running_loop().create_task(self._work())
            except RuntimeError:
                # Sinxron endpoint'dan çaqirilgan: keyingi async sörov navbatni işga tuşiradi
                logger.debug("No running loop, the timbre queue starts with the next request")

    def _next(self) -> TimbreLine | None:
        earliest = self.position + MIN_LEAD_SECONDS
        # Ötib ketgan gaplar ham kerak emas: orqaga qaytilsa, server ularni yana navbatga qöyadi
        self._lines = {start: line for start, line in self._lines.items() if start >= earliest}
        return self._lines.pop(min(self._lines)) if self._lines else None

    async def _work(self) -> None:
        while line := self._next():
            if self.is_ready(line):
                continue
            filename = self._engine.get_audio_filename(line.text, line.style)
            started = time.monotonic()
            result = await self._engine.generate_speech_async(line.text, line.style)
            if result and result["filename"] == filename:
                self.version += 1
                logger.info("[Timbre] Line at %.1f s converted in %.1f s, %.0f s ahead",
                            line.start, time.monotonic() - started, line.start - self.position)
            else:
                self._failed.add(filename)


timbre_queue = TimbreQueue()
