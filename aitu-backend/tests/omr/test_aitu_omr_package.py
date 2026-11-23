"""The package ``aitu_backend.omr`` alone (plan 02c, section 4.1): no text detector until the caller names one, no drawing patch in its ``app.py``,
and the networks checked against ``models.json`` before they load. These tests go to aimpromptu; the two that need the research are in
``test_aitu_omr_research.py``."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

MODULES = ["pages", "staff_space", "staffs", "symnet", "textboxes", "symbols", "trills", "rhythm", "assembly", "reading", "reader", "app", "models"]


def test_the_package_has_no_text_detector_until_the_caller_names_one():
    code = "import aitu_backend.omr.textboxes as t; print(t.MODEL)"
    import os

    env = {k: v for k, v in os.environ.items() if k != "OMR_TEXT_MODEL"}
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)  # the child imports what this process imports
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, env=env).stdout.strip() == "None"


def test_the_drawing_patches_stay_out_of_the_package_file():
    import aitu_backend.omr.app as package_app

    text = Path(package_app.__file__).read_text()
    for name in ("def drawing_rules", "def hollow_heads", "def small_heads", "def trill_marks", "def printed_signs", "import no_overlaps",
                 "import two_voices", "aitu_backend.sheet.engrave"):
        assert name not in text, name


def _fake_models(folder: Path, change: str | None = None) -> None:
    from aitu_backend.omr.models import FINGERPRINTS

    for role, fp in FINGERPRINTS.items():
        if role != change:
            (folder / fp["file"]).write_bytes(b"x")


def test_a_missing_network_is_refused(tmp_path):
    from aitu_backend.omr import models

    with pytest.raises(models.ModelError, match="is not in"):
        models.check(tmp_path)


def test_a_network_of_another_size_or_fingerprint_is_refused(tmp_path, monkeypatch):
    from aitu_backend.omr import models

    fps = {role: dict(fp) for role, fp in models.FINGERPRINTS.items()}
    for fp in fps.values():
        (tmp_path / fp["file"]).write_bytes(b"abc")
    monkeypatch.setattr(models, "FINGERPRINTS", fps)
    with pytest.raises(models.ModelError, match="bytes"):
        models.check(tmp_path)
    for fp in fps.values():
        fp["bytes"] = 3
    with pytest.raises(models.ModelError, match="SHA-256"):
        models.check(tmp_path)
    import hashlib

    for fp in fps.values():
        fp["sha256"] = hashlib.sha256(b"abc").hexdigest()
    assert set(models.check(tmp_path)) == set(fps)


def test_the_cpu_is_chosen_when_no_gpu_has_room(monkeypatch):
    from aitu_backend.omr import models

    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    assert models.choose_device() == "cpu"
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda: (1 * 2**30, 8 * 2**30))
    assert models.choose_device(room_gb=2.0) == "cpu"
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda: (3 * 2**30, 8 * 2**30))
    assert models.choose_device(room_gb=2.0) == "cuda"


def test_the_measured_images_are_black_and_white():
    import numpy as np

    from aitu_backend.omr.reader import black_and_white

    g = np.array([[0, 127, 128, 255]], np.uint8)
    assert black_and_white(g).tolist() == [[0, 0, 255, 255]]
