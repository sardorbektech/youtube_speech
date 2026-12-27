"""AI tarjimon gap boşiga qöyadigan hissiyot belgilari."""

import re

# Chatterbox luğatida bor belgilar
EMOTIONS = frozenset({
    "angry", "crying", "fear", "whispering", "happy", "surprised", "sarcastic", "laugh", "sigh", "gasp", "dramatic",
})

EMOTION_RULE = (
    "\nEMOTION: when a line is clearly spoken with an emotion, start its translation with exactly one tag from this "
    f"list: {', '.join(f'[{name}]' for name in sorted(EMOTIONS))}. Judge by the whole scene. "
    "Most lines are neutral and get no tag. Never use other tags and never put a tag inside the sentence."
)

_TAG = re.compile(r"\s*\[([A-Za-z ]{2,20})\]\s*")


def split_emotion(text: str) -> tuple[str, str]:
    """Belgini matndan ajratadi: (toza matn, hissiyot). Notaniş belgi olib taşlanadi."""
    emotion = next((name.lower() for name in _TAG.findall(text) if name.lower() in EMOTIONS), "")
    return " ".join(_TAG.sub(" ", text).split()), emotion
