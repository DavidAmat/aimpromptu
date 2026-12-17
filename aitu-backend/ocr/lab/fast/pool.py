"""The 09 reader pool in the lab (Phase 2, task 2.1): the command line and the lab's own page cutter and reader.

The pool itself (N long-lived worker processes, each with one scene-9 ``Chain`` loaded once, the queues, the OOM retry, the big lock) is run-time code and
lives in ``src/aitu_backend/pdf_piece/pool.py`` (the app uses it, 2.7); this module imports it (the lab runs with ``PYTHONPATH=ocr:src``) and names the
lab's chain, page cutter and reader by default (``lab.granular...``, ``aitu_ocr...``). The reading is the one of today; only who reads which línea and
when changes. Same names as before: ``Pool``, ``PageResult``, ``LineaResult``, ``PoolAborted``, ``parse_cores``, ``is_oom``.

    cd aitu-backend && OMP_NUM_THREADS=1 PYTHONPATH=ocr:src .venv/bin/python -m lab.fast.pool \\
        --pages ../context/implementations/09-ocr-fast/09-speed-bench.json --device cuda --workers 4 --threads 1 --cores 16-25 --out DIR [--second-pass]

    with Pool(workers=4, threads=1, device="cuda", cores="16-25") as pool:          # starts the processes, waits until every chain is loaded (``pool.startup_s``)
        for page in pool.read_pages([("/x/a.pdf", 9), ("/x/a.pdf", 10)]):       # PageResult in reading order; the pages are read ahead, the pages given are one run
            for ln in page.lineas:                                             # LineaResult in línea order: ann (text | None), error, info, worker, seconds ...
                ...
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from aitu_backend.pdf_piece import pool as _app_pool
from aitu_backend.pdf_piece.pool import LineaResult, PageResult, PoolAborted, clk, is_oom, parse_cores  # noqa: F401 - the names the lab's tests and scripts use

HOT_C = 95.0

DEFAULT_CHAIN = "lab.granular.scene9.linea:Chain"
DEFAULT_PREP = "lab.fast.pool:lab_prep"
DEFAULT_READ = "lab.fast.pool:lab_read"


# ------------------------------------------------------------------------------------------------------------------------------ the lab's page cutter and reader (what the profiler does)


def lab_prep(path: str, page: int):
    """segmentation (live, the app's way) and the cut of the líneas -> (seg, [(linea number, Linea, bytes of its image)])"""
    from aitu_ocr.segment import segment_page

    from lab.granular.scene9 import linea as L

    seg = segment_page(path, page)
    return seg, [(ln.linea, ln, int(ln.img.nbytes)) for ln in L.cut_lineas(path, page, seg)]


def lab_read(chain, ln, seg):
    """one línea: the scene-9 scene, the reading, the annotation text -> (text, info)"""
    from aitu_ocr.annotation import write

    from lab.granular.scene9 import linea as L

    scene, info = chain.scene(ln, seg)
    ann, _ = L.read_linea(scene)
    return write(ann), info


class Pool(_app_pool.Pool):
    """the app's pool with the lab's chain, page cutter and reader as defaults"""

    def __init__(self, workers: int = 2, threads: int = 1, device: str = "cuda", cores=None, chain: str = DEFAULT_CHAIN, prep: str = DEFAULT_PREP, read: str = DEFAULT_READ, **kw):
        super().__init__(workers, threads, device, cores, chain=chain, prep=prep, read=read, **kw)


# ------------------------------------------------------------------------------------------------------------------------------ the CLI: a run with the profiler's outputs




def _package_file() -> str | None:
    for d in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        try:
            if (d / "name").read_text().strip() == "coretemp" and (d / "temp1_label").read_text().strip() == "Package id 0":
                return str(d / "temp1_input")
        except OSError:
            continue
    return None


def _core_temps() -> tuple[float, float] | None:
    """(hottest efficiency core 16-31, hottest performance core 0-15) in C, from the kernel's per-core files; None when they cannot be read"""
    try:
        d = Path(_package_file()).parent
        e = p = 0.0
        for lab in d.glob("temp*_label"):
            name = lab.read_text().strip()
            if not name.startswith("Core "):
                continue
            t = int((d / lab.name.replace("_label", "_input")).read_text()) / 1000.0
            if int(name.split()[1]) >= 32:
                e = max(e, t)
            else:
                p = max(p, t)
        return e, p
    except (OSError, ValueError, TypeError):
        return None


_prev_stat: dict[int, tuple[int, int]] = {}


def _cpu_busy() -> tuple[float, float]:
    """(% busy of the logical cpus 0-15, of 16-31) since the last call, from /proc/stat: what else uses the performance cores while the pool runs on 16-31"""
    out = {"p": [0, 0], "e": [0, 0]}
    try:
        for line in Path("/proc/stat").read_text().splitlines():
            if not line.startswith("cpu") or line.startswith("cpu "):
                continue
            n = int(line.split()[0][3:])
            v = [int(x) for x in line.split()[1:]]
            tot, idle = sum(v[:8]), v[3] + v[4]
            pt, pi = _prev_stat.get(n, (tot, idle))
            _prev_stat[n] = (tot, idle)
            k = "p" if n < 16 else "e" if n < 32 else None
            if k:
                out[k][0] += tot - pt
                out[k][1] += (tot - pt) - (idle - pi)
    except (OSError, ValueError):
        return -1.0, -1.0
    return tuple(round(100.0 * o[1] / o[0], 0) if o[0] else 0.0 for o in (out["p"], out["e"]))  # type: ignore[return-value]


def _sensors_temp() -> float | None:
    """the CPU package temperature in C: the kernel's file (microseconds to read), else the ``sensors`` command"""
    try:
        f = _package_file()
        if f:
            return int(Path(f).read_text()) / 1000.0
    except (OSError, ValueError):
        pass
    try:
        out = subprocess.run(["sensors"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"Package id 0:\s*\+?([\d.]+)", out)
        return float(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


def _nvsmi(args: list[str]) -> list[list[str]]:
    try:
        out = subprocess.run(["nvidia-smi", *args, "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20).stdout
    except Exception:  # noqa: BLE001
        return []
    return [[x.strip() for x in line.split(",")] for line in out.strip().splitlines() if line.strip()]


class Monitor(threading.Thread):
    """samples the CPU package temperature every ``temp_s`` (2 s; each sample is logged to ``log`` when given) and, in a second thread, the GPU memory every
    ``gpu_s`` (the total used, and the part of the pool's processes). ONE sample above ``HOT_C`` calls ``on_hot`` (the hard safety limit: no average, no second chance)."""

    def __init__(self, pids_fn, on_hot, temp_s: float = 2.0, gpu_s: float = 2.0, log: str | Path | None = None):
        super().__init__(daemon=True)
        self.pids_fn, self.on_hot, self.temp_s, self.gpu_s = pids_fn, on_hot, temp_s, gpu_s
        self.stop = threading.Event()
        self.temps: list[tuple[float, float]] = []
        self.gpu: list[tuple[float, float, float]] = []  # (t, total MB, pool MB)
        self.hot = False
        self.hot_c: float | None = None
        self.log = Path(log) if log else None
        self._gpu_thread = threading.Thread(target=self._gpu_loop, daemon=True)

    def start(self) -> None:
        super().start()
        self._gpu_thread.start()

    def run(self) -> None:
        f = self.log.open("a") if self.log else None
        try:
            while not self.stop.is_set():
                t0 = clk()
                t = _sensors_temp()
                if t is not None:
                    self.temps.append((t0, t))
                    ec = _core_temps()
                    pb, eb = _cpu_busy()
                    if f:
                        f.write(f"{time.time():.1f},{t0:.1f},{t},{ec[0] if ec else ''},{ec[1] if ec else ''},{os.getloadavg()[0]:.1f},{pb:.0f},{eb:.0f}\n")
                        f.flush()
                    if t > HOT_C and not self.hot:
                        self.hot, self.hot_c = True, t
                        print(f"STOP: CPU package at {t} C", file=sys.stderr, flush=True)
                        self.on_hot()
                self.stop.wait(max(0.0, self.temp_s - (clk() - t0)))
        finally:
            if f:
                f.close()

    def _gpu_loop(self) -> None:
        while not self.stop.is_set():
            now = clk()
            tot = _nvsmi(["--query-gpu=memory.used"])
            apps = _nvsmi(["--query-compute-apps=pid,used_memory"])
            mine = set(self.pids_fn())
            pool_mb = sum(float(a[1]) for a in apps if len(a) > 1 and a[0].isdigit() and int(a[0]) in mine and a[1].replace(".", "").isdigit())
            if tot:
                self.gpu.append((now, float(tot[0][0]), pool_mb))
            self.stop.wait(self.gpu_s)


def _f(x, nd=2):
    return "-" if x is None else f"{x:.{nd}f}"


def render_md(s: dict, title: str) -> str:
    L = [f"# {title}", ""]
    L.append(f"- device {s['device']}, workers {s['workers']} x threads {s['threads']}, cores {s['cores']}, prep processes {s['prep_workers']}; max_inflight {s['max_inflight']}, max_bytes {s['max_bytes_mb']:.0f} MB, "
            f"max_open_pages {s['max_open_pages']}")
    L.append(f"- {s['pages']} pages, {s['lineas']} líneas ({s['lineas_failed']} failed); startup (processes + chains + warm-up) {s['startup_s']:.1f} s apart")
    L.append(f"- **wall {s['wall_s']:.1f} s = {s['page_time_s']:.2f} s a page = {s['s_per_linea']:.2f} s a línea** (PDF to annotations, startup apart; second pass apart)")
    L.append(f"- busy cores (sum of process CPU in the chains / wall) {s['busy_cores']:.1f}; worker occupation {100 * s['occupation']:.0f} %; mean queue wait {s['mean_wait_s']:.2f} s")
    L.append(f"- big_lock {s['big_lock']} (gpu slots {s.get('gpu_slots', 1)}), empty_cache {s['empty_cache']}; Grupos passes in the lock {s['grupos_gpu_s']:.0f} s (all workers), waiting for it {s['lock_wait_s']:.0f} s (all workers)")
    L.append(f"- OOM: {s['oom']} first tries ran out of memory, {s['retried']} retried at {s['oom_factor']}x the cap, {s['retry_failed']} still failed; worker deaths {s['worker_deaths']}")
    L.append(f"- GPU memory (nvidia-smi): peak of the whole card {_f(s['gpu_total_peak_mb'], 0)} MB (before start {_f(s['gpu_before_mb'], 0)}), peak of the pool's processes {_f(s['gpu_pool_peak_mb'], 0)} MB; "
            f"torch peak per worker: allocated max {_f(s['worker_peak_alloc_mb'], 0)} MB, reserved max {_f(s['worker_peak_reserved_mb'], 0)} MB")
    L.append(f"- CPU package: start {_f(s['temp_start_c'], 0)} C, max {_f(s['temp_max_c'], 0)} C" + (", **stopped: hot**" if s["stopped_hot"] else ""))
    if s.get("second_pass"):
        L.append(f"- second pass (apart): {s['second_pass']['s']:.1f} s over {s['second_pass']['anns']} annotations, {s['second_pass']['problems']} problems")
    L += ["", "## Pages", "", "| pdf | page | s (first línea start -> last done) | prep s | líneas | failed |", "|---|---:|---:|---:|---:|---:|"]
    for p in s["pages_rows"]:
        L.append(f"| {p['pdf']} | {p['page']} | {p['seconds']:.2f} | {p['prep_s']:.2f} | {p['lineas']} | {p['failed']} |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pages", required=True, help='a bench JSON or "pdf:9-11,14;pdf2:1" (as lab.fast.profile)')
    ap.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--cores", default="", help='e.g. "16-25": the process is pinned to them; worker i gets cores[i*threads:(i+1)*threads]')
    ap.add_argument("--prep-workers", type=int, default=2)
    ap.add_argument("--max-inflight", type=int, default=0)
    ap.add_argument("--max-mb", type=int, default=256)
    ap.add_argument("--max-open-pages", type=int, default=0)
    ap.add_argument("--oom-factor", type=float, default=3.0)
    ap.add_argument("--no-empty-cache", action="store_true", help="do not call torch.cuda.empty_cache() after every línea (the default does: a smaller footprint per worker)")
    ap.add_argument("--no-big-lock", action="store_true", help="do not serialise the Grupos network passes over the workers (the default does, with --gpu-slots at a time, their memory given back after each: a smaller footprint per worker; 8 workers without it fill a 24 GB card)")
    ap.add_argument("--gpu-slots", type=int, default=1, help="how many Grupos network passes may run on the card at once over all the workers (1: a lock)")
    ap.add_argument("--stagger", type=float, default=0.0, help="seconds between the starts of two workers (they load and compile one after the other)")
    ap.add_argument("--ramp", type=float, default=0.0, help="seconds between one more línea in flight at the start of the run (0: all at once)")
    ap.add_argument("--spread", type=int, default=0, help="cores per cluster (4 on the E-cores 16-31): the workers take one core per cluster in turn instead of the next core")
    ap.add_argument("--early", action="store_true", help="read as soon as the first worker is loaded, the others start meanwhile (the app does)")
    ap.add_argument("--no-pin", action="store_true")
    ap.add_argument("--no-warmup", action="store_true")
    ap.add_argument("--second-pass", action="store_true")
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="")
    a = ap.parse_args(argv)

    from .profile import ann_name, cpu_temp, parse_pages, second_pass_of

    out = Path(a.out)
    (out / "anns").mkdir(parents=True, exist_ok=True)
    jobs = parse_pages(a.pages)
    cores = parse_cores(a.cores)
    if cores:
        os.sched_setaffinity(0, set(cores))
    pairs = [(j.pdf, j.page) for j in jobs]
    warm = None if a.no_warmup else (jobs[0].pdf, jobs[0].page)
    gpu_before = None
    if a.device == "cuda":
        t = _nvsmi(["--query-gpu=memory.used"])
        gpu_before = float(t[0][0]) if t else None
    temp_start = cpu_temp()
    pool = Pool(a.workers, a.threads, a.device, cores, warmup=warm, prep_workers=a.prep_workers, max_inflight=a.max_inflight or None, max_bytes=a.max_mb * 2**20,
                max_open_pages=a.max_open_pages or None, oom_factor=a.oom_factor, empty_cache=not a.no_empty_cache, pin=not a.no_pin, big_lock=not a.no_big_lock, gpu_slots=a.gpu_slots,
                stagger_s=a.stagger, ramp_s=a.ramp, spread=a.spread, wait_all=not a.early)
    mon = Monitor(pool.pids, pool.abort, log=out / "temps.csv")
    mon.start()
    try:
        pool.start()
    except (PoolAborted, RuntimeError) as exc:
        if not mon.hot:
            raise
        print(f"stopped while the workers loaded: {exc}", flush=True)
        mon.stop.set()
        pool.close()
        (out / "summary.json").write_text(json.dumps({"stopped_hot": True, "hot_c": mon.hot_c, "phase": "startup", "argv": sys.argv[1:], "temps": mon.temps}))
        return 3
    startup = pool.startup_s
    print(f"pool up: {a.workers} workers x {a.threads} threads in {startup:.1f} s", flush=True)
    lineas_rows, pages_rows, names, anns_by_pdf = [], [], {}, {}
    t_wall = clk()
    stopped = False
    done_pages = 0
    try:
        for pr, job in zip(pool.read_pages(pairs), jobs):
            done_pages += 1
            for r in pr.lineas:
                if r.ann is not None:
                    (out / "anns" / ann_name(job, r.linea, names)).write_text(r.ann)
                lineas_rows.append({"pdf": job.rel, "page": job.page, "linea": r.linea, "worker": r.worker, "seconds": r.seconds, "wait_s": r.wait_s, "cpu_s": r.cpu_s, "oom": r.oom,
                                    "retried": r.retried, "oom_again": r.oom_again, "ok": r.ok, "error": r.error, "info": r.info, "bytes": r.nbytes})
            pages_rows.append({"pdf": job.rel, "page": job.page, "seconds": pr.seconds, "prep_s": pr.prep_s, "lineas": len(pr.lineas), "failed": sum(1 for r in pr.lineas if not r.ok), "error": pr.error,
                               "t_end": pr.t_last})
            anns_by_pdf.setdefault(job.pdf, []).extend(r.ann for r in pr.lineas if r.ann is not None)
            if done_pages % 5 == 0:
                print(f"  {done_pages}/{len(jobs)} pages, {clk() - t_wall:.0f} s", flush=True)
    except PoolAborted:
        stopped = True
    wall = clk() - t_wall
    mon.stop.set()
    st = pool.stats()
    sp = None
    if a.second_pass and not stopped:
        t0 = clk()
        n = problems = 0
        for anns in anns_by_pdf.values():
            r = second_pass_of(anns)
            n += r["anns"]
            problems += r["problems"]
        sp = {"s": clk() - t0, "anns": n, "problems": problems}
    pool.close()
    temps = [t for _, t in mon.temps]
    gtot = [t for _, t, _ in mon.gpu]
    gpool = [p for _, _, p in mon.gpu]
    nlin = len(lineas_rows)
    sum_s = sum(r["seconds"] for r in lineas_rows)
    s = {
        "device": a.device, "workers": a.workers, "threads": a.threads, "cores": a.cores or "all", "prep_workers": a.prep_workers, "max_inflight": pool.max_inflight, "max_bytes_mb": pool.max_bytes / 2**20,
        "max_open_pages": pool.max_open, "pages": len(pages_rows), "lineas": nlin, "lineas_failed": sum(1 for r in lineas_rows if not r["ok"]), "wall_s": wall, "page_time_s": wall / max(1, len(pages_rows)),
        "s_per_linea": wall / max(1, nlin), "startup_s": startup, "busy_cores": sum(r["cpu_s"] for r in lineas_rows) / wall if wall else 0.0, "occupation": sum_s / (wall * a.workers) if wall else 0.0,
        "mean_wait_s": sum(r["wait_s"] for r in lineas_rows) / max(1, nlin), "oom": st["oom"], "retried": st["retried"], "retry_failed": st["retry_failed"], "oom_factor": a.oom_factor,
        "worker_deaths": st["worker_deaths"], "big_lock": pool.big_lock is not None, "gpu_slots": pool.gpu_slots, "empty_cache": not a.no_empty_cache, "lock_wait_s": sum(b.get("scene_stats", {}).get("lock_wait_s", 0.0) for b in st["bye"].values()),
        "grupos_gpu_s": sum(b.get("scene_stats", {}).get("gpu_s", 0.0) for b in st["bye"].values()), "gpu_before_mb": gpu_before, "gpu_total_peak_mb": max(gtot) if gtot else None, "gpu_pool_peak_mb": max(gpool) if gpool else None,
        "worker_peak_alloc_mb": max((v["alloc"] for v in st["peaks_mb"].values()), default=None), "worker_peak_reserved_mb": max((v["reserved"] for v in st["peaks_mb"].values()), default=None),
        "temp_start_c": temp_start, "temp_max_c": max(temps) if temps else None, "stopped_hot": mon.hot or stopped, "hot_c": mon.hot_c, "stagger": a.stagger, "ramp": a.ramp, "spread": a.spread, "second_pass": sp, "pool": {k: v for k, v in st.items() if k != "bye"},
        "pages_rows": pages_rows, "argv": sys.argv[1:], "date": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (out / "lineas.jsonl").write_text("".join(json.dumps(r) + "\n" for r in lineas_rows))
    (out / "pages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in pages_rows))
    (out / "temps.json").write_text(json.dumps({"temps": mon.temps, "gpu": mon.gpu}))
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    (out / "summary.md").write_text(render_md(s, a.title or f"Pool run ({a.workers} workers x {a.threads} threads, {a.device})"))
    print((out / "summary.md").read_text()[:2500])
    return 3 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
