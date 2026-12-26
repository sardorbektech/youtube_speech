"""OpenVoice V2 tembr modelini yuklab, protsessorda ikki barobar tez işlaydigan ONNX şakliga ötkazadi.

Model va kodi MIT litsenziyasida (MyShell). Ikkalasi ham qotirilgan versiyadan olinadi va
SHA-256 böyiça tekşiriladi; vaqtinçalik fayllar oxirida öçiriladi.
"""

import hashlib
import importlib
import json
import os
import sys
import tempfile

import requests

TIMBRE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models", "timbre"))
WEIGHTS = "https://huggingface.co/myshell-ai/OpenVoiceV2/resolve/f36e7edfe1684461a8343844af60babc2efbb727/converter"
SOURCE = "https://raw.githubusercontent.com/myshell-ai/OpenVoice/74a1d147b17a8c3092dd5430504bd83ef6c7eb23/openvoice"
CHECKPOINT_SHA256 = "9652c27e92b6b2a91632590ac9962ef7ae2b712e5c5b7f4c34ec55ee2b37ab9e"
CONFIG_SHA256 = "9dfff60350b8c63f2c664efd92a61b2516efb22671466960f0e5dfebd881fa47"
SOURCE_SHA256 = {
    "models.py": "54f9e8284a0e9a89c75cb3163d2694cf34d90a5d05cfbcbf12ccd4f0b1ba2dc8",
    "commons.py": "046943d265635c3d9c99195562e703564a26300981a7db5b87d4cd3fd180ae0d",
    "modules.py": "b2376049141934eb63bb4d905920c486a286bec65f0735b78ba52b2fb54564d0",
    "attentions.py": "6a392057838e6051afc8beed43c2d1279d75de8c8b600552e7232ad930b356c3",
    "transforms.py": "e6798989a0d75cbec45e7e24e3697e1c4886b3664c6a80a452645ef1d2a93f9c",
}
NOISE = 0.3
OPSET = 17


def _download(url: str, digest: str, path: str) -> None:
    checksum = hashlib.sha256()
    with requests.get(url, timeout=(15, 120), stream=True) as response, open(path, "wb") as f:
        response.raise_for_status()
        for part in response.iter_content(1 << 20):
            checksum.update(part)
            f.write(part)
    if checksum.hexdigest() != digest:
        raise ValueError(f"checksum mismatch for {os.path.basename(path)}")


def _load(folder: str):
    import torch
    from torch.nn.utils import remove_weight_norm

    with open(os.path.join(folder, "config.json"), encoding="utf-8") as f:
        config = json.load(f)
    sys.path.insert(0, folder)
    network = importlib.import_module("openvoice.models").SynthesizerTrn
    model = network(0, config["data"]["filter_length"] // 2 + 1, n_speakers=0, **config["model"]).eval()
    weights = torch.load(os.path.join(folder, "checkpoint.pth"), map_location="cpu", weights_only=True)
    model.load_state_dict(weights["model"])
    for module in model.modules():
        try:
            remove_weight_norm(module)
        except ValueError:
            continue  # bu qatlamda weight norm yöq
    # Weight norm olib taşlangaç parametrlar yangidan yaratiladi, şuning uçun oxirida
    return model.requires_grad_(False)


def _export(model, folder: str) -> None:
    import torch

    class Print(torch.nn.Module):
        def forward(self, spec):
            return model.ref_enc(spec.transpose(1, 2)).unsqueeze(-1)

    class Convert(torch.nn.Module):
        def forward(self, spec, length, source, target):
            return model.voice_conversion(spec, length, source, target, tau=NOISE)[0]

    spec, tone = torch.rand(1, 513, 200), torch.rand(1, 256, 1)
    torch.onnx.export(
        Print(), (spec,), os.path.join(folder, "print.onnx"), input_names=["spec"], output_names=["tone"],
        dynamic_axes={"spec": {2: "frames"}}, opset_version=OPSET, dynamo=False,
    )
    torch.onnx.export(
        Convert(), (spec, torch.tensor([200]), tone, tone), os.path.join(folder, "convert.onnx"),
        input_names=["spec", "length", "source", "target"], output_names=["audio"],
        dynamic_axes={"spec": {2: "frames"}, "audio": {2: "samples"}}, opset_version=OPSET, dynamo=False,
    )


def main() -> int:
    """Modelni tayyorlaydi; xatoda 1 qaytaradi."""
    names = ("print.onnx", "convert.onnx")
    if all(os.path.exists(os.path.join(TIMBRE_DIR, name)) for name in names):
        print("Timbre model is ready")
        return 0
    os.makedirs(TIMBRE_DIR, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=TIMBRE_DIR, prefix="build_", ignore_cleanup_errors=True) as folder:
            print("Downloading OpenVoice V2 (131 MB)")
            os.makedirs(os.path.join(folder, "openvoice"))
            for name, digest in SOURCE_SHA256.items():
                _download(f"{SOURCE}/{name}", digest, os.path.join(folder, "openvoice", name))
            _download(f"{WEIGHTS}/config.json", CONFIG_SHA256, os.path.join(folder, "config.json"))
            _download(f"{WEIGHTS}/checkpoint.pth", CHECKPOINT_SHA256, os.path.join(folder, "checkpoint.pth"))
            print("Converting the model")
            _export(_load(folder), folder)
            for name in names:
                os.replace(os.path.join(folder, name), os.path.join(TIMBRE_DIR, name))
    except (requests.RequestException, OSError, ValueError, RuntimeError, ImportError) as e:
        print(f"Timbre model failed: {e}", file=sys.stderr)
        return 1
    print("Timbre model is ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
