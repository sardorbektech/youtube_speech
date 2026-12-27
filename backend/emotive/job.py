"""Bitta video navbatining holati."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..speech_style import SpeechStyle
from .schedule import Line

# Kattaroq siljiş — ijro emas, sakraş
JUMP_SECONDS = 8.0

# (gap, kutmaslik) -> ovoz; suxandoni hali aniqlanmagan bölsa None
StyleChooser = Callable[[Line, bool], SpeechStyle | None]


@dataclass(frozen=True)
class VoiceChoice:
    """Foydalanuvçi tanlagan ovoz va daraja, hamda gapga ovoz beradigan funksiya."""

    voice: str
    quality: str
    style_of: StyleChooser

    def same_as(self, other: "VoiceChoice") -> bool:
        """Tayyor gaplar yaroqli qoladimi."""
        return (self.voice, self.quality) == (other.voice, other.quality)


@dataclass
class Job:
    """Bitta videoning navbati."""

    video_id: str
    choice: VoiceChoice
    lines: dict[float, Line] = field(default_factory=dict)
    # Tarjimasi hali kelmagan subtitrlar; `known` — uçragan hammasi
    subtitles: dict[float, tuple[float, float]] = field(default_factory=dict)
    known: set[float] = field(default_factory=set)
    is_translating: bool = False
    position: float = 0.0
    error: str | None = None
    seen_at: float = field(default_factory=time.monotonic)
    # Video oxirgi marta qaçon siljigan: kutiş şundan ölçanadi
    moved_at: float = field(default_factory=time.monotonic)
    is_playing: bool = False
    stopped: bool = False

    def move(self, position: float) -> None:
        """Tomoşabin joyini yangilaydi."""
        shift = position - self.position
        self.seen_at = time.monotonic()
        if shift:
            self.moved_at = self.seen_at
            self.is_playing = 0 < shift < JUMP_SECONDS
        self.position = position

    def waited(self) -> float:
        """Video neça soniyadan beri joyida turibdi."""
        return time.monotonic() - self.moved_at
