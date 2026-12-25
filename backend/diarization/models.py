"""Lokal model fayllarining joyi (oğir kutubxonalarni yuklamasdan tekşiriş uçun alohida)."""

import os

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models", "diarization"))
SEGMENTATION_MODEL = os.path.join(MODEL_DIR, "segmentation-3-0.int8.onnx")
EMBEDDING_MODEL = os.path.join(MODEL_DIR, "nemo_en_titanet_small.onnx")


def models_available() -> bool:
    """Ikkala model fayli ham yuklab olinganmi."""
    return os.path.exists(SEGMENTATION_MODEL) and os.path.exists(EMBEDDING_MODEL)
