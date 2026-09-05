import pytest
import asyncio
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


def test_sayro_model_is_downloaded():
    from backend.sayro_tts import is_sayro_downloaded
    assert is_sayro_downloaded() is True
