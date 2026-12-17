"""The room a PDF reading may take: the whole machine stays at 80 % or less (the user's rule)."""

from __future__ import annotations

import pytest

from aitu_backend import config
from aitu_backend.pdf_piece import networks, room

GPU = {"on_gpu": True, "gpu_base_gb": networks.GPU_BASE_GB, "gpu_reader_gb": networks.GPU_WORKER_GB}


def a_use(cpu: float = 5.0, ram: float = 36.0, gpu: float = 0.4) -> room.Use:
    return room.Use(cpu, 32, ram, 62.5, gpu, 24.0)


def test_the_limit_is_80_percent_of_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AITU_MACHINE_MAX_PERCENT", raising=False)
    assert config.machine_max_percent() == 80
    assert room.over(a_use()) is None
    assert str(room.over(a_use(cpu=81))).startswith("CPU")
    assert str(room.over(a_use(ram=51))).startswith("RAM")
    assert str(room.over(a_use(gpu=20))).startswith("GPU memory")
    monkeypatch.setenv("AITU_MACHINE_MAX_PERCENT", "0")
    with pytest.raises(ValueError):
        config.machine_max_percent()


@pytest.mark.parametrize(
    "use", [a_use(), a_use(ram=20), a_use(ram=44), a_use(cpu=70), a_use(gpu=11.5, ram=20)]
)
def test_the_readers_that_fit_never_pass_the_limit(use: room.Use) -> None:
    n = room.readers(use, **GPU)
    assert n >= 1
    ram = use.ram_gb + room.RAM_BASE_GB + n * room.RAM_READER_GB
    gpu = use.gpu_gb + networks.GPU_BASE_GB + n * networks.GPU_WORKER_GB
    assert ram <= 0.8 * use.ram_total_gb and gpu <= 0.8 * use.gpu_total_gb
    assert use.cpu_percent / 100 * use.cpus + n + 1 <= 0.8 * use.cpus + 1e-9


def test_a_busy_machine_has_no_room() -> None:
    assert room.readers(a_use(ram=49), **GPU) == 0
    assert room.readers(a_use(cpu=79), **GPU) == 0
    assert room.readers(a_use(gpu=15), **GPU) == 0
    assert room.processes(a_use(ram=50), ram_each_gb=0.5) == 0


def test_the_use_of_this_machine_is_read() -> None:
    now = room.use(0.1)
    assert 0 <= now.cpu_percent <= 100 and 0 < now.ram_gb < now.ram_total_gb and now.cpus >= 1


def test_heat_is_a_limit_too() -> None:
    hot = room.Use(5, 32, 36, 62.5, 0.4, 24.0, 96.0)
    warm = room.Use(5, 32, 36, 62.5, 0.4, 24.0, 85.0)
    assert str(room.over(hot)).startswith("HEAT") and room.over(warm) is None
    assert room.readers(warm, **GPU) == 0 and room.processes(warm, ram_each_gb=0.5) == 0
