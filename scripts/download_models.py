"""Suxandon va fonni ajratiş modellarini sherpa-onnx relizi va Hugging Face'dan yuklab, SHA-256 böyiça tekşiradi."""

import hashlib
import io
import os
import sys
import tarfile

import build_english_voices
import requests

MODEL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))
MODEL_DIR = os.path.join(MODEL_ROOT, "diarization")
SEPARATION_DIR = os.path.join(MODEL_ROOT, "separation")
RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEGMENTATION_ARCHIVE = "sherpa-onnx-pyannote-segmentation-3-0"

EMBEDDING = (
    "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
    "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b",
)
GENDER = ("voice_gender_q8.onnx", "fdc2dbdcf99b9217977f7472f7d677dd48219c4759ca3f38d0626b600d86c252")
GENDER_URL = (
    "https://huggingface.co/Alice-Sabrina-Ivy/voice-gender-classifier-onnx-q8-v2/resolve/"
    "8aedeb1a399945e52e6f3f61714abe07c1c48742/onnx/model_quantized.onnx"
)
SEGMENTATION = ("segmentation-3-0.int8.onnx", "d582f4b4c6b48205de7e0643c57df0df5615a3c176189be3fc461e9d18827b5d")

SPLEETER_ARCHIVE = "sherpa-onnx-spleeter-2stems-int8"
SPLEETER_ARCHIVE_SHA256 = "c5dc8edfa08cc9a6d82670fcca15cfe671e446385e1a28c9da8c1816d238ea17"
SPLEETER_FILES = ("vocals.int8.onnx", "accompaniment.int8.onnx")


def _fetch(url: str) -> bytes:
    response = requests.get(url, timeout=(15, 120))
    response.raise_for_status()
    return response.content


def _is_valid(name: str, digest: str) -> bool:
    path = os.path.join(MODEL_DIR, name)
    if not os.path.exists(path):
        return False
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest() == digest


def _store(name: str, digest: str, content: bytes) -> None:
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError(f"checksum mismatch for {name}, file was not saved")
    with open(os.path.join(MODEL_DIR, name), "wb") as f:
        f.write(content)


def _install_spleeter(archive: bytes) -> None:
    if hashlib.sha256(archive).hexdigest() != SPLEETER_ARCHIVE_SHA256:
        raise ValueError("checksum mismatch for the Spleeter archive, files were not saved")
    os.makedirs(SEPARATION_DIR, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:bz2") as tar:
        for name in SPLEETER_FILES:
            member = tar.extractfile(f"{SPLEETER_ARCHIVE}/{name}")
            if member is None:
                raise ValueError(f"{name} is missing in the archive")
            # Yarim yozilgan fayl keyingi safar tayyor model deb qabul qilinmasligi kerak
            temporary = os.path.join(SEPARATION_DIR, f"{name}.tmp")
            with open(temporary, "wb") as f:
                f.write(member.read())
            os.replace(temporary, os.path.join(SEPARATION_DIR, name))


def download_translation_model(model: str) -> int:
    """Mahalliy tarjima modelini `models/<model>` ga yuklaydi; xatoda 1 qaytaradi."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import HfHubHTTPError

    print(f"Downloading {model} (2.5 GB)")
    try:
        snapshot_download(
            model, local_dir=os.path.join(MODEL_ROOT, *model.split("/")),
            allow_patterns=["*.json", "*.model", "model.safetensors"],
        )
    except (HfHubHTTPError, OSError, ValueError) as e:
        print(f"Model download failed: {e}", file=sys.stderr)
        return 1
    print("Translation model is ready")
    return 0


def main() -> int:
    """Yetişmayotgan modellarni yuklaydi; xatoda 1 qaytaradi."""
    os.makedirs(MODEL_DIR, exist_ok=True)
    try:
        if not _is_valid(*EMBEDDING):
            print(f"Downloading {EMBEDDING[0]} (28 MB)")
            _store(*EMBEDDING, _fetch(f"{RELEASES}/speaker-recongition-models/{EMBEDDING[0]}"))
        if not _is_valid(*GENDER):
            print(f"Downloading {GENDER[0]} (16 MB)")
            _store(*GENDER, _fetch(GENDER_URL))
        if not _is_valid(*SEGMENTATION):
            print(f"Downloading {SEGMENTATION[0]} (7 MB)")
            archive = _fetch(f"{RELEASES}/speaker-segmentation-models/{SEGMENTATION_ARCHIVE}.tar.bz2")
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:bz2") as tar:
                member = tar.extractfile(f"{SEGMENTATION_ARCHIVE}/model.int8.onnx")
                if member is None:
                    raise ValueError("segmentation model is missing in the archive")
                _store(*SEGMENTATION, member.read())
        if not all(os.path.exists(os.path.join(SEPARATION_DIR, name)) for name in SPLEETER_FILES):
            print("Downloading Spleeter (46 MB)")
            _install_spleeter(_fetch(f"{RELEASES}/source-separation-models/{SPLEETER_ARCHIVE}.tar.bz2"))
    except (requests.RequestException, OSError, KeyError, ValueError, tarfile.TarError) as e:
        print(f"Model download failed: {e}", file=sys.stderr)
        return 1
    print("Speaker and background models are ready")
    return build_english_voices.main()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--translation":
        sys.exit(download_translation_model(sys.argv[2]))
    sys.exit(main())
