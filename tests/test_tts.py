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
