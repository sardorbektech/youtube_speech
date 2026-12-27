"""Ovoz balandligi (F0) va kuçini ölçaş."""

import numpy as np

SAMPLE_RATE = 16000
FRAME = 640
HOP = 320
FFT = 2048
MIN_F0 = 65
MAX_F0 = 350
MIN_PERIODICITY = 0.6
OCTAVE_PEAK_RATIO = 0.9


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
