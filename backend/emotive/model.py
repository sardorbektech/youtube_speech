"""Chatterbox Nano: inglizça gapni hissiyot bilan aytadigan model (ONNX, CPU, alohida jarayonda)."""

import os
import re

import numpy as np

from ..diarization.worker import WorkerProcess
from ..speech_style import estimate_duration
from .model_files import GRAPHS, MODEL_DIR, REFERENCE_VOICES, SAMPLE_RATE, TOKENIZER, graph_path, voice_path

# Ölçangan: 4 va 10 oqimda 6 tadagidan sekinroq
NUM_THREADS = 6
START_TOKEN = 6561
STOP_TOKEN = 6562
SILENCE_TOKEN = 4299
TOKENS_PER_SECOND = 25
REPETITION_PENALTY = 1.2
TEMPERATURE = 0.8
TOP_P = 0.95

MAX_PART_CHARS = 220
PART_GAP_SECONDS = 0.15
# Birinçi yuklaş sekin diskda 1–2 daqiqa olişi mumkin
LOAD_TIMEOUT_SECONDS = 240.0
MIN_LINE_TIMEOUT_SECONDS = 60.0
TIMEOUT_PER_SPEECH_SECOND = 8.0

_BRACKETS = re.compile(r"\[[^\]]*\]|\([^)]*\)|[♪♫*_#<>]")
_TYPOGRAPHY = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "…": "...", "–": ", ", "—": ", "})

_state: dict = {}


class SpeechFailedError(RuntimeError):
    """Model gapni oxirigaça ayta olmadi yoki juda qisqa audio berdi."""


def clean_text(text: str) -> str:
    """Modelga beriladigan matn: qavsdagi izohlarsiz va tiniş belgisi bilan tugaydigan."""
    clean = " ".join(_BRACKETS.sub(" ", text.translate(_TYPOGRAPHY)).split())
    if clean and clean[-1] not in ".!?,;:\"'-":
        clean += "."
    return clean


def split_text(text: str) -> list[str]:
    """Uzun matnni gap çegarasidan böladi: uzun bölakda model adaşişi mumkin."""
    parts: list[str] = []
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        if parts and len(parts[-1]) + len(sentence) < MAX_PART_CHARS:
            parts[-1] = f"{parts[-1]} {sentence}"
        else:
            parts.append(sentence)
    return parts


def pick_token(logits: np.ndarray, previous: list[int], rng: np.random.Generator) -> int:
    """Takrorni jazolab, eng ehtimolli tovuşlardan birini tanlaydi."""
    scores = logits.astype(np.float64)
    seen = np.unique(previous)
    scores[seen] = np.where(scores[seen] < 0, scores[seen] * REPETITION_PENALTY, scores[seen] / REPETITION_PENALTY)
    scores /= TEMPERATURE
    chances = np.exp(scores - scores.max())
    chances /= chances.sum()
    order = np.argsort(-chances)
    kept = order[:int(np.searchsorted(np.cumsum(chances[order]), TOP_P)) + 1]
    return int(rng.choice(kept, p=chances[kept] / chances[kept].sum()))


def _load() -> bool:
    if not _state:
        import onnxruntime
        from tokenizers import Tokenizer

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = NUM_THREADS
        sessions = {
            name: onnxruntime.InferenceSession(graph_path(name), options, providers=["CPUExecutionProvider"])
            for name in GRAPHS
        }
        voices = {}
        for voice in REFERENCE_VOICES:
            with np.load(voice_path(voice)) as data:
                voices[voice] = dict(data)
        _state.update(
            embed=sessions[GRAPHS[0]], language=sessions[GRAPHS[1]], decoder=sessions[GRAPHS[2]],
            tokenizer=Tokenizer.from_file(os.path.join(MODEL_DIR, TOKENIZER)), voices=voices,
        )
    return True


def _speech_tokens(text: str, condition: np.ndarray, rng: np.random.Generator) -> list[int]:
    language = _state["language"]
    past = {
        item.name: np.zeros([1, item.shape[1], 0, item.shape[3]], np.float32)
        for item in language.get_inputs() if "past" in item.name
    }
    ids = np.array([_state["tokenizer"].encode(text).ids], np.int64)
    tokens, length = [START_TOKEN], 0
    for step in range(int(estimate_duration(text) * TOKENS_PER_SECOND * 2.5) + 50):
        embeds = _state["embed"].run(None, {"input_ids": ids})[0]
        if step == 0:
            embeds = np.concatenate((condition, embeds), axis=1)
        added = embeds.shape[1]
        length += added
        logits, *present = language.run(None, {
            "inputs_embeds": embeds,
            "attention_mask": np.ones((1, length), np.int64),
            "position_ids": np.arange(length - added, length, dtype=np.int64)[None],
            **past,
        })
        token = pick_token(logits[0, -1], tokens, rng)
        if token == STOP_TOKEN:
            return tokens[1:]
        tokens.append(token)
        past = dict(zip(past, present))
        ids = np.array([[token]], np.int64)
    raise SpeechFailedError("the model did not finish the line")


def _speak_part(text: str, voice: dict, rng: np.random.Generator) -> np.ndarray:
    tokens = _speech_tokens(text, voice["condition"], rng)
    # Matn yarmida töxtab qolgan audio "tayyor" hisoblanmasligi kerak
    if len(tokens) / TOKENS_PER_SECOND < estimate_duration(text) * 0.3:
        raise SpeechFailedError("the line came out too short")
    speech = np.array([[*tokens, SILENCE_TOKEN, SILENCE_TOKEN, SILENCE_TOKEN]], np.int64)
    return _state["decoder"].run(None, {
        "speech_tokens": np.concatenate([voice["prompt"], speech], axis=1),
        "speaker_embeddings": voice["speaker"],
        "speaker_features": voice["features"],
    })[0].reshape(-1)


def _speak(text: str, voice: str, emotion: str, seed: int) -> np.ndarray:
    _load()
    clean = clean_text(text)
    if not re.search(r"\w", clean):
        return np.zeros(SAMPLE_RATE // 2, np.float32)
    rng = np.random.default_rng(seed)
    pieces: list[np.ndarray] = []
    for part in split_text(clean):
        if pieces:
            pieces.append(np.zeros(int(SAMPLE_RATE * PART_GAP_SECONDS), np.float32))
        pieces.append(_speak_part(f"[{emotion}] {part}" if emotion else part, _state["voices"][voice], rng))
    return np.concatenate(pieces)


class NanoModel(WorkerProcess):
    """Matnni tanlangan ovoz va hissiyotda aytadi; javob kelmasa TimeoutError beradi."""

    def __init__(self) -> None:
        super().__init__(_load)

    def wait_ready(self) -> None:
        """Model xotiraga yuklanişini kutadi: bu vaqt gap tezligiga qöşilmasligi kerak."""
        self._pool.submit(_load).result(LOAD_TIMEOUT_SECONDS)

    def speak(self, text: str, voice: str, emotion: str, seed: int) -> np.ndarray:
        """24 kHz mono nutq.

        Args:
            text: Inglizça matn.
            voice: `REFERENCE_VOICES` kaliti.
            emotion: Hissiyot belgisi; böş bölsa ohang matndan olinadi.
            seed: Qayta urinişda boşqa natija oliş uçun son.

        Raises:
            SpeechFailedError: Model gapni oxirigaça aytmadi.
            TimeoutError: Model kutilgan vaqtda javob bermadi.
        """
        limit = max(MIN_LINE_TIMEOUT_SECONDS, estimate_duration(text) * TIMEOUT_PER_SPEECH_SECOND)
        return self._pool.submit(_speak, text, voice, emotion, seed).result(limit)
