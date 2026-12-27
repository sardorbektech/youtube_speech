"""Model bergan nutqni pleyer uçun MP3 qilib saqlaş."""

import os
import subprocess
import uuid

import numpy as np

from .model_files import SAMPLE_RATE

# Çetdagi sukunat gapni bekorga uzun qiladi
TRIM = (
    "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03,areverse,"
    "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.1,areverse"
)
FFMPEG_TIMEOUT_SECONDS = 20.0
MAX_PEAK = 0.95


def save_speech(samples: np.ndarray, path: str, tempo: float) -> None:
    """Nutqni kerak bölsa tezlaştirib yozadi; fayl faqat töliq tayyor bölganda paydo böladi.

    Raises:
        subprocess.SubprocessError: FFmpeg audioni yoza olmadi.
    """
    # Model ba'zan me'yordan baland aytadi: kesilsa xirillab eşitiladi
    samples = samples * min(1.0, MAX_PEAK / max(float(np.abs(samples).max()), 1e-6))
    temporary = os.path.join(os.path.dirname(path), f"temp_{uuid.uuid4().hex}.mp3")
    filters = f"{TRIM},atempo={tempo:.2f}" if tempo > 1.0 else TRIM
    command = ["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "-",
               "-af", filters if np.any(samples) else "anull", "-b:a", "64k", temporary]
    try:
        subprocess.run(command, input=samples.astype("<f4").tobytes(),
                       capture_output=True, check=True, timeout=FFMPEG_TIMEOUT_SECONDS)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
