"""Matnni inglizça ovoz modellariga tayyorlaş."""

import re

_BRACKETS = re.compile(r"\[[^\]]*\]|\([^)]*\)|[♪♫*_#<>]")
_TYPOGRAPHY = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "…": "...", "–": ", ", "—": ", "})


class SpeechFailedError(RuntimeError):
    """Model gapni oxirigaça ayta olmadi yoki juda qisqa audio berdi."""


def clean_text(text: str) -> str:
    """Modelga beriladigan matn: qavsdagi izohlarsiz va tiniş belgisi bilan tugaydigan."""
    clean = " ".join(_BRACKETS.sub(" ", text.translate(_TYPOGRAPHY)).split())
    if clean and clean[-1] not in ".!?,;:\"'-":
        clean += "."
    return clean


def has_words(text: str) -> bool:
    """Aytiladigan harf yoki son bormi."""
    return bool(re.search(r"\w", text))
