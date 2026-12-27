"""Suxandon ajratiş, ovoz tanlaş, ohang va audio keş testlari (taşqi xizmatlarsiz)."""

import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import server, tts_engine as tts_module
from backend.diarization import service as service_module
from backend.diarization.audio_source import AudioUnavailableError
from backend.diarization.models import models_available
from backend.diarization.service import AUDIO_FAILED, MODEL_MISSING, SpeakerService
from backend.diarization.speaker_map import SegmentVoice, SpeakerMap, Turn
from backend.diarization.voice_profile import SAMPLE_RATE, pitch_track
from backend.diarization.worker import ProcessAnalyzer
from backend.prosody import offsets_from_deviation
from backend.sentence_builder import build_sentences
from backend.speech_style import MAX_RATE, SpeechStyle, fit_to_window, max_chars
from backend.transcriber import clean_and_semantic_group
from backend.transcription import Transcript, TranscriptionService, WhisperRecognizer
from backend.voice_casting import cast_voice

VIDEO = "abcdefghijk"


def _voice(pitch: float, seconds: float = 3.0) -> np.ndarray:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return sum(np.sin(2 * np.pi * pitch * k * t) / k for k in range(1, 6)).astype(np.float32) * 0.2


@pytest.mark.parametrize("pitch", [110, 135, 200, 230])
def test_pitch_is_measured(pitch):
    assert np.median(pitch_track(_voice(pitch))) == pytest.approx(pitch, rel=0.03)
    assert len(pitch_track(np.zeros(SAMPLE_RATE, np.float32))) == 0


MALE, FEMALE = -3.0, 4.0


def test_gender_is_unknown_without_enough_speech():
    result = SpeakerMap()
    result.match_speaker(np.array([1.0, 0.0]), 0.8, FEMALE)
    assert result.speakers[0].gender == "unknown"


def test_one_strong_line_does_not_decide_the_gender():
    """Baqirgan erkakning bitta gapi ayolga öxşasa ham, qolgan gaplari ustun keladi."""
    result, voice = SpeakerMap(), np.array([1.0, 0.0])
    result.match_speaker(voice, 2.0, 40.0)
    result.match_speaker(voice, 6.0, MALE)
    assert result.speakers[0].gender == "male"


def test_same_speaker_is_recognized_across_chunks():
    result = SpeakerMap()
    assert result.match_speaker(np.array([1.0, 0.0, 0.1]), 5.0, MALE) == 0
    assert result.match_speaker(np.array([0.0, 1.0, 0.0]), 5.0, FEMALE) == 1
    assert result.match_speaker(np.array([0.9, 0.1, 0.1]), 5.0, MALE) == 0
    assert result.match_speaker(np.array([0.0, 0.0, 1.0]), 5.0, MALE) == 2
    assert [(s.gender, s.rank) for s in result.speakers] == [("male", 0), ("female", 0), ("male", 1)]


def test_wrong_early_gender_is_corrected_but_does_not_flicker():
    """Boşidagi hayajonli gap sabab erkak butun video davomida ayol ovozida qolmasligi kerak."""
    result, voice = SpeakerMap(), np.array([1.0, 0.0])
    result.match_speaker(voice, 22.0, 2.0)
    assert result.speakers[0].gender == "female"
    result.match_speaker(voice, 40.0, -0.8)
    assert result.speakers[0].gender == "female"
    result.match_speaker(voice, 120.0, MALE)
    assert result.speakers[0].gender == "male"


def _at_similarity(similarity):
    return np.array([similarity, np.sqrt(1 - similarity**2)])


@pytest.mark.parametrize("seconds, similarity, speakers", [
    (6.0, 0.45, 1),  # bir odamning ikki gapi orasidagi odatiy öxşaşlik
    (2.0, 0.33, 1),  # qisqa gapning izi noaniq, yangi odam öylab topilmaydi
    (6.0, 0.33, 2),
    (2.0, 0.2, 2),
])
def test_one_person_is_not_split_into_several(seconds, similarity, speakers):
    result = SpeakerMap()
    result.match_speaker(_at_similarity(1.0), 6.0, MALE)
    result.match_speaker(_at_similarity(similarity), seconds, MALE)
    assert len(result.speakers) == speakers


def test_segment_voice_uses_the_longest_overlap():
    result = SpeakerMap(chunks=[0])
    result.match_speaker(np.array([1.0, 0.0]), 5.0, MALE)
    result.match_speaker(np.array([0.0, 1.0]), 5.0, FEMALE)
    result.turns = [Turn(0, 5, 0), Turn(5, 10, 1)]
    assert result.voice_for(4, 9).gender == "female"
    assert result.voice_for(1, 5.5).gender == "male"
    assert result.voice_for(50, 55) is None
    assert SpeakerMap.from_dict(result.to_dict()) == result


def test_casting_by_gender_and_speaker():
    man, second_man, woman = (SegmentVoice(i, g, r, 0, 0) for i, (g, r) in
                              enumerate([("male", 0), ("male", 1), ("female", 0)]))
    assert cast_voice("uz", man).voice == "uz-UZ-SardorNeural"
    assert cast_voice("uz", woman).voice == "uz-UZ-MadinaNeural"
    assert cast_voice("ru", woman).voice == "en-US-EmmaMultilingualNeural"
    assert cast_voice("uz", man).pitch != cast_voice("uz", second_man).pitch
    assert cast_voice("en", None) == SpeechStyle(voice="en-US-GuyNeural")


def test_prosody_follows_the_original_and_is_limited():
    excited, calm = offsets_from_deviation(30, 30, 120), offsets_from_deviation(-30, -30, 120)
    assert (excited.volume, excited.rate) == (25, 12)
    assert (calm.volume, calm.rate) == (-25, -12)
    assert offsets_from_deviation(0.1, 0.2, 120) == offsets_from_deviation(0, 0, 120)


def test_one_person_keeps_a_recognizable_pitch():
    """Balandlik 2 yarim tondan köp siljisa, bitta odam bir neçta odamdek eşitiladi."""
    for semitones in (-30, -4, 4, 30):
        pitch = offsets_from_deviation(semitones, 0, 120).pitch
        assert 0 < abs(12 * np.log2(1 + pitch / 120)) <= 2


def test_the_same_tone_change_sounds_equal_in_low_and_high_voices():
    low, high = offsets_from_deviation(4, 0, 120).pitch, offsets_from_deviation(4, 0, 200).pitch
    assert low / 120 == pytest.approx(high / 200, abs=0.02)
    assert 12 * np.log2(1 + low / 120) > 1


def test_rate_never_exceeds_the_natural_limit():
    style = SpeechStyle()
    assert fit_to_window(style, "Salom", 5.0).rate == 0
    assert fit_to_window(style, "a" * 60, 3.4).rate == 10
    assert fit_to_window(style, "a" * 500, 1.0).rate == MAX_RATE
    assert max_chars(3.0) < max_chars(6.0)


def test_audio_cache_name_depends_on_style():
    names = {tts_module.tts_engine.get_audio_filename("Salom", s) for s in
             (SpeechStyle(), SpeechStyle(pitch=3), SpeechStyle(rate=5), SpeechStyle(voice="uz-UZ-MadinaNeural"))}
    assert len(names) == 4
    assert all(server.AUDIO_FILENAME_RE.fullmatch(n) for n in names)


@pytest.mark.asyncio
async def test_failed_female_voice_never_falls_back_to_male(monkeypatch, tmp_path):
    used = []

    class FailingSpeech:
        def __init__(self, text, voice, **kwargs):
            used.append(voice)

        async def save(self, path):
            raise ConnectionError("403")

    async def no_wait(_):
        return None

    monkeypatch.setattr(tts_module, "AUDIO_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(tts_module.edge_tts, "Communicate", FailingSpeech)
    monkeypatch.setattr(tts_module.asyncio, "sleep", no_wait)
    result = await tts_module.UzbekTTSEngine().generate_speech_async("Salom", SpeechStyle(voice="uz-UZ-MadinaNeural"))
    assert result is None
    assert set(used) == {"uz-UZ-MadinaNeural"}
    assert list(tmp_path.iterdir()) == []


def test_speaker_turn_survives_the_transcript_cache():
    raw = [{"start": 0, "duration": 1.0, "text": "Do you like it"}, {"start": 1.0, "duration": 1.0, "text": ">> yes I do"}]
    first = clean_and_semantic_group(raw)
    again = clean_and_semantic_group(first)
    assert [s["speaker_turn"] for s in again] == [False, True]
    assert [s["text"] for s in again] == [s["text"] for s in first]


class _FakeAnalyzer:
    def process(self, samples, offset, result):
        speaker = result.match_speaker(np.array([1.0, 0.0]), 5.0, FEMALE)
        result.turns.append(Turn(offset, offset + 120, speaker))


def _service(tmp_path, chunks=3, downloader=None, factory=_FakeAnalyzer, seen=None):
    def decoder(path, start, seconds):
        if seen is not None:
            seen.append(int(start // 120))
        return np.ones(10) if start < chunks * 120 else np.array([])

    return SpeakerService(str(tmp_path), factory, downloader or (lambda *_: "audio"), decoder)


def _wait(service, status):
    deadline = time.time() + 5
    while service.status(VIDEO)["status"] != status and time.time() < deadline:
        time.sleep(0.01)
    assert service.status(VIDEO)["status"] == status


def test_long_video_is_analyzed_only_near_the_viewer(tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, "AHEAD_CHECK_SECONDS", 0.01)
    seen = []
    service = _service(tmp_path, chunks=300, seen=seen)
    service.start(VIDEO, 0)
    time.sleep(0.5)
    assert max(seen) == service_module.AHEAD_SECONDS // 120
    service.start(VIDEO, 6000)
    deadline = time.time() + 5
    while max(seen) < 65 and time.time() < deadline:
        time.sleep(0.01)
    service.stop()
    assert max(seen) == 65 and 30 not in seen


def test_analysis_starts_at_the_playback_position_and_is_cached(tmp_path):
    seen = []
    service = _service(tmp_path, seen=seen)
    service.start(VIDEO, 130)
    _wait(service, "done")
    assert seen == [1, 2, 3, 0]
    assert service.voice_for(VIDEO, 10, 12).gender == "female"

    cached = _service(tmp_path, factory=lambda: pytest.fail("cache was not used"))
    cached.start(VIDEO, 0)
    assert cached.status(VIDEO)["status"] == "done"


def test_analysis_continues_after_a_network_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, "RETRY_SECONDS", (0,))
    calls = []

    def flaky(*_):
        calls.append(1)
        if len(calls) == 1:
            raise AudioUnavailableError("403")

    service = _service(tmp_path, downloader=flaky)
    service.start(VIDEO, 0)
    _wait(service, "done")
    assert len(calls) == 2


def test_missing_audio_or_model_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, "RETRY_SECONDS", (0,))

    def blocked(*_):
        raise AudioUnavailableError("403")

    def no_models():
        raise FileNotFoundError("models")

    service = _service(tmp_path, downloader=blocked)
    service.start(VIDEO, 0)
    _wait(service, "failed")
    assert service.status(VIDEO)["error"] == AUDIO_FAILED
    assert not service.is_pending(VIDEO, 0, 3)
    assert service.voice_for(VIDEO, 0, 3) is None

    service = _service(tmp_path, factory=no_models)
    service.start(VIDEO, 0)
    _wait(service, "failed")
    assert service.status(VIDEO)["error"] == MODEL_MISSING


def test_unsafe_video_id_never_reaches_the_file_system(tmp_path):
    service = _service(tmp_path, downloader=lambda *_: pytest.fail("must not download"))
    service.start("../../evil", 0)
    assert service.status("../../evil")["status"] == "failed"


def test_voices_endpoint_returns_the_recast_audio(tmp_path, monkeypatch):
    release = threading.Event()

    def slow_download(*_):
        release.wait(5)
        return "audio"

    service = _service(tmp_path, downloader=slow_download)
    monkeypatch.setattr(server, "speaker_service", service)
    monkeypatch.setattr(server, "CURRENT_ACTIVE_VIDEO_ID", VIDEO)
    monkeypatch.setattr(server, "VOICED_SEGMENTS", {})
    monkeypatch.setattr(server, "enqueue_segments_for_tts", lambda *_: None)
    service.start(VIDEO, 0)
    segment = {"start": 1.0, "end": 3.0, "duration": 2.0, "uzbek_text": "Salom"}
    server.attach_audio(VIDEO, "auto", "uz", segment)
    before = segment["audio_url"]
    client = TestClient(server.app)
    url = f"/api/dub/voices?video_id={VIDEO}&target_lang=uz&position=0"
    assert client.get(url).json()["segments"] == []
    release.set()
    _wait(service, "done")
    data = client.get(url).json()
    assert data["segments"][0]["voice"] == "uz-UZ-MadinaNeural"
    assert data["segments"][0]["audio_url"] != before
    assert client.get(f"{url}&since={data['version']}").json()["segments"] == []


def test_llm_request_carries_length_limits():
    from backend.chat_translation import _build_prompt_items

    assert _build_prompt_items(["a", "b"], {"a": 20}) == [
        {"id": 0, "text": "a", "max_chars": 20}, {"id": 1, "text": "b"}]




@pytest.mark.skipif(not models_available(), reason="speaker models are not downloaded")
def test_real_analysis_does_not_block_the_server(tmp_path):
    """sherpa-onnx GIL'ni uşlaydi: tahlil server jarayonida işlasa, bu oqim uzoq qotib qoladi."""
    analyzer = ProcessAnalyzer()
    worker = threading.Thread(target=analyzer.process, args=(_voice(120, 30), 0.0, SpeakerMap()))
    worker.start()
    longest, last = 0.0, time.perf_counter()
    while worker.is_alive():
        time.sleep(0.01)
        now = time.perf_counter()
        longest, last = max(longest, now - last), now
    assert longest < 0.5


def test_dialog_dash_without_a_space_starts_a_new_speaker():
    raw = [{"start": 0, "duration": 3.0, "text": "-Thank you for coming.\n-That's very nice."}]
    grouped = clean_and_semantic_group(raw)
    assert [s["text"] for s in grouped] == ["Thank you for coming.", "That's very nice."]


def test_dialog_dash_in_the_middle_of_a_line_starts_a_new_speaker():
    raw = [{"start": 0, "duration": 3.0, "text": "You're a great partner. -Thank you."}]
    assert [s["text"] for s in clean_and_semantic_group(raw)] == ["You're a great partner.", "Thank you."]
    plain = [{"start": 0, "duration": 3.0, "text": "A well-known idea - simple and good."}]
    assert len(clean_and_semantic_group(plain)) == 1


def test_video_without_subtitles_is_transcribed_locally(monkeypatch, tmp_path):
    class Recognizer:
        texts = iter(["Hello everyone.", "Today we talk about space."])

        def recognize(self, samples, language):
            return [(1.0, 4.0, next(self.texts))], "en"

    gate = threading.Event()

    def decoder(path, start, seconds):
        if start:
            gate.wait(5)
        return np.ones(10) if start < 120 else np.array([])

    service = TranscriptionService(Recognizer, lambda *_: "audio", decoder)
    monkeypatch.setattr(server, "transcription_service", service)
    monkeypatch.setattr(server, "TRANSCRIPT_CACHE_DIR", str(tmp_path))
    transcript = service.start(VIDEO)
    deadline = time.time() + 5
    while transcript.ready_until < 60 and time.time() < deadline:
        time.sleep(0.01)
    assert server.transcript_reply(transcript, 0, True) is None
    waiting = server.transcript_reply(transcript, 100, True)
    assert waiting["pending"] and "1:00" in waiting["error"]
    assert (waiting["ready_until"], waiting["needed_until"]) == (60, 130)
    gate.set()
    while not transcript.complete and time.time() < deadline:
        time.sleep(0.01)
    segments = server.subtitles_from_transcript(transcript)
    assert [(s["start"], s["source_lang"]) for s in segments] == [(1.0, "en"), (61.0, "en")]
    assert (tmp_path / f"{VIDEO}.json").exists()


def test_transcription_failure_is_explained():
    def blocked(*_):
        raise AudioUnavailableError("403")

    transcript = TranscriptionService(downloader=blocked).start(VIDEO)
    deadline = time.time() + 5
    while not transcript.error and time.time() < deadline:
        time.sleep(0.01)
    reply = server.transcript_reply(transcript, 0, True)
    assert reply["success"] is False and "pending" not in reply and reply["error"]


def test_song_is_not_taken_for_speech():
    """Regressiya: qöşiqdan "tanilgan" ma'nosiz sözlar dublyaj qilingan."""
    def segment(text, confidence):
        return SimpleNamespace(start=0.0, end=2.0, text=text, avg_logprob=confidence)

    recognizer = WhisperRecognizer.__new__(WhisperRecognizer)
    found = [segment(" ao, sao, seo", -1.33), segment(" Thank you.", -0.34)]
    recognizer._model = SimpleNamespace(transcribe=lambda *_, **__: (found, SimpleNamespace(language="en")))
    assert recognizer.recognize(None, None) == ([(0.0, 2.0, "Thank you.")], "en")


def test_viewer_is_told_about_missing_subtitles_until_speech_is_found():
    transcript = Transcript(VIDEO, ready_until=60.0)
    reply = server.transcript_reply(transcript, 0, True)
    assert reply["pending"] and reply["no_subtitles"]
    transcript.snippets.append({"start": 50.0, "duration": 2.0, "text": "Hi", "source_lang": "en"})
    assert server.transcript_reply(transcript, 0, True) is None


def test_overlapping_caption_lines_become_whole_sentences():
    """YouTube avtomatik subtitrlari ustma-ust tuşadi va qator örtasida kesiladi."""
    raw = [
        {"start": 0.0, "duration": 3.4, "text": "Elon Musk, thank you so much for joining"},
        {"start": 1.6, "duration": 3.5, "text": "me on this side of it. Thank you for"},
        {"start": 2.8, "duration": 4.0, "text": "having us here at Tesla Giga."},
    ]
    grouped = clean_and_semantic_group(raw)
    assert [s["text"] for s in grouped] == [
        "Elon Musk, thank you so much for joining me on this side of it.",
        "Thank you for having us here at Tesla Giga.",
    ]
    assert grouped[0]["end"] <= grouped[1]["start"]
    assert clean_and_semantic_group(grouped) == grouped


def test_abbreviations_and_long_speech_are_split_at_natural_places():
    short = build_sentences([{"start": 0, "end": 4, "text": "I met Dr. Smith in the U.S. last year."}])
    assert len(short) == 1
    text = "we walked along the river for a while " * 4 + "and then we went back home to make some dinner"
    parts = build_sentences([{"start": 0, "end": 18, "text": text}])
    assert " ".join(p["text"] for p in parts) == text
    assert len(parts) > 1 and all(p["duration"] <= 10 for p in parts)


def test_question_and_answer_stay_separate():
    parts = build_sentences([{"start": 0, "end": 2.5, "text": "Can you do it? Yes."}])
    assert [p["text"] for p in parts] == ["Can you do it?", "Yes."]


def test_analysis_process_exits_when_the_server_is_killed():
    """--reload serverni keskin töxtatadi: tahlil jarayoni yetim qolmasligi kerak."""
    code = (
        "import os\n"
        "from backend.diarization import worker\n"
        "if __name__ == '__main__':\n"
        "    worker._load_models = os.getpid\n"
        "    pool = worker.ProcessAnalyzer()._pool\n"
        "    pool.submit(os.getpid).result()\n"
        "    os._exit(0)\n"
    )
    # Yetim bola çiqiş kanalini oçiq uşlab turadi, şuning uçun kutiş vaqtida tugamay qoladi
    done = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, timeout=20, check=False)
    assert done.returncode == 0


@pytest.mark.skipif(not models_available(), reason="speaker models are not downloaded")
def test_closing_the_service_does_not_wait_for_the_analysis(tmp_path):
    service = SpeakerService(str(tmp_path), None, lambda *_: "audio", lambda *_: _voice(120, 120))
    service.start(VIDEO, 0)
    deadline = time.time() + 5
    while service._analyzer is None and time.time() < deadline:
        time.sleep(0.01)
    processes = service._analyzer._processes
    time.sleep(1.5)
    started = time.time()
    service.close()
    for process in processes:
        process.join(3)
    assert processes and not any(p.is_alive() for p in processes)
    assert time.time() - started < 3
