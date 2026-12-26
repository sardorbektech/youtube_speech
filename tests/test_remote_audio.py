"""Audioni mayda böliklab öqiş testlari (tarmoqsiz)."""

import io
import json
import threading
import wave

import numpy as np
import pytest

from backend.diarization import audio_source, remote_audio
from backend.diarization.remote_audio import AudioUnavailableError, RemoteAudio, RemoteFile, StreamAddress, decode

RATE = 16000
VIDEO = "abcdefghijk"


def _wav(seconds):
    # Har soniyada balandlik özgaradi: notöğri joy öqilsa, test sezadi
    levels = np.repeat(np.arange(1, seconds + 1) * 1000, RATE).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(levels.tobytes())
    return buffer.getvalue()


class _Response:
    def __init__(self, status, content=b"", total=0):
        self.status_code = status
        self.content = content
        self.headers = {"Content-Range": f"bytes 0-1/{total}"}


class _Session:
    """Navbatdagi nosozliklardan keyin haqiqiy bölikni beradi."""

    def __init__(self, data, failures=()):
        self.data, self.failures, self.requests = data, list(failures), 0

    def get(self, url, headers, timeout):
        self.requests += 1
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return _Response(failure)
        first, last = headers["Range"].removeprefix("bytes=").split("-")
        return _Response(206, self.data[int(first) : int(last) + 1], len(self.data))


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(remote_audio, "RETRY_PAUSE_SECONDS", 0)


def _remote(session):
    resolved = []

    def resolve(_stop):
        resolved.append(1)
        return StreamAddress("https://example.invalid/audio")

    audio = RemoteAudio(resolve, threading.Event())
    audio._session = session
    return audio, resolved


def test_only_the_requested_part_is_read():
    session = _Session(_wav(60))
    audio, _ = _remote(session)
    samples = decode(RemoteFile(audio, threading.Event()), (50, 2), RATE, 1)
    assert samples.shape == (1, 2 * RATE)
    assert samples[0, RATE // 2] == pytest.approx(51000 / 32768 - 2, abs=0.01)
    assert session.requests < len(session.data) / remote_audio.BLOCK_BYTES


def test_reading_past_the_end_is_empty():
    audio, _ = _remote(_Session(_wav(3)))
    assert decode(RemoteFile(audio, threading.Event()), (100, 5), RATE, 2).shape == (2, 0)


def test_expired_address_is_renewed_and_timeouts_are_retried():
    session = _Session(_wav(3), [remote_audio.requests.ConnectTimeout("signed url"), 403, 503])
    audio, resolved = _remote(session)
    assert decode(RemoteFile(audio, threading.Event()), (0, 3), RATE, 1).shape == (1, 3 * RATE)
    assert len(resolved) == 2


def test_failure_message_never_contains_the_signed_address():
    failures = [remote_audio.requests.ConnectTimeout("https://example.invalid/audio")] * remote_audio.ATTEMPTS
    audio, _ = _remote(_Session(b"", failures))
    with pytest.raises(AudioUnavailableError) as error:
        audio.block(0, threading.Event())
    assert "example.invalid" not in str(error.value)


def test_slow_address_request_is_overtaken_by_a_second_one(monkeypatch):
    cancelled = threading.Event()
    calls = []

    def ytdlp(video_id, options, stop):
        calls.append(1)
        if len(calls) == 1:
            stop.wait(5)
            cancelled.set()
            raise AudioUnavailableError("stopped")
        return json.dumps({"url": "https://example.invalid/second"})

    monkeypatch.setattr(audio_source, "_run_ytdlp", ytdlp)
    monkeypatch.setattr(audio_source, "HEDGE_SECONDS", 0.05)
    assert audio_source._resolve(VIDEO, threading.Event()).url.endswith("second")
    assert cancelled.wait(1)


def test_address_failure_is_reported_after_all_attempts(monkeypatch):
    def blocked(*_):
        raise AudioUnavailableError("bot check")

    monkeypatch.setattr(audio_source, "_run_ytdlp", blocked)
    with pytest.raises(AudioUnavailableError, match="bot check"):
        audio_source._resolve(VIDEO, threading.Event())


def test_services_share_one_stream_and_fall_back_to_a_download(monkeypatch, tmp_path):
    printed = []

    def ytdlp(video_id, options, stop):
        if "--print" in options:
            printed.append(1)
            return '{"url": "https://example.invalid/a", "http_headers": {"User-Agent": "x"}}\n'
        (tmp_path / "audio.wav").write_bytes(_wav(3))
        return ""

    monkeypatch.setattr(audio_source, "_run_ytdlp", ytdlp)
    monkeypatch.setattr(audio_source, "_shared", {})
    first = audio_source.AudioSource(VIDEO, str(tmp_path), threading.Event())
    second = audio_source.AudioSource(VIDEO, str(tmp_path), threading.Event())
    assert first._remote is second._remote and len(printed) == 1

    first._remote._session = _Session(b"", [503] * remote_audio.ATTEMPTS)
    assert first.read(0, 3).shape == (3 * RATE,)
