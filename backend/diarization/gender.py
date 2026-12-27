"""Ovozdan jinsni aniqlaydigan kiçik model (ECAPA-TDNN, CPU).

F0 bu işga yaramaydi: baqirgan erkak ham 200–300 Hz da gapiradi, fon musiqasi esa uni yana çalkaştiradi.
"""

import numpy as np
import onnxruntime

from .models import GENDER_MODEL

NUM_THREADS = 3


class GenderModel:
    """16 kHz nutqdan ayollik bahosini hisoblaydi."""

    def __init__(self) -> None:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = NUM_THREADS
        self._session = onnxruntime.InferenceSession(GENDER_MODEL, options, providers=["CPUExecutionProvider"])

    def femininity(self, samples: np.ndarray) -> float:
        """Ayol va erkak logitlari farqi: katta musbat son — ayol, manfiy — erkak."""
        batch = np.ascontiguousarray(samples, np.float32)[None]
        male, female = self._session.run(None, {"input_values": batch})[0][0]
        return float(female - male)
