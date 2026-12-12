"""Download only explicitly pinned upstream distributions; never ship weights in git."""

import hashlib
import os
import shutil
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from .audio import ASR, SPEAKER, TTS

ASSETS = [
    (
        "asr-models/" + ASR + ".tar.bz2",
        "5462a1fce42693deae572af1e8c4687124b12aa85fe61ff4d3168bb5280e205f",
    ),
    (
        "tts-models/" + TTS + ".tar.bz2",
        "e58351ed7149f290a54534538badd4077cdbe6fddc964b24d0bee870415d1514",
    ),
    (
        "speaker-recongition-models/" + SPEAKER,
        "e6af4d4c444f3dab01d991bb9b7d5af98eb979e329f6c8880a19d5553561ed25",
    ),
]


def obtain(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for path, digest in ASSETS:
        name = path.split("/")[1]
        target = folder / name.removesuffix(".tar.bz2")
        if (
            target.is_dir()
            and (target / ".version").exists()
            and (target / ".version").read_text() == digest
        ):
            continue
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
            continue
        if target.exists():
            raise SystemExit(
                f"Existing unverified model in {target}, move it aside before downloading."
            )
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            tmp = Path(tmp)
            file = tmp / "artifact"
            existing = folder / name
            if existing.is_file():
                file = existing
            else:
                print("Fetching", name, flush=True)
                url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/" + path
                with urlopen(url, timeout=180) as src, file.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            with file.open("rb") as inp:
                if hashlib.file_digest(inp, "sha256").hexdigest() != digest:
                    raise SystemExit(f"Invalid checksum for {name}")
            if name == SPEAKER:
                file.replace(target)
                continue
            with tarfile.open(file, mode="r|bz2") as archive:
                for item in archive:
                    entry = Path(item.name)
                    if not item.isfile() or entry.parts[0] != target.name or ".." in entry.parts:
                        continue
                    if target.name == ASR and entry.name not in {
                        "encoder.int8.onnx",
                        "decoder.int8.onnx",
                        "tokens.txt",
                        "README.md",
                        "LICENSE",
                        "0.wav",
                    }:
                        continue
                    out = tmp / entry
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(item) as src, out.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
            (tmp / target.name / ".version").write_text(digest)
            (tmp / target.name).replace(target)


if __name__ == "__main__":
    obtain(Path(os.getenv("EAR_MODELS", ".models")))
