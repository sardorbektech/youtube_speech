"""Dublyajni aktyor tembriga ötkaziş testlari (model va tarmoqsiz)."""

import time

import numpy as np
import pytest

from backend import server, timbre_queue as queue_module, tts_engine as tts_module
from backend.diarization import SegmentVoice
from backend.diarization.audio_source import AudioUnavailableError
from backend.speech_style import SpeechStyle
from backend.timbre import service as timbre_module
from backend.timbre.model import spectrogram
from backend.timbre.service import CONVERT_FAILED, MODEL_MISSING, TimbreService
from backend.timbre_queue import TimbreLine, TimbreQueue

VIDEO = "abcdefghijk"
LONG = [(0.0, 9.0), (20.0, 24.0)]


class _Model:
    def voice_print(self, samples):
        return np.full((1, 256, 1), float(len(samples)), np.float32)

    def convert(self, samples, source, target):
        return samples * 0.5


class _Source:
    def __init__(self, *_):
        pass

    def read(self, start, seconds, rate, channels):
        return np.ones((channels, int(seconds * rate)), np.float32)


def _service(tmp_path, model=_Model, source=_Source, spans=LONG):
    service = TimbreService(str(tmp_path), model, source)
    service.start(VIDEO, lambda *_: spans, lambda stereo: stereo)
    return service


def _wait(condition):
    deadline = time.time() + 5
    while time.time() < deadline and not condition():
        time.sleep(0.01)
    assert condition()


def test_voice_is_plain_until_the_print_is_ready(tmp_path):
    service = _service(tmp_path)
    assert service.timbre_for(VIDEO, 3) == ""
    _wait(lambda: service.status(VIDEO)["ready"] == 1)
    assert service.timbre_for(VIDEO, 3) == f"{VIDEO}:3"
    assert service.status(VIDEO)["version"] == 1
    # Iz diskda: keyingi safar audio va model kerak bölmaydi
    again = _service(tmp_path, model=lambda: pytest.fail("print was not cached"))
    again.timbre_for(VIDEO, 3)
    _wait(lambda: again.status(VIDEO)["ready"] == 1)


def test_disabled_or_barely_heard_person_keeps_the_plain_voice(tmp_path):
    service = _service(tmp_path, spans=[(0.0, 2.0)])
    assert service.timbre_for(VIDEO, 0) == "" and not service._session.busy
    service.stop()
    assert service.timbre_for(VIDEO, 0) == ""
    assert not service.status(VIDEO)["enabled"]


def test_missing_model_is_explained_and_network_failure_is_retried(tmp_path):
    def missing():
        raise FileNotFoundError("model")

    def blocked(*_):
        raise AudioUnavailableError("403")

    service = _service(tmp_path, model=missing)
    service.timbre_for(VIDEO, 0)
    _wait(lambda: service.status(VIDEO)["error"] == MODEL_MISSING)

    service = _service(tmp_path, source=blocked)
    service.timbre_for(VIDEO, 0)
    _wait(lambda: service.status(VIDEO)["error"] and not service._session.busy)


def test_conversion_keeps_loudness_and_reports_failure(tmp_path, monkeypatch):
    written = {}
    monkeypatch.setattr(timbre_module, "_read_audio", lambda _: np.full(22050, 0.4, np.float32))
    monkeypatch.setattr(timbre_module, "_write_audio", lambda samples, path: written.update({path: samples}))
    service = _service(tmp_path)
    service.timbre_for(VIDEO, 1)
    _wait(lambda: service.status(VIDEO)["ready"] == 1)
    assert service.convert("in", "out", "voice", f"{VIDEO}:1")
    assert np.abs(written["out"]).max() == pytest.approx(0.4, abs=0.01)
    assert not service.convert("in", "out", "voice", "otherVideo1:1")

    monkeypatch.setattr(service._model, "convert", lambda *_: 1 / 0)
    assert not service.convert("in", "out", "voice", f"{VIDEO}:1")
    assert service.status(VIDEO)["error"] == CONVERT_FAILED


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome, expected", [("ok", "converted"), ("failed", "plain")])
async def test_line_is_never_lost_when_conversion_fails(tmp_path, monkeypatch, outcome, expected):
    engine = tts_module.UzbekTTSEngine()
    styled = SpeechStyle(timbre=f"{VIDEO}:1")
    plain_name = engine.get_audio_filename("Salom", SpeechStyle())
    assert plain_name != engine.get_audio_filename("Salom", styled)

    async def synthesize(text, style, path):
        assert style.timbre == ""
        with open(path, "wb") as f:
            f.write(b"x" * 2000)
        return True

    def convert(source, target, voice, timbre):
        return outcome == "ok"

    monkeypatch.setattr(tts_module, "AUDIO_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(tts_module, "get_audio_duration", lambda _: 1.0)
    monkeypatch.setattr(engine, "_synthesize", synthesize)
    monkeypatch.setattr(tts_module.timbre_service, "convert", convert)
    result = await engine.generate_speech_async("Salom", styled)
    assert (result["filename"] == plain_name) == (expected == "plain")


def test_segment_gets_the_timbre_of_its_speaker(monkeypatch):
    seg = {"start": 0.0, "end": 2.0, "duration": 2.0, "uzbek_text": "Salom"}
    monkeypatch.setattr(server.speaker_service, "voice_for", lambda *_: SegmentVoice(4, "male", 0, 0, 0))
    monkeypatch.setattr(server.timbre_service, "timbre_for", lambda video, speaker: f"{video}:{speaker}")
    lines = []
    monkeypatch.setattr(server.timbre_queue, "ready_style", lambda line, plain: lines.append(line) or plain)
    assert server.style_for_segment(VIDEO, "auto", "uz", seg).timbre == ""
    assert lines[0].style.timbre == f"{VIDEO}:4"
    assert server.style_for_segment(VIDEO, "uz-UZ-SardorNeural", "uz", seg).timbre == ""


@pytest.mark.asyncio
async def test_player_gets_the_plain_voice_until_the_line_is_converted(tmp_path, monkeypatch):
    """Regressiya: hali ötkazilmagan fayl manzili berilganda, gaplar 28 soniya aytilmay qolgan."""
    order = []

    class Engine(tts_module.UzbekTTSEngine):
        async def generate_speech_async(self, text, style=None):
            order.append(text)
            name = self.get_audio_filename(text, style)
            (tmp_path / name).write_bytes(b"x" * 2000)
            return {"filename": name}

    monkeypatch.setattr(queue_module, "AUDIO_CACHE_DIR", str(tmp_path))
    queue, plain, styled = TimbreQueue(Engine()), SpeechStyle(), SpeechStyle(timbre=f"{VIDEO}:1")
    queue.move(VIDEO, 100.0)
    lines = [TimbreLine(start, str(start), styled) for start in (90.0, 103.0, 130.0, 110.0)]
    assert [queue.ready_style(line, plain) for line in lines] == [plain] * 4
    await queue._task
    # Ötib ketgan va ulgurilmaydigan gaplarga vaqt sarflanmaydi, yaqini birinçi
    assert order == ["110.0", "130.0"] and queue.version == 2
    assert queue.ready_style(lines[2], plain) == styled


def test_spectrogram_matches_the_model_input():
    spec = spectrogram(np.random.default_rng(0).normal(size=22050).astype(np.float32))
    assert spec.shape == (1, 513, 22050 // 256) and spec.dtype == np.float32
