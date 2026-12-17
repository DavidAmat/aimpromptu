"""How much of the machine a PDF reading may take (the user's rule of 2026-12-16): the WHOLE machine, everybody included, stays at
``AITU_MACHINE_MAX_PERCENT`` (80) of its CPU, its RAM and its GPU memory, so that the user always has the rest.

* :func:`use` is what is used now, in percent, by everybody (``/proc`` gives the host's numbers in a container too).
* :func:`readers` is how many reader processes still fit (0: none), from the measured cost of a reader.
* :func:`over` says, in words, what is above the limit now; the ingest job asks it while it reads and gives room back.

A process of ours runs at the lowest priority (:func:`lowest_priority`), so the machine stays quick for the user whatever is left.
"""

from __future__ import annotations

import glob
import os
import subprocess
import time
from dataclasses import dataclass

from aitu_backend import config

__all__ = [
    "COOL_C",
    "HOT_C",
    "RAM_BASE_GB",
    "RAM_READER_GB",
    "Use",
    "lowest_priority",
    "over",
    "processes",
    "readers",
    "use",
]

#: The RAM of a reading, measured on the speed bench (implementation 09, Phase 5): 4 readers with their 2 page cutters and the parent
#: took 8.1 GB at the peak; whole ingest jobs (the skeleton and the LLM client beside) 10.0 GB with 5 readers and 10.9 with 6. That is a line of
#: 3.7 GB + 1.1 GB a reader, and 1 GB for the skeleton (``pdf_ingest.job``); rounded up here.
RAM_BASE_GB = 4.0
RAM_READER_GB = 1.15

#: The CPU package: a reading stops above ``HOT_C`` (the user's limit, whoever makes the heat) and starts only under ``COOL_C``.
HOT_C = 95.0
COOL_C = 80.0


@dataclass(frozen=True)
class Use:
    """What everybody uses now. The GPU numbers are 0 without a card."""

    cpu_percent: float
    cpus: int
    ram_gb: float
    ram_total_gb: float
    gpu_gb: float = 0.0
    gpu_total_gb: float = 0.0
    cpu_c: float = 0.0  # 0: the machine does not say

    @property
    def ram_percent(self) -> float:
        return 100.0 * self.ram_gb / self.ram_total_gb

    @property
    def gpu_percent(self) -> float:
        return 100.0 * self.gpu_gb / self.gpu_total_gb if self.gpu_total_gb else 0.0


def _cpu_times() -> tuple[int, int]:
    with open("/proc/stat", encoding="ascii") as f:
        v = [int(x) for x in f.readline().split()[1:9]]
    return sum(v), v[3] + v[4]


def _ram() -> tuple[float, float]:
    with open("/proc/meminfo", encoding="ascii") as f:
        m = {line.split(":")[0]: int(line.split()[1]) for line in f}
    return (m["MemTotal"] - m["MemAvailable"]) / 2**20, m["MemTotal"] / 2**20


def _gpu() -> tuple[float, float]:
    """(used, total) GB of the card, asked from ``nvidia-smi`` (torch would open a CUDA context in this process)."""
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        used, total = (float(x) / 1024 for x in out.splitlines()[0].split(","))
        return used, total
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return 0.0, 0.0


def _cpu_c() -> float:
    """The temperature of the CPU package in C; 0 when it cannot be read."""
    for label in glob.glob("/sys/class/hwmon/hwmon*/temp*_label"):
        try:
            with open(label, encoding="ascii") as f:
                if not f.read().startswith("Package"):
                    continue
            with open(label.replace("_label", "_input"), encoding="ascii") as f:
                return int(f.read()) / 1000.0
        except (OSError, ValueError):
            continue
    return 0.0


def use(seconds: float = 1.0) -> Use:
    """What the machine uses now, the CPU over the next ``seconds``."""
    a = _cpu_times()
    time.sleep(seconds)
    b = _cpu_times()
    total = max(b[0] - a[0], 1)
    ram, ram_total = _ram()
    gpu, gpu_total = _gpu()
    return Use(
        100.0 * (1.0 - (b[1] - a[1]) / total),
        os.cpu_count() or 1,
        ram,
        ram_total,
        gpu,
        gpu_total,
        _cpu_c(),
    )


def readers(now: Use, *, on_gpu: bool, gpu_base_gb: float, gpu_reader_gb: float) -> int:
    """How many reader processes fit under the limit beside what is used now; 0 when not even one does."""
    top = config.machine_max_percent() / 100.0
    if now.cpu_c > COOL_C:
        return 0
    by_ram = (now.ram_total_gb * top - now.ram_gb - RAM_BASE_GB) / RAM_READER_GB
    by_cpu = (100.0 * top - now.cpu_percent) / 100.0 * now.cpus - 1  # one core for the page cutters
    fits = min(by_ram, by_cpu)
    if on_gpu and now.gpu_total_gb:
        fits = min(fits, (now.gpu_total_gb * top - now.gpu_gb - gpu_base_gb) / gpu_reader_gb)
    return max(0, int(fits))


def processes(now: Use, *, ram_each_gb: float, ram_base_gb: float = 0.5) -> int:
    """How many CPU processes of ``ram_each_gb`` fit under the limit beside what is used now."""
    top = config.machine_max_percent() / 100.0
    if now.cpu_c > COOL_C:
        return 0
    by_ram = (now.ram_total_gb * top - now.ram_gb - ram_base_gb) / ram_each_gb
    by_cpu = (100.0 * top - now.cpu_percent) / 100.0 * now.cpus
    return max(0, int(min(by_ram, by_cpu)))


def over(now: Use) -> str | None:
    """What is above the limit now, in words; ``None`` when nothing is."""
    if now.cpu_c > HOT_C:
        return f"HEAT {now.cpu_c:.0f} C (limit {HOT_C:.0f} C)"
    top = config.machine_max_percent()
    for name, value in (
        ("CPU", now.cpu_percent),
        ("RAM", now.ram_percent),
        ("GPU memory", now.gpu_percent),
    ):
        if value > top:
            return f"{name} {value:.0f} % (limit {top} %)"
    return None


def lowest_priority() -> None:
    """This process, and those it starts, after everybody else's (nice 19)."""
    try:
        os.setpriority(os.PRIO_PROCESS, 0, 19)
    except (OSError, AttributeError):
        pass
