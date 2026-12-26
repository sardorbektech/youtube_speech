"""Tarmoqdagi audio faylni mayda böliklab, qayta urinib öqiş.

YouTube bitta uzun ulanişni sekinlaştiradi yoki 403 bilan uzadi, bir neçta yuz KB'lik
alohida sörovlarga esa barqaror javob beradi.
"""

import io
import json
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

import av
import av.error
import numpy as np
import requests

from ..logger import get_logger

logger = get_logger("remote_audio")

BLOCK_BYTES = 512 * 1024
MAX_BLOCKS = 160
ATTEMPTS = 5
TIMEOUT_SECONDS = (8, 15)
RETRY_PAUSE_SECONDS = 0.5
EXPIRED_STATUSES = (403, 404, 410)


class AudioUnavailableError(RuntimeError):
    """Video audiosini olib bölmadi."""


@dataclass(frozen=True)
class StreamAddress:
    """Audio oqimining imzoli manzili va u talab qiladigan sarlavhalar."""

    url: str
    headers: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_json(cls, line: str) -> "StreamAddress":
        """yt-dlp çiqargan `{url, http_headers}` satridan yaratadi."""
        data = json.loads(line)
        return cls(data["url"], data.get("http_headers") or {})


class RemoteAudio:
    """Bitta videoning audio fayli; bir neçta xizmat bitta nusxadan foydalanadi."""

    def __init__(self, resolve: Callable[[threading.Event], StreamAddress], stop: threading.Event) -> None:
        """Manzilni darhol aniqlaydi.

        Args:
            resolve: Yangi manzil beruvçi funksiya; manzil eskirsa yana çaqiriladi.
            stop: Birinçi söragan işning töxtatiş belgisi.
        """
        self._resolve = resolve
        self._address = resolve(stop)
        self._session = requests.Session()
        self._blocks: OrderedDict[int, bytes] = OrderedDict()
        self._lock = threading.Lock()
        self._size: int | None = None

    def size(self, stop: threading.Event) -> int:
        """Faylning bayt hajmi."""
        if self._size is None:
            self.block(0, stop)
        return self._size or 0

    def block(self, index: int, stop: threading.Event) -> bytes:
        """Bölikni xotiradan yoki tarmoqdan beradi."""
        with self._lock:
            if index not in self._blocks:
                self._blocks[index] = self._fetch(index, stop)
                if len(self._blocks) > MAX_BLOCKS:
                    self._blocks.popitem(last=False)
            self._blocks.move_to_end(index)
            return self._blocks[index]

    def _fetch(self, index: int, stop: threading.Event) -> bytes:
        start = index * BLOCK_BYTES
        reason = "stopped"
        for attempt in range(ATTEMPTS):
            if stop.is_set():
                break
            address = self._address
            try:
                response = self._session.get(
                    address.url, headers={**address.headers, "Range": f"bytes={start}-{start + BLOCK_BYTES - 1}"},
                    timeout=TIMEOUT_SECONDS,
                )
            except requests.RequestException as e:
                # Xato matnida imzoli manzil bor, şuning uçun faqat turi yoziladi
                reason = type(e).__name__
            else:
                if response.status_code == 206:
                    self._size = int(response.headers["Content-Range"].rsplit("/", 1)[1])
                    return response.content
                reason = f"HTTP {response.status_code}"
                if response.status_code in EXPIRED_STATUSES and attempt < ATTEMPTS - 1:
                    self._address = self._resolve(stop)
            logger.info("[Audio] Block %d attempt %d failed: %s", index, attempt + 1, reason)
            time.sleep(RETRY_PAUSE_SECONDS * attempt)
        raise AudioUnavailableError(f"audio block {index} failed: {reason}")


class RemoteFile(io.RawIOBase):
    """RemoteAudio ustidagi oddiy fayl körinişi (dekoder şuni öqiydi)."""

    def __init__(self, audio: RemoteAudio, stop: threading.Event) -> None:
        super().__init__()
        self._audio = audio
        self._stop = stop
        self._position = 0

    def readable(self) -> bool:
        """Fayl öqiladi."""
        return True

    def seekable(self) -> bool:
        """Istalgan joyga ötiş mumkin."""
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        """Öqiş joyini özgartiradi."""
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._position}.get(whence)
        self._position = offset + (self._audio.size(self._stop) if base is None else base)
        return self._position

    def tell(self) -> int:
        """Hozirgi öqiş joyi."""
        return self._position

    def read(self, size: int = -1) -> bytes:
        """Köpi bilan bitta bölik çegarasigaça öqiydi."""
        total = self._audio.size(self._stop)
        if self._position >= total:
            return b""
        index, inside = divmod(self._position, BLOCK_BYTES)
        block = self._audio.block(index, self._stop)
        data = block[inside:] if size < 0 else block[inside : inside + size]
        self._position += len(data)
        return data


def decode(source: RemoteFile | str, span: tuple[float, float], rate: int, channels: int) -> np.ndarray:
    """Audioning oraliğini oçadi.

    Args:
        source: Tarmoqdagi fayl yoki diskdagi yöl.
        span: Boşlaniş vaqti va davomiyligi (soniya).
        rate: Kerakli namuna çastotasi.
        channels: 1 — mono, 2 — stereo.

    Returns:
        (kanal, namuna) massivi, [-1, 1]; audio tugagan bölsa böş.

    Raises:
        AudioUnavailableError: Faylni oçib yoki öqib bölmadi.
    """
    start, seconds = span
    pieces: list[np.ndarray] = []
    first: float | None = None
    try:
        with av.open(source) as container:
            stream = container.streams.audio[0]
            if start > 0:
                container.seek(int(start * av.time_base), backward=True)
            resampler = av.AudioResampler(format="fltp", layout="mono" if channels == 1 else "stereo", rate=rate)
            for frame in container.decode(stream):
                moment = float(frame.time or 0.0)
                if moment >= start + seconds:
                    break
                if moment + frame.samples / frame.sample_rate <= start:
                    continue
                first = moment if first is None else first
                pieces.extend(f.to_ndarray() for f in resampler.resample(frame))
            if pieces:
                pieces.extend(f.to_ndarray() for f in resampler.resample(None))
    except (av.error.FFmpegError, IndexError) as e:
        raise AudioUnavailableError(f"audio decoding failed: {type(e).__name__}") from e
    if not pieces or first is None:
        return np.zeros((channels, 0), np.float32)
    samples = np.concatenate(pieces, axis=1)
    skip = max(0, round((start - first) * rate))
    return np.ascontiguousarray(samples[:, skip : skip + round(seconds * rate)])
