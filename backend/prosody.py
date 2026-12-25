"""Asl suxandon ohangini (balandlik, kuç) Edge TTS parametrlariga ötkaziş."""

from dataclasses import dataclass

# Kiçik çegaralar: bundan oşsa Edge ovozi sun'iy eşitiladi
MAX_PITCH_HZ = 12
MAX_VOLUME_PERCENT = 15
MAX_RATE_PERCENT = 6

PITCH_STEP = 3
VOLUME_STEP = 5
RATE_STEP = 3


@dataclass(frozen=True)
class ProsodyOffsets:
    """Gapning şu odam odatiy nutqidan farqi, TTS birliklarida."""

    rate: int = 0
    pitch: int = 0
    volume: int = 0


def _quantize(value: float, step: int, limit: int) -> int:
    return max(-limit, min(limit, round(value / step) * step))


def offsets_from_deviation(semitones: float, decibels: float) -> ProsodyOffsets:
    """Ohang farqini kiçik TTS özgarişlariga aylantiradi.

    Args:
        semitones: Ovoz balandligi odatdagidan neça yarim ton farq qiladi.
        decibels: Ovoz kuçi odatdagidan neça dB farq qiladi.

    Returns:
        Çegaralangan va yaxlitlangan ProsodyOffsets.
    """
    # Hayajonda odam ham baland, ham tezroq gapiradi; sokin gapda aksinça
    energy = semitones / 4 + decibels / 6
    return ProsodyOffsets(
        rate=_quantize(energy * 3, RATE_STEP, MAX_RATE_PERCENT),
        pitch=_quantize(semitones * 3, PITCH_STEP, MAX_PITCH_HZ),
        volume=_quantize(decibels * 2, VOLUME_STEP, MAX_VOLUME_PERCENT),
    )
