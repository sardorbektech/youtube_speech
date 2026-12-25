"""Subtitr böliklarini töliq gaplarga yiğiş.

YouTube avtomatik subtitrlari ekran qatori böyiça kesiladi. Yarim gap alohida
tarjima qilinsa ma'no, alohida öqilsa ohang buziladi, şuning uçun böliklar
sözlarga yoyilib, gap çegarasi böyiça qayta yiğiladi.
"""

import re
from dataclasses import dataclass

MERGE_BELOW_SECONDS = 0.7
MERGE_MAX_PAUSE = 0.6
BREAK_PAUSE = 1.0
MAX_SENTENCE_SECONDS = 10.0
MIN_CLAUSE_SECONDS = 3.0

SENTENCE_END = re.compile(r'[.!?…]["”’\')\]]*$')
CLAUSE_END = re.compile(r'[,;:—–]["”’\')\]]*$')
ABBREVIATION = re.compile(r"^(?:mr|mrs|ms|dr|st|vs|prof|jr|sr|etc|e\.g|i\.e|[a-z](?:\.[a-z])*)\.$", re.IGNORECASE)
CONJUNCTIONS = {
    "and", "but", "because", "so", "which", "when", "where", "while", "if", "or", "then", "that",
    "и", "но", "потому", "поэтому", "который", "которая", "которые", "когда", "где", "если", "или", "что",
}


@dataclass
class _Word:
    text: str
    start: float
    end: float
    turn: bool
    pause: float


def _spread_words(segments: list[dict]) -> list[_Word]:
    """Har bir sözga bölik davomiyligidan uzunligiga mos vaqt ajratadi."""
    words: list[_Word] = []
    for seg in segments:
        tokens = seg["text"].split()
        total = sum(len(t) + 1 for t in tokens)
        clock = seg["start"]
        for i, token in enumerate(tokens):
            end = clock + (seg["end"] - seg["start"]) * (len(token) + 1) / total
            pause = max(0.0, clock - words[-1].end) if words else 0.0
            words.append(_Word(token, clock, end, i == 0 and bool(seg.get("speaker_turn")), pause))
            clock = end
    return words


def _ends_sentence(word: _Word) -> bool:
    return bool(SENTENCE_END.search(word.text)) and not ABBREVIATION.match(word.text)


def _split_long(words: list[_Word]) -> list[list[_Word]]:
    """Juda uzun yoki tiniş belgisiz oqimni eng tabiiy joydan böladi."""
    if words[-1].end - words[0].start <= MAX_SENTENCE_SECONDS:
        return [words]
    middle = min(words[0].start + MAX_SENTENCE_SECONDS * 0.7, (words[0].start + words[-1].end) / 2)
    best, best_score = None, float("-inf")
    for i in range(1, len(words)):
        before, after = words[i - 1], words[i]
        if before.end - words[0].start < MIN_CLAUSE_SECONDS or words[-1].end - after.start < MIN_CLAUSE_SECONDS / 2:
            continue
        if before.end - words[0].start > MAX_SENTENCE_SECONDS:
            break
        score = 4.0 * bool(CLAUSE_END.search(before.text)) + 6.0 * min(after.pause, 1.0)
        score += 2.0 * (after.text.lower().strip(",") in CONJUNCTIONS) - 0.5 * abs(before.end - middle)
        if score > best_score:
            best, best_score = i, score
    if best is None:
        return [words]
    return [words[:best], *_split_long(words[best:])]


def _can_merge(left: list[_Word], right: list[_Word]) -> bool:
    """Qisqa gapni qöşnisiga qöşadi; savolga javob boşqa odamniki bölişi mumkin, unga tegmaydi."""
    if right[0].turn or right[0].pause > MERGE_MAX_PAUSE or left[-1].text.rstrip("\"”’')").endswith("?"):
        return False
    shortest = min(left[-1].end - left[0].start, right[-1].end - right[0].start)
    return shortest < MERGE_BELOW_SECONDS and right[-1].end - left[0].start <= MAX_SENTENCE_SECONDS


def build_sentences(segments: list[dict]) -> list[dict]:
    """Vaqt böyiça tartiblangan böliklarni töliq gaplarga aylantiradi.

    Args:
        segments: `start`, `end`, `text` va ixtiyoriy `speaker_turn` maydonli böliklar.

    Returns:
        Xuddi şu maydonli, gap çegarasida tugaydigan segmentlar.
    """
    sentences: list[list[_Word]] = []
    current: list[_Word] = []
    for word in _spread_words(segments):
        if current and (word.turn or word.pause >= BREAK_PAUSE or _ends_sentence(current[-1])):
            sentences.append(current)
            current = []
        current.append(word)
    if current:
        sentences.append(current)

    merged: list[list[_Word]] = []
    for sentence in sentences:
        if merged and _can_merge(merged[-1], sentence):
            merged[-1] = merged[-1] + sentence
        else:
            merged.append(sentence)

    result = []
    for sentence in merged:
        for part in _split_long(sentence):
            start, end = round(part[0].start, 2), round(part[-1].end, 2)
            result.append({
                "start": start, "end": end, "duration": round(max(0.4, end - start), 2),
                "text": " ".join(w.text for w in part), "speaker_turn": part[0].turn, "sentence": True,
            })
    return result
