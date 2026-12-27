"""Gaplar navbati va video boşlanişi uçun kerakli zaxira hisobi (modelsiz, sof hisob)."""

import math
from dataclasses import dataclass

from ..speech_style import SpeechStyle, estimate_duration

# Tezlik özgarib turadi: hisobga ehtiyot uluşi qöşiladi
SAFETY = 1.15


@dataclass
class Line:
    """Aytilişi kerak bölgan bitta gap."""

    start: float
    end: float
    text: str
    emotion: str = ""
    window: float = 0.0
    # Tayyor bölgan ovoz: keyin suxandon xaritasi özgarsa ham almaşmaydi
    style: SpeechStyle | None = None
    filename: str = ""
    attempts: int = 0

    @property
    def is_ready(self) -> bool:
        """Audio fayli tayyormi."""
        return bool(self.filename)


def line_key(start: float) -> float:
    """Bir gapning barqaror kaliti."""
    return round(start, 2)


def pending_work(
    lines: dict[float, Line], untranslated: list[tuple[float, float]], position: float, until: float = math.inf
) -> list[tuple[float, float]]:
    """Hali aytilmagan nutq: (boşlaniş vaqti, taxminiy uzunligi), vaqt tartibida.

    Args:
        lines: Tarjimasi tayyor gaplar.
        untranslated: Tarjimasi hali kelmagan subtitrlar oraliğlari.
        position: Tomoşabin joyi; undan oldingi gaplar kerak emas.
        until: Şu vaqtdan keyin boşlanadigan gaplar hisobga olinmaydi.
    """
    work = [(line.start, estimate_duration(line.text)) for line in lines.values()
            if not line.is_ready and line.end > position and line.start < until]
    work += [(start, end - start) for start, end in untranslated if end > position and start < until]
    return sorted(work)


def seconds_to_wait(work: list[tuple[float, float]], position: float, speed: float, rate: float = 1.0) -> float:
    """Video uzilmay ketişi uçun yana neça soniya kutiş kerak.

    Args:
        work: `pending_work` natijasi.
        position: Tomoşabin joyi.
        speed: Bir soniya nutqqa ketadigan soniya.
        rate: Videoning ijro tezligi.
    """
    spent = wait = 0.0
    for start, seconds in work:
        spent += seconds * speed * SAFETY
        wait = max(wait, spent - max(0.0, start - position) / rate)
    return wait
