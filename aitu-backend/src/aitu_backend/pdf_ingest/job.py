"""The ingest job: one big music PDF becomes one piece per work (implementation 09, Phase 5; notes section 2).

    segment (8 processes) -> exact segments (pickle) + rounded cache (json)
       |-> skeleton: decoder_stage(seg_dir) -> refine_skeleton (LLM)   -> final skeleton        (a child process, no GPU)
       |      (the reading starts when the decoder's skeleton is there: its OCR and the readers together overheat the CPU)
       |-> reading: every page with music, one file per page                                  (a GPU job, gives way)
            both -> each work is written as soon as the final skeleton is there and all its pages are read

:class:`Ingest` runs one job in the thread (or process) that calls :meth:`Ingest.run`; the segmentation and the skeleton run in
child processes and the reading in the GPU queue of :mod:`aitu_backend.transcription.jobs`, so this thread only waits and writes.

* **Stop** (:func:`stop`): a file in the job's folder. The segmentation stops after its pages in flight, the skeleton child is
  killed, the reading ends after the open pages, the work being written is finished. Status ``stopped``.
* **Resume** (:func:`resume`): does only what is missing. A segment with its files, a page with its file, the skeleton file, a
  written work are not made again; the project id of a work is saved before the project is made, so no work is ever made twice.
* **Giving way**: the reading is a GPU job; when another GPU job waits, the reading ends after its open pages and goes to the end of
  the queue (the page files make this cheap), so a user's transcription never waits for a whole book.
* **The report** (``report.json``): per work the title, span, notes, failed líneas and pages, problems, review flag and filing;
  per job the times of each stage, the splitter, and why the LLM was not used.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from aitu_backend import config
from aitu_backend.pdf_ingest import segments, work_piece
from aitu_backend.pdf_ingest.state import (
    AlreadyRunning,
    JobDir,
    new_job_id,
    now,
    read_json,
    write_json,
)
from aitu_backend.pdf_piece import room
from aitu_backend.progress import BaseProgress, NullProgress, ProgressEvent
from aitu_backend.skeleton.model import Skeleton

__all__ = [
    "AlreadyRunning",
    "Ingest",
    "IngestError",
    "OPTIONS",
    "create",
    "failures",
    "report",
    "resume",
    "run_job",
    "stop",
]

log = logging.getLogger(__name__)

#: The options of a job and their defaults (``job.json``'s ``options``).
OPTIONS: dict[str, Any] = {
    "structure": "llm",  # llm: the LLM refines the decoder's skeleton; decoder: the decoder's alone
    "title_prefix": "",
    "processes": 8,  # segmentation processes (one thread each; more than 8 overheat this CPU)
    "skeleton_workers": 4,  # the signal processes and the OCR threads of the skeleton stage
    "sound": False,  # the piano sound is made on demand by GET /audio/{uuid}/file (sound.wav_for)
    "device": None,  # None: pdf_piece.networks.device()
    "fn": None,  # skeleton stage function ("module:function"); the tests name a fake
    "llm_reader": None,  # LLM reader factory ("module:function"); the tests name a fake
    "llm_timeout": 1800,
    "segmenter": None,  # "module:function" (path, page) -> PageSegments; the tests name a fake
}

#: ``True``/``False`` forces the reading into (or out of) the GPU queue whatever the device; ``None``: in it on ``cuda``. Tests.
FORCE_QUEUE: bool | None = None
#: The RAM of one segmentation process, and of the skeleton stage that runs beside the reading (rounded up).
SEGMENT_RAM_GB = 0.5
SKELETON_RAM_GB = 1.0
#: Seconds between two looks at the machine: while the job waits for room, and while it reads.
ROOM_WAIT_S = 5.0
ROOM_WATCH_S = 2.0
#: Failures of the reading child before the job gives up (a resume tries again).
READ_ATTEMPTS = 3
#: How long :meth:`Ingest._leave` waits for a reading child to end after its open pages.
LEAVE_SECONDS = 300


class IngestError(RuntimeError):
    """The job cannot go on; the message says why."""


class _Stopped(Exception):
    """The user stopped the job."""


class _Abort(Exception):
    """Raised inside the reading's page callback to end the child when the coordinator is leaving."""


# ------------------------------------------------------------------------------------------------------ jobs


def create(
    pdf: str | Path,
    *,
    library_path: str | None = None,
    owner: int | None = None,
    **options: Any,
) -> str:
    """A new job for the PDF at ``pdf`` (checked as a PDF: :class:`pdf_piece.piece.NotAPdf` otherwise); its id. The PDF is copied
    into the job's folder; ``library_path`` (``Chopin/nocturnes/x.pdf``) is the hint for the composer, the genre and the file name
    (default: the file's name). Unknown ``options`` raise ``ValueError``."""
    from aitu_backend.db.users import current_user_id  # noqa: PLC0415
    from aitu_backend.pdf_piece import piece  # noqa: PLC0415

    unknown = set(options) - set(OPTIONS)
    if unknown:
        raise ValueError(f"Unknown option: {', '.join(sorted(unknown))}")
    if options.get("structure", "llm") not in ("llm", "decoder"):
        raise ValueError("structure is 'llm' or 'decoder'")
    source = Path(pdf)
    with source.open("rb") as f:
        if not f.read(1024).lstrip().startswith(b"%PDF"):
            raise piece.NotAPdf("This file is not a PDF.")
    if source.stat().st_size > piece.MAX_BYTES:
        raise piece.NotAPdf(f"This PDF is larger than {piece.MAX_BYTES // (1024 * 1024)} MB.")
    doc = piece._open(source)  # noqa: SLF001 - the checks of the upload: a PDF, no password, a page
    pages = doc.page_count
    doc.close()
    job = JobDir(new_job_id())
    job.root.mkdir(parents=True)
    tmp = job.source.with_suffix(".tmp")
    shutil.copyfile(source, tmp)
    tmp.replace(job.source)
    sha1 = hashlib.sha1()
    with job.source.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            sha1.update(block)
    write_json(
        job.job_file,
        {
            "id": job.id,
            "owner": owner if owner is not None else current_user_id(),
            "file_name": source.name,
            "library_path": (library_path or source.name).strip().lstrip("/"),
            "sha1": sha1.hexdigest(),
            "pages": pages,
            "options": {**OPTIONS, **options},
            "status": "waiting",
            "created": now(),
            "runs": [],
            "error": None,
        },
    )
    return job.id


def run_job(
    job_id: str, reporter: BaseProgress | None = None, *, retry_failed: bool = False
) -> str:
    """Run (or go on with) job ``job_id`` here; its final status."""
    return Ingest(JobDir(job_id), reporter, retry_failed=retry_failed).run()


def resume(job_id: str, reporter: BaseProgress | None = None, *, retry_failed: bool = False) -> str:
    """Go on with a job that was stopped, interrupted or failed; :class:`AlreadyRunning` when it is running.

    A work whose pages were not read (the reading gave up) is tried again by any resume. ``retry_failed=True`` also reads again
    the pages that failed for good (a page that could not be cut, a línea that failed: the cause may have been temporary, a dead
    worker, the GPU's memory) and writes again, in the same project, only the works they touch; it is allowed on a ``done`` job
    that has failures (:func:`failures`). A page that fails again stays in the report."""
    return run_job(job_id, reporter, retry_failed=retry_failed)


def failures(job_id: str) -> dict[str, Any]:
    """What a ``retry_failed`` resume would try again: ``pages`` (read or segmented with an error, or with a failed línea) and
    ``works`` (indices with a failed page or línea, or failed themselves). Both empty: nothing to retry.
    """
    job = JobDir(job_id)
    pages: set[int] = set()
    for page, body in job.read_pages().items():
        if body.get("error") or any(ln.get("ann") is None for ln in body.get("lineas", [])):
            pages.add(page)
    pages |= {p for p, m in job.seg_meta().items() if m.get("status") == "error"}
    works = []
    for state in job.work_states():
        if (
            state.get("status") == "failed"
            or state.get("failed_pages")
            or state.get("failed_lineas")
        ):
            works.append(state["index"])
    return {"pages": sorted(pages), "works": sorted(works)}


def stop(job_id: str) -> bool:
    """Ask job ``job_id`` to stop (a file the running job looks at, so it works from any process); whether it was running."""
    job = JobDir(job_id)
    if not job.exists():
        raise FileNotFoundError(f"No ingest job '{job_id}'.")
    live = job.status() == "running"
    if live:
        job.request_stop()
    return live


def report(job_id: str) -> dict[str, Any]:
    """The report of a job: the saved one, or one built now from what is on disk."""
    job = JobDir(job_id)
    body = read_json(job.report_file)
    if body is not None:
        body["status"] = job.status()
        return body
    return Ingest(job).build_report()


# ------------------------------------------------------------------------------------------------------ the run


class Ingest:
    """One run of a job (new or resumed)."""

    def __init__(
        self, job: JobDir, reporter: BaseProgress | None = None, *, retry_failed: bool = False
    ) -> None:
        self.job = job
        self.retry_failed = retry_failed
        self._active = 0  # reading runs in progress (a reading child may be alive while > 0)
        self._active_cv = threading.Condition()
        self.progress = reporter if reporter is not None else NullProgress()
        self.meta = job.read()
        self.options: dict[str, Any] = {**OPTIONS, **self.meta.get("options", {})}
        self.abort = threading.Event()
        self.wake = threading.Event()
        self.local_stop = threading.Event()
        self.skeleton: Skeleton | None = None
        self.skeleton_error: str | None = None
        self.read_error: str | None = None
        self.reading_over = threading.Event()
        self.decoder_ready = threading.Event()  # the title OCR has ended: the readers may start
        self.times: dict[str, float] = {}
        self.music: set[int] = set()
        self.seg_failed: dict[int, str] = {}
        self.gave_way = 0
        self.gave_room = 0
        self.read_t0 = 0.0
        self.readers: list[int] = []  # the reader processes of each go at the reading
        self.reads = 0
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._attempted: set[int] = set()
        self._ticks: dict[str, int] = {}

    # ---- small helpers
    def say(self, stage: str, current: int, total: int, message: str = "") -> None:
        with self._lock:
            self.progress.emit(
                ProgressEvent(stage=stage, current=current, total=total, message=message)
            )

    def _stopping(self) -> bool:
        return self.local_stop.is_set() or self.job.stop_requested()

    def _check_stop(self) -> None:
        if self._stopping():
            raise _Stopped()

    def _status(self, status: str, **extra: Any) -> None:
        self.job.update(status=status, **extra)

    # ---- the whole run
    def run(self) -> str:
        job = self.job
        lock = job.lock
        lock.acquire()
        started = time.perf_counter()
        threads: list[threading.Thread] = []
        try:
            if self.meta["status"] == "done" and not (
                self.retry_failed and any(failures(job.id).values())
            ):
                return "done"
            job.clear_stop()
            self._status("running", error=None, started=now())
            try:
                if self.retry_failed:
                    self._prepare_retry()
                self._segment()
                threads = [
                    threading.Thread(
                        target=self._skeleton_thread, name="ingest-skeleton", daemon=True
                    ),
                    threading.Thread(
                        target=self._reading_thread, name="ingest-reading", daemon=True
                    ),
                ]
                for t in threads:
                    t.start()
                self._write_loop()
                status, error = self._final_state()
            except _Stopped:
                status, error = "stopped", None
            except (
                Exception
            ) as exc:  # noqa: BLE001 - a failure of the job: its message goes in the file
                log.exception("ingest job %s failed", job.id)
                status, error = "failed", f"{type(exc).__name__}: {exc}"[:800]
            self.times["total"] = round(time.perf_counter() - started, 2)
            self._finish(status, error)
            return status
        finally:  # a crash (BaseException) leaves ``running`` in the file: the job shows as interrupted
            self._leave(threads)
            lock.release()

    def _leave(self, threads: list[threading.Thread]) -> None:
        """End everything this run started. The job's lock is released after this returns, so it returns only when no reading
        run is going (its child ends after its open pages) and a reading still waiting in the GPU queue will do nothing.
        """
        self.abort.set()
        self.wake.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.kill()
        if threads:
            self.job.read_stop_file.parent.mkdir(parents=True, exist_ok=True)
            self.job.read_stop_file.write_text("leave", encoding="utf-8")
        deadline = time.monotonic() + LEAVE_SECONDS
        with self._active_cv:
            while self._active > 0 and time.monotonic() < deadline:
                self._active_cv.wait(timeout=0.5)
            if self._active > 0:
                log.warning("ingest %s left with a reading still running", self.job.id)
        for t in threads:
            t.join(timeout=60)

    def _finish(self, status: str, error: str | None) -> None:
        self.say("write", 1, 1, status)
        body = self.build_report()
        write_json(self.job.report_file, body)
        runs = self.meta.get("runs", [])
        runs.append(
            {"finished": now(), "status": status, "times": self.times, "gave_way": self.gave_way}
        )
        self._status(status, error=error, finished=now(), runs=runs)
        if status == "done":
            shutil.rmtree(self.job.seg_dir, ignore_errors=True)
            self.job.read_stop_file.unlink(missing_ok=True)

    def _prepare_retry(self) -> None:
        """``retry_failed``: forget the pages that failed (so they are segmented and read again) and mark the works they touch to be
        written again, in the same project."""
        job = self.job
        found = failures(job.id)
        for page in found["pages"]:
            job.page_file(page).unlink(missing_ok=True)
            job.seg_dir.joinpath(f"p{page:04d}.meta.json").unlink(missing_ok=True)
        gone = set(found["pages"])
        for state in job.work_states():
            span = range(int(state["start"]["page"]), int(state["end"]["page"]) + 1)
            if state["index"] in found["works"] or gone & set(span):
                keep: dict[str, Any] = {
                    k: state[k]
                    for k in ("index", "start", "end", "project_id", "title")
                    if k in state
                }
                if "project_id" in keep:
                    keep["stage"] = (
                        "created"  # the project is there: its PDF and notes are made again
                    )
                keep["filing"] = state.get("filing", {})
                write_json(job.work_file(state["index"]), {**keep, "status": "pending"})

    # ---- the machine's room: the user always keeps a part of it (``pdf_piece.room``)
    def _wait_for_room(self, stage: str, fits: Callable[[], int]) -> int:
        """Wait until ``fits()`` says at least 1 twice in a row; how many fit (0: the job ended meanwhile)."""
        t0 = time.perf_counter()
        told = False
        good = 0
        try:
            while not self.abort.is_set() and not self._stopping():
                n = fits()
                good = good + 1 if n >= 1 else 0
                if good >= 2 or (n >= 1 and not told):
                    return n
                if not told:
                    self.say(stage, 0, 1, "waiting: the machine is busy")
                    told = True
                self.abort.wait(ROOM_WAIT_S)
            return 0
        finally:
            if told:
                waited = self.times.get("waited_for_room", 0.0) + time.perf_counter() - t0
                self.times["waited_for_room"] = round(waited, 2)

    def _device(self) -> str:
        """Where a book is read: on the GPU whenever there is one (a busy card is waited for: the CPU takes minutes a page)."""
        from aitu_backend.pdf_piece import networks  # noqa: PLC0415

        if self.options.get("device"):
            return str(self.options["device"])
        if config.device() != "cpu" and networks.gpu_free_gb() is not None:
            return "cuda"
        return "cpu"

    # ---- 1. segmentation
    def _segment(self) -> None:
        job = self.job
        total = int(self.meta["pages"])
        have = job.seg_meta()
        todo = [p for p in range(1, total + 1) if p not in have]
        self.say("segment", total - len(todo), total, "segmenting")
        t0 = time.perf_counter()
        cores = sorted(config.omr_cpu_cores())
        done = [total - len(todo)]

        def on_page(m: dict[str, Any]) -> None:
            done[0] += 1
            self.say("segment", done[0], total, f"page {m['page']}")

        processes = int(self.options["processes"])
        if todo:
            processes = min(
                processes,
                self._wait_for_room(
                    "segment", lambda: room.processes(room.use(), ram_each_gb=SEGMENT_RAM_GB)
                ),
            )
            self._check_stop()
        segments.segment_pages(
            job.source,
            todo,
            job.seg_dir,
            processes=processes,
            cores=cores,
            spec=self.options.get("segmenter"),
            on_page=on_page,
            should_stop=self._stopping,
        )
        self.times["segment"] = round(time.perf_counter() - t0, 2)
        self._check_stop()
        for page, m in job.seg_meta().items():
            if m["status"] == "error":
                self.seg_failed[page] = m.get("message") or "the page could not be segmented"
            elif m["status"] == "ok" and m["lineas"] > 0:
                self.music.add(page)
        self.say("segment", total, total, "segmented")

    # ---- 2. the skeleton (child process)
    def _skeleton_thread(self) -> None:
        job = self.job
        t0 = time.perf_counter()
        try:
            if job.skeleton_file.is_file():
                self.skeleton = Skeleton.load(job.skeleton_file)
                return
            self.say("skeleton", 0, 1, "work skeleton")
            cfg = {
                "pdf": str(job.source),
                "seg_dir": str(job.seg_dir),
                "rel": self.meta["library_path"],
                "decoder_out": str(job.decoder_file),
                "final_out": str(job.skeleton_file),
                "structure": self.options["structure"],
                "workers": int(self.options["skeleton_workers"]),
                "cores": sorted(config.omr_cpu_cores()),
                "fn": self.options.get("fn"),
                "llm_reader": self.options.get("llm_reader"),
                "llm_timeout": self.options.get("llm_timeout"),
            }
            cfg_file = job.root / "skeleton.stage.json"
            write_json(cfg_file, cfg)
            env = dict(os.environ)
            root = str(Path(__file__).resolve().parents[2])
            env["PYTHONPATH"] = os.pathsep.join([root, *filter(None, [env.get("PYTHONPATH")])])
            err_file = job.root / "skeleton.stderr.txt"
            with err_file.open("w", encoding="utf-8") as err:
                proc = subprocess.Popen(
                    [sys.executable, "-m", "aitu_backend.pdf_ingest.skeleton_stage", str(cfg_file)],
                    stdout=subprocess.PIPE,
                    stderr=err,
                    text=True,
                    env=env,
                )
                self._proc = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    words = line.split()
                    if words[:1] == ["decoder"] and len(words) == 2:
                        self.times["decoder"] = float(words[1])
                        self.decoder_ready.set()
                        self.say(
                            "skeleton", 0, 1, "decoder skeleton ready; the LLM reads the structure"
                        )
                code = proc.wait()
            if self.abort.is_set() or self._stopping():
                return
            if code != 0 or not job.skeleton_file.is_file():
                tail = err_file.read_text(encoding="utf-8")[-1500:].strip()
                if (
                    job.decoder_file.is_file()
                ):  # the decoder's skeleton is the answer, with the reason
                    sk = Skeleton.load(job.decoder_file)
                    sk.structure = {
                        "failure": f"the skeleton child failed (exit {code}): {tail[-300:]}"
                    }
                    sk.save(job.skeleton_file)
                else:
                    raise IngestError(f"The skeleton stage failed (exit {code}): {tail[-600:]}")
            self.skeleton = Skeleton.load(job.skeleton_file)
        except Exception as exc:  # noqa: BLE001
            self.skeleton_error = f"{type(exc).__name__}: {exc}"[:800]
            log.exception("skeleton of %s", job.id)
        finally:
            self.times["skeleton"] = round(time.perf_counter() - t0, 2)
            self.decoder_ready.set()
            if self.skeleton is not None:
                self.say(
                    "skeleton",
                    1,
                    1,
                    f"skeleton: {len(self.skeleton.works)} works ({self.skeleton.splitter})",
                )
            self.wake.set()

    # ---- 3. the reading
    def _to_read(self) -> list[int]:
        return sorted(p for p in self.music if not self.job.page_file(p).is_file())

    def _reading_thread(self) -> None:
        failures = 0
        total = len(self.music)
        # The OCR of the titles and the readers together heat this CPU to 96 C (Beethoven, 435 pages): one after the other.
        while not self.decoder_ready.wait(0.2):
            if self.abort.is_set() or self._stopping():
                break
        t0 = self.read_t0 = time.perf_counter()
        try:
            while not self.abort.is_set() and not self._stopping():
                todo = self._to_read()
                self.say("read", total - len(todo), max(total, 1), "reading")
                if not todo:
                    return
                try:
                    self._read_once(todo)
                    failures = 0
                except _Abort:
                    return
                except Exception as exc:  # noqa: BLE001 - the child failed; the page files stay
                    failures += 1
                    log.exception("reading of %s", self.job.id)
                    self.read_error = f"{type(exc).__name__}: {exc}"[:800]
                    if failures >= READ_ATTEMPTS:
                        return
                    time.sleep(1)
                else:
                    self.read_error = None
        finally:
            self.times["read"] = round(time.perf_counter() - t0, 2)
            self.reading_over.set()
            self.wake.set()

    def _reserve(self) -> float:
        """The RAM to leave for the skeleton stage while it runs."""
        return 0.0 if self.job.skeleton_file.is_file() else SKELETON_RAM_GB

    def _read_once(self, todo: list[int]) -> None:
        """One go at ``todo``: in the GPU queue on the GPU (waits behind other GPU jobs), at once on the CPU."""
        from aitu_backend.pdf_piece import networks  # noqa: PLC0415
        from aitu_backend.transcription import jobs  # noqa: PLC0415

        device = self._device()
        if (
            self._wait_for_room("read", lambda: networks.readers_that_fit(device, self._reserve()))
            < 1
        ):
            return
        queued = FORCE_QUEUE if FORCE_QUEUE is not None else device == "cuda"
        job = self.job
        total = len(self.music)
        base = total - len(todo)

        def work(_reporter: Any) -> Any:
            with self._active_cv:
                if self.abort.is_set() or self._stopping():
                    return None  # the run is over (a reading that waited in the GPU queue): load nothing
                self._active += 1
            try:
                return run_reading()
            finally:
                with self._active_cv:
                    self._active -= 1
                    self._active_cv.notify_all()

        def run_reading() -> Any:
            from aitu_backend.pdf_piece import reading  # noqa: PLC0415

            fit = networks.readers_that_fit(device, self._reserve())
            if fit < 1:  # taken while this reading waited in the queue: wait again, outside it
                return None
            job.read_stop_file.unlink(missing_ok=True)
            seen = [0]
            over = threading.Event()
            hot_stop = threading.Event()
            child: list[subprocess.Popen[str]] = []

            def watch() -> None:
                hot = 0
                while not over.wait(ROOM_WATCH_S):
                    now = room.use(0.5)
                    why = room.over(now)
                    hot = hot + 1 if why else 0
                    if why and why.startswith(
                        "HEAT"
                    ):  # at once: the open pages are read again later
                        log.warning("ingest %s stops its readers: %s", job.id, why)
                        self.gave_room += 1
                        hot_stop.set()
                        for c in child:
                            c.kill()
                        return
                    # one moment of CPU is nothing; memory above the limit is taken at once
                    if why and (hot >= 3 or not why.startswith("CPU")):
                        log.warning("ingest %s gives room back: %s", job.id, why)
                        self.gave_room += 1
                        job.read_stop_file.write_text("room", encoding="utf-8")
                        return

            def on_page(page: int, done: int, count: int) -> None:
                seen[0] = done
                # (kept page by page: the last work may be written, and the report made, before this thread ends)
                self.times["read"] = round(time.perf_counter() - self.read_t0, 2)
                self.say("read", base + done, total, f"page {page}")
                self.wake.set()
                if self.abort.is_set():
                    raise _Abort()
                if self._stopping():
                    job.read_stop_file.write_text("stop", encoding="utf-8")
                elif queued and done >= 1 and jobs.waiting_on_gpu() > 0:
                    if not job.read_stop_file.exists():
                        self.gave_way += 1
                    job.read_stop_file.write_text("give way", encoding="utf-8")

            def read(workers: int) -> Any:
                return reading.read_pdf(
                    job.source,
                    todo,
                    device=device,
                    on_page=on_page,
                    seg_dir=job.seg_dir,
                    page_dir=job.pages_dir,
                    stop_file=job.read_stop_file,
                    keep_going=True,
                    workers=workers,
                    on_child=child.append,
                )

            self.reads += 1
            workers = min(networks.workers_for(device), fit)
            self.readers.append(workers)
            threading.Thread(target=watch, name="ingest-room", daemon=True).start()
            try:
                return read(workers)
            except reading.ReadingError:
                if hot_stop.is_set():
                    return None  # ended by ``watch``: the loop waits for room and goes on
                raise
            finally:
                over.set()

        sub = jobs.submit(work, gpu=queued, mirror_to_terminal=False)
        with sub._changed:  # noqa: SLF001 - the job's own condition
            while not sub.finished:
                if self.abort.is_set():
                    raise _Abort()
                sub._changed.wait(timeout=0.5)
        if sub.status == "error":
            if self.abort.is_set():
                raise _Abort()
            raise IngestError(sub.error or "the reading failed")

    # ---- 4. the writing
    def _settled(self, page: int) -> bool:
        return page not in self.music or self.job.page_file(page).is_file()

    def _write_loop(self) -> None:
        job = self.job
        total_works = 0
        written = 0
        t0 = time.perf_counter()
        while True:
            self._check_stop()
            if self.skeleton_error and self.skeleton is None:
                raise IngestError(f"The skeleton could not be made: {self.skeleton_error}")
            sk = self.skeleton
            progressed = False
            if sk is not None:
                hint = sk.file_hint
                total_works = len(sk.works)
                pending = 0
                for work in sk.works:
                    state = read_json(job.work_file(work.index)) or {}
                    status = state.get("status")
                    needs = (
                        status in (None, "writing", "pending")
                        or (status == "failed" and state.get("retryable"))
                    ) or (
                        status == "written"
                        and state.get("filing", {}).get("status") != "filed"
                        and work.index not in self._attempted
                    )
                    if not needs:
                        continue
                    pages = range(work.start.page, work.end.page + 1)
                    if all(self._settled(p) for p in pages):
                        self._check_stop()
                        self._write_one(work, hint)
                        progressed = True
                    elif self.reading_over.is_set():
                        if (
                            status != "failed"
                        ):  # failed already: a resume that reads its pages tries again
                            work_piece.fail_work(
                                job,
                                work,
                                "its pages were not read: "
                                + (self.read_error or "the reading ended early"),
                                retryable=True,
                            )
                            progressed = True
                    else:
                        pending += 1
                written = sum(
                    1
                    for w in sk.works
                    if (read_json(job.work_file(w.index)) or {}).get("status")
                    in ("written", "failed")
                )
                self.say("write", written, max(total_works, 1), f"{written} of {total_works} works")
                if pending == 0 and not progressed:
                    break
            if not progressed:
                self.wake.wait(timeout=0.5)
                self.wake.clear()
        self.times["write"] = round(self.times.get("write", 0.0) + time.perf_counter() - t0, 2)

    def _write_one(self, work: Any, hint: Any) -> None:
        self._attempted.add(work.index)
        lineas, _, bad = work_piece.gather(self.job, work)
        if not any(ln.ann for ln in lineas):
            reason = "no música línea of this work was read" + (
                f" (page {bad[0]['page']} could not be cut)" if bad else ""
            )
            work_piece.fail_work(self.job, work, reason, bad)
            return
        work_piece.write_work(
            self.job,
            {
                **self.meta,
                "sha1": (self.skeleton.sha1 if self.skeleton else "") or self.meta.get("sha1"),
            },
            work,
            hint,
            owner=int(self.meta["owner"]),
            prefix=str(self.options.get("title_prefix") or ""),
            sound=bool(self.options.get("sound")),
        )

    def _final_state(self) -> tuple[str, str | None]:
        sk = self.skeleton
        assert sk is not None
        states = {w.index: read_json(self.job.work_file(w.index)) or {} for w in sk.works}
        unread = [
            i
            for i, s in states.items()
            if s.get("status") == "failed" and "not read" in str(s.get("error"))
        ]
        if unread and self.read_error:
            return "failed", f"The reading failed: {self.read_error}"
        return "done", None

    # ---- the report
    def build_report(self) -> dict[str, Any]:
        job = self.job
        meta = job.read()
        sk = Skeleton.load(job.skeleton_file) if job.skeleton_file.is_file() else None
        works = []
        for state in job.work_states():
            works.append(
                {
                    "index": state["index"],
                    "title": state.get("title"),
                    "project_id": state.get("project_id"),
                    "status": state.get("status"),
                    "start": state.get("start"),
                    "end": state.get("end"),
                    "notes": state.get("notes"),
                    "lineas": state.get("lineas"),
                    "failed_lineas": state.get("failed_lineas", []),
                    "failed_pages": state.get("failed_pages", []),
                    "problems": state.get("problems", []),
                    "changes": state.get("changes", {}),
                    "error": state.get("error"),
                    "filing": state.get("filing"),
                    "review": (
                        next((w.review for w in sk.works if w.index == state["index"]), None)
                        if sk
                        else None
                    ),
                }
            )
        pages = job.read_pages()
        structure = (sk.structure if sk else None) or {}
        return {
            "id": job.id,
            "status": meta.get("status"),
            "file": meta.get("library_path"),
            "pages": meta.get("pages"),
            "music_pages": len(self.music) or len(pages),
            "segment_failed_pages": {str(p): m for p, m in sorted(self.seg_failed.items())},
            "read_failed_pages": {
                str(p): str(b["error"]).strip().splitlines()[-1][:300]
                for p, b in sorted(pages.items())
                if b.get("error")
            },
            "failed_lineas": sum(
                1 for b in pages.values() for ln in b.get("lineas", []) if ln.get("ann") is None
            ),
            "splitter": sk.splitter if sk else None,
            "llm_failure": structure.get("failure"),
            "structure": structure or None,
            "works_in_skeleton": len(sk.works) if sk else None,
            "times": self.times,
            "gave_way": self.gave_way,
            "gave_room": self.gave_room,
            "readers": self.readers,
            "read_error": self.read_error,
            "works": works,
        }
