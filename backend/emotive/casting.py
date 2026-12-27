"""Videodagi odamga Nano ovozini tanlaş."""

from ..diarization import SegmentVoice
from ..speech_style import SpeechStyle

NANO_PREFIX = "nano-"
VOICES = {"male": ("m1", "m2", "m3", "m4"), "female": ("f1", "f2", "f3", "f4")}
# Popup'dagi "Erkak" va "Ayol": Edge'ga ruxsat berilsa, öşa ovozning özi gapiradi
CHOSEN = {"en-US-GuyNeural": "male", "en-US-JennyNeural": "female"}


def is_nano(style: SpeechStyle) -> bool:
    """Bu gapni Nano aytişi kerakmi."""
    return style.voice.startswith(NANO_PREFIX)


def cast_nano(voice: str, spoken: SegmentVoice | None, emotion: str = "") -> SpeechStyle:
    """Suxandon yoki foydalanuvçi tanloviga mos Nano ovozi.

    Args:
        voice: Sozlamadagi ovoz ("auto" yoki `CHOSEN` kaliti).
        spoken: Avto rejimda aniqlangan odam; None bölsa birinçi erkak ovozi.
        emotion: Hissiyot belgisi.
    """
    gender, rank = CHOSEN.get(voice, "male"), 0
    if spoken and voice not in CHOSEN and spoken.gender in VOICES:
        gender, rank = spoken.gender, spoken.rank
    names = VOICES[gender]
    return SpeechStyle(voice=f"{NANO_PREFIX}{names[rank % len(names)]}", emotion=emotion)
