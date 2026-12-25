"""Suxandonlarni ajratiş modellarini rasmiy sherpa-onnx relizidan yuklab, SHA-256 böyiça tekşiradi."""

import hashlib
import io
import os
import sys
import tarfile

import requests

MODEL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models", "diarization"))
RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEGMENTATION_ARCHIVE = "sherpa-onnx-pyannote-segmentation-3-0"

EMBEDDING = ("nemo_en_titanet_small.onnx", "ad4a1802485d8b34c722d2a9d04249662f2ece5d28a7a039063ca22f515a789e")
SEGMENTATION = ("segmentation-3-0.int8.onnx", "d582f4b4c6b48205de7e0643c57df0df5615a3c176189be3fc461e9d18827b5d")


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


def main() -> int:
    """Yetişmayotgan modellarni yuklaydi; xatoda 1 qaytaradi."""
    os.makedirs(MODEL_DIR, exist_ok=True)
    try:
        if not _is_valid(*EMBEDDING):
            print(f"Downloading {EMBEDDING[0]} (40 MB)")
            _store(*EMBEDDING, _fetch(f"{RELEASES}/speaker-recongition-models/{EMBEDDING[0]}"))
        if not _is_valid(*SEGMENTATION):
            print(f"Downloading {SEGMENTATION[0]} (7 MB)")
            archive = _fetch(f"{RELEASES}/speaker-segmentation-models/{SEGMENTATION_ARCHIVE}.tar.bz2")
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:bz2") as tar:
                member = tar.extractfile(f"{SEGMENTATION_ARCHIVE}/model.int8.onnx")
                if member is None:
                    raise ValueError("segmentation model is missing in the archive")
                _store(*SEGMENTATION, member.read())
    except (requests.RequestException, OSError, KeyError, ValueError, tarfile.TarError) as e:
        print(f"Model download failed: {e}", file=sys.stderr)
        return 1
    print("Speaker models are ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
