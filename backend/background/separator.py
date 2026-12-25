"""Spleeter yordamida ovoz va fonni ajratiş (alohida jarayonda, CPU)."""

import os

import numpy as np

from ..diarization.worker import WorkerProcess

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models", "separation"))
VOCALS_MODEL = os.path.join(MODEL_DIR, "vocals.int8.onnx")
BACKGROUND_MODEL = os.path.join(MODEL_DIR, "accompaniment.int8.onnx")
SEPARATION_RATE = 44100
NUM_THREADS = 3
# Model oxirgi kadrlarda şovqin portlatadi: bu qism sukunatga töğri kelib, kesib taşlanadi
TAIL_SECONDS = 2

_separator = None


def separator_available() -> bool:
    """Ikkala model fayli ham yuklab olinganmi."""
    return os.path.exists(VOCALS_MODEL) and os.path.exists(BACKGROUND_MODEL)


def _load_model() -> None:
    global _separator
    if _separator is None:
        import sherpa_onnx

        spleeter = sherpa_onnx.OfflineSourceSeparationSpleeterModelConfig(
            vocals=VOCALS_MODEL, accompaniment=BACKGROUND_MODEL
        )
        model = sherpa_onnx.OfflineSourceSeparationModelConfig(spleeter=spleeter, num_threads=NUM_THREADS)
        _separator = sherpa_onnx.OfflineSourceSeparation(sherpa_onnx.OfflineSourceSeparationConfig(model=model))


def _separate(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    _load_model()
    length = samples.shape[1]
    padded = np.pad(samples, ((0, 0), (0, TAIL_SECONDS * SEPARATION_RATE)))
    stems = _separator.process(sample_rate=SEPARATION_RATE, samples=np.ascontiguousarray(padded)).stems
    vocals, background = (np.asarray(stem.data, np.float32)[:, :length] for stem in stems)
    return vocals, background


class Separator(WorkerProcess):
    """Stereo audioni (kanal, namuna) ovoz va fonga ajratadi."""

    def __init__(self) -> None:
        super().__init__(_load_model)

    def separate(self, samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Ovoz va fon yölkalarini kiriş bilan bir xil uzunlikda qaytaradi."""
        return self.run(_separate, samples)
