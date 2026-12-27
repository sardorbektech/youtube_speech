"""Videodagi odamga inglizça ovoz tanlaş."""

from ..diarization import SegmentVoice
from ..speech_style import SpeechStyle

# Model -> bir jinsdagi ovozlar soni (`m1`, `m2`, ...)
VOICE_COUNTS = {"super": 5, "nano": 4, "turbo": 4}
# Popup'dagi "Erkak" va "Ayol": Edge'ga ruxsat berilsa, öşa ovozning özi gapiradi
CHOSEN = {"en-US-GuyNeural": "male", "en-US-JennyNeural": "female"}


def is_local(style: SpeechStyle) -> bool:
    """Bu gapni şu kompyuterdagi inglizça model aytişi kerakmi."""
    return style.voice.partition("-")[0] in VOICE_COUNTS


def cast_english(engine: str, voice: str, spoken: SegmentVoice | None, emotion: str = "") -> SpeechStyle:
    """Suxandon yoki foydalanuvçi tanloviga mos inglizça ovoz.

    Args:
        engine: `VOICE_COUNTS` kaliti.
        voice: Sozlamadagi ovoz ("auto" yoki `CHOSEN` kaliti).
        spoken: Avto rejimda aniqlangan odam; None bölsa birinçi erkak ovozi.
        emotion: Hissiyot belgisi.
    """
    gender, rank = CHOSEN.get(voice, "male"), 0
    if spoken and voice not in CHOSEN and spoken.gender in ("male", "female"):
        gender, rank = spoken.gender, spoken.rank
    return SpeechStyle(voice=f"{engine}-{gender[0]}{rank % VOICE_COUNTS[engine] + 1}", emotion=emotion)
