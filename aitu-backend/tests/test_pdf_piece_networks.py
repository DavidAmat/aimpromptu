"""The networks of the PDF sheet reader as the app loads them (implementation 07, Phase 6).

The tests that load the real files need ``AITU_OMR_MODELS`` (set in the container by compose.yaml),
as the golden pages of ``tests/omr`` do; without it they are skipped.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from aitu_backend import config
from aitu_backend.omr import models as omr_models
from aitu_backend.pdf_piece import networks

REAL = Path(os.environ["AITU_OMR_MODELS"]) if os.environ.get("AITU_OMR_MODELS") else None
needs_files = pytest.mark.skipif(
    REAL is None or not REAL.is_dir(), reason="AITU_OMR_MODELS does not name the networks' folder"
)


@pytest.fixture(autouse=True)
def _nothing_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(networks, "_loaded", {})


def test_no_folder_says_what_to_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OMR_MODELS", raising=False)
    with pytest.raises(networks.NetworksError, match="AITU_OMR_MODELS"):
        networks.folder()
    with pytest.raises(networks.NetworksError, match="AITU_OMR_MODELS"):
        networks.load("cpu")


def test_a_folder_without_the_files_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AITU_OMR_MODELS", str(tmp_path))
    with pytest.raises(networks.NetworksError, match="is not in"):
        networks.check()


@needs_files
def test_the_real_files_match_their_fingerprints() -> None:
    paths = networks.check()
    assert set(paths) == set(omr_models.FINGERPRINTS)
    assert all(p.parent == REAL for p in paths.values())


@needs_files
def test_a_changed_file_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Same size, one byte changed: the SHA-256 refuses it, so a wrong network is never loaded."""
    for fp in omr_models.FINGERPRINTS.values():
        shutil.copyfile(REAL / fp["file"], tmp_path / fp["file"])
    text = tmp_path / omr_models.FINGERPRINTS["text"]["file"]
    data = bytearray(text.read_bytes())
    data[len(data) // 2] ^= 0xFF
    text.write_bytes(bytes(data))
    monkeypatch.setenv("AITU_OMR_MODELS", str(tmp_path))
    with pytest.raises(networks.NetworksError, match="SHA-256"):
        networks.check()
    with pytest.raises(networks.NetworksError, match="SHA-256"):
        networks.load("cpu")
    assert networks.loaded() == []


def test_the_device_follows_aitu_device(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[float] = []

    def choose(room_gb: float = omr_models.GPU_ROOM_GB) -> str:
        asked.append(room_gb)
        return "cuda"

    monkeypatch.setattr(omr_models, "choose_device", choose)
    monkeypatch.setenv("AITU_DEVICE", "cpu")
    assert networks.device() == "cpu"
    assert asked == []  # a laptop or a test never asks the GPU
    monkeypatch.setenv("AITU_DEVICE", "cuda")
    assert networks.device() == "cuda"
    monkeypatch.setattr(omr_models, "choose_device", lambda room_gb=5.0: "cpu")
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


@needs_files
def test_the_networks_load_once_per_device(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AITU_DEVICE", "cpu")
    first = networks.load()
    assert first.device == "cpu"
    assert networks.load("cpu") is first
    assert networks.loaded() == ["pdf-reader (cpu)"]
    networks.release(first)  # nothing to give back on the CPU
