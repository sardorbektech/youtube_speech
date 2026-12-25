"""Tarjima vositasini tanlaş, xatolarni tuşuntiriş va model almaştiriş testlari (tarmoqsiz)."""

import io
import json
import urllib.error
import urllib.request
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend import chat_translation, server
from backend.translation_engines import CHAT_PROVIDERS, HUGGINGFACE_MODEL, resolve_engine
from backend.translator import UzbekTranslator

SEGMENTS = [{"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Let me catch you up.", "source_lang": "en"}]


def _reply(content):
    response = MagicMock()
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
    response.read1.side_effect = [body, b""]
    return response


def _http_error(status, body):
    return urllib.error.HTTPError("https://example.test", status, "error", {}, io.BytesIO(json.dumps(body).encode()))


@pytest.fixture
def requests_log(monkeypatch):
    """Soxta javoblar navbati va yuborilgan sörovlar röyxati."""
    replies, sent = [], []

    def urlopen(request, timeout):
        sent.append((request.full_url, json.loads(request.data)))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(chat_translation.time, "sleep", lambda _: None)
    return replies, sent


@pytest.mark.parametrize(("engine", "model", "expected"), [
    ("google", None, ("google", "Google Translate")),
    ("google", "google", ("google", "Google Translate")),
    ("gemini", "gemini-3.8-flash", ("gemini", "gemini-3.8-flash")),
    ("gemini", None, ("gemini", CHAT_PROVIDERS["gemini"].default_model)),
    ("custom", "gemini:gemini-3.8-flash", ("gemini", "gemini-3.8-flash")),
    ("openai", "openai:gpt-4o", ("openai", "gpt-4o")),
    ("openrouter", "gpt-4o-mini", ("openai", "gpt-4o-mini")),
    ("openrouter", "google/gemma-4-31b-it:free", ("openrouter", "google/gemma-4-31b-it:free")),
    ("openrouter", "openrouter/free", ("openrouter", "openrouter/free")),
    ("openrouter", None, ("openrouter", "anthropic/claude-haiku-5.5")),
    ("hf", None, ("huggingface", HUGGINGFACE_MODEL)),
    ("openrouter", "tahrirchi/dilmash-raw", ("huggingface", "tahrirchi/dilmash-raw")),
])
def test_choice_is_resolved_to_an_engine(engine, model, expected):
    assert resolve_engine(engine, model) == expected


@pytest.mark.parametrize("name", ["openai", "openrouter", "gemini"])
def test_rejected_key_is_explained_without_retries(requests_log, name):
    replies, sent = requests_log
    replies.append(_http_error(401, {"error": {"message": "User not found."}}))
    result, error = chat_translation.translate_with_chat(name, ["Hi"], "secret-value", "some-model")
    assert result is None and len(sent) == 1 and sent[0][0] == CHAT_PROVIDERS[name].url
    assert CHAT_PROVIDERS[name].key_name in error and "secret-value" not in error


def test_gemini_list_error_and_overload_are_retried(requests_log):
    replies, sent = requests_log
    replies += [_http_error(503, [{"error": {"message": "overloaded"}}]), _reply('[{"id": 0, "tr": "Salom"}]')]
    assert chat_translation.translate_with_chat("gemini", ["Hi"], "k", "m") == (["Salom"], None)
    assert len(sent) == 2


def test_endless_keepalive_response_is_cut_off(requests_log, monkeypatch):
    replies, _ = requests_log
    endless = _reply("")
    endless.read1.side_effect = None
    endless.read1.return_value = b" "
    replies.append(endless)
    monkeypatch.setattr(chat_translation, "REQUEST_TIMEOUT_SECONDS", 0.05)
    result, error = chat_translation.translate_with_chat("openrouter", ["Hi"], "k", "m", max_retries=1)
    assert result is None and error


def test_only_missing_lines_are_requested_again(requests_log):
    replies, sent = requests_log
    replies += [_reply('[{"id": 0, "tr": "Bir"}, {"id": 2, "tr": "Uch"}]'), _reply('[{"id": 0, "tr": "Ikki"}]')]
    result, _ = chat_translation.translate_with_chat("gemini", ["One", "Two", "Three"], "k", "m")
    assert result == ["Bir", "Ikki", "Uch"]
    assert "Two" in sent[1][1]["messages"][1]["content"] and "Three" not in sent[1][1]["messages"][1]["content"]


def test_failed_translation_never_returns_the_original_text(requests_log):
    replies, _ = requests_log
    replies.append(_http_error(401, {"error": {"message": "expired"}}))
    translator = UzbekTranslator()
    translator.cache = {}
    result = translator.translate_segments(SEGMENTS, "en", "openai", openai_key="k", model_name="gpt-4o")
    assert result["warning"] and result["segments"][0]["uzbek_text"] == ""
    assert translator.cache == {}


def test_missing_local_model_is_reported_at_once(monkeypatch):
    monkeypatch.setattr("backend.translator._find_local_model", lambda _: None)
    result, error = UzbekTranslator().translate_with_huggingface(["Hi"], source_lang="en")
    assert result is None and "download_models.py --translation" in error


def _dub(monkeypatch, model, translate):
    monkeypatch.setattr(server, "get_video_subtitles", lambda *_: [dict(s) for s in SEGMENTS])
    monkeypatch.setattr(server.translator, "translate_segments", translate)
    monkeypatch.setattr(server, "enqueue_segments_for_tts", lambda *_: None)
    return TestClient(server.app).post("/api/dub", json={
        "video_id": "engine_test", "voice": "uz-UZ-SardorNeural", "engine": "gemini", "openrouter_model": model,
    }).json()


def test_dub_reports_why_the_chosen_engine_failed(monkeypatch):
    def failed(segments, **_):
        return {"segments": [{**segments[0], "original_text": "x", "uzbek_text": ""}], "engine": "gemini",
                "model": "m", "warning": "kalit yaroqsiz"}

    reply = _dub(monkeypatch, "gemini-3.8-flash", failed)
    assert reply["success"] is False and reply["translation_failed"] and reply["error"] == "kalit yaroqsiz"


def test_switching_the_model_ignores_the_old_translation(monkeypatch):
    async def silent(**_):
        return {"path": "x"}

    def translated(segments, model_name, **_):
        return {"segments": [{**s, "original_text": s["text"], "uzbek_text": f"yangi {model_name}", "source": "gemini",
                              "model": model_name} for s in segments], "engine": "gemini", "model": model_name, "warning": None}

    monkeypatch.setattr(server.tts_engine, "generate_speech_async", silent)
    key = "engine_test_uz-UZ-SardorNeural_uz"
    old = {**SEGMENTS[0], "original_text": "x", "uzbek_text": "eski", "source": "gemini", "model": "old-model"}
    monkeypatch.setitem(server.AI_UPGRADES, key, {"timeline": [old], "engine": "gemini", "model": "old-model",
                                                  "target_lang": "uz", "timestamp": 1.0})
    reply = _dub(monkeypatch, "gemini-3.8-flash", translated)
    assert [s["uzbek_text"] for s in reply["timeline"]] == ["yangi gemini-3.8-flash"]
