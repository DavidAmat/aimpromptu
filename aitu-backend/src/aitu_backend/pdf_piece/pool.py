"""The reader pool of the app: N long-lived processes, each with one scene-9 ``Chain`` loaded once, read the líneas of many pages at the
same time (implementation 09, Phase 2, tasks 2.1 and 2.7).

The reading is the one of :class:`aitu_backend.ocr.reader.Reader` (``chain.scene`` + ``read_linea`` on one línea at a time, per process); only who
reads which línea and when changes, so the annotations are byte for byte the same. The lab (``ocr/lab/fast/pool.py``) imports this module and
only adds its command line and its own page cutter and reader; the module imports only the standard library, and the chain, the page cutter and
the reader are named by ``"module:function"`` strings, loaded inside the processes (a fake chain in the tests, the lab's in the lab).

    with Pool(workers=8, threads=1, device="cuda", cores=[16, 17, 18]) as pool:      # starts the processes, waits until every chain is loaded
        for page in pool.read_pages([("/x/a.pdf", 9), ("/x/a.pdf", 10)]):           # PageResult in reading order; the pages are read ahead
            for ln in page.lineas:                                                 # LineaResult in línea order: ann, error, info, ...
                ...

How it works.
  * ``prep_workers`` CPU processes (no chain) segment and cut the pages (``prep``: ``(path, page) -> (seg, [(linea number, linea object, bytes)])``);
    the parent keeps at most ``max_open_pages`` pages open (prepared or being read, not yet given back), so the readings and the images are bounded.
  * the parent hands the líneas, in reading order, to ONE shared task queue (so the workers balance by themselves), at most ``max_inflight`` líneas and
    ``max_bytes`` of línea images at a time.
  * a worker reads a línea with its own chain (``read``: ``(chain, linea, seg) -> (annotation text, info)``). Two calls never overlap on one chain
    (``scene7`` changes ``det.scale`` inside its loop).
  * on the GPU the Grupos network passes (the big ones) take one slot at a time over all the workers (``big_lock``), and each worker gives its cached
    GPU memory back after every línea (``empty_cache``): 8 workers need about 15-17 GB, without them they fill a 24 GB card.
  * CUDA out of memory in a línea: ``empty_cache`` and one more try at ``oom_factor`` times the cap of the Scene (4 GB), in the same worker
    (``torch.cuda.set_per_process_memory_fraction`` is wrapped in the worker: while the larger cap is on, no loader can lower it again). Counted:
    ``oom`` (the first failed) and ``retried``; an error that is not an OOM is reported per línea, never dropped.
  * a worker that dies (killed, segfault) fails the línea it was reading and is started again. Results are given in reading order whatever the order
    they finish in. Every process dies with its parent (``PR_SET_PDEATHSIG``).
"""

from __future__ import annotations

import contextlib
import gc
import heapq
import importlib
import multiprocessing as mp
import os
import queue
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "LineaResult",
    "PageResult",
    "Pool",
    "PoolAborted",
    "app_prep",
    "app_read",
    "is_oom",
    "parse_cores",
]

clk = time.perf_counter  # CLOCK_MONOTONIC on Linux: the same clock in every process

#: What the app's pool loads inside its processes (the lab names its own, ``lab.fast.pool``).
APP_CHAIN = "aitu_backend.ocr.granular.scene9.linea:Chain"
APP_PREP = "aitu_backend.pdf_piece.pool:app_prep"
APP_READ = "aitu_backend.pdf_piece.pool:app_read"


# ------------------------------------------------------------------------------------------------------------------------------ the app's page cutter and reader (what ``Reader.page`` does)


def app_prep(path: str, page: int):
    """segmentation and the cut of the líneas -> (seg, [(linea number, Linea of the cut, bytes of its image)])"""
    from aitu_backend.ocr.core.segment import segment_page  # noqa: PLC0415
    from aitu_backend.ocr.granular.scene9 import linea as L  # noqa: PLC0415

    seg = segment_page(str(path), page)
    return seg, [(ln.linea, ln, int(ln.img.nbytes)) for ln in L.cut_lineas(str(path), page, seg)]


def app_read(chain, ln, seg):
    """one línea: the scene-9 scene, the reading, the annotation text -> (text, info)"""
    from aitu_backend.ocr.core.annotation import write  # noqa: PLC0415
    from aitu_backend.ocr.granular.scene9 import linea as L  # noqa: PLC0415

    scene, info = chain.scene(ln, seg)
    ann, _ = L.read_linea(scene)
    return write(ann), info


def _load(spec: str):
    mod, _, fn = spec.partition(":")
    return getattr(importlib.import_module(mod), fn)


def parse_cores(spec) -> list[int] | None:
    """``"16-25"`` / ``"16,18-20"`` / a list -> sorted list of cores (None for None)"""
    if spec is None or spec == "":
        return None
    if isinstance(spec, (list, tuple, set)):
        return sorted(int(c) for c in spec)
    out: set[int] = set()
    for part in str(spec).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out |= set(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return sorted(out)


def is_oom(msg: str) -> bool:
    return "OutOfMemoryError" in msg or "CUDA out of memory" in msg


def _pin(cores) -> None:
    if cores:
        with contextlib.suppress(Exception):
            os.sched_setaffinity(0, set(cores))


def _die_with_parent() -> None:
    """Linux: SIGKILL this process when the parent dies (a killed run leaves no worker on the GPU)"""
    with contextlib.suppress(Exception):
        import ctypes
        import signal

        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
        if os.getppid() == 1:
            os._exit(1)


def _threads_env(n: int) -> None:
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[k] = str(n)


# ------------------------------------------------------------------------------------------------------------------------------ the processes


def _prep_main(pid: int, cfg: dict, qin, qout) -> None:
    _die_with_parent()
    _threads_env(1)
    _pin(cfg.get("cores"))
    prep = _load(cfg["prep"])
    with contextlib.suppress(Exception):
        import cv2

        cv2.setNumThreads(1)
    qout.put(("ready", pid))
    while True:
        job = qin.get()
        if job is None:
            return
        idx, path, page = job
        t0 = clk()
        try:
            seg, lns = prep(path, page)
            qout.put(("page", idx, seg, lns, clk() - t0, None))
        except (
            Exception
        ):  # noqa: BLE001 - a page that does not cut is a finding of the page, not a stop
            qout.put(("page", idx, None, [], clk() - t0, traceback.format_exc(limit=6)))


def _gpu_cap_floor(torch):
    """wrap ``set_per_process_memory_fraction`` so that a larger cap set for a retry cannot be lowered by a loader (the last call wins otherwise) -> the state dict (``floor``: a fraction)"""
    state = {"floor": 0.0}
    orig = torch.cuda.set_per_process_memory_fraction

    def patched(fraction, device=None):
        f = max(float(fraction), state["floor"])
        return orig(min(1.0, f)) if device is None else orig(min(1.0, f), device)

    torch.cuda.set_per_process_memory_fraction = patched
    return state


def _worker_main(wid: int, cfg: dict, task_q, res_q, big_lock=None) -> None:
    _die_with_parent()
    _threads_env(cfg["threads"])
    _pin(cfg.get("cores"))
    cuda = cfg["device"] == "cuda"
    t_imp = clk()
    torch: Any = None
    floor = None
    if cuda:
        import torch  # noqa: PLC0415

        floor = _gpu_cap_floor(torch)
    t_imp = clk() - t_imp
    t0 = clk()
    chain = _load(cfg["chain"])(device=cfg["device"], threads=cfg["threads"])
    load_s = clk() - t0
    read = _load(cfg["read"])
    sc = getattr(chain, "sc", None)
    if (
        big_lock is not None and sc is not None and hasattr(sc, "_guard_big_raw")
    ):  # the Grupos network passes (the big ones) one at a time over the workers; memory given back after each (run.py's ``big_lock``)
        sc.big_lock = big_lock
        sc._guard_big_raw()
    base_bytes = getattr(sc, "gpu_bytes", None)
    total = torch.cuda.get_device_properties(0).total_memory if cuda else None

    def cap(nbytes):
        if cuda and sc is not None and hasattr(sc, "_cap"):
            sc._cap(nbytes)

    def empty():
        if cuda:
            torch.cuda.empty_cache()

    warm_s = 0.0
    warm_err = None
    if cfg.get("warmup"):  # one línea of a page read and thrown away: lazy loaders, cuDNN, numba
        t0 = clk()
        try:
            seg, lns = _load(cfg["prep"])(*cfg["warmup"])
            if lns:
                read(chain, lns[0][1], seg)
        except Exception:  # noqa: BLE001
            warm_err = traceback.format_exc(limit=6)
        empty()
        warm_s = clk() - t0
        if cuda:
            torch.cuda.reset_peak_memory_stats()
    res_q.put(
        (
            "ready",
            wid,
            {
                "pid": os.getpid(),
                "import_s": t_imp,
                "load_s": load_s,
                "warm_s": warm_s,
                "warm_error": warm_err,
                "cores": sorted(os.sched_getaffinity(0)),
            },
        )
    )

    def attempt(ln, seg):
        try:
            return True, read(chain, ln, seg)
        except Exception:  # noqa: BLE001
            return False, traceback.format_exc(limit=6)

    n_done = 0
    while True:
        task = task_q.get()
        if task is None:
            break
        tid, ln, seg, t_sent = task
        t_start = clk()
        res_q.put(("start", wid, tid, t_start))
        c0 = time.process_time()
        oom = retried = 0
        ok, r = attempt(ln, seg)
        if not ok and is_oom(r):
            oom = 1
            gc.collect()
            empty()
            if base_bytes and floor is not None:
                floor["floor"] = min(1.0, cfg["oom_factor"] * base_bytes / total)
                cap(int(cfg["oom_factor"] * base_bytes))
            retried = 1
            ok, r = attempt(ln, seg)
            if base_bytes and floor is not None:
                floor["floor"] = 0.0
                cap(base_bytes)
            gc.collect()
            empty()
        elif not ok or cfg.get("empty_cache"):
            gc.collect()
            empty()
        if cfg.get("empty_cache") and ok:
            empty()
        t_end = clk()
        n_done += 1
        text, info, err = (r[0], r[1], None) if ok else (None, {}, r)
        peaks = (
            (torch.cuda.max_memory_allocated() / 2**20, torch.cuda.max_memory_reserved() / 2**20)
            if cuda
            else (0.0, 0.0)
        )
        res_q.put(
            (
                "done",
                wid,
                tid,
                {
                    "text": text,
                    "info": info,
                    "error": err,
                    "t_sent": t_sent,
                    "t_start": t_start,
                    "t_end": t_end,
                    "cpu_s": time.process_time() - c0,
                    "oom": oom,
                    "retried": retried,
                    "oom_again": int(bool(err) and is_oom(err or "")),
                    "peak_alloc_mb": peaks[0],
                    "peak_reserved_mb": peaks[1],
                },
            )
        )
    res_q.put(
        (
            "bye",
            wid,
            {
                "lineas": n_done,
                "scene_stats": dict(getattr(sc, "stats", {}) or {}),
                "peak_alloc_mb": torch.cuda.max_memory_allocated() / 2**20 if cuda else 0.0,
                "peak_reserved_mb": torch.cuda.max_memory_reserved() / 2**20 if cuda else 0.0,
            },
        )
    )


# ------------------------------------------------------------------------------------------------------------------------------ results


@dataclass
class LineaResult:
    pdf: str
    page: int
    linea: int
    ann: str | None = None  # the annotation text; None when the línea failed (see error)
    error: str | None = None
    info: dict = field(default_factory=dict)
    worker: int | None = None
    seconds: float = 0.0  # in the worker, from the start of the reading to its end (retry included)
    wait_s: float = 0.0  # in the queue: handed over -> the worker starts
    cpu_s: float = 0.0
    oom: int = 0  # 1: the first try ran out of CUDA memory
    retried: int = 0  # 1: read again at the larger cap
    oom_again: int = 0  # 1: the error of the línea is an OOM still
    nbytes: int = 0
    t_start: float | None = None
    t_end: float | None = None

    @property
    def ok(self) -> bool:
        return self.ann is not None


@dataclass
class PageResult:
    pdf: str
    page: int
    lineas: list[LineaResult] = field(default_factory=list)  # in línea order
    error: str | None = None  # the page did not segment / cut (no línea then)
    prep_s: float = 0.0
    t_first: float | None = None  # first línea started
    t_last: float | None = None  # last línea done

    @property
    def seconds(self) -> float:
        return (
            (self.t_last - self.t_first)
            if self.t_first is not None and self.t_last is not None
            else 0.0
        )


class PoolAborted(RuntimeError):
    pass


@dataclass
class _Page:
    job: tuple
    n: int | None = None  # lineas, known when the page is prepared
    done: int = 0
    prep_s: float = 0.0
    error: str | None = None
    results: dict = field(default_factory=dict)


class Pool:
    """see the module text. ``cores``: ``"16-25"`` or a list; worker ``i`` is pinned to ``cores[i*threads:(i+1)*threads]`` (wrapping), the prep processes to all of them."""

    def __init__(
        self,
        workers: int = 2,
        threads: int = 1,
        device: str = "cuda",
        cores=None,
        chain: str = APP_CHAIN,
        prep: str = APP_PREP,
        read: str = APP_READ,
        warmup: tuple[str, int] | None = None,
        prep_workers: int = 2,
        max_inflight: int | None = None,
        max_bytes: int = 256 * 2**20,
        max_open_pages: int | None = None,
        oom_factor: float = 3.0,
        empty_cache: bool = True,
        pin: bool = True,
        big_lock: bool = True,
        gpu_slots: int = 1,
    ):
        self.workers, self.threads, self.device, self.cores = (
            workers,
            threads,
            device,
            parse_cores(cores),
        )
        self.cfg = {
            "threads": threads,
            "device": device,
            "chain": chain,
            "prep": prep,
            "read": read,
            "warmup": warmup,
            "oom_factor": oom_factor,
            "empty_cache": empty_cache,
        }
        self.prep_workers = prep_workers
        self.max_inflight = max_inflight or 2 * workers
        self.max_bytes = max_bytes
        self.max_open = max_open_pages or max(3, (workers + 1) // 2 + 2)
        self.pin = pin
        self.ctx = mp.get_context("spawn")
        self.gpu_slots = max(1, int(gpu_slots))
        # the Grupos network passes (the big ones) take one of ``gpu_slots`` slots: a lock for 1, a semaphore for more (``Scene`` only does ``with self.big_lock:``); only on a card
        self.big_lock = (
            (self.ctx.Lock() if self.gpu_slots == 1 else self.ctx.Semaphore(self.gpu_slots))
            if (big_lock and device == "cuda")
            else None
        )
        self.task_q = self.ctx.Queue()
        self.res_q = self.ctx.Queue()
        self.prep_in = self.ctx.Queue()
        self.prep_out = self.ctx.Queue()
        self.procs: dict[int, mp.process.BaseProcess] = {}
        self.pprocs: dict[int, mp.process.BaseProcess] = {}
        self.cv = threading.Condition()
        self.startup_s = 0.0
        self.ready_info: dict[int, dict] = {}
        self.bye: dict[int, dict] = {}
        self.peaks: dict[int, tuple[float, float]] = {}
        self.counts = {
            "lineas": 0,
            "failed": 0,
            "oom": 0,
            "retried": 0,
            "retry_failed": 0,
            "worker_deaths": 0,
            "prep_deaths": 0,
            "max_inflight_seen": 0,
            "max_bytes_seen": 0,
            "max_open_seen": 0,
        }
        self._running: dict[int, int] = {}  # worker -> tid it is reading
        self._closing = False
        self._aborted = False
        self._threads: list[threading.Thread] = []
        self._reset_run([])

    # -------------------------------------------------------------------------------------------------------------- run state
    def _reset_run(self, jobs: list) -> None:
        self.jobs = jobs
        self.pages: dict[int, _Page] = {}
        self.heap: list = []  # (job idx, linea number, seq, ln, seg, nbytes)
        self.tasks: dict[int, tuple] = {}  # tid -> (job idx, linea number, nbytes)
        self._tid = 0
        self._seq = 0
        self.next_prep = 0
        self.next_yield = 0
        self.inflight = 0
        self.inflight_bytes = 0
        self._ready_count = 0

    def worker_cores(self, wid: int) -> list[int] | None:
        if not self.cores or not self.pin:
            return self.cores if self.pin else None
        t = self.threads
        return [self.cores[(wid * t + k) % len(self.cores)] for k in range(t)]

    def _start_worker(self, wid: int) -> None:
        cfg = dict(self.cfg, cores=self.worker_cores(wid))
        p = self.ctx.Process(
            target=_worker_main,
            args=(wid, cfg, self.task_q, self.res_q, self.big_lock),
            daemon=True,
            name=f"pool-worker-{wid}",
        )
        p.start()
        self.procs[wid] = p

    def _start_prep(self, k: int) -> None:
        cfg = {"prep": self.cfg["prep"], "cores": self.cores if self.pin else None}
        p = self.ctx.Process(
            target=_prep_main,
            args=(k, cfg, self.prep_in, self.prep_out),
            daemon=True,
            name=f"pool-prep-{k}",
        )
        p.start()
        self.pprocs[k] = p

    def start(self) -> "Pool":
        if self.procs:
            return self
        t0 = clk()
        for k in range(self.prep_workers):
            self._start_prep(k)
        for wid in range(self.workers):
            self._start_worker(wid)
        for target in (self._res_loop, self._prep_loop):
            th = threading.Thread(target=target, daemon=True, name=target.__name__)
            th.start()
            self._threads.append(th)
        with self.cv:
            while len(self.ready_info) < self.workers:
                if not self.cv.wait(timeout=1.0) and any(
                    not p.is_alive() for p in self.procs.values()
                ):
                    dead = [
                        w
                        for w, p in self.procs.items()
                        if not p.is_alive() and w not in self.ready_info
                    ]
                    if dead:
                        self.close()
                        raise RuntimeError(
                            f"worker(s) {dead} died while loading the chain (exit codes {[self.procs[w].exitcode for w in dead]})"
                        )
        self.startup_s = clk() - t0
        return self

    # -------------------------------------------------------------------------------------------------------------- the two collector threads
    def _res_loop(self) -> None:
        while not self._closing:
            try:
                msg = self.res_q.get(timeout=0.5)
            except queue.Empty:
                self._check_workers()
                continue
            with self.cv:
                kind = msg[0]
                if kind == "ready":
                    self.ready_info[msg[1]] = msg[2]
                elif kind == "start":
                    self._running[msg[1]] = msg[2]
                elif kind == "bye":
                    self.bye[msg[1]] = msg[2]
                elif kind == "done":
                    self._running.pop(msg[1], None)
                    self._on_done(msg[1], msg[2], msg[3])
                self.cv.notify_all()

    def _prep_loop(self) -> None:
        while not self._closing:
            try:
                msg = self.prep_out.get(timeout=0.5)
            except queue.Empty:
                self._check_prep()
                continue
            if msg[0] != "page":
                continue
            _, idx, seg, lns, secs, err = msg
            with self.cv:
                pg = self.pages.get(idx)
                if pg is None:
                    continue
                pg.prep_s, pg.error, pg.n = secs, err, len(lns)
                for ln_no, ln, nbytes in lns:
                    self._seq += 1
                    heapq.heappush(self.heap, (idx, ln_no, self._seq, ln, seg, nbytes))
                self._pump()
                self.cv.notify_all()

    def _on_done(self, wid: int, tid: int, d: dict) -> None:
        idx, ln_no, nbytes = self.tasks.pop(tid)
        self.inflight -= 1
        self.inflight_bytes -= nbytes
        pg = self.pages.get(idx)
        if d["peak_reserved_mb"]:
            self.peaks[wid] = (d["peak_alloc_mb"], d["peak_reserved_mb"])
        self.counts["lineas"] += 1
        self.counts["oom"] += d["oom"]
        self.counts["retried"] += d["retried"]
        self.counts["retry_failed"] += d["oom_again"]
        self.counts["failed"] += d["text"] is None
        if pg is not None:
            job = pg.job
            pg.results[ln_no] = LineaResult(
                job[0],
                job[1],
                ln_no,
                d["text"],
                d["error"],
                d["info"],
                wid,
                d["t_end"] - d["t_start"],
                d["t_start"] - d["t_sent"],
                d["cpu_s"],
                d["oom"],
                d["retried"],
                d["oom_again"],
                nbytes,
                d["t_start"],
                d["t_end"],
            )
            pg.done += 1
        self._pump()

    def _fail_task(self, tid: int, wid: int | None, why: str) -> None:
        idx, ln_no, nbytes = self.tasks.pop(tid)
        self.inflight -= 1
        self.inflight_bytes -= nbytes
        self.counts["lineas"] += 1
        self.counts["failed"] += 1
        pg = self.pages.get(idx)
        if pg is not None:
            now = clk()
            pg.results[ln_no] = LineaResult(
                pg.job[0],
                pg.job[1],
                ln_no,
                None,
                why,
                {},
                wid,
                0.0,
                0.0,
                0.0,
                nbytes=nbytes,
                t_start=now,
                t_end=now,
            )
            pg.done += 1

    def _check_workers(self) -> None:
        if self._closing:
            return
        with self.cv:
            for wid, p in list(self.procs.items()):
                if p.is_alive() or wid in self.bye:
                    continue
                self.counts["worker_deaths"] += 1
                tid = self._running.pop(wid, None)
                if tid is not None and tid in self.tasks:
                    self._fail_task(
                        tid,
                        wid,
                        f"the worker {wid} died (exit code {p.exitcode}) while reading this línea",
                    )
                self.ready_info.pop(wid, None)
                self._start_worker(wid)
                self._pump()
                self.cv.notify_all()

    def _check_prep(self) -> None:
        if self._closing:
            return
        with self.cv:
            for k, p in list(self.pprocs.items()):
                if not p.is_alive():
                    self.counts["prep_deaths"] += 1
                    self._start_prep(
                        k
                    )  # the page it held is lost: ``read_pages`` times it out below
                    self.cv.notify_all()

    # -------------------------------------------------------------------------------------------------------------- the flow (lock held)
    def _pump(self) -> None:
        """submit pages to the prep processes while fewer than ``max_open`` pages are open; hand líneas to the workers while the budget (count, bytes) allows"""
        if self._aborted:
            return
        while self.next_prep < len(self.jobs) and self.next_prep - self.next_yield < self.max_open:
            path, page = self.jobs[self.next_prep]
            self.pages[self.next_prep] = _Page((path, page))
            self.prep_in.put((self.next_prep, path, page))
            self.next_prep += 1
        self.counts["max_open_seen"] = max(
            self.counts["max_open_seen"], self.next_prep - self.next_yield
        )
        while self.heap:
            idx, ln_no, _, ln, seg, nbytes = self.heap[0]
            if self.inflight and (
                self.inflight >= self.max_inflight or self.inflight_bytes + nbytes > self.max_bytes
            ):
                break
            heapq.heappop(self.heap)
            self._tid += 1
            self.tasks[self._tid] = (idx, ln_no, nbytes)
            self.inflight += 1
            self.inflight_bytes += nbytes
            self.counts["max_inflight_seen"] = max(self.counts["max_inflight_seen"], self.inflight)
            self.counts["max_bytes_seen"] = max(self.counts["max_bytes_seen"], self.inflight_bytes)
            self.task_q.put((self._tid, ln, seg, clk()))

    # -------------------------------------------------------------------------------------------------------------- the API
    def read_pages(self, jobs, prep_timeout: float = 900.0):
        """``jobs``: ``[(pdf path, page from 1), ...]`` -> an iterator of ``PageResult`` in the order of ``jobs``. One run at a time."""
        self.start()
        jobs = [(str(p), int(n)) for p, n in jobs]
        with self.cv:
            if self.jobs and self.next_yield < len(self.jobs):
                raise RuntimeError(
                    "a run is still open: read its pages to the end (or close the pool) first"
                )
            self._reset_run(jobs)
            self._pump()
        for idx in range(len(jobs)):
            t_wait = clk()
            with self.cv:
                while True:
                    if self._aborted:
                        raise PoolAborted("the pool was aborted")
                    pg = self.pages[idx]
                    if pg.n is not None and pg.done >= pg.n:
                        break
                    if pg.n is None and clk() - t_wait > prep_timeout:
                        raise TimeoutError(
                            f"page {pg.job} was not prepared in {prep_timeout} s (a prep process died?)"
                        )
                    self.cv.wait(timeout=0.5)
                res = PageResult(
                    pg.job[0],
                    pg.job[1],
                    [pg.results[k] for k in sorted(pg.results)],
                    pg.error,
                    pg.prep_s,
                )
                if res.lineas:
                    res.t_first = min(r.t_start for r in res.lineas if r.t_start is not None)
                    res.t_last = max(r.t_end for r in res.lineas if r.t_end is not None)
                del self.pages[idx]
                self.next_yield = idx + 1
                self._pump()
            yield res

    def abort(self) -> None:
        self._aborted = True
        for p in list(self.procs.values()) + list(self.pprocs.values()):
            with contextlib.suppress(Exception):
                p.terminate()
        with self.cv:
            self.cv.notify_all()

    def pids(self) -> list[int]:
        return [p.pid for p in list(self.procs.values()) + list(self.pprocs.values()) if p.pid]

    def stats(self) -> dict:
        return {
            "workers": self.workers,
            "threads": self.threads,
            "startup_s": self.startup_s,
            "ready": self.ready_info,
            "peaks_mb": {w: {"alloc": a, "reserved": r} for w, (a, r) in self.peaks.items()},
            "bye": self.bye,
            **self.counts,
        }

    def close(self) -> None:
        if self._closing:
            return
        for _ in self.procs:
            self.task_q.put(None)
        t0 = clk()
        while (
            len(self.bye) < len(self.procs)
            and clk() - t0 < 15
            and not self._aborted
            and any(p.is_alive() for p in self.procs.values())
        ):
            time.sleep(0.1)
        self._closing = True
        for _ in self.pprocs:
            self.prep_in.put(None)
        for p in list(self.procs.values()) + list(self.pprocs.values()):
            p.join(timeout=5)
            if p.is_alive():
                p.terminate()
                p.join(timeout=5)
        for q in (self.task_q, self.res_q, self.prep_in, self.prep_out):
            with contextlib.suppress(Exception):
                q.cancel_join_thread()
                q.close()

    def __enter__(self) -> "Pool":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()
