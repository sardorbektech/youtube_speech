"""Inglizça hissiyotli ovoz testlari (model va tarmoqsiz)."""

import asyncio
import time
from concurrent.futures import BrokenExecutor

import numpy as np
import pytest
from starlette.testclient import TestClient

from backend import server
from backend.chat_translation import _build_messages
from backend.diarization import SegmentVoice
from backend.emotive import (
    EmotiveService,
    Line,
    cast_nano,
    is_nano,
    service as service_module,
    split_emotion,
    translate_ahead,
)
from backend.emotive.model import SpeechFailedError, clean_text, pick_token, split_text
from backend.emotive.schedule import SAFETY, pending_work, seconds_to_wait
from backend.emotive.service import LINE_FAILED, MODEL_CRASHED, MODEL_MISSING, MODEL_STUCK
from backend.speech_style import SpeechStyle, estimate_duration
from backend.translator import translator
from backend.tts_engine import tts_engine

VIDEO = "abcdefghijk"


class _Model:
    """Aytilgan gaplarni eslab qoladi; `failure` berilsa har safar şu xatoni beradi."""

    def __init__(self, failure=None):
        self.failure, self.spoken, self.closed = failure, [], False

    def wait_ready(self):
        pass

    def speak(self, text, voice, emotion, seed):
        self.spoken.append((text, voice, emotion))
        if self.failure:
            raise self.failure
        return np.full(24000, 0.1, np.float32)

    def close(self):
        self.closed = True


@pytest.fixture
def no_ffmpeg(monkeypatch):
    def save(samples, path, tempo):
        with open(path, "wb") as f:
            f.write(b"x" * 2000)

    monkeypatch.setattr(service_module, "save_speech", save)


def _service(tmp_path, model, available=True):
    return EmotiveService(str(tmp_path), tts_engine.get_audio_filename, lambda: model, lambda: available)


def _line(start, text="Hello there.", emotion=""):
    return Line(start, start + 2, text, emotion, 3.0)


def _wait(condition):
    deadline = time.time() + 5
    while time.time() < deadline and not condition():
        time.sleep(0.01)
    assert condition()


def _always(line):
    return cast_nano("auto", None, line.emotion)


def test_each_person_keeps_one_voice_of_their_gender():
    first = cast_nano("auto", SegmentVoice(0, "female", 0, 0.0, 0.0))
    second = cast_nano("auto", SegmentVoice(1, "female", 1, 3.0, 5.0))
    man = cast_nano("auto", SegmentVoice(2, "male", 0, 0.0, 0.0))
    assert [s.voice for s in (first, second, man)] == ["nano-f1", "nano-f2", "nano-m1"]
    # Qölda tanlangan jins suxandondan ustun
    assert cast_nano("en-US-JennyNeural", SegmentVoice(2, "male", 3, 0.0, 0.0)).voice == "nano-f1"
    assert is_nano(man) and not is_nano(SpeechStyle())


def test_emotion_changes_the_cached_file():
    plain, angry = SpeechStyle(voice="nano-m1"), SpeechStyle(voice="nano-m1", emotion="angry")
    assert tts_engine.get_audio_filename("Hi", plain) != tts_engine.get_audio_filename("Hi", angry)


@pytest.mark.parametrize("raw, expected", [
    ("[angry] Get out!", ("Get out!", "angry")),
    ("[ANGRY] Get out!", ("Get out!", "angry")),
    ("[music] Get out!", ("Get out!", "")),
    ("Get out!", ("Get out!", "")),
])
def test_emotion_tag_never_reaches_the_subtitle(raw, expected):
    assert split_emotion(raw) == expected


def test_only_english_translations_ask_for_emotions():
    assert "[whispering]" in _build_messages(["a"], "en", "", None)[0]["content"]
    assert "[whispering]" not in _build_messages(["a"], "ru", "", None)[0]["content"]


def test_translator_returns_and_caches_the_emotion(monkeypatch):
    monkeypatch.setattr(translator, "cache", {})
    monkeypatch.setattr(translator, "_save_cache", lambda: None)
    calls = []

    def answer(texts, *_, **__):
        calls.append(texts)
        return ["[crying] Do not go."], None

    monkeypatch.setattr(translator, "translate_with_gemini", answer)
    segment = {"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Ketma."}
    for _ in range(2):
        result = translator.translate_segments(
            [segment], source_lang="uz", engine="gemini", gemini_key="test", model_name="m", target_lang="en"
        )["segments"][0]
        assert (result["uzbek_text"], result["emotion"]) == ("Do not go.", "crying")
    assert len(calls) == 1


def test_text_is_prepared_for_the_model():
    assert clean_text("[Music] “Stop…” ♪ (laughs)") == '"Stop..."'
    assert clean_text("Hello there") == "Hello there."
    parts = split_text(" ".join(["This is a sentence of forty characters ok."] * 12))
    assert len(parts) > 1 and max(map(len, parts)) <= 220


def test_token_choice_avoids_repeating_and_unlikely_sounds():
    logits = np.array([5.0, 4.9, -20.0])
    rng = np.random.default_rng(0)
    picked = [pick_token(logits, [0], rng) for _ in range(200)]
    assert 2 not in picked and picked.count(1) > picked.count(0)


def test_video_waits_only_for_the_missing_reserve():
    # Har soniya nutq 2 soniyada tayyor böladi
    assert seconds_to_wait([(0.0, 5.0)], 0.0, 2.0) == pytest.approx(10 * SAFETY)
    assert seconds_to_wait([(100.0, 5.0)], 0.0, 2.0) == 0.0
    dense = [(float(t), 4.0) for t in range(0, 40, 5)]
    assert seconds_to_wait(dense, 0.0, 2.0) == pytest.approx(8 * 8 * SAFETY - 35)
    assert seconds_to_wait([], 0.0, 2.0) == 0.0


def test_untranslated_and_passed_lines_in_the_work():
    ready = _line(4.0)
    ready.filename = "x.mp3"
    lines = {0.0: _line(0.0), 4.0: ready, 8.0: _line(8.0)}
    assert pending_work(lines, [(12.0, 15.0)], 3.0) == [(8.0, estimate_duration("Hello there.")), (12.0, 3.0)]


def test_nearest_line_is_spoken_first(tmp_path, no_ffmpeg):
    model = _Model()
    service = _service(tmp_path, model)
    ready = []
    service.start(VIDEO, 10.0, "auto", lambda line: _always(line) if ready else None)
    for start, text in ((30.0, "third"), (0.0, "passed"), (12.0, "first"), (20.0, "second")):
        service.add(VIDEO, _line(start, text))
    ready.append(True)
    _wait(lambda: service.status(VIDEO, 10.0)["status"] == "done")
    assert [text for text, *_ in model.spoken] == ["first", "second", "third"]
    state = service.status(VIDEO, 10.0)
    assert state["wait"] == 0.0
    assert [line["start"] for line in state["lines"]] == [30.0, 12.0, 20.0]
    service.close()
    assert model.closed


def test_line_waits_until_its_speaker_is_known(tmp_path, no_ffmpeg):
    model = _Model()
    service = _service(tmp_path, model)
    known = set()
    service.start(VIDEO, 0.0, "auto", lambda line: _always(line) if line.start in known else None)
    service.add(VIDEO, _line(1.0, "unknown speaker"))
    service.add(VIDEO, _line(5.0, "known speaker"))
    known.add(5.0)
    _wait(lambda: service.status(VIDEO, 0.0)["lines"])
    assert [text for text, *_ in model.spoken] == ["known speaker"]
    known.add(1.0)
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    service.close()


def test_finished_line_keeps_its_voice(tmp_path, no_ffmpeg):
    service = _service(tmp_path, _Model())
    service.start(VIDEO, 0.0, "auto", _always)
    service.add(VIDEO, _line(1.0))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    assert service.add(VIDEO, _line(1.0)).voice == "nano-m1"
    # Tarjima özgarsa, eski ovoz yaroqsiz
    assert service.add(VIDEO, _line(1.0, "Another text.")) is None
    service.close()


def test_changing_the_voice_speaks_the_lines_again(tmp_path, no_ffmpeg):
    model = _Model()
    service = _service(tmp_path, model)
    service.start(VIDEO, 0.0, "auto", _always)
    service.add(VIDEO, _line(1.0))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    service.start(VIDEO, 0.0, "en-US-JennyNeural", lambda line: cast_nano("en-US-JennyNeural", None))
    _wait(lambda: len(model.spoken) == 2 and service.status(VIDEO, 0.0)["status"] == "done")
    assert model.spoken[-1][1] == "f1"
    service.close()


@pytest.mark.parametrize("failure, message", [
    (SpeechFailedError("too short"), LINE_FAILED),
    (TimeoutError(), MODEL_STUCK),
    (BrokenExecutor(), MODEL_CRASHED),
])
def test_failure_stops_and_waits_for_the_user(tmp_path, no_ffmpeg, failure, message):
    model = _Model(failure)
    service = _service(tmp_path, model)
    service.start(VIDEO, 0.0, "auto", _always)
    service.add(VIDEO, _line(1.0))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "failed")
    assert service.status(VIDEO, 0.0)["error"] == message
    # Ruxsatsiz Edge'ga ötilmaydi
    assert service.uses_nano(VIDEO, "en")
    attempts = len(model.spoken)
    model.failure = None
    assert service.decide(VIDEO, use_edge=False)
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    assert len(model.spoken) == attempts + 1
    service.close()


def test_permission_for_edge_covers_one_video(tmp_path):
    service = _service(tmp_path, _Model(), available=False)
    service.start(VIDEO, 0.0, "auto", _always)
    assert service.status(VIDEO, 0.0)["error"] == MODEL_MISSING
    assert service.decide("other_video", use_edge=True) is False
    assert service.decide(VIDEO, use_edge=True)
    assert not service.uses_nano(VIDEO, "en")
    assert service.uses_nano("other_video", "en")
    assert not service.uses_nano("other_video", "ru")


def test_work_stops_when_the_page_is_closed(tmp_path, no_ffmpeg, monkeypatch):
    monkeypatch.setattr(service_module, "ABANDONED_SECONDS", -1.0)
    model = _Model()
    service = _service(tmp_path, model)
    service.start(VIDEO, 0.0, "auto", _always)
    service.add(VIDEO, _line(1.0))
    time.sleep(0.1)
    assert model.spoken == []
    service.close()


def test_rest_of_the_video_is_translated_ahead(tmp_path):
    service = _service(tmp_path, _Model(), available=False)
    service.start(VIDEO, 0.0, "auto", _always)
    segments = [{"start": float(i), "end": i + 0.9, "duration": 0.9, "text": str(i)} for i in range(60)]
    service.expect(VIDEO, [(s["start"], s["end"]) for s in segments])
    service.add(VIDEO, _line(0.0, "from the player"))
    service.set_translating(VIDEO, True)
    sizes = []

    def translate(batch):
        sizes.append(len(batch))
        return [{**s, "uzbek_text": f"line {s['text']}"} for s in batch]

    asyncio.run(translate_ahead(service, VIDEO, segments, translate))
    assert sizes == [25, 25, 10]
    assert service.untranslated(VIDEO) == set()
    lines = service._job.lines
    assert len(lines) == 60 and lines[0.0].text == "from the player"
    service.close()


def test_server_never_speaks_english_with_edge_without_permission(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "TRANSCRIPT_CACHE_DIR", str(tmp_path))
    client = TestClient(server.app)
    spoken = []

    async def synthesize(self, text, style, path):
        spoken.append(style.voice)
        return False

    monkeypatch.setattr(type(tts_engine), "_synthesize", synthesize)
    body = {
        "video_id": VIDEO, "voice": "en-US-GuyNeural", "target_lang": "en",
        "client_subtitles": [{"start": 1.0, "duration": 2.0, "text": "Hello my friend.", "source_lang": "en"}],
    }
    reply = client.post("/api/dub", json=body).json()
    assert reply["success"] and not spoken
    state = client.get("/api/emotive", params={"video_id": VIDEO, "position": 0}).json()
    assert (state["status"], state["error"]) == ("failed", MODEL_MISSING)
    assert client.post("/api/emotive/decision", json={"video_id": VIDEO, "action": "other"}).status_code == 422
    assert client.post("/api/emotive/decision", json={"video_id": "zzzzzzzzzzz", "action": "edge"}).status_code == 409
    assert client.post("/api/emotive/decision", json={"video_id": VIDEO, "action": "edge"}).status_code == 200
    client.post("/api/dub", json=body)
    assert set(spoken) == {"en-US-GuyNeural"}


def test_one_short_line_does_not_distort_the_speed(tmp_path):
    service = _service(tmp_path, _Model())
    for _ in range(5):
        service._learn(6.0, 3.0)
    service._learn(5.0, 0.5)
    assert 2.0 < service._speed < 2.5
