import asyncio

import pytest
from fastapi import HTTPException

from backend import server, tts_engine as tts_module
from backend.speech_style import SpeechStyle
from backend.tts_engine import VOICES, tts_engine


def test_voices_configuration():
    assert len(VOICES) >= 2
    ids = [v["id"] for v in VOICES]
    assert "uz-UZ-SardorNeural" in ids
    assert "uz-UZ-MadinaNeural" in ids
    default_voice = next(v for v in VOICES if v.get("default"))
    assert default_voice["id"] == "uz-UZ-SardorNeural"


@pytest.mark.asyncio
async def test_empty_text_returns_none():
    res = await tts_engine.generate_speech_async("")
    assert res is None
    res_space = await tts_engine.generate_speech_async("   ")
    assert res_space is None


def test_edge_tts_uzbek_normalizer():
    from backend.uzbek_normalizer import normalize_uzbek_for_edge_tts
    # O' va G' harflari
    res = normalize_uzbek_for_edge_tts("o'quvchi to'g'ri g'alaba")
    assert "oʻ" in res and "gʻ" in res
    assert "toʻgʻri" in res and "gʻalaba" in res

    # Ch va Sh harflari (kirill va turkcha harflardan)
    res_ch = normalize_uzbek_for_edge_tts("чиройли çoynak шаҳар şahar")
    assert "chiroyli" in res_ch.lower() and "choynak" in res_ch.lower()
    assert "shahar" in res_ch.lower()

    # Tartib sonlar (1-chi -> birinchi)
    res_num = normalize_uzbek_for_edge_tts("1-chi dars va 5-ta kitob")
    assert "birinchi" in res_num
    assert "5 ta" in res_num


def test_uzbek_normalizer():
    from backend.uzbek_normalizer import clean_uzbek_text
    # 1. Kirilldan lotinga
    cyr = "Ассалому алайкум"
    lat = clean_uzbek_text(cyr)
    assert "Assalomu alaykum" in lat

    # 2. Raqamlarni so'zga aylantirish
    num_txt = "2026 yilda"
    norm_txt = clean_uzbek_text(num_txt)
    assert "ikki ming yigirma olti" in norm_txt

    # 3. Apostroflarni to'g'rilash
    apo_txt = "O'zbekiston"
    norm_apo = clean_uzbek_text(apo_txt)
    assert "ʻ" in norm_apo or "'" in norm_apo


def test_clean_repeated_phrases():
    from backend.uzbek_normalizer import clean_repeated_phrases
    # 1. Oral repetition of phrases
    assert clean_repeated_phrases("ertaga kechasi, ertaga kechasi biz bilan bog'laning") == "ertaga kechasi biz bilan bog'laning"
    # 2. Triple repetitions
    assert clean_repeated_phrases("Bugun to'xtovsizman, bugun to'xtovsizman, bugun to'xtovsizman") == "Bugun to'xtovsizman"
    # 3. Does not break different words with shared prefixes (e.g. ham hamma)
    assert clean_repeated_phrases("rejimida ham hamma narsaga ega") == "rejimida ham hamma narsaga ega"
    # 4. Multi-word phrase repetition
    assert clean_repeated_phrases("Bu qimmat edi. Bu qimmat edi, lekin ajoyib edi") == "Bu qimmat edi, lekin ajoyib edi"


def _fake_voice(monkeypatch, tmp_path, stalled):
    calls = []

    class Communicate:
        def __init__(self, text, voice, **_):
            calls.append(voice)

        async def stream(self):
            if len(calls) <= stalled:
                await asyncio.sleep(5)
            yield {"type": "audio", "data": b"x" * 3000}

    monkeypatch.setattr(tts_module.edge_tts, "Communicate", Communicate)
    monkeypatch.setattr(tts_module, "STALL_SECONDS", 0.02)
    monkeypatch.setattr(tts_module, "RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(tts_module, "trim_silence", lambda raw, out: tts_module.os.replace(raw, out))
    monkeypatch.setattr(tts_module, "get_audio_duration", lambda _: 1.0)
    monkeypatch.setattr(tts_module, "AUDIO_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(server, "AUDIO_CACHE_DIR", str(tmp_path))
    return calls


@pytest.mark.asyncio
async def test_stalled_voice_connection_is_replaced_quickly(monkeypatch, tmp_path):
    """Regressiya: rus ovozida jim qolgan ulaniş 14 soniya kutilib, gap ovozsiz qolgan."""
    calls = _fake_voice(monkeypatch, tmp_path, stalled=2)
    style = SpeechStyle(voice="ru-RU-DmitryNeural")
    result = await tts_module.UzbekTTSEngine().generate_speech_async("Привет", style)
    assert result and calls == ["ru-RU-DmitryNeural"] * 3


@pytest.mark.asyncio
async def test_missing_voice_is_an_error_not_silence(monkeypatch, tmp_path):
    _fake_voice(monkeypatch, tmp_path, stalled=99)
    engine = tts_module.UzbekTTSEngine()
    monkeypatch.setattr(server, "tts_engine", engine)
    style = SpeechStyle(voice="ru-RU-DmitryNeural")
    name = engine.get_audio_filename("Привет", style)
    monkeypatch.setitem(server.AUDIO_TEXT_MAP, name, {"text": "Привет", "style": style})
    with pytest.raises(HTTPException) as error:
        await server.get_audio(name)
    assert error.value.status_code == 503 and not list(tmp_path.iterdir())
