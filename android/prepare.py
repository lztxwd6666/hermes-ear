"""Fetch the two pinned upstream archives. No binary dependencies in git."""

import hashlib
import os
import shutil
import tarfile
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).parent / "app"
cache = Path(os.environ.get("EAR_CACHE", Path.home() / ".cache" / "hermes-ear"))
cache.mkdir(parents=True, exist_ok=True)


def fetch(name, path, sha):
    f = cache / name
    if not f.is_file():
        with (
            urlopen(
                "https://github.com/k2-fsa/sherpa-onnx/releases/download/" + path,
                timeout=120,
            ) as response,
            f.with_suffix(".part").open("wb") as output,
        ):
            shutil.copyfileobj(response, output)
        Path(output.name).replace(f)
    if hashlib.sha256(f.read_bytes()).hexdigest() != sha:
        raise SystemExit(f"Invalid checksum: {f}. Remove this file and rerun.")
    return f


lib = fetch(
    "sherpa.aar",
    "v1.12.23/sherpa-onnx-1.12.23.aar",
    "67aa920e08c6fb6d784009ae8c58f8a151c59041bdf77fd90bbbe56eb9522975",
)
(root / "libs").mkdir(exist_ok=True)
shutil.copyfile(lib, root / "libs" / lib.name)
kws = fetch(
    "kws.tar.bz2",
    "kws-models/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01.tar.bz2",
    "b2f7c89690dc8ce4c6ed6afeab7cd800c36ad1421fb6b6302b4a4b194cf7f35f",
)
assets = root / "src/main/assets/kws"
assets.mkdir(parents=True, exist_ok=True)
with tarfile.open(kws) as archive:
    for item in archive:
        name = Path(item.name).name
        if item.isfile() and (
            name == "tokens.txt" or name.endswith("-epoch-12-avg-2-chunk-16-left-64.int8.onnx")
        ):
            dst = "tokens.txt" if name == "tokens.txt" else name.split("-")[0] + ".onnx"
            with (assets / dst).open("wb") as out:
                shutil.copyfileobj(archive.extractfile(item), out)
