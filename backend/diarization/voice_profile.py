"""Ovoz balandligi (F0) va kuçini ölçaş, jinsni taxminlaş."""

import numpy as np

SAMPLE_RATE = 16000
FRAME = 640
HOP = 320
FFT = 2048
MIN_F0 = 65
MAX_F0 = 350
MIN_PERIODICITY = 0.6
OCTAVE_PEAK_RATIO = 0.9

HIST_EDGES = np.arange(MIN_F0, MAX_F0 + 6, 5)

# Olqişlaş va kulgi medianani yuqoriga suradi, 40-kvantil esa barqaror (sinovda: erkaklar 123–155, ayollar 173–207 Hz)
GENDER_QUANTILE = 0.40
MALE_BELOW_HZ = 162
FEMALE_ABOVE_HZ = 168
MIN_GENDER_FRAMES = 25


def pitch_track(samples: np.ndarray) -> np.ndarray:
    """Audioning ovozli kadrlaridagi F0 qiymatlarini (Hz) avtokorrelyatsiya bilan topadi."""
    if len(samples) < FRAME:
        return np.array([])
    frames = np.lib.stride_tricks.sliding_window_view(samples, FRAME)[::HOP]
    frames = frames - frames.mean(axis=1, keepdims=True)
    energy = (frames**2).mean(axis=1)
    # Eng jim 40% kadr — pauza va fon şovqini
    loud = energy >= max(np.percentile(energy, 40), 1e-7)
    if not loud.any():
        return np.array([])
    window = np.hanning(FRAME)
    corr = np.fft.irfft(np.abs(np.fft.rfft(frames[loud] * window, FFT)) ** 2)[:, :FRAME]
    window_corr = np.fft.irfft(np.abs(np.fft.rfft(window, FFT)) ** 2)[:FRAME]
    corr = corr / np.maximum(corr[:, :1], 1e-9) / (window_corr / window_corr[0] + 1e-3)
    low, high = SAMPLE_RATE // MAX_F0, SAMPLE_RATE // MIN_F0
    search = corr[:, low:high]
    strongest = search.max(axis=1)
    search = search[strongest > MIN_PERIODICITY]
    strongest = strongest[strongest > MIN_PERIODICITY, None]
    # Ikki davr ham deyarli bir xil kuçli çöqqi beradi: birinçisini olmasak, ovoz bir oktava past körinadi
    is_peak = (search[:, 1:-1] >= search[:, :-2]) & (search[:, 1:-1] >= search[:, 2:])
    is_peak &= search[:, 1:-1] >= OCTAVE_PEAK_RATIO * strongest
    found = is_peak.any(axis=1)
    return SAMPLE_RATE / (is_peak.argmax(axis=1)[found] + 1 + low)


def loudness_db(samples: np.ndarray) -> float:
    """Audio bölagining örtaça kuçi (dB)."""
    if len(samples) == 0:
        return -90.0
    return float(10 * np.log10(np.mean(samples**2) + 1e-9))


def pitch_histogram(pitches: np.ndarray) -> list[int]:
    """F0 qiymatlarini qöşiladigan (böliklararo yiğiladigan) gistogrammaga aylantiradi."""
    return np.histogram(pitches, bins=HIST_EDGES)[0].tolist()


def classify_gender(histogram: list[int], margin_hz: float = 0.0) -> str:
    """F0 gistogrammasidan jinsni taxminlaydi: male, female yoki unknown.

    Args:
        histogram: `pitch_histogram` natijasi.
        margin_hz: Çegaradan yana qança uzoq bölişi kerak; aniqlangan jinsni özgartiriş uçun.
    """
    counts = np.asarray(histogram)
    total = counts.sum()
    if total < MIN_GENDER_FRAMES:
        return "unknown"
    index = int(np.searchsorted(np.cumsum(counts), total * GENDER_QUANTILE))
    pitch = float(HIST_EDGES[index] + 2.5)
    if pitch < MALE_BELOW_HZ - margin_hz:
        return "male"
    return "female" if pitch > FEMALE_ABOVE_HZ + margin_hz else "unknown"
