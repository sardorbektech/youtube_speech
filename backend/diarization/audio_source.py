"""Video audiosini vaqtinçalik yuklab oliş va kerakli böligini oçiş."""

import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable

import numpy as np

from .voice_profile import SAMPLE_RATE

DOWNLOAD_TIMEOUT_SECONDS = 600
DECODE_TIMEOUT_SECONDS = 60


class AudioUnavailableError(RuntimeError):
    """Video audiosini olib bölmadi."""


def download_audio(video_id: str, folder: str, stop: threading.Event) -> str:
    """Eng kiçik audio oqimini papkaga yuklaydi.

    Args:
        video_id: Tekşirilgan YouTube video identifikatori.
        folder: Vaqtinçalik papka.
        stop: Boşqa video oçilganda yuklaşni töxtatuvçi belgi.

    Returns:
        Yuklangan fayl yöli.

    Raises:
        AudioUnavailableError: Yuklab bölmasa yoki jarayon töxtatilsa.
    """
    command = [
        sys.executable, "-m", "yt_dlp", "--quiet", "--no-warnings", "--no-playlist",
        "--match-filters", "!is_live", "--socket-timeout", "15",
        "--format", "worstaudio/worst", "--output", os.path.join(folder, "audio.%(ext)s"),
    ]
    if shutil.which("node"):
        command += ["--js-runtimes", "node"]
    command.append(f"https://www.youtube.com/watch?v={video_id}")
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for _ in range(DOWNLOAD_TIMEOUT_SECONDS * 2):
        try:
            _, error = process.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if stop.is_set():
                break
    if process.poll() is None:
        process.kill()
        process.communicate()
        raise AudioUnavailableError("audio download was stopped or timed out")
    files = [name for name in os.listdir(folder) if name.startswith("audio.") and not name.endswith(".part")]
    if process.returncode != 0 or not files:
        lines = error.decode("utf-8", "replace").strip().splitlines()
        raise AudioUnavailableError(lines[-1][:200] if lines else "no audio stream (live video?)")
    return os.path.join(folder, files[0])


def decode_chunk(path: str, start: float, seconds: float) -> np.ndarray:
    """Faylning bir böligini 16 kHz mono formatga oçadi; fayl tugagan bölsa böş massiv."""
    command = [
        "ffmpeg", "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", path,
        "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1",
    ]
    output = subprocess.run(command, capture_output=True, timeout=DECODE_TIMEOUT_SECONDS, check=False).stdout
    return np.frombuffer(output[: len(output) // 2 * 2], np.int16).astype(np.float32) / 32768


AudioDownloader = Callable[[str, str, threading.Event], str]
ChunkDecoder = Callable[[str, float, float], np.ndarray]
