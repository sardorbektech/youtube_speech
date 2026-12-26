"""Nutqsiz fonni tayyorlaş testlari (model va tarmoqsiz)."""

import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.background import service as background_module
from backend.background.mixer import mix_background, speech_gain
from backend.background.service import BackgroundService
from backend.diarization.audio_source import AudioUnavailableError
from backend.diarization.service import SpeakerService

VIDEO = "abcdefghijk"
RATE = 1000


class _FakeSeparator:
    def separate(self, samples):
        return samples * 0.5, samples * 0.25


class _FakeSource:
    def __init__(self, seconds=150):
        self.seconds = seconds

    def read(self, start, seconds, rate, channels):
        length = int(max(0, min(seconds, self.seconds - start)) * 100)
        return np.ones((channels, length), np.float32) * 0.5


@pytest.fixture
def written(monkeypatch):
    files = {}

    def write(samples, path):
        files[path] = samples
        with open(path, "wb") as f:
            f.write(b"mp3")

    monkeypatch.setattr(background_module, "_write_mp3", write)
    return files


def _wait_ready(service, position, expected, spans=lambda *_: []):
    deadline = time.time() + 5
    while time.time() < deadline:
        state = service.request(VIDEO, position, spans)
        if state["ready"] == expected or state["error"]:
            break
        time.sleep(0.02)
    return state


def test_speech_is_removed_and_laughter_is_kept():
    gain = speech_gain(10 * RATE, RATE, 60.0, [(63.0, 65.0)])
    assert gain[4 * RATE] == 0 and gain[int(2.8 * RATE)] == 0
    assert gain[RATE] == 1 and gain[8 * RATE] == 1
    assert np.abs(np.diff(gain)).max() < 1
    vocals, background = np.full((2, 10 * RATE), 0.5), np.full((2, 10 * RATE), 0.2)
    mixed = mix_background(vocals, background, gain)
    assert mixed[0, 4 * RATE] == pytest.approx(0.2) and mixed[0, RATE] == pytest.approx(0.7)


def test_only_nearby_chunks_are_prepared_and_the_video_end_is_respected(tmp_path, written):
    service = BackgroundService(str(tmp_path), _FakeSeparator, lambda *_: _FakeSource(150))
    assert _wait_ready(service, 70, [1, 2])["ready"] == [1, 2]
    time.sleep(0.1)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{VIDEO}_1.mp3", f"{VIDEO}_2.mp3"]
    service.close()


def test_music_starts_before_speakers_are_known_and_is_refined_later(tmp_path, written):
    known = []
    service = BackgroundService(str(tmp_path), _FakeSeparator, lambda *_: _FakeSource(50))

    def spans(*_):
        return [] if known else None

    assert _wait_ready(service, 0, [0], spans)["ready"] == [0]
    quick = service.playable_path(VIDEO, 0)
    assert quick.endswith("_0.quick.mp3")
    # Nutq qayerdaligi noma'lum: asl ovoz butunlay olib taşlanadi
    assert written[quick].max() == pytest.approx(0.125)
    known.append(True)
    deadline = time.time() + 5
    while service.playable_path(VIDEO, 0) == quick and time.time() < deadline:
        time.sleep(0.02)
    assert written[service.playable_path(VIDEO, 0)].max() == pytest.approx(0.375)
    service.close()


def test_distant_chunks_wait_for_the_speaker_analysis(tmp_path, written):
    service = BackgroundService(str(tmp_path), _FakeSeparator, lambda *_: _FakeSource())
    _wait_ready(service, 0, [0], lambda *_: None)
    time.sleep(0.2)
    assert [p.name for p in tmp_path.iterdir()] == [f"{VIDEO}_0.quick.mp3"]
    service.close()


def test_speech_places_are_unknown_until_subtitles_arrive(monkeypatch):
    monkeypatch.setattr(server.speaker_service, "speech_spans", lambda *_: [(5.0, 6.0)])
    assert server.background_speech_spans("notloaded00", 0, 60) is None


def test_missing_model_and_blocked_audio_are_reported(tmp_path):
    def no_model():
        raise FileNotFoundError("model")

    def blocked(*_):
        raise AudioUnavailableError("403")

    assert "install.py" in _wait_ready(BackgroundService(str(tmp_path), no_model), 0, [0])["error"]
    service = BackgroundService(str(tmp_path), _FakeSeparator, blocked)
    assert _wait_ready(service, 0, [0])["error"]


def test_music_returns_after_a_network_failure(tmp_path, monkeypatch, written):
    monkeypatch.setattr(background_module, "RETRY_SECONDS", (0.05,))
    source, calls = _FakeSource(), []

    def flaky(*_):
        calls.append(1)
        if len(calls) < 3:
            raise AudioUnavailableError("403")
        return source

    service = BackgroundService(str(tmp_path), _FakeSeparator, flaky)
    deadline = time.time() + 5
    state = service.request(VIDEO, 0, lambda *_: [])
    while time.time() < deadline and not state["ready"]:
        time.sleep(0.02)
        state = service.request(VIDEO, 0, lambda *_: [])
    assert 0 in state["ready"] and state["error"] is None
    service.close()


def test_whole_range_counts_as_speech_without_speaker_analysis(tmp_path):
    assert SpeakerService(str(tmp_path)).speech_spans(VIDEO, 60, 120) == [(60, 120)]


def test_background_file_names_are_checked():
    client = TestClient(server.app)
    assert client.get("/api/background/..%2F..%2Fsecret.mp3").status_code == 404
    assert client.get("/api/background/abcdefghijk_0.txt").status_code == 404


def test_dubbed_lines_missed_by_the_speaker_analysis_are_still_speech(monkeypatch):
    monkeypatch.setitem(server.SUBTITLE_SPANS, VIDEO, [(1.0, 2.0), (22.4, 23.4), (70.0, 71.0)])
    monkeypatch.setattr(server.speaker_service, "speech_spans", lambda *_: [(5.0, 6.0)])
    assert server.background_speech_spans(VIDEO, 0, 60) == [(5.0, 6.0), (1.0, 2.0), (22.4, 23.4)]
    monkeypatch.setattr(server.speaker_service, "speech_spans", lambda *_: None)
    assert server.background_speech_spans(VIDEO, 0, 60) is None
