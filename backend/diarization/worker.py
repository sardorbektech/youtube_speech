"""Tahlilni alohida jarayonda bajariş.

sherpa-onnx hisoblaş paytida GIL'ni uşlab turadi: server jarayonida işlasa,
butun API (audio, tarjima) bölik tugagunça javob bermay qoladi.
"""

import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .speaker_map import SpeakerMap

_BELOW_NORMAL_PRIORITY = 0x4000
_diarizer = None


def _lower_priority() -> None:
    # Video va dublyaj ijrosi tahlildan muhimroq
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), _BELOW_NORMAL_PRIORITY)
    else:
        os.nice(5)


def _process(samples: np.ndarray, offset: float, data: dict) -> dict:
    global _diarizer
    if _diarizer is None:
        from .diarizer import Diarizer

        _diarizer = Diarizer()
    result = SpeakerMap.from_dict(data)
    _diarizer.process(samples, offset, result)
    return result.to_dict()


class ProcessAnalyzer:
    """Diarizer bilan bir xil interfeys, lekin hisob boşqa jarayonda ketadi."""

    def __init__(self) -> None:
        self._pool = ProcessPoolExecutor(max_workers=1, initializer=_lower_priority)

    def process(self, samples: np.ndarray, offset: float, result: SpeakerMap) -> None:
        """Audio böligini tahlil qilib, natijani xaritaga qöşadi."""
        updated = SpeakerMap.from_dict(self._pool.submit(_process, samples, offset, result.to_dict()).result())
        result.speakers, result.turns = updated.speakers, updated.turns
