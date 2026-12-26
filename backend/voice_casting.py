"""Aniqlangan suxandonga mos TTS ovozini tanlaş."""

from .diarization import SegmentVoice
from .prosody import offsets_from_deviation
from .speech_style import DEFAULT_VOICE, SpeechStyle

AUTO_VOICE = "auto"

VOICES_BY_GENDER: dict[str, dict[str, str]] = {
    "uz": {"male": "uz-UZ-SardorNeural", "female": "uz-UZ-MadinaNeural"},
    "kaa": {"male": "uz-UZ-SardorNeural", "female": "uz-UZ-MadinaNeural"},
    # Dmitry va Svetlana ulanişlarining köpi jim uziladi; köp tilli ovozlar barqaror işlaydi
    "ru": {"male": "en-US-BrianMultilingualNeural", "female": "en-US-EmmaMultilingualNeural"},
    "en": {"male": "en-US-GuyNeural", "female": "en-US-JennyNeural"},
}

# Edge ovozlarining odatiy balandligi
BASE_PITCH_HZ = {"male": 120.0, "female": 200.0}

# Bir jinsdagi odamlarni farqlaş uçun balandlik siljişi (Hz), gapirgan tartibi böyiça
SPEAKER_PITCH_OFFSETS = (0, -9, 9, -15, 15)


def default_voice(lang: str) -> str:
    """Til uçun standart ovozni qaytaradi."""
    return VOICES_BY_GENDER.get(lang, {}).get("male", DEFAULT_VOICE)


def cast_voice(lang: str, segment_voice: SegmentVoice | None) -> SpeechStyle:
    """Gapni aytgan odamga mos ovoz va ohangni tanlaydi.

    Args:
        lang: Dublyaj tili.
        segment_voice: Asl audiodan aniqlangan suxandon; None — aniqlanmagan.

    Returns:
        Ovozi, balandligi va kuçi tanlangan SpeechStyle.
    """
    if segment_voice is None or segment_voice.gender not in ("male", "female"):
        return SpeechStyle(voice=default_voice(lang))
    voices = VOICES_BY_GENDER.get(lang, VOICES_BY_GENDER["uz"])
    offsets = offsets_from_deviation(segment_voice.semitones, segment_voice.decibels, BASE_PITCH_HZ[segment_voice.gender])
    speaker_pitch = SPEAKER_PITCH_OFFSETS[segment_voice.rank % len(SPEAKER_PITCH_OFFSETS)]
    return SpeechStyle(
        voice=voices[segment_voice.gender],
        rate=offsets.rate,
        pitch=speaker_pitch + offsets.pitch,
        volume=offsets.volume,
    )
