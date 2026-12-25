"""Video audiosini vaqtinçalik yuklab oliş va kerakli böligini oçiş."""

import os
import shutil
import subprocess
import sys
import threading

import numpy as np

from ..logger import get_logger
from .voice_profile import SAMPLE_RATE

logger = get_logger("audio_source")

DOWNLOAD_TIMEOUT_SECONDS = 600
DECODE_TIMEOUT_SECONDS = 60


class AudioUnavailableError(RuntimeError):
    """Video audiosini olib bölmadi."""


class AudioSource:
    """Video audiosining kerakli böliklarini beradi.

    Avval tarmoqdan faqat söralgan bölik öqiladi: uzun videoni töliq yuklaş
    daqiqalab vaqt oladi. Oqim oçilmasa, fayl bir marta töliq yuklanadi.
    """

    def __init__(self, video_id: str, folder: str, stop: threading.Event) -> None:
        self._video_id = video_id
        self._folder = folder
        self._stop = stop
        lines = _run_ytdlp(video_id, ["--print", "urls"], stop).splitlines()
        if not lines:
            raise AudioUnavailableError("no audio stream (live video?)")
        self._location = lines[0].strip()

    def read(self, start: float, seconds: float) -> np.ndarray:
        """Bölikni 16 kHz mono formatda qaytaradi; video tugagan bölsa böş massiv."""
        try:
            return _decode(self._location, start, seconds)
        except AudioUnavailableError as e:
            if not self._location.startswith("http"):
                raise
            logger.warning("[Audio] %s: stream failed, downloading the file: %s", self._video_id, e)
            self._location = self._download()
            return _decode(self._location, start, seconds)

    def _download(self) -> str:
        _run_ytdlp(self._video_id, ["--output", os.path.join(self._folder, "audio.%(ext)s")], self._stop)
        files = [n for n in os.listdir(self._folder) if n.startswith("audio.") and not n.endswith(".part")]
        if not files:
            raise AudioUnavailableError("audio file was not downloaded")
        return os.path.join(self._folder, files[0])


def _run_ytdlp(video_id: str, options: list[str], stop: threading.Event) -> str:
    """yt-dlp'ni eng kiçik audio formati uçun işga tuşiradi va çiqişini qaytaradi."""
    command = [
        sys.executable, "-m", "yt_dlp", "--quiet", "--no-warnings", "--no-playlist",
        "--match-filters", "!is_live", "--socket-timeout", "15", "--format", "worstaudio/worst", *options,
    ]
    if shutil.which("node"):
        command += ["--js-runtimes", "node"]
    command.append(f"https://www.youtube.com/watch?v={video_id}")
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(DOWNLOAD_TIMEOUT_SECONDS * 2):
        try:
            output, error = process.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if stop.is_set():
                break
    if process.poll() is None:
        process.kill()
        process.communicate()
        raise AudioUnavailableError("audio request was stopped or timed out")
    if process.returncode != 0:
        lines = error.decode("utf-8", "replace").strip().splitlines()
        raise AudioUnavailableError(lines[-1][:200] if lines else "yt-dlp failed")
    return output.decode("utf-8", "replace")


def _decode(location: str, start: float, seconds: float) -> np.ndarray:
    command = [
        "ffmpeg", "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", location,
        "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1",
    ]
    try:
        process = subprocess.run(command, capture_output=True, timeout=DECODE_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as e:
        raise AudioUnavailableError("audio decoding timed out") from e
    output = process.stdout
    if process.returncode != 0 and not output:
        # Manzil imzoli havola bölişi mumkin, şuning uçun xato matni logga yozilmaydi
        raise AudioUnavailableError(f"ffmpeg exited with code {process.returncode}")
    return np.frombuffer(output[: len(output) // 2 * 2], np.int16).astype(np.float32) / 32768


def read_chunk(source: AudioSource, start: float, seconds: float) -> np.ndarray:
    """Manbadan bitta bölikni öqiydi (testlarda almaştiriladi)."""
    return source.read(start, seconds)
