"""Inglizça ovozning uç darajasini örnatadi: Supertonic 3 (OpenRAIL-M), Chatterbox Nano va Turbo (MIT).

Namuna uçun faqat Edge'ning sun'iy ovozlari olinadi, haqiqiy odam ovozi nusxalanmaydi.
"""

import asyncio
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

import numpy as np
import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from backend.emotive.model_files import (  # noqa: E402
    CHATTERBOX_DIRS,
    CHATTERBOX_RATE,
    REFERENCE_VOICES,
    SUPERTONIC_DIR,
    SUPERTONIC_FILES,
    chatterbox_available,
    supertonic_available,
    voice_path,
)

NANO_SOURCE = "https://huggingface.co/Masterx/chatterbox-nano-ONNX/resolve/dd54e272a5706eebebcd781d69cfb47463441218"
NANO_FILES = {
    "tokenizer.json": "3f04e34bea22f9144d1a19151154095bc9ce0430bf421304f5797e716288a906",
    "onnx/embed_tokens_q4.onnx": "c506a66346fdd64cd43c15bb1ce3815a21839017a6bc37a76578e7d1fc44ab3a",
    "onnx/embed_tokens_q4.onnx_data": "0e872b16aa420b3113767e1520535b3959063584bc3499a2a4bcf2d5359b193f",
    "onnx/language_model_q4.onnx": "1949cc7ffbd240f6d2aada650655e628bbdc49adb786c8c7a6fcceffa463f059",
    "onnx/language_model_q4.onnx_data": "22cb15777c54596b4676a84036ddf20cf0d1bdb3ad66b2527b4817ec011851f7",
    "onnx/conditional_decoder_q4.onnx": "dccb7a6cea3472dc7f7d070eeb70ade18e6327fb4ec61a3d62cf211bfed90ea2",
    "onnx/conditional_decoder_q4.onnx_data": "b5c5317e0b79a1a19dd3d5e2b2091ea06b15716716ab801a54eaeb906c6971ec",
}
# Faqat namuna ovozlarni tayyorlaşda kerak, keyin saqlanmaydi
NANO_ENCODER = {
    "onnx/speech_encoder_q4.onnx": "6baedcdbab54c07bcad345a343b8dceecfeb5893c955096ceb7e2024513ea283",
    "onnx/speech_encoder_q4.onnx_data": "15f4e52b0bd202275c5d70e922b8f9eeb9fec3ce1f7a3410144e68c45b6a2900",
}
TURBO_SOURCE = "https://huggingface.co/ResembleAI/chatterbox-turbo-ONNX/resolve/d21799bd0354adb85e348b8a0442a8405110a2cf"
TURBO_FILES = {
    "onnx/embed_tokens_q4.onnx": "fd6ba1d22902e8f539d3dd6d7c1c44b98ebb4c84ebbb5e47fcb826ddcf667561",
    "onnx/embed_tokens_q4.onnx_data": "f54a51e234b509b64c3a03bb79e1149fba7e2eba6c2d9c222f18883379e1f5d8",
    "onnx/language_model_q4.onnx": "b39d03d3f8b943b9e60c6fce3fb41191dbc1df4589f913291db1e214eef669b1",
    "onnx/language_model_q4.onnx_data": "2c029dc0acf48752473d8c74c72b5ceaaad76b9886fe106eaf2022142d5b5d5e",
}
TURBO_ENCODER = {
    "onnx/speech_encoder_q4.onnx": "37956c20b67bed85a0da4bc83509d67b5969a1b257d1c546516a5236a17ad71e",
    "onnx/speech_encoder_q4.onnx_data": "58956db217c6443e49c91bdd54d7cf76b4a243f225c748b7bf746459fc27bc7d",
}
SUPERTONIC_SOURCE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models"
SUPERTONIC_ARCHIVE = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2"
SUPERTONIC_DIGEST = "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"
REFERENCE_TEXT = (
    "The mountain gate opens at dawn, and every disciple must be ready. "
    "I have walked this road many times, and I still remember the first day I came here."
)
REFERENCE_SECONDS = 5
VOICE_ATTEMPTS = 5


def _digest(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _download(source: str, files: dict[str, str], folder: str) -> None:
    os.makedirs(folder, exist_ok=True)
    for name, digest in files.items():
        path = os.path.join(folder, os.path.basename(name))
        if os.path.exists(path) and _digest(path) == digest:
            continue
        print(f"Downloading {os.path.basename(name)}")
        temporary = f"{path}.tmp"
        with requests.get(f"{source}/{name}", stream=True, timeout=(15, 120)) as response:
            response.raise_for_status()
            with open(temporary, "wb") as f:
                for chunk in response.iter_content(1 << 20):
                    f.write(chunk)
        if _digest(temporary) != digest:
            os.remove(temporary)
            raise ValueError(f"checksum mismatch for {name}, file was not saved")
        os.replace(temporary, path)


async def _record(voice: str, path: str) -> None:
    import edge_tts

    for attempt in range(1, VOICE_ATTEMPTS + 1):
        try:
            await asyncio.wait_for(edge_tts.Communicate(REFERENCE_TEXT, voice).save(path), 20)
            return
        except (TimeoutError, OSError, edge_tts.exceptions.EdgeTTSException) as e:
            print(f"{voice}: attempt {attempt} failed ({type(e).__name__})", file=sys.stderr)
    raise ValueError(f"could not record the sample voice {voice}")


def _samples(path: str) -> np.ndarray:
    command = ["ffmpeg", "-v", "error", "-i", path, "-t", str(REFERENCE_SECONDS),
               "-f", "f32le", "-ac", "1", "-ar", str(CHATTERBOX_RATE), "-"]
    raw = subprocess.run(command, capture_output=True, check=True, timeout=30).stdout
    return np.frombuffer(raw, np.float32).copy()


def _build_voices(model: str, folder: str) -> None:
    import onnxruntime

    encoder = onnxruntime.InferenceSession(
        os.path.join(folder, "speech_encoder_q4.onnx"), providers=["CPUExecutionProvider"]
    )
    os.makedirs(os.path.dirname(voice_path(model, "m1")), exist_ok=True)
    for voice, source in REFERENCE_VOICES.items():
        if os.path.exists(voice_path(model, voice)):
            continue
        print(f"Preparing sample voice {model}-{voice} ({source})")
        clip = os.path.join(folder, f"{voice}.mp3")
        asyncio.run(_record(source, clip))
        condition, prompt, speaker, features = encoder.run(None, {"audio_values": _samples(clip)[None]})
        temporary = voice_path(model, f"{voice}.tmp")
        np.savez(temporary, condition=condition, prompt=prompt, speaker=speaker, features=features)
        os.replace(temporary, voice_path(model, voice))


def _install_chatterbox(model: str, source: str, files: dict[str, str], encoder: dict[str, str]) -> None:
    _download(source, files, CHATTERBOX_DIRS[model])
    if not chatterbox_available(model):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            _download(source, encoder, folder)
            _build_voices(model, folder)


def _unpack_supertonic(archive: str) -> None:
    os.makedirs(SUPERTONIC_DIR, exist_ok=True)
    # Litsenziya model bilan birga saqlanişi şart
    wanted = {*SUPERTONIC_FILES.values(), "LICENSE"}
    with tarfile.open(archive) as bundle:
        for member in bundle:
            name = os.path.basename(member.name)
            if not member.isfile() or name not in wanted:
                continue
            path = os.path.join(SUPERTONIC_DIR, name)
            with bundle.extractfile(member) as source, open(f"{path}.tmp", "wb") as target:
                shutil.copyfileobj(source, target)
            os.replace(f"{path}.tmp", path)


def _install_supertonic() -> None:
    if supertonic_available():
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        _download(SUPERTONIC_SOURCE, {SUPERTONIC_ARCHIVE: SUPERTONIC_DIGEST}, folder)
        _unpack_supertonic(os.path.join(folder, SUPERTONIC_ARCHIVE))


def main() -> int:
    """Yetişmayotgan fayllarni örnatadi; xatoda 1 qaytaradi."""
    try:
        _install_supertonic()
        _install_chatterbox("nano", NANO_SOURCE, NANO_FILES, NANO_ENCODER)
        # Decoder va tokenizer Nano bilan umumiy
        _install_chatterbox("turbo", TURBO_SOURCE, TURBO_FILES, TURBO_ENCODER)
    except (requests.RequestException, OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as e:
        print(f"English voice setup failed: {e}", file=sys.stderr)
        return 1
    print("English voices are ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
