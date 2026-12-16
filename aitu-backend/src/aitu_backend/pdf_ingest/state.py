"""The folder of an ingest job and how it is written (implementation 09, Phase 5, notes section 2.2).

``<paths.jobs_dir()>/pdf-ingest/<job id>/``: ``job.json``, ``source.pdf``, ``seg/``, ``skeleton.decoder.json``,
``skeleton.json``, ``pages/pNNNN.json``, ``works/NNN.json``, ``report.json``. Every file is written to a temporary name and then
renamed, so a file is whole or absent after a crash. A running job holds an exclusive ``flock`` on ``lock``: the kernel lets it go
when the process dies, so a job whose file says ``running`` and whose lock is free is ``interrupted`` (whichever process made it).
"""

from __future__ import annotations

import fcntl
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from aitu_backend.storage import paths

__all__ = [
    "AlreadyRunning",
    "JobDir",
    "Lock",
    "STATUSES",
    "list_jobs",
    "new_job_id",
    "read_json",
    "write_json",
]

STATUSES = ("waiting", "running", "stopped", "interrupted", "failed", "done")


class AlreadyRunning(RuntimeError):
    """Another process or thread holds this job."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_json(path: Path, body: Any) -> None:
    """``body`` as JSON at ``path``, written whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def new_job_id() -> str:
    return uuid.uuid4().hex[:12]


def root_dir() -> Path:
    return paths.jobs_dir() / "pdf-ingest"


class Lock:
    """The exclusive lock of a running job (``flock``: two open files of one process conflict too)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: int | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            raise AlreadyRunning("This job is running.") from None
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def held_by_other(self) -> bool:
        """Whether someone holds the lock now (a probe that takes and gives it back)."""
        probe = Lock(self.path)
        try:
            probe.acquire()
        except AlreadyRunning:
            return True
        probe.release()
        return False


class JobDir:
    """One job's folder."""

    def __init__(self, job_id: str) -> None:
        self.id = job_id
        self.root = root_dir() / job_id

    # ---- places
    @property
    def job_file(self) -> Path:
        return self.root / "job.json"

    @property
    def source(self) -> Path:
        return self.root / "source.pdf"

    @property
    def seg_dir(self) -> Path:
        return self.root / "seg"

    @property
    def pages_dir(self) -> Path:
        return self.root / "pages"

    @property
    def works_dir(self) -> Path:
        return self.root / "works"

    @property
    def decoder_file(self) -> Path:
        return self.root / "skeleton.decoder.json"

    @property
    def skeleton_file(self) -> Path:
        return self.root / "skeleton.json"

    @property
    def report_file(self) -> Path:
        return self.root / "report.json"

    @property
    def stop_file(self) -> Path:
        return self.root / "stop"

    @property
    def read_stop_file(self) -> Path:
        return self.root / "read.stop"

    @property
    def lock(self) -> Lock:
        return Lock(self.root / "lock")

    def page_file(self, page: int) -> Path:
        return self.pages_dir / f"p{page:04d}.json"

    def work_file(self, index: int) -> Path:
        return self.works_dir / f"{index:03d}.json"

    # ---- job.json
    def exists(self) -> bool:
        return self.job_file.is_file()

    def read(self) -> dict[str, Any]:
        found = read_json(self.job_file)
        if found is None:
            raise FileNotFoundError(f"No ingest job '{self.id}'.")
        return found

    def update(self, **changes: Any) -> dict[str, Any]:
        job = self.read()
        job.update(changes)
        write_json(self.job_file, job)
        return job

    def status(self) -> str:
        """The status as the user sees it: ``running`` in the file with nobody holding the job is ``interrupted``."""
        stored = self.read()["status"]
        if stored == "running" and not self.lock.held_by_other():
            return "interrupted"
        return stored

    # ---- stop
    def request_stop(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.stop_file.write_text(now(), encoding="utf-8")

    def stop_requested(self) -> bool:
        return self.stop_file.exists()

    def clear_stop(self) -> None:
        self.stop_file.unlink(missing_ok=True)
        self.read_stop_file.unlink(missing_ok=True)

    # ---- pages and works
    def read_pages(self) -> dict[int, dict[str, Any]]:
        """Every page file there is: page number -> its body."""
        out: dict[int, dict[str, Any]] = {}
        for f in sorted(self.pages_dir.glob("p*.json")):
            body = read_json(f)
            if body is not None:
                out[int(body["page"])] = body
        return out

    def work_states(self) -> list[dict[str, Any]]:
        return [b for f in sorted(self.works_dir.glob("*.json")) if (b := read_json(f)) is not None]

    def seg_meta(self) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for f in sorted(self.seg_dir.glob("p*.meta.json")):
            body = read_json(f)
            if body is not None:
                out[int(body["page"])] = body
        return out


def jobs() -> Iterator[JobDir]:
    folder = root_dir()
    if folder.is_dir():
        for f in sorted(folder.iterdir()):
            if (f / "job.json").is_file():
                yield JobDir(f.name)


def list_jobs() -> list[dict[str, Any]]:
    """Every job, newest first: its ``job.json`` with the effective ``status`` and the number of works written."""
    out = []
    for job in jobs():
        body = job.read()
        body["status"] = job.status()
        body["works"] = len(job.work_states())
        out.append(body)
    return sorted(out, key=lambda b: b.get("created", ""), reverse=True)
