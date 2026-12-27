"""Supertonic 3: nutqdan tezroq gapiradigan inglizça model ("Yaxşi" daraja, alohida jarayonda)."""

import os

import numpy as np

from ..diarization.worker import WorkerProcess
from ..speech_style import estimate_duration
from .model_files import SUPERTONIC_DIR, SUPERTONIC_FILES
from .text import SpeechFailedError, clean_text, has_words

# Ölçangan: 1 oqimda ham, 4–6 oqimda ham 2 tadagidan sekinroq
NUM_THREADS = 2
# 2 qadamda sözlar buziladi (aniqlik 83%), 5 qadamda 96–97%
STEPS = 5
# Model odatda sekin gapiradi; 1.25 da qisqa gaplar tuşunarsiz böladi
SPEED = 1.1
RATE = 44100
LOAD_TIMEOUT_SECONDS = 120.0
MIN_LINE_TIMEOUT_SECONDS = 30.0
TIMEOUT_PER_SPEECH_SECOND = 6.0
SPEAKERS = {"f": 0, "m": 5}
# Model tuşunadigan belgilar; qolgan hissiyotlarda ohang matndan olinadi
TAGS = {"laugh": "<laugh>", "sigh": "<sigh>", "gasp": "<breath>"}

_state: dict = {}


def _load() -> bool:
    if not _state:
        import sherpa_onnx

        files = {field: os.path.join(SUPERTONIC_DIR, name) for field, name in SUPERTONIC_FILES.items()}
        model = sherpa_onnx.OfflineTtsModelConfig(
            supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(**files), num_threads=NUM_THREADS
        )
        _state["tts"] = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=model))
    return True


def speaker_id(voice: str) -> int:
    """`m1`..`m5`, `f1`..`f5` belgisidan modeldagi ovoz raqami."""
    return SPEAKERS[voice[0]] + int(voice[1:]) - 1


def _speak(text: str, voice: str, emotion: str) -> np.ndarray:
    import sherpa_onnx

    _load()
    clean = clean_text(text)
    if not has_words(clean):
        return np.zeros(RATE // 2, np.float32)
    config = sherpa_onnx.GenerationConfig()
    config.sid = speaker_id(voice)
    config.num_steps = STEPS
    config.speed = SPEED
    config.extra = {"lang": "en"}
    audio = _state["tts"].generate(f"{TAGS.get(emotion, '')} {clean}".strip(), config)
    samples = np.asarray(audio.samples, np.float32)
    if len(samples) / RATE < estimate_duration(clean) * 0.3:
        raise SpeechFailedError("the line came out too short")
    return samples


class SupertonicModel(WorkerProcess):
    """Tez model; `ChatterboxModel` bilan bir xil ulanadi."""

    sample_rate = RATE

    def __init__(self) -> None:
        super().__init__(_load)

    def wait_ready(self) -> None:
        """Model xotiraga yuklanişini kutadi."""
        self._pool.submit(_load).result(LOAD_TIMEOUT_SECONDS)

    def speak(self, text: str, voice: str, emotion: str, seed: int) -> np.ndarray:
        """44.1 kHz mono nutq; `seed` kerak emas, model har safar özi tasodifiy boşlaydi.

        Raises:
            SpeechFailedError: Audio juda qisqa çiqdi.
            TimeoutError: Model kutilgan vaqtda javob bermadi.
        """
        limit = max(MIN_LINE_TIMEOUT_SECONDS, estimate_duration(text) * TIMEOUT_PER_SPEECH_SECOND)
        return self._pool.submit(_speak, text, voice, emotion).result(limit)
