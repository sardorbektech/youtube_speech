"""Inglizça ovoz modellarining joyi (oğir kutubxonalarni yuklamasdan tekşiriş uçun alohida)."""

import os

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models", "emotive"))
CHATTERBOX_DIRS = {"nano": MODEL_DIR, "turbo": os.path.join(MODEL_DIR, "turbo")}
TOKENIZER = "tokenizer.json"
GRAPHS = ("embed_tokens_q4", "language_model_q4", "conditional_decoder_q4")
# Ikkala modelda bayt-ma-bayt bir xil, şuning uçun bitta nusxasi saqlanadi
SHARED_GRAPH = GRAPHS[2]
CHATTERBOX_RATE = 24000

SUPERTONIC_DIR = os.path.join(MODEL_DIR, "supertonic")
# `OfflineTtsSupertonicModelConfig` maydoni -> fayl nomi
SUPERTONIC_FILES = {
    "duration_predictor": "duration_predictor.int8.onnx",
    "text_encoder": "text_encoder.int8.onnx",
    "vector_estimator": "vector_estimator.int8.onnx",
    "vocoder": "vocoder.int8.onnx",
    "tts_json": "tts.json",
    "unicode_indexer": "unicode_indexer.bin",
    "voice_style": "voice.bin",
}

# Ovoz belgisi -> namunasi olinadigan sun'iy Edge ovozi
REFERENCE_VOICES = {
    "m1": "en-US-BrianNeural", "m2": "en-US-ChristopherNeural", "m3": "en-US-GuyNeural", "m4": "en-GB-OliverNeural",
    "f1": "en-US-AvaNeural", "f2": "en-US-JennyNeural", "f3": "en-US-AriaNeural", "f4": "en-GB-HollieNeural",
}


def graph_path(model: str, name: str) -> str:
    """Chatterbox ONNX graf faylining yöli."""
    folder = MODEL_DIR if name == SHARED_GRAPH else CHATTERBOX_DIRS[model]
    return os.path.join(folder, f"{name}.onnx")


def voice_path(model: str, voice: str) -> str:
    """Namuna ovozdan olingan, modelga beriladigan ma'lumot fayli."""
    return os.path.join(CHATTERBOX_DIRS[model], "voices", f"{voice}.npz")


def chatterbox_available(model: str) -> bool:
    """Model va hamma namuna ovozlar örnatilganmi."""
    paths = [os.path.join(MODEL_DIR, TOKENIZER)]
    paths += [graph_path(model, name) + suffix for name in GRAPHS for suffix in ("", "_data")]
    paths += [voice_path(model, voice) for voice in REFERENCE_VOICES]
    return all(os.path.exists(path) for path in paths)


def supertonic_available() -> bool:
    """Supertonic fayllari örnatilganmi."""
    return all(os.path.exists(os.path.join(SUPERTONIC_DIR, name)) for name in SUPERTONIC_FILES.values())
