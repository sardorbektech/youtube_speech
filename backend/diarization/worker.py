"""Tahlilni alohida jarayonda bajariş.

sherpa-onnx hisoblaş paytida GIL'ni uşlab turadi: server jarayonida işlasa,
butun API (audio, tarjima) bölik tugagunça javob bermay qoladi.
"""

import multiprocessing
import os
import signal
import sys
import threading
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .speaker_map import SpeakerMap

_BELOW_NORMAL_PRIORITY = 0x4000
_diarizer = None


def _exit_with_parent() -> None:
    # Server keskin töxtasa (masalan --reload), jarayon yetim qolib ~700 MB xotirani band qiladi
    parent = multiprocessing.parent_process()
    if parent is not None:
        parent.join()
        os._exit(0)


def _start_worker() -> None:
    # Ctrl+C butun konsolga tarqaladi: hisob örtasida uzilsa server yopilişda osilib qoladi
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if sys.platform == "win32":
        signal.signal(signal.SIGBREAK, signal.SIG_IGN)
    threading.Thread(target=_exit_with_parent, daemon=True).start()
    _lower_priority()


def _lower_priority() -> None:
    # Video va dublyaj ijrosi tahlildan muhimroq
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), _BELOW_NORMAL_PRIORITY)
    else:
        os.nice(5)


def _load_models() -> None:
    global _diarizer
    if _diarizer is None:
        from .diarizer import Diarizer

        _diarizer = Diarizer()


def _process(samples: np.ndarray, offset: float, data: dict) -> dict:
    _load_models()
    result = SpeakerMap.from_dict(data)
    _diarizer.process(samples, offset, result)
    return result.to_dict()


class WorkerProcess:
    """Oğir hisob uçun bitta past ustuvorlikdagi jarayon."""

    def __init__(self, warm_up: Callable[[], None]) -> None:
        others = set(multiprocessing.active_children())
        self._pool = ProcessPoolExecutor(max_workers=1, initializer=_start_worker)
        # Audio manzili aniqlanguniça modellar yuklanib turadi
        self._pool.submit(warm_up)
        self._processes = set(multiprocessing.active_children()) - others

    def run(self, function, *args):
        """Funksiyani jarayonda bajarib, natijasini kutadi."""
        return self._pool.submit(function, *args).result()

    def close(self) -> None:
        """Hisob tugaşini kutmasdan jarayonni töxtatadi."""
        for process in self._processes:
            process.terminate()
        self._pool.shutdown(wait=False, cancel_futures=True)


class ProcessAnalyzer(WorkerProcess):
    """Diarizer bilan bir xil interfeys, lekin hisob boşqa jarayonda ketadi."""

    def __init__(self) -> None:
        super().__init__(_load_models)

    def process(self, samples: np.ndarray, offset: float, result: SpeakerMap) -> None:
        """Audio böligini tahlil qilib, natijani xaritaga qöşadi."""
        updated = SpeakerMap.from_dict(self.run(_process, samples, offset, result.to_dict()))
        result.speakers, result.turns = updated.speakers, updated.turns
