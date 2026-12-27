"""Inglizça ovozning uç darajasi: tezlik va hissiyot orasidagi tanlov."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from .model_files import chatterbox_available, supertonic_available

DEFAULT_QUALITY = "fast"


@dataclass(frozen=True)
class Quality:
    """Bitta daraja.

    Attributes:
        engine: Ovoz nomining old qismi va keş kaliti (`super-m1`).
        create: Modelni alohida jarayonda oçadi.
        is_available: Fayllari örnatilganmi.
        max_wait: Zaxira töliq bölmasa ham video şunça soniyadan keyin boşlanadi; None — çeksiz.
    """

    engine: str
    create: Callable[[], object]
    is_available: Callable[[], bool]
    max_wait: float | None = None


def _create_supertonic():
    from .supertonic import SupertonicModel

    return SupertonicModel()


def _create_chatterbox(name: str):
    from .chatterbox import ChatterboxModel

    return ChatterboxModel(name)


QUALITIES = {
    "fast": Quality("super", _create_supertonic, supertonic_available, max_wait=100.0),
    "medium": Quality("nano", partial(_create_chatterbox, "nano"), partial(chatterbox_available, "nano")),
    "high": Quality("turbo", partial(_create_chatterbox, "turbo"), partial(chatterbox_available, "turbo")),
}
