"""Model bergan nutqni pleyer uçun MP3 qilib saqlaş."""

import os
import subprocess
import uuid

import numpy as np

from ..speech_style import SpeechStyle
from .casting import pitch_ratio

# Çetdagi sukunat gapni bekorga uzun qiladi
TRIM = (
    "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03,areverse,"
    "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.1,areverse"
)
FFMPEG_TIMEOUT_SECONDS = 20.0
MAX_PEAK = 0.95


def save_speech(samples: np.ndarray, path: str, rate: int, style: SpeechStyle) -> None:
    """Nutqni `style` dagi tezlik, balandlik va kuç bilan yozadi; fayl faqat töliq tayyor bölganda paydo böladi.

    Raises:
        subprocess.SubprocessError: FFmpeg audioni yoza olmadi.
    """
    # Model ba'zan me'yordan baland aytadi: kesilsa xirillab eşitiladi
    gain = 1 + style.volume / 100
    samples = samples * min(gain, MAX_PEAK / max(float(np.abs(samples).max()), 1e-6))
    temporary = os.path.join(os.path.dirname(path), f"temp_{uuid.uuid4().hex}.mp3")
    filters = ",".join([TRIM, *_tone_filters(rate, style)])
    command = ["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-",
               "-af", filters if np.any(samples) else "anull", "-b:a", "64k", temporary]
    try:
        subprocess.run(command, input=samples.astype("<f4").tobytes(),
                       capture_output=True, check=True, timeout=FFMPEG_TIMEOUT_SECONDS)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def _tone_filters(rate: int, style: SpeechStyle) -> list[str]:
    ratio, tempo = pitch_ratio(style), 1 + style.rate / 100
    filters = []
    if style.pitch:
        # Tezroq öqiş balandlikni oşiradi, `atempo` esa davomiylikni joyiga qaytaradi
        filters += [f"asetrate={round(rate * ratio)}", f"aresample={rate}"]
        tempo /= ratio
    if abs(tempo - 1) >= 0.01:
        filters.append(f"atempo={tempo:.3f}")
    return filters
