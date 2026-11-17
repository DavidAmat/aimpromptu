"""The reader's three networks: their fingerprints, their check, the device (plan 02c, section 4.1).

The files are not part of the package. The caller gives the folder that holds them (in the research ``data/derived/omr/``; in aimpromptu the
mounted model folder), and :func:`load` checks each file against ``models.json`` (size, then SHA-256) before it loads it. A file with another
size or fingerprint is refused: the readings of the measures hold only for these networks.

    models = load(folder)                # device: "cuda" when the GPU has room, else "cpu"
    models = load(folder, device="cpu")
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from aitu_backend.omr import symnet, textboxes

__all__ = ["FINGERPRINTS", "GPU_ROOM_GB", "ModelError", "Models", "check", "choose_device", "load"]

FINGERPRINTS: dict[str, dict] = json.loads(Path(__file__).with_name("models.json").read_text())["files"]
GPU_ROOM_GB = 5.0  # the GPU is "free" when it has this much memory free: a page of 10 Mpx held 4.25 GB at most (plan 02c, phase 1), plus the CUDA context


class ModelError(RuntimeError):
    """A network file is missing, or is not the one of ``models.json``."""


@dataclass
class Models:
    pair: symnet.Pair  # the symbol network and the signs network
    text: Path  # the text detector's file (loaded by OpenCV on first use, on the CPU)
    device: str


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check(folder: str | Path) -> dict[str, Path]:
    """The path of each network in ``folder``, once its size and SHA-256 match ``models.json``; :class:`ModelError` otherwise."""
    folder = Path(folder)
    out = {}
    for role, fp in FINGERPRINTS.items():
        p = folder / fp["file"]
        if not p.is_file():
            raise ModelError(f"{fp['file']} is not in {folder}")
        size = p.stat().st_size
        if size != fp["bytes"]:
            raise ModelError(f"{p} has {size} bytes, models.json says {fp['bytes']}")
        digest = _sha256(p)
        if digest != fp["sha256"]:
            raise ModelError(f"{p} has SHA-256 {digest}, models.json says {fp['sha256']}")
        out[role] = p
    return out


def choose_device(room_gb: float = GPU_ROOM_GB) -> str:
    """``"cuda"`` when a GPU is there and has ``room_gb`` of free memory, else ``"cpu"``. The networks are the only step that uses the GPU."""
    try:
        import torch
    except ImportError:
        return "cpu"
    if not torch.cuda.is_available():
        return "cpu"
    try:
        free, _ = torch.cuda.mem_get_info()
    except RuntimeError:
        return "cpu"
    return "cuda" if free >= room_gb * 2**30 else "cpu"


def load(folder: str | Path, device: str | None = None) -> Models:
    """The networks of ``folder``, checked, on ``device`` (``None``: :func:`choose_device`). It also makes the text detector of ``folder`` the one
    the reader uses (:func:`aitu_backend.omr.textboxes.use`)."""
    paths = check(folder)
    device = device or choose_device()
    pair = symnet.load_pair(paths["symbols"], paths["signs"], device)
    textboxes.use(paths["text"])
    return Models(pair, paths["text"], device)
