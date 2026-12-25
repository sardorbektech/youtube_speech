"""Asl suxandon ohangini (balandlik, kuç) Edge TTS parametrlariga ötkaziş."""

from dataclasses import dataclass

# Asl nutqda gaplar orasidagi farq odatda ±3–5 yarim ton: şuning köp qismi ötkaziladi,
# çegara esa olqiş va kulgidan kelgan xato ölçovlarni kesadi
PITCH_TRANSFER = 0.8
MAX_SEMITONES = 4.0
MAX_VOLUME_PERCENT = 30
MAX_RATE_PERCENT = 12

PITCH_STEP = 3
VOLUME_STEP = 5
RATE_STEP = 3


@dataclass(frozen=True)
class ProsodyOffsets:
    """Gapning şu odam odatiy nutqidan farqi, TTS birliklarida."""

    rate: int = 0
    pitch: int = 0
    volume: int = 0


def _quantize(value: float, step: int, limit: float) -> int:
    return round(max(-limit, min(limit, value)) / step) * step


def offsets_from_deviation(semitones: float, decibels: float, base_hz: float) -> ProsodyOffsets:
    """Ohang farqini TTS özgarişlariga aylantiradi.

    Args:
        semitones: Ovoz balandligi odatdagidan neça yarim ton farq qiladi.
        decibels: Ovoz kuçi odatdagidan neça dB farq qiladi.
        base_hz: TTS ovozining odatiy balandligi; bir xil yarim ton past ovozda kamroq Hz.

    Returns:
        Çegaralangan va yaxlitlangan ProsodyOffsets.
    """
    # Hayajonda odam ham baland, ham tezroq gapiradi; sokin gapda aksinça
    energy = semitones / 4 + decibels / 6
    shift = max(-MAX_SEMITONES, min(MAX_SEMITONES, semitones * PITCH_TRANSFER))
    hertz = base_hz * (2 ** (shift / 12) - 1)
    return ProsodyOffsets(
        rate=_quantize(energy * 6, RATE_STEP, MAX_RATE_PERCENT),
        pitch=_quantize(hertz, PITCH_STEP, base_hz),
        volume=_quantize(decibels * 5, VOLUME_STEP, MAX_VOLUME_PERCENT),
    )
