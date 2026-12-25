"""Ajratilgan ovoz va fondan dublyaj ostida çalinadigan yölkani yiğiş."""

import numpy as np

FADE_SECONDS = 0.15
SPEECH_MARGIN_SECONDS = 0.25


def speech_gain(length: int, rate: int, offset: float, spans: list[tuple[float, float]]) -> np.ndarray:
    """Nutq bor joyda 0, yöq joyda 1 böladigan silliq köpaytuvçi.

    Args:
        length: Namunalar soni.
        rate: Namuna çastotasi (Hz).
        offset: Bölikning videodagi boşlaniş vaqti (soniya).
        spans: Nutq oraliqlari, video vaqti böyiça.
    """
    gain = np.ones(length, np.float32)
    for start, end in spans:
        first = int(max(0.0, start - offset - SPEECH_MARGIN_SECONDS) * rate)
        last = int(max(0.0, end - offset + SPEECH_MARGIN_SECONDS) * rate)
        gain[first:last] = 0.0
    width = max(1, int(FADE_SECONDS * rate))
    # Keskin kesilgan joyda "çirt" etgan tovuş eşitiladi
    total = np.cumsum(np.pad(gain.astype(np.float64), (width // 2 + 1, width - width // 2), mode="edge"))
    smooth = ((total[width:] - total[:-width]) / width)[:length].astype(np.float32)
    return np.minimum(smooth, gain) if spans else gain


def mix_background(vocals: np.ndarray, background: np.ndarray, gain: np.ndarray) -> np.ndarray:
    """Fonga nutq bölmagan joydagi ovozlarni (kulgi, qöşiq) qöşadi."""
    return np.clip(background + vocals * gain, -1.0, 1.0)
