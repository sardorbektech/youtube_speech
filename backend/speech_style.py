"""Bitta gap qanday ovozda öqilişini ifodalovçi tur va tezlikni oldindan tanlaş qoidasi."""

from dataclasses import dataclass, replace

DEFAULT_VOICE = "uz-UZ-SardorNeural"

# Edge ovozlarida ölçangan: nutq davomiyligi ≈ 0.0565 * belgi + 0.25 s (sukunat kesilgandan keyin)
SECONDS_PER_CHAR = 0.0565
SPEECH_OVERHEAD_SECONDS = 0.25

MIN_CHAR_LIMIT = 15

MIN_RATE = -12
MAX_RATE = 20
RATE_STEP = 5


@dataclass(frozen=True)
class SpeechStyle:
    """Ovoz va uning ohangi: rate va volume — foizda, pitch — Hz da."""

    voice: str = DEFAULT_VOICE
    rate: int = 0
    pitch: int = 0
    volume: int = 0
    # Aktyor tembri belgisi; böş — oddiy Edge ovozi
    timbre: str = ""
    # Nano ovozidagi hissiyot belgisi; böş — ohang matndan olinadi
    emotion: str = ""

    @property
    def cache_key(self) -> str:
        """Keş fayli nomiga kiradigan barqaror kalit."""
        plain = f"{self.voice}_r{self.rate:+d}_p{self.pitch:+d}_v{self.volume:+d}"
        if self.emotion:
            plain = f"{plain}_e{self.emotion}"
        return f"{plain}_t{self.timbre}" if self.timbre else plain


def estimate_duration(text: str) -> float:
    """Matn oddiy tezlikda neça soniya öqilişini taxminlaydi."""
    return len(text.strip()) * SECONDS_PER_CHAR + SPEECH_OVERHEAD_SECONDS


def max_chars(window: float) -> int:
    """Vaqt oynasiga tabiiy tezlikda siğadigan belgilar soni (AI tarjimonga limit sifatida beriladi)."""
    return max(MIN_CHAR_LIMIT, int((window - SPEECH_OVERHEAD_SECONDS) / SECONDS_PER_CHAR))


def fit_to_window(style: SpeechStyle, text: str, window: float | None) -> SpeechStyle:
    """Gap vaqt oynasiga siğişi uçun `rate`ni köpi bilan MAX_RATE gaça oşiradi.

    Args:
        style: Boşlanğiç ohang.
        text: Öqiladigan matn.
        window: Gap uçun bor vaqt (soniya); None bölsa moslaştirilmaydi.

    Returns:
        Tezligi moslangan yangi SpeechStyle.
    """
    needed = 0
    if window and window > 0:
        overrun = (estimate_duration(text) / window - 1.0) * 100
        if overrun > 0:
            # Qadamga yaxlitlaş bir xil gap uçun keşni qayta işlatişga yordam beradi
            needed = int(-(-overrun // RATE_STEP) * RATE_STEP)
    return replace(style, rate=max(MIN_RATE, min(MAX_RATE, style.rate + needed)))
