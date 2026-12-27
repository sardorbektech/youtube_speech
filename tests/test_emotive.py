"""Inglizça hissiyotli ovoz testlari (model va tarmoqsiz)."""

import asyncio
import subprocess
import time
from concurrent.futures import BrokenExecutor

import numpy as np
import pytest
from starlette.testclient import TestClient

from backend import server
from backend.chat_translation import _build_messages
from backend.diarization import SegmentVoice
from backend.diarization.voice_profile import pitch_track
from backend.emotive import (
    EmotiveService,
    Line,
    VoiceChoice,
    cast_english,
    is_local,
    service as service_module,
    split_emotion,
    translate_ahead,
)
from backend.emotive.audio_file import save_speech
from backend.emotive.casting import pitch_ratio
from backend.emotive.chatterbox import pick_token, split_text
from backend.emotive.quality import QUALITIES, Quality
from backend.emotive.schedule import SAFETY, pending_work, seconds_to_wait
from backend.emotive.service import LINE_FAILED, MODEL_CRASHED, MODEL_MISSING, MODEL_STUCK
from backend.emotive.supertonic import speaker_id
from backend.emotive.text import SpeechFailedError, clean_text
from backend.speech_style import SpeechStyle, estimate_duration
from backend.translator import translator
from backend.tts_engine import tts_engine

VIDEO = "abcdefghijk"


class _Model:
    """Aytilgan gaplarni eslab qoladi; `failure` berilsa har safar şu xatoni beradi."""

    sample_rate = 24000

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
    def save(samples, path, rate, style):
        with open(path, "wb") as f:
            f.write(b"x" * 2000)

    monkeypatch.setattr(service_module, "save_speech", save)


def _service(tmp_path, model, available=True):
    qualities = {
        "fast": Quality("super", lambda: model, lambda: available, max_wait=100.0),
        "medium": Quality("nano", lambda: model, lambda: available),
    }
    return EmotiveService(str(tmp_path), tts_engine.get_audio_filename, qualities)


def _choice(style_of=None, voice="auto", quality="medium"):
    return VoiceChoice(voice, quality, style_of or _always)


def _line(start, text="Hello there.", emotion=""):
    return Line(start, start + 2, text, emotion, 3.0)


def _wait(condition):
    deadline = time.time() + 5
    while time.time() < deadline and not condition():
        time.sleep(0.01)
    assert condition()


def _always(line, is_urgent=False):
    return cast_english("nano", "auto", None, line.emotion)


def test_each_person_keeps_one_voice_of_their_gender():
    first = cast_english("nano", "auto", SegmentVoice(0, "female", 0, 0.0, 0.0))
    second = cast_english("nano", "auto", SegmentVoice(1, "female", 1, 3.0, 5.0))
    man = cast_english("nano", "auto", SegmentVoice(2, "male", 0, 0.0, 0.0))
    assert [s.voice for s in (first, second, man)] == ["nano-f1", "nano-f2", "nano-m1"]
    # Qölda tanlangan jins suxandondan ustun
    assert cast_english("nano", "en-US-JennyNeural", SegmentVoice(2, "male", 3, 0.0, 0.0)).voice == "nano-f1"
    assert is_local(man) and not is_local(SpeechStyle())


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
    service.start(VIDEO, 10.0, _choice(lambda line, _: _always(line) if ready else None))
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
    service.start(VIDEO, 0.0, _choice(lambda line, _: _always(line) if line.start in known else None))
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
    service.start(VIDEO, 0.0, _choice())
    service.add(VIDEO, _line(1.0))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    assert service.add(VIDEO, _line(1.0)).voice == "nano-m1"
    # Tarjima özgarsa, eski ovoz yaroqsiz
    assert service.add(VIDEO, _line(1.0, "Another text.")) is None
    service.close()


def test_changing_the_voice_speaks_the_lines_again(tmp_path, no_ffmpeg):
    model = _Model()
    service = _service(tmp_path, model)
    service.start(VIDEO, 0.0, _choice())
    service.add(VIDEO, _line(1.0))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    service.start(VIDEO, 0.0, _choice(lambda *_: cast_english("nano", "en-US-JennyNeural", None), "en-US-JennyNeural"))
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
    service.start(VIDEO, 0.0, _choice())
    service.add(VIDEO, _line(1.0))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "failed")
    assert service.status(VIDEO, 0.0)["error"] == message
    # Ruxsatsiz Edge'ga ötilmaydi
    assert service.uses_local(VIDEO, "en")
    attempts = len(model.spoken)
    model.failure = None
    assert service.decide(VIDEO, use_edge=False)
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    assert len(model.spoken) == attempts + 1
    service.close()


def test_permission_for_edge_covers_one_video(tmp_path):
    service = _service(tmp_path, _Model(), available=False)
    service.start(VIDEO, 0.0, _choice())
    assert service.status(VIDEO, 0.0)["error"] == MODEL_MISSING
    assert service.decide("other_video", use_edge=True) is False
    assert service.decide(VIDEO, use_edge=True)
    assert not service.uses_local(VIDEO, "en")
    assert service.uses_local("other_video", "en")
    assert not service.uses_local("other_video", "ru")


def test_work_stops_when_the_page_is_closed(tmp_path, no_ffmpeg, monkeypatch):
    monkeypatch.setattr(service_module, "ABANDONED_SECONDS", -1.0)
    model = _Model()
    service = _service(tmp_path, model)
    service.start(VIDEO, 0.0, _choice())
    service.add(VIDEO, _line(1.0))
    time.sleep(0.1)
    assert model.spoken == []
    service.close()


def test_rest_of_the_video_is_translated_ahead(tmp_path):
    service = _service(tmp_path, _Model(), available=False)
    service.start(VIDEO, 0.0, _choice())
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


def test_the_fast_voice_follows_the_actor():
    """Baqirgan gap balandroq va tezroq, şivirlagan gap esa pastroq aytiladi."""
    shout, whisper = (cast_english("super", "auto", SegmentVoice(0, "male", 0, tone, power))
                      for tone, power in ((3.0, 5.0), (-3.0, -8.0)))
    assert shout.rate > 0 and shout.volume > 0 and pitch_ratio(shout) > 1
    assert whisper.rate < 0 and whisper.volume < 0 and pitch_ratio(whisper) < 1
    assert shout.voice == whisper.voice == "super-m1"
    # Chatterbox ohangni özi yaratadi, qölda tanlangan ovoz esa özgarmaydi
    assert cast_english("nano", "auto", SegmentVoice(0, "male", 0, 3.0, 5.0)) == SpeechStyle(voice="nano-m1")
    assert cast_english("super", "en-US-GuyNeural", SegmentVoice(0, "male", 0, 3.0, 5.0)) == SpeechStyle(voice="super-m1")


def test_people_beyond_the_voice_count_still_sound_different():
    styles = {cast_english("super", "auto", SegmentVoice(i, "male", i, 0.0, 0.0)).cache_key for i in range(15)}
    assert len(styles) == 15


@pytest.mark.parametrize("pitch, rate, seconds", [(0, 0, 1.0), (10, 0, 1.0), (-10, 0, 1.0), (0, 20, 0.83), (0, -10, 1.11)])
def test_saved_speech_keeps_its_length_when_only_the_pitch_changes(tmp_path, pitch, rate, seconds):
    t = np.arange(44100) / 44100
    tone, path = (np.sin(2 * np.pi * 120 * t) * 0.3).astype(np.float32), tmp_path / "a.mp3"
    save_speech(tone, str(path), 44100, SpeechStyle(voice="super-m1", pitch=pitch, rate=rate))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    samples = np.frombuffer(raw, np.float32)
    assert len(samples) / 16000 == pytest.approx(seconds, abs=0.12)
    assert np.median(pitch_track(samples)) == pytest.approx(120 + pitch, rel=0.03)


def test_every_level_has_its_own_voices():
    fifth = SegmentVoice(4, "female", 4, 0.0, 0.0)
    assert cast_english("super", "auto", fifth).voice == "super-f5"
    assert cast_english("turbo", "auto", fifth).voice == "turbo-f1"
    assert [speaker_id(voice) for voice in ("f1", "f5", "m1", "m5")] == [0, 4, 5, 9]
    assert all(is_local(cast_english(quality.engine, "auto", None)) for quality in QUALITIES.values())


def _slow_job(service, quality, lines=1000):
    """Gaplari uzluksiz, modeli sekin video: hammasini kutiş soatlab çöziladi."""
    service.start(VIDEO, 0.0, _choice(lambda *_: None, quality=quality))
    for i in range(lines):
        service.add(VIDEO, _line(i * 4.0, "This line takes about three seconds to say out loud."))
    service._speed, service._model_quality = 3.0, quality


def test_a_long_video_waits_only_for_the_next_minutes(tmp_path):
    service = _service(tmp_path, _Model())
    _slow_job(service, "medium", 300)
    short = service.status(VIDEO, 0.0)["wait"]
    service.stop()
    _slow_job(service, "medium", 9000)
    assert service.status(VIDEO, 0.0)["wait"] == pytest.approx(short) and short < 1200
    service.close()


def test_the_fast_level_never_waits_longer_than_its_limit(tmp_path):
    service = _service(tmp_path, _Model())
    _slow_job(service, "fast")
    assert 95 < service.status(VIDEO, 0.0)["wait"] <= 100
    service._job.moved_at -= 60
    assert 35 < service.status(VIDEO, 0.0)["wait"] <= 40
    service._speed = None
    assert service.status(VIDEO, 0.0)["wait"] is None
    service._job.moved_at -= 60
    assert service.status(VIDEO, 0.0)["wait"] == 0.0
    # Boşqa joyga sakralsa, hisob yangidan boşlanadi
    service._speed = 3.0
    assert service.status(VIDEO, 500.0)["wait"] > 95
    service.close()


def test_the_fast_level_does_not_wait_forever_for_the_speaker(tmp_path, no_ffmpeg):
    model = _Model()
    service = _service(tmp_path, model)
    service.start(VIDEO, 0.0, _choice(lambda line, is_urgent: _always(line) if is_urgent else None, quality="fast"))
    service.add(VIDEO, _line(5.0))
    time.sleep(0.05)
    assert not model.spoken
    service._job.moved_at -= 60
    _wait(lambda: service.status(VIDEO, 0.0)["lines"])
    service.close()


def test_changing_the_level_uses_the_other_model(tmp_path, no_ffmpeg):
    nano, fast = _Model(), _Model()
    service = EmotiveService(str(tmp_path), tts_engine.get_audio_filename, {
        "fast": Quality("super", lambda: fast, lambda: True, max_wait=100.0),
        "medium": Quality("nano", lambda: nano, lambda: True),
    })
    service.start(VIDEO, 0.0, _choice())
    service.add(VIDEO, _line(1.0))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    service.start(VIDEO, 0.0, _choice(lambda *_: cast_english("super", "auto", None), quality="fast"))
    _wait(lambda: service.status(VIDEO, 0.0)["status"] == "done")
    assert len(nano.spoken) == len(fast.spoken) == 1 and nano.closed
    service.close()


def test_choosing_another_level_cancels_the_edge_permission(tmp_path):
    service = _service(tmp_path, _Model(), available=False)
    service.start(VIDEO, 0.0, _choice(quality="medium"))
    service.decide(VIDEO, use_edge=True)
    assert not service.uses_local(VIDEO, "en", "medium")
    assert service.uses_local(VIDEO, "en", "fast")


def test_lines_far_ahead_are_not_translated_yet(tmp_path):
    service = _service(tmp_path, _Model(), available=False)
    service.start(VIDEO, 0.0, _choice())
    service.expect(VIDEO, [(0.0, 2.0), (40000.0, 40002.0)])
    assert service.untranslated(VIDEO) == {0.0}
    assert service.has_untranslated(VIDEO)
    service.status(VIDEO, 39990.0)
    assert service.untranslated(VIDEO) == {40000.0}
    service.close()
