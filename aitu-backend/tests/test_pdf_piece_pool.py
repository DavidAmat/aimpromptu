"""The reader pool of the app (implementation 09, Phase 2, task 2.7): how many reader processes a reading starts, the
settings that say it, the numba cache folder, and the child process that runs the pool, with a fake reader (fast: no GPU,
no weights, no PDF; the readings of the real chain are checked in ``test_pdf_piece_reading.py`` and by the lab's gate).
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from aitu_backend import config
from aitu_backend.pdf_piece import networks, pool, reading, worker

TESTS = str(Path(__file__).parent)
FAKES = {
    "chain": "pdf_piece_fakes:chain",
    "prep": "pdf_piece_fakes:prep",
    "read": "pdf_piece_fakes:read",
}


def _some_cores(n: int = 4) -> list[int]:
    available = sorted(os.sched_getaffinity(0))
    return available[-n:] if len(available) > n else available


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The reading uses the fake reader, on a few cores, with the weights check and the CUDA device out of the way."""
    monkeypatch.setattr(reading, "READER", FAKES)
    monkeypatch.setattr(reading.networks, "check", lambda: Path("/weights"))
    monkeypatch.setenv("PYTHONPATH", TESTS)
    monkeypatch.setenv("AITU_OMR_CPU_CORES", ",".join(map(str, _some_cores())))
    monkeypatch.setenv("FAKE_PIDS", str(tmp_path / "pids"))
    (tmp_path / "pids").mkdir()
    for name in ("AITU_OMR_CPU_THREADS", "AITU_OMR_CPU_WORKERS", "AITU_OMR_GPU_WORKERS"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


# ------------------------------------------------------------------------------------------------------------ settings


def test_the_workers_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OMR_GPU_WORKERS", raising=False)
    monkeypatch.delenv("AITU_OMR_CPU_WORKERS", raising=False)
    assert (config.omr_gpu_workers(), config.omr_cpu_workers()) == (8, 1)
    monkeypatch.setenv("AITU_OMR_GPU_WORKERS", " 3 ")
    monkeypatch.setenv("AITU_OMR_CPU_WORKERS", "2")
    assert (config.omr_gpu_workers(), config.omr_cpu_workers()) == (3, 2)
    for name, getter in (
        ("AITU_OMR_GPU_WORKERS", config.omr_gpu_workers),
        ("AITU_OMR_CPU_WORKERS", config.omr_cpu_workers),
    ):
        for bad in ("0", "65", "many", "1.5"):
            monkeypatch.setenv(name, bad)
            with pytest.raises(ValueError, match=name):
                getter()


def test_the_numba_cache_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AITU_NUMBA_CACHE_DIR", raising=False)
    monkeypatch.delenv("AITU_OMR_MODELS", raising=False)
    assert config.numba_cache_dir() is None  # no models folder, no choice: numba's own place
    # beside the models folder, in the data volume (compose: /home/app/omr -> /home/app/numba-cache)
    monkeypatch.setenv("AITU_OMR_MODELS", str(tmp_path / "home" / "omr"))
    assert config.numba_cache_dir() == (tmp_path / "home" / "numba-cache").resolve()
    assert (tmp_path / "home" / "numba-cache").is_dir()
    # named by the setting
    monkeypatch.setenv("AITU_NUMBA_CACHE_DIR", str(tmp_path / "mine"))
    assert config.numba_cache_dir() == tmp_path / "mine"
    # a file where the folder should be: not writable, so numba's own place
    (tmp_path / "file").write_text("x")
    monkeypatch.setenv("AITU_NUMBA_CACHE_DIR", str(tmp_path / "file" / "sub"))
    assert config.numba_cache_dir() is None
    if os.geteuid() != 0:
        (tmp_path / "ro").mkdir(mode=0o500)
        monkeypatch.setenv("AITU_NUMBA_CACHE_DIR", str(tmp_path / "ro"))
        assert config.numba_cache_dir() is None


# ------------------------------------------------------------------------------------------------------------ how many


def test_the_gpu_workers_follow_the_free_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OMR_GPU_WORKERS", raising=False)
    assert networks.threads_for("cuda") == 1
    free = lambda gb: networks.workers_for("cuda", free_gb=gb, cores=16)  # noqa: E731
    assert free(24.0) == 8  # an empty card: the setting (8)
    assert free(13.0) == 5  # (13 - 1.5) / 2 GB: the card holds the transcription model
    assert free(5.0) == 1  # the least that makes the card "free" (GPU_ROOM_GB): one worker
    assert free(0.5) == 1  # never less than one
    monkeypatch.setenv("AITU_OMR_GPU_WORKERS", "12")
    assert networks.workers_for("cuda", free_gb=40.0, cores=16) == 12
    assert networks.workers_for("cuda", free_gb=40.0, cores=6) == 6  # never more than the cores
    monkeypatch.setenv("AITU_OMR_GPU_WORKERS", "2")
    assert networks.workers_for("cuda", free_gb=40.0, cores=16) == 2
    assert networks.GPU_ROOM_GB >= networks.GPU_WORKER_GB + networks.GPU_HEADROOM_GB - 0.5


def test_the_cpu_default_is_one_process_of_the_threads_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("AITU_OMR_CPU_THREADS", "AITU_OMR_CPU_WORKERS"):
        monkeypatch.delenv(name, raising=False)
    assert networks.threads_for("cpu") == config.DEFAULT_OMR_CPU_THREADS == 4
    assert networks.workers_for("cpu", cores=16) == 1
    monkeypatch.setenv("AITU_OMR_CPU_WORKERS", "3")
    assert networks.workers_for("cpu", cores=16) == 3
    assert networks.workers_for("cpu", cores=8) == 2  # 4 threads each: two fit in 8 cores
    assert networks.workers_for("cpu", cores=2) == 1
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "2")
    assert networks.workers_for("cpu", cores=16) == 3


def test_workers_for_asks_the_cores_of_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_OMR_GPU_WORKERS", raising=False)
    monkeypatch.setenv(
        "AITU_OMR_CPU_CORES", "9990-9999"
    )  # cores this machine has not: it uses all its own
    assert networks.workers_for("cuda", free_gb=100.0) == min(8, len(os.sched_getaffinity(0)))


# ------------------------------------------------------------------------------------------------------------ the child


def test_the_child_reads_with_a_pool_in_page_order(fakes: Path) -> None:
    seen: list[tuple[int, int, int]] = []
    got = reading.read_pdf(
        "x.pdf", [3, 1, 2, 5, 4], device="cpu", on_page=lambda *p: seen.append(p)
    )
    assert seen == [(3, 1, 5), (1, 2, 5), (2, 3, 5), (5, 4, 5), (4, 5, 5)]  # the order of the job
    assert [(ln.page, ln.linea) for ln in got.lineas] == [
        (3, 1), (1, 1), (1, 2), (2, 1), (2, 2), (2, 3), (5, 1), (5, 2), (5, 3), (4, 1), (4, 2),
    ]  # fmt: skip
    ok = [ln for ln in got.lineas if ln.error is None]
    assert [ln.ann for ln in ok][:3] == ["ann 3:1", "ann 1:1", "ann 1:2"]
    assert all(ln.info["device"] == "cpu" for ln in ok)
    # the same fields as ever, and a línea that failed keeps its error and gives no annotation
    bad = [ln for ln in got.lineas if ln.error]
    assert [(ln.page, ln.linea, ln.ann) for ln in bad] == [(2, 2, None)]
    assert "a línea that cannot be read" in str(bad[0].error)
    assert bad[0].info == {} and isinstance(bad[0].seconds, float)
    assert (got.device, got.workers, got.threads) == (
        "cpu",
        1,
        4,
    )  # the CPU default: one process of 4 threads
    assert got.cores == sorted(_some_cores())


def test_several_workers_take_one_core_each(fakes: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cores = _some_cores(4)
    if len(cores) < 4:
        pytest.skip("needs 4 cores")
    monkeypatch.setenv("AITU_OMR_CPU_WORKERS", "4")
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "1")
    got = reading.read_pdf("x.pdf", list(range(1, 9)), device="cpu")
    assert (got.workers, got.threads) == (4, 1)
    assert len(got.lineas) == sum(1 + p % 3 for p in range(1, 9))
    pinned = {tuple(ln.info["cores"]) for ln in got.lineas if ln.error is None}
    assert pinned <= {(c,) for c in cores}  # a reader per core
    assert len(list((fakes / "pids").iterdir())) <= 4


def test_the_child_gets_the_numba_cache_and_the_threads(
    fakes: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NUMBA_CACHE_DIR", raising=False)
    monkeypatch.setenv("AITU_NUMBA_CACHE_DIR", str(fakes / "numba"))
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "2")
    got = reading.read_pdf("x.pdf", [1], device="cpu")
    assert {ln.info["numba"] for ln in got.lineas} == {str(fakes / "numba")}
    assert {ln.info["threads"] for ln in got.lineas} == {"2"}
    # a NUMBA_CACHE_DIR of the operator wins
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(fakes / "theirs"))
    got = reading.read_pdf("x.pdf", [1], device="cpu")
    assert {ln.info["numba"] for ln in got.lineas} == {str(fakes / "theirs")}


def test_a_page_that_does_not_cut_stops_the_reading(fakes: Path) -> None:
    with pytest.raises(reading.ReadingError, match="(?s)page 99.*cannot cut page 99"):
        reading.read_pdf("x.pdf", [1, 99], device="cpu")


def test_a_stopped_reading_leaves_no_reader_process(
    fakes: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AITU_OMR_CPU_WORKERS", "2")
    monkeypatch.setenv("AITU_OMR_CPU_THREADS", "1")
    monkeypatch.setenv("FAKE_SLEEP", "0.4")  # the readers are busy when the parent stops the child
    children = []
    real_popen = reading.subprocess.Popen

    def popen(*args, **kwargs):
        children.append(real_popen(*args, **kwargs))
        return children[-1]

    monkeypatch.setattr(reading.subprocess, "Popen", popen)

    def stop(page: int, done: int, total: int) -> None:
        raise KeyboardInterrupt("the user stopped it")

    with pytest.raises(KeyboardInterrupt):
        reading.read_pdf("x.pdf", list(range(1, 9)), device="cpu", on_page=stop)
    assert children[0].poll() is not None
    pids = [int(p.name) for p in (fakes / "pids").iterdir()]
    assert pids, "the readers had started"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and any(_alive(p) for p in pids):
        time.sleep(0.1)
    assert [p for p in pids if _alive(p)] == []  # they die with the child (PR_SET_PDEATHSIG)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:  # a zombie of a process that is not ours is gone for our purposes
        return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def test_the_worker_module_alone(tmp_path: Path) -> None:
    """``python -m aitu_backend.pdf_piece.worker job.json``, as the parent starts it: the protocol on stdout and the JSON."""
    import json
    import sys

    src = str(Path(pool.__file__).resolve().parents[2])
    job = {
        "path": "x.pdf",
        "pages": [1, 2],
        "device": "cpu",
        "models": "/weights",
        "cores": _some_cores(2),
        "threads": 1,
        "workers": 2,
        "out": str(tmp_path / "out.json"),
        **FAKES,
    }
    (tmp_path / "job.json").write_text(json.dumps(job))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([src, TESTS]), CUDA_VISIBLE_DEVICES="")
    done = subprocess.run(
        [sys.executable, "-m", "aitu_backend.pdf_piece.worker", str(tmp_path / "job.json")],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    lines = done.stdout.split("\n")
    assert lines[0].startswith("cores ") and lines[0].endswith(" threads 1")
    assert lines[1:] == ["workers 2", "page 1 1 2", "page 2 2 2", ""]
    rows = json.loads((tmp_path / "out.json").read_text())
    assert [(r["page"], r["linea"]) for r in rows] == [(1, 1), (1, 2), (2, 1), (2, 2), (2, 3)]
    assert set(rows[0]) == {"page", "linea", "ann", "error", "seconds", "info"}


def test_the_pool_of_the_app_names_its_own_reader() -> None:
    p = pool.Pool(workers=2, threads=1, device="cpu")
    assert p.cfg["chain"] == "aitu_backend.ocr.granular.scene9.linea:Chain"
    assert p.cfg["prep"] == "aitu_backend.pdf_piece.pool:app_prep"
    assert p.cfg["read"] == "aitu_backend.pdf_piece.pool:app_read"
    assert (
        p.big_lock is None and p.cfg["empty_cache"] is True
    )  # a card: the big lock and the emptied cache are the defaults
    assert pool.Pool(workers=2, threads=1, device="cuda").big_lock is not None
    assert worker.cores_for([1], {1, 2}) == {1}
    for spec in (p.cfg["prep"], p.cfg["read"]):
        assert callable(pool._load(spec))
