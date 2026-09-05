"""
Sayro: Uzbek Text-to-Speech (Qwen3-TTS Fine-tuned 1.7B) moduli v1.0.
- uzlm/sayro-tts-1.7B modelini lokal yuklash va keshda saqlash.
- O'zbek tili uchun maxsus tozalovchi (clean_uzbek_text).
- Emotsiyalar: sayro-neutral, sayro-happy, sayro-excited.
- Har qanday xatolikda xavfsiz qaytarish.
"""

import os
import sys
import time
import types
import threading
import asyncio
import torch
import soundfile as sf
from typing import Optional, Dict, Tuple
from dotenv import load_dotenv

# Agar tizimda sox bo'lmasa, qwen_tts ning keraksiz ogohlantirishini to'xtatish
if "sox" not in sys.modules:
    dummy_sox = types.ModuleType("sox")
    dummy_sox.Transformer = type("Transformer", (), {})
    dummy_sox.Combiner = type("Combiner", (), {})
    sys.modules["sox"] = dummy_sox

from .uzbek_normalizer import clean_uzbek_text

ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
MODELS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))
SAYRO_MODEL_DIR = os.path.join(MODELS_DIR, "sayro-tts-1.7B")
SAYRO_REPO_ID = "uzlm/sayro-tts-1.7B"

SAYRO_MODEL = None
_MODEL_LOAD_LOCK = threading.Lock()
_INFERENCE_LOCK = threading.Lock()


def get_hf_token() -> Optional[str]:
    load_dotenv(ENV_PATH, override=True)
    tok = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_HUB_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN")
    return tok.strip() if tok else None


def is_sayro_downloaded() -> bool:
    main_model = os.path.join(SAYRO_MODEL_DIR, "model.safetensors")
    tokenizer_model = os.path.join(SAYRO_MODEL_DIR, "speech_tokenizer", "model.safetensors")
    return os.path.exists(main_model) and os.path.exists(tokenizer_model) and os.path.getsize(main_model) > 1000000000


def download_sayro_model():
    """Modelni Hugging Face dan bir martta yuklab olish."""
    if is_sayro_downloaded():
        print(f"[Sayro TTS] Model allaqachon mavjud: {SAYRO_MODEL_DIR}")
        return SAYRO_MODEL_DIR

    token = get_hf_token()
    if not token:
        raise ValueError("HF_TOKEN topilmadi! .env faylida HF_TOKEN ko'rsatilgan bo'lishi shart.")

    print(f"[Sayro TTS] Model birinchi marta yuklab olinmoqda ({SAYRO_REPO_ID} -> {SAYRO_MODEL_DIR})...")
    from huggingface_hub import snapshot_download

    os.makedirs(SAYRO_MODEL_DIR, exist_ok=True)
    snapshot_download(
        repo_id=SAYRO_REPO_ID,
        token=token,
        local_dir=SAYRO_MODEL_DIR,
        resume_download=True
    )
    print(f"[Sayro TTS] Model muvaffaqiyatli yuklab olindi!")
    return SAYRO_MODEL_DIR


def get_sayro_model():
    """Qwen3TTSModel nusxasini yuklash (Singleton, Thread-Safe)."""
    global SAYRO_MODEL
    if SAYRO_MODEL is not None:
        return SAYRO_MODEL

    with _MODEL_LOAD_LOCK:
        if SAYRO_MODEL is not None:
            return SAYRO_MODEL

        from qwen_tts.inference.qwen3_tts_model import Qwen3TTSModel

        model_path = SAYRO_MODEL_DIR if is_sayro_downloaded() else download_sayro_model()

        token = get_hf_token()
        if token:
            os.environ["HF_TOKEN"] = token

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        # CPU da float32 barqaror, CUDA bo'lsa bfloat16
        dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32

        if not torch.cuda.is_available():
            cpu_cores = os.cpu_count() or 4
            torch.set_num_threads(max(1, min(cpu_cores, 8)))

        print(f"[Sayro TTS] Model xotiraga yuklanmoqda ({device}, {dtype})...")
        start_t = time.time()
        SAYRO_MODEL = Qwen3TTSModel.from_pretrained(
            model_path,
            device_map=device,
            dtype=dtype
        )
        print(f"[Sayro TTS] Model muvaffaqiyatli yuklandi ({time.time() - start_t:.2f}s).")
        return SAYRO_MODEL


def synthesize_sayro_sync(text: str, voice_id: str, output_path: str) -> Tuple[bool, float]:
    """Sayro modeli orqali sinxron audio sintezlash (Thread-Safe)."""
    clean = clean_uzbek_text(text)
    if not clean:
        return False, 0.0

    instruct_map = {
        "sayro-happy": "Happy",
        "sayro-excited": "Excited",
        "sayro-neutral": "Neutral",
        "sayro": "Neutral"
    }
    instruct_text = instruct_map.get(voice_id, "Neutral")

    model = get_sayro_model()

    with _INFERENCE_LOCK:
        with torch.inference_mode():
            wavs, sr = model.generate_custom_voice(
                text=[clean],
                speaker=["sayro"],
                instruct=[instruct_text]
            )

    if wavs is None or len(wavs) == 0:
        return False, 0.0

    wav_data = wavs[0]
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    sf.write(output_path, wav_data, sr, format="MP3")

    duration = float(len(wav_data)) / float(sr)
    return True, duration
