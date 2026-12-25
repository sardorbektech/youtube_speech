"""Tarjima vositalari röyxati va foydalanuvçi tanlovini aniq vositaga aylantiriş."""

from dataclasses import dataclass

HUGGINGFACE_MODEL = "OvozifyLabs/nllb-200-uz-en-v1"
GOOGLE_MODEL = "Google Translate"
_UNSPECIFIED_MODELS = {"", "openai", "oa", "gemini", "google", "openrouter", "openrouter/free"}


@dataclass(frozen=True)
class ChatProvider:
    """OpenAI bilan mos `chat/completions` manziliga ega xizmat."""

    label: str
    url: str
    key_name: str
    key_page: str
    default_model: str
    cache_prefix: str
    temperature: float | None = None
    reasoning_effort: str | None = None


CHAT_PROVIDERS = {
    "gemini": ChatProvider(
        "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "GEMINI_API_KEY", "aistudio.google.com/apikey", "gemini-3.1-flash-lite", "gm",
        # Töliq "öylaş" bilan katta modellar 30 soniyada ham javob bermaydi
        reasoning_effort="low",
    ),
    "openai": ChatProvider(
        "OpenAI", "https://api.openai.com/v1/chat/completions",
        "OPENAI_API_KEY", "platform.openai.com/api-keys", "gpt-5.6-luna", "oa",
    ),
    "openrouter": ChatProvider(
        "OpenRouter", "https://openrouter.ai/api/v1/chat/completions",
        "OPENROUTER_API_KEY", "openrouter.ai/keys", "anthropic/claude-haiku-5.5", "or",
        temperature=0.2, reasoning_effort="low",
    ),
}
AI_ENGINES = frozenset({*CHAT_PROVIDERS, "huggingface"})


def _huggingface_model(model: str) -> str:
    name = model.lower()
    if "dilmash" in name or "tahrirchi" in name:
        if "raw" in name:
            return "tahrirchi/dilmash-raw"
        return "tahrirchi/dilmash-TIL" if "til" in name else "tahrirchi/dilmash"
    return HUGGINGFACE_MODEL if not model or "openrouter" in name else model


def resolve_engine(engine: str | None, model: str | None) -> tuple[str, str]:
    """Foydalanuvçi tanlovidan vosita nomi va model nomini aniqlaydi.

    Args:
        engine: Popup yuborgan vosita (`openai`, `gemini`, `hf`, `google`, ...).
        model: Model nomi, old qöşimçali bölişi mumkin (`openai:gpt-4o`).

    Returns:
        `CHAT_PROVIDERS` kaliti, `huggingface` yoki `google` va model nomi.
    """
    name = (engine or "google").strip().lower()
    chosen = (model or "").strip()
    lowered = chosen.lower()

    for provider, model_prefix in (("openai", "gpt-"), ("gemini", "gemini-")):
        aliases = {provider, "oa"} if provider == "openai" else {provider}
        if name in aliases or name.startswith(f"{provider}:") or lowered.startswith((f"{provider}:", model_prefix)):
            for prefix in (f"{provider}:", "openai/"):
                if lowered.startswith(prefix):
                    chosen = chosen[len(prefix):]
                    break
            if chosen.lower() in _UNSPECIFIED_MODELS:
                chosen = CHAT_PROVIDERS[provider].default_model
            return provider, chosen

    is_local = any(word in lowered for word in ("ovozify", "nllb", "dilmash", "tahrirchi"))
    if is_local or name in ("huggingface", "hf") or name.startswith("hf:") or lowered.startswith("hf:"):
        return "huggingface", _huggingface_model(chosen[3:] if lowered.startswith("hf:") else chosen)

    if name in ("openrouter", "custom") or ("/" in chosen and name != "google"):
        return "openrouter", chosen or CHAT_PROVIDERS["openrouter"].default_model
    return "google", GOOGLE_MODEL
