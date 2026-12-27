"""Videodagi odamga inglizça ovoz tanlaş."""

from dataclasses import replace

from ..diarization import SegmentVoice
from ..prosody import offsets_from_deviation
from ..speech_style import SpeechStyle
from ..voice_casting import BASE_PITCH_HZ

# Model -> bir jinsdagi ovozlar soni (`m1`, `m2`, ...)
VOICE_COUNTS = {"super": 5, "nano": 4, "turbo": 4}
# Popup'dagi "Erkak" va "Ayol": Edge'ga ruxsat berilsa, öşa ovozning özi gapiradi
CHOSEN = {"en-US-GuyNeural": "male", "en-US-JennyNeural": "female"}
# Bu model ohangni matndan kam oladi, şuning uçun asl aktyorniki köçiriladi; Chatterbox özi hissiyotli
FOLLOWS_ACTOR = "super"
# Model ovozi past darajada çiqadi: baqiriq Edge'dagidan köproq balandlatilsa ham kesilmaydi
VOLUME_BOOST = 2
MIN_VOLUME = -30
# Ovozlar tugagaç qaytadan beriladi: har aylanişda balandligi özgaradi (yarim ton), ikki odam bir xil eşitilmaydi
CYCLE_SEMITONES = (0.0, -1.5, 1.5)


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
    cycle, index = divmod(rank, VOICE_COUNTS[engine])
    style = SpeechStyle(voice=f"{engine}-{gender[0]}{index + 1}", emotion=emotion)
    if engine != FOLLOWS_ACTOR or spoken is None or voice in CHOSEN:
        return style
    base = BASE_PITCH_HZ[gender]
    offsets = offsets_from_deviation(spoken.semitones, spoken.decibels, base)
    own_pitch = base * (2 ** (CYCLE_SEMITONES[cycle % len(CYCLE_SEMITONES)] / 12) - 1)
    return replace(
        style,
        rate=offsets.rate,
        pitch=offsets.pitch + round(own_pitch),
        volume=max(MIN_VOLUME, offsets.volume * VOLUME_BOOST),
    )


def pitch_ratio(style: SpeechStyle) -> float:
    """Ovoz balandligi neça baravar özgariş kerakligi (`pitch` jins odatiy balandligiga nisbatan Hz)."""
    is_female = style.voice.partition("-")[2].startswith("f")
    return 1 + style.pitch / BASE_PITCH_HZ["female" if is_female else "male"]
