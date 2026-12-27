"""Lokal model fayllarining joyi (oğir kutubxonalarni yuklamasdan tekşiriş uçun alohida)."""

import os

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models", "diarization"))
SEGMENTATION_MODEL = os.path.join(MODEL_DIR, "segmentation-3-0.int8.onnx")
EMBEDDING_MODEL = os.path.join(MODEL_DIR, "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx")
GENDER_MODEL = os.path.join(MODEL_DIR, "voice_gender_q8.onnx")


def models_available() -> bool:
    """Hamma model fayllari yuklab olinganmi."""
    return all(map(os.path.exists, (SEGMENTATION_MODEL, EMBEDDING_MODEL, GENDER_MODEL)))
