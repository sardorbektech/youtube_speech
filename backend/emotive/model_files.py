"""Chatterbox Nano fayllarining joyi (oğir kutubxonalarni yuklamasdan tekşiriş uçun alohida)."""

import os

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models", "emotive"))
TOKENIZER = "tokenizer.json"
GRAPHS = ("embed_tokens_q4", "language_model_q4", "conditional_decoder_q4")
SAMPLE_RATE = 24000

# Ovoz belgisi -> namunasi olinadigan sun'iy Edge ovozi
REFERENCE_VOICES = {
    "m1": "en-US-BrianNeural", "m2": "en-US-ChristopherNeural", "m3": "en-US-GuyNeural", "m4": "en-GB-OliverNeural",
    "f1": "en-US-AvaNeural", "f2": "en-US-JennyNeural", "f3": "en-US-AriaNeural", "f4": "en-GB-HollieNeural",
}


def graph_path(name: str) -> str:
    """ONNX graf faylining yöli."""
    return os.path.join(MODEL_DIR, f"{name}.onnx")


def voice_path(voice: str) -> str:
    """Namuna ovozdan olingan, modelga beriladigan ma'lumot fayli."""
    return os.path.join(MODEL_DIR, "voices", f"{voice}.npz")


def nano_available() -> bool:
    """Model va hamma namuna ovozlar örnatilganmi."""
    paths = [os.path.join(MODEL_DIR, TOKENIZER)]
    paths += [graph_path(name) + suffix for name in GRAPHS for suffix in ("", "_data")]
    paths += [voice_path(voice) for voice in REFERENCE_VOICES]
    return all(os.path.exists(path) for path in paths)
