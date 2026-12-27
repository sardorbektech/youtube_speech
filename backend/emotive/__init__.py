"""Inglizça dublyajning uç darajali ovozi (Supertonic 3, Chatterbox Nano va Turbo, şu kompyuterda)."""

from .casting import cast_english, is_local
from .emotions import EMOTION_RULE, split_emotion
from .prefetch import translate_ahead
from .quality import DEFAULT_QUALITY, QUALITIES
from .schedule import Line
from .service import EmotiveService, VoiceChoice

__all__ = [
    "DEFAULT_QUALITY", "EMOTION_RULE", "QUALITIES", "EmotiveService", "Line", "VoiceChoice", "cast_english", "is_local",
    "split_emotion", "translate_ahead",
]
