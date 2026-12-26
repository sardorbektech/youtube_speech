"""Video audiosini vaqtinçalik yuklab oliş va kerakli böligini oçiş."""

import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

import numpy as np

from ..logger import get_logger
from .remote_audio import AudioUnavailableError, RemoteAudio, RemoteFile, StreamAddress, decode
from .voice_profile import SAMPLE_RATE

logger = get_logger("audio_source")

DOWNLOAD_TIMEOUT_SECONDS = 600
# Manzil odatda 5–15 soniyada keladi, ba'zan esa 50 soniya osilib qoladi: keçiksa, yonma-yon yana söraladi
HEDGE_SECONDS = 12
MAX_REQUESTS = 3
POLL_SECONDS = 0.25

# Hamma xizmat bitta oqimdan foydalanadi: alohida format bölsa, audio ikki marta yuklanardi
AUDIO_FORMAT = "bestaudio[abr<=140]/bestaudio/best"

_shared: dict[str, RemoteAudio] = {}
_shared_lock = threading.Lock()


class AudioSource:
    """Video audiosining kerakli böliklarini beradi.

    Tarmoqdan faqat söralgan joy öqiladi. Mayda sörovlar ham ötmasa, fayl bir marta
    töliq yuklanadi.
    """

    def __init__(self, video_id: str, folder: str, stop: threading.Event) -> None:
        self._video_id = video_id
        self._folder = folder
        self._stop = stop
        self._remote: RemoteAudio | None = _open_shared(video_id, stop)
        self._file = ""

    def read(self, start: float, seconds: float, rate: int = SAMPLE_RATE, channels: int = 1) -> np.ndarray:
        """Bölikni qaytaradi: mono — (namuna,), stereo — (kanal, namuna); video tugagan bölsa böş massiv."""
        samples = self._read(start, seconds, rate, channels)
        return samples[0] if channels == 1 else samples

    def _read(self, start: float, seconds: float, rate: int, channels: int) -> np.ndarray:
        if self._remote is not None:
            try:
                return decode(RemoteFile(self._remote, self._stop), (start, seconds), rate, channels)
            except AudioUnavailableError as e:
                _forget_shared(self._video_id, self._remote)
                if self._stop.is_set():
                    raise
                logger.warning("[Audio] %s: stream failed, downloading the file: %s", self._video_id, e)
                self._file = self._download()
                self._remote = None
        return decode(self._file, (start, seconds), rate, channels)

    def _download(self) -> str:
        _run_ytdlp(self._video_id, ["--format", AUDIO_FORMAT, "--output", os.path.join(self._folder, "audio.%(ext)s")], self._stop)
        files = [n for n in os.listdir(self._folder) if n.startswith("audio.") and not n.endswith(".part")]
        if not files:
            raise AudioUnavailableError("audio file was not downloaded")
        return os.path.join(self._folder, files[0])


def _open_shared(video_id: str, stop: threading.Event) -> RemoteAudio:
    # Manzilni aniqlaş 5–25 soniya oladi: ikkinçi xizmat şu natijani kutib, qayta söramaydi
    with _shared_lock:
        if video_id not in _shared:
            remote = RemoteAudio(lambda current: _resolve(video_id, current), stop)
            _shared.clear()
            _shared[video_id] = remote
        return _shared[video_id]


def _forget_shared(video_id: str, remote: RemoteAudio) -> None:
    with _shared_lock:
        if _shared.get(video_id) is remote:
            del _shared[video_id]


def _resolve(video_id: str, stop: threading.Event) -> StreamAddress:
    """Manzilni aniqlaydi: javob keçiksa yoki xato bölsa, köpi bilan MAX_REQUESTS marta söraydi."""
    cancel = threading.Event()
    requests: list[Future[StreamAddress]] = []
    error: AudioUnavailableError | None = None
    pool = ThreadPoolExecutor(MAX_REQUESTS, thread_name_prefix="audio-address")
    try:
        next_at = 0.0
        while not stop.is_set():
            running = [r for r in requests if not r.done()]
            if len(requests) < MAX_REQUESTS and (not running or time.monotonic() >= next_at):
                running.append(pool.submit(_request_address, video_id, cancel))
                requests.append(running[-1])
                next_at = time.monotonic() + HEDGE_SECONDS
            if not running:
                break
            for request in wait(running, POLL_SECONDS, FIRST_COMPLETED).done:
                try:
                    return request.result()
                except AudioUnavailableError as e:
                    error = e
        raise error or AudioUnavailableError("audio request was stopped")
    finally:
        cancel.set()
        pool.shutdown(wait=False)


def _request_address(video_id: str, cancel: threading.Event) -> StreamAddress:
    lines = _run_ytdlp(video_id, ["--format", AUDIO_FORMAT, "--print", "%(.{url,http_headers})j"], cancel).splitlines()
    if not lines:
        raise AudioUnavailableError("no audio stream (live video?)")
    return StreamAddress.from_json(lines[0])


def _run_ytdlp(video_id: str, options: list[str], stop: threading.Event) -> str:
    """yt-dlp'ni işga tuşiradi va çiqişini qaytaradi."""
    command = [
        sys.executable, "-m", "yt_dlp", "--quiet", "--no-warnings", "--no-playlist",
        "--match-filters", "!is_live", "--socket-timeout", "15", *options,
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


def read_chunk(source: AudioSource, start: float, seconds: float) -> np.ndarray:
    """Manbadan bitta bölikni öqiydi (testlarda almaştiriladi)."""
    return source.read(start, seconds)
