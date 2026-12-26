"""OpenVoice V2 tembr modeli (ONNX, CPU, alohida jarayonda)."""

import os

import numpy as np

from ..diarization.worker import WorkerProcess

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models", "timbre"))
PRINT_MODEL = os.path.join(MODEL_DIR, "print.onnx")
CONVERT_MODEL = os.path.join(MODEL_DIR, "convert.onnx")
SAMPLE_RATE = 22050
NUM_THREADS = 4
FFT = 1024
HOP = 256

_sessions: dict = {}


def timbre_available() -> bool:
    """Ikkala model fayli ham tayyorlanganmi."""
    return os.path.exists(PRINT_MODEL) and os.path.exists(CONVERT_MODEL)


def spectrogram(samples: np.ndarray) -> np.ndarray:
    """Model kutadigan çiziqli spektrogramma: (1, 513, kadr)."""
    padded = np.pad(samples, (FFT - HOP) // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, FFT)[::HOP]
    window = np.hanning(FFT + 1)[:-1]
    power = np.abs(np.fft.rfft(frames * window)) ** 2
    return np.sqrt(power + 1e-6).T[None].astype(np.float32)


def _load() -> None:
    if _sessions:
        return
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = NUM_THREADS
    for name, path in (("print", PRINT_MODEL), ("convert", CONVERT_MODEL)):
        _sessions[name] = onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"])


def _voice_print(samples: np.ndarray) -> np.ndarray:
    _load()
    return _sessions["print"].run(None, {"spec": spectrogram(samples)})[0]


def _convert(samples: np.ndarray, source: np.ndarray, target: np.ndarray) -> np.ndarray:
    _load()
    spec = spectrogram(samples)
    length = np.array([spec.shape[2]], np.int64)
    return _sessions["convert"].run(None, {"spec": spec, "length": length, "source": source, "target": target})[0][0, 0]


class TimbreModel(WorkerProcess):
    """Ovoz izini oladi va gapni boşqa odam tembriga ötkazadi."""

    def __init__(self) -> None:
        super().__init__(_load)

    def voice_print(self, samples: np.ndarray) -> np.ndarray:
        """22050 Hz mono nutqdan ovoz izini oladi."""
        return self.run(_voice_print, samples)

    def convert(self, samples: np.ndarray, source: np.ndarray, target: np.ndarray) -> np.ndarray:
        """Gapni `source` izli ovozdan `target` izli ovozga ötkazadi."""
        return self.run(_convert, samples, source, target)
