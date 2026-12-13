"""The weights of the PDF sheet reader as the app checks them (implementation 08, Phase 5).

The tests that check the real files need ``AITU_OMR_MODELS`` (set in the container by compose.yaml; the weights are
in its ``ocr08`` folder); without them they are skipped.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from aitu_backend import config
from aitu_backend.ocr import weights
from aitu_backend.pdf_piece import networks

REAL = weights.folder()
needs_files = pytest.mark.skipif(
    REAL is None or not (REAL / "det").is_dir(), reason="AITU_OMR_MODELS/ocr08 does not hold the weights"
)


@pytest.fixture(autouse=True)
def _nothing_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(networks, "_checked", set())


def test_no_folder_says_what_to_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OCR_MODELS", raising=False)
    monkeypatch.delenv("AITU_OMR_MODELS", raising=False)
    with pytest.raises(networks.NetworksError, match="AITU_OMR_MODELS"):
        networks.folder()
    with pytest.raises(networks.NetworksError, match="AITU_OMR_MODELS"):
        networks.check()


def test_the_folder_is_the_ocr08_folder_of_aitu_omr_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OCR_MODELS", raising=False)
    monkeypatch.setenv("AITU_OMR_MODELS", "/home/app/omr")
    assert networks.folder() == Path("/home/app/omr/ocr08")
    assert weights.det("figuras") == Path("/home/app/omr/ocr08/det/figuras")
    monkeypatch.setenv("AITU_OCR_MODELS", "/elsewhere")
    assert networks.folder() == Path("/elsewhere")


def test_a_folder_without_the_files_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AITU_OCR_MODELS", str(tmp_path))
    with pytest.raises(networks.NetworksError, match="is missing"):
        networks.check()


def test_the_fingerprints_name_every_detector() -> None:
    files = json.loads(weights.FINGERPRINTS.read_text())["files"]
    kinds = {f["path"].split("/")[1] for f in files}
    assert kinds == {"adornos", "alteraciones", "claves", "figuras", "grupos", "octavas", "otros", "puntillos", "silencios"}
    assert all(len(f["sha256"]) == 64 and f["bytes"] > 0 for f in files)


@needs_files
def test_the_real_files_match_their_fingerprints() -> None:
    assert networks.check() == REAL


@needs_files
def test_a_changed_file_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Same size, one byte changed: the SHA-256 refuses it, so a wrong network is never loaded."""
    files = json.loads(weights.FINGERPRINTS.read_text())["files"]
    for f in files:
        (tmp_path / f["path"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REAL / f["path"], tmp_path / f["path"])
    one = tmp_path / files[0]["path"]
    data = bytearray(one.read_bytes())
    data[len(data) // 2] ^= 0xFF
    one.write_bytes(bytes(data))
    monkeypatch.setenv("AITU_OCR_MODELS", str(tmp_path))
    with pytest.raises(networks.NetworksError, match="not the expected file"):
        networks.check()


def test_the_device_follows_aitu_device(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[float] = []

    def choose(room_gb: float = networks.GPU_ROOM_GB) -> str:
        asked.append(room_gb)
        return "cuda"

    monkeypatch.setattr(networks, "choose_device", choose)
    monkeypatch.setenv("AITU_DEVICE", "cpu")
    assert networks.device() == "cpu"
    assert asked == []  # a laptop or a test never asks the GPU
    monkeypatch.setenv("AITU_DEVICE", "cuda")
    assert networks.device() == "cuda"
    monkeypatch.setattr(networks, "choose_device", lambda room_gb=5.0: "cpu")
    assert networks.device() == "cpu"  # the GPU has no room: the CPU, not an error


def test_the_cpu_threads_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OMR_CPU_THREADS", raising=False)
    assert config.omr_cpu_threads() == config.DEFAULT_OMR_CPU_THREADS
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", " 4 ")
    assert config.omr_cpu_threads() == 4
    for wrong in ("0", "65", "four"):
        monkeypatch.setenv("AITU_OMR_CPU_THREADS", wrong)
        with pytest.raises(ValueError, match="AITU_OMR_CPU_THREADS"):
            config.omr_cpu_threads()


def test_the_cpu_cores_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OMR_CPU_CORES", raising=False)
    assert config.omr_cpu_cores() == set(range(16, 32))
    monkeypatch.setenv("AITU_OMR_CPU_CORES", "0, 2,4-6")
    assert config.omr_cpu_cores() == {0, 2, 4, 5, 6}
    for wrong in ("a-b", "7-3", "-1", "1,,2"):
        monkeypatch.setenv("AITU_OMR_CPU_CORES", wrong)
        with pytest.raises(ValueError, match="AITU_OMR_CPU_CORES"):
            config.omr_cpu_cores()


def test_the_copy_of_the_reader_is_the_lab_s() -> None:
    """``aitu_backend/ocr/core`` and ``granular`` are what ``ocr/lab/export_app.py`` writes from the lab (when the lab is here)."""
    lab = Path(__file__).resolve().parents[1] / "ocr"
    listed = lab / "lab" / "export_app.modules.txt"
    if not listed.is_file():
        pytest.skip("no lab in this checkout")
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("export_app", lab / "lab" / "export_app.py")
    ex = importlib.util.module_from_spec(spec)
    sys.modules["export_app"] = ex
    spec.loader.exec_module(ex)
    dest = Path(weights.__file__).parent
    wrong = []
    for mod in listed.read_text().split():
        src = ex._source(mod)
        rel = ex.target(mod).split(".")[2:]
        out = dest.joinpath(*rel)
        out = out / "__init__.py" if src.name == "__init__.py" else out.with_suffix(".py")
        copied = out.read_text().split("\n", 1)[1] if out.is_file() else None
        if copied != ex.rewrite(src.read_text()):
            wrong.append(mod)
    assert wrong == [], f"copy again with ocr/lab/export_app.py write: {wrong[:5]}"


def test_no_module_of_the_copy_reaches_the_lab() -> None:
    root = Path(weights.__file__).parent
    for p in list(root.joinpath("core").rglob("*.py")) + list(root.joinpath("granular").rglob("*.py")):
        body = p.read_text().split("\n", 1)[1]
        assert "import lab" not in body and "from lab" not in body and "aitu_ocr" not in body.replace("``", ""), p
    assert os.sep + "omr" + os.sep not in str(root)
