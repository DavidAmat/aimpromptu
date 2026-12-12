"""The scenes of a granular split: every línea that holds a pasajes crop of the split, one pass of all the detectors (``Scene.read_cut``), the crop scenes and the index (``README.md`` section 2).

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.scene.run --split val [--max-lineas N] [--only-pdfs a,b] [--resume] [--out DIR]
    ... --workers 1 --pages-in-flight 3 --helpers 4      # líneas and pages in parallel (below)

Writes ``<out>/lineas-<split>/<línea>.json`` + ``.png``, ``<out>/crops-<split>/<crop id>.json`` and ``<out>/index-<split>.json``
(``{"lineas": [...], "crops": {crop id: {"linea", "box": the crop's box in línea pixels, "shift", "ncc"}}, "version", "written"}``). ``test`` and ``pval`` (``C.EXTRA_SPLITS``) are
accepted only with ``--crops-file`` (one crop id a line) and go through the write-once guard of ``full/once.py`` (a second run needs ``--again "<reason>"``); the driver ``full/run.py`` calls this.

``--workers 0`` (the default): one línea after the other in this process, ``--threads`` torch threads, everything in this process.
``--workers N`` (N >= 1): N worker processes, each owning a CUDA context (the card is shared with other jobs: one worker is 1.5 to 2.5 GB), each running ``--pages-in-flight`` pages at the same time
in threads, and ``--helpers`` CPU-only processes (no CUDA) per worker for what does not need the card: the Grupos decode (``find_grupo``, pure Python: most of the CPU time; run while the worker goes on with
the detectors that do not need it and with the other pages), the drawing of a page, and the crop scenes with every file written. The output is the same as one by one (the order of the index too). Processes of
the whole run: ``workers * (1 + helpers)`` with one torch / cv2 thread each, and the idle main process, which plans the pages and collects the results.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2

from . import assemble as A
from . import crop as C

LOG = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene")
GPU_TOTAL_MB = 4800  # what the whole run may hold on the card (torch allocations, shared by the workers: one Grupos pass 1.5 GB + the detectors of the other pages); the CUDA contexts come on top

_SC = None  # the Scene of this process (a worker's, or the main process's when ``--workers 0``)
_HELP = None  # the helpers of this process (None: everything runs here)


# ------------------------------------------------------------------------------------------------------------------------------ the helpers: CPU-only processes
def _init_helper():
    import torch

    torch.set_num_threads(1)
    cv2.setNumThreads(1)
    from ..det.grupos import predict  # noqa: F401  (imports and compiles once per process)


def _h_decode(m, img, gst, find):
    from .scene import decode_task

    t = time.process_time()
    return decode_task(m, img, gst, find), time.process_time() - t


def _draw(pdf, page, todo):
    """-> (lineas, seconds of drawing and cutting)"""
    from aitu_ocr.segment import load_page

    from ..det import lineas as L

    return L.cut_page(pdf, page, "page", only=set(todo), seg=load_page(pdf, page))


def _h_draw(pdf, page, todo):
    t = time.process_time()
    return _draw(pdf, page, todo), time.process_time() - t


def _post(job: dict) -> dict:
    """The files of one línea: its scene (unless it was read from disk) with the image, the checks, and the crop scenes of the crops that lie in it. -> the index entries and the problems."""
    from aitu_ocr.segment import load_page

    split, out = job["split"], Path(job["out"])
    ld, cd = out / f"lineas-{split}", out / f"crops-{split}"
    sc_, name, img = job["scene"], job["name"], job["img"]
    res = {"bad": None, "crops": {}, "problems": [], "skipped": []}
    if job["write"]:
        C.write_scene(sc_, ld / f"{name}.json", img)
    bad = A.check_scene(sc_)
    if bad:
        res["bad"] = (name, bad[:5])
    if job["crops"]:
        seg = load_page(job["pdf"], job["page"])
    for c in job["crops"]:
        try:
            al = C.align_crop(sc_, c, img, seg)
        except Exception as e:  # noqa
            res["skipped"].append((c, repr(e)))
            continue
        cs_ = C.cut_scene(sc_, c, al["shift"], al["size"], al["box_pt"], al["ncc"])
        bad = A.check_scene(cs_)
        if bad:
            res["problems"].append((c, bad[:5]))
        C.write_scene(cs_, cd / f"{c}.json")
        dx, dy = al["shift"]
        res["crops"][c] = {"linea": name, "box": [dx, dy, dx + al["size"][0], dy + al["size"][1]], "shift": [dx, dy], "ncc": round(al["ncc"], 4)}
    return res


def _h_post(job):
    t = time.process_time()
    return _post(job), time.process_time() - t


class _Pending:
    def __init__(self, fut, owner, kind):
        self.fut, self.owner, self.kind = fut, owner, kind

    def result(self):
        r, dt = self.fut.result()
        self.owner.cpu_s[self.kind] += dt
        return r


class Helpers:
    """``n`` CPU-only processes for the Grupos decode, the drawing of a page and the files of a línea; ``cpu_s``: the CPU seconds they used, by kind"""

    def __init__(self, n: int):
        import multiprocessing as mp
        from concurrent.futures import ProcessPoolExecutor

        self.cpu_s = Counter()
        self.pool = ProcessPoolExecutor(max_workers=n, mp_context=mp.get_context("spawn"), initializer=_init_helper)
        list(self.pool.map(int, ["0"] * n))  # start them: the imports run in the initializer

    def submit(self, kind, fn, *args):
        return _Pending(self.pool.submit(fn, *args), self, kind)

    def submit_decode(self, m, img, gst, find):
        return self.submit("decode", _h_decode, m, img, gst, find)

    def close(self):
        self.pool.shutdown()


class _DecodeSide:
    """the ``decoder`` of a ``Scene``: its Grupos decodes go to the helpers"""

    def __init__(self, h):
        self.h = h

    def submit(self, m, img, gst, find):
        return self.h.submit_decode(m, img, gst, find)


# ------------------------------------------------------------------------------------------------------------------------------ one worker
def _init_worker(device, threads, lock, gpu_bytes, share, release=False, helpers=None):
    global _SC, _HELP
    import torch

    torch.set_num_threads(threads)
    cv2.setNumThreads(1)
    from .scene import Scene

    _HELP = helpers
    _SC = Scene(device, threads, share_enlarged=share, gpu_bytes=gpu_bytes, big_lock=lock, release_gpu=release, decoder=_DecodeSide(helpers) if helpers else None)


def _read(sc, ln, seg, tries: int = 6):
    """``Scene.read_cut``; the card is shared with other jobs: when it is full the pass is tried again after a pause (the same input, the same output)"""
    for k in range(tries):
        try:
            return sc.read_cut(ln, seg)
        except Exception as e:  # noqa
            if "out of memory" not in str(e).lower() or k == tries - 1:
                raise
            if sc.device == "cuda":
                sc.torch.cuda.empty_cache()
            time.sleep(5 * (k + 1))


def _do_page(task: dict) -> dict:
    """One page: draw it, one pass of the detectors per línea, the files and the crop scenes. -> the entries of the index, the timing and the problems (all small)."""
    from aitu_ocr.segment import load_page

    sc, H = _SC, _HELP
    split, out, resume = task["split"], Path(task["out"]), task["resume"]
    ld = out / f"lineas-{split}"
    pdf, page, cs, want = task["pdf"], task["page"], task["crops"], task["want"]
    t_begin = time.time()
    res = {"pdf": pdf, "page": page, "lineas": [], "crops": {}, "problems": [], "skipped": [], "timing": Counter(), "n_bad": 0, "n_read": 0}
    seg = load_page(pdf, page)
    lineas, t_draw = H.submit("draw", _h_draw, pdf, page, task["todo"]).result() if H else _draw(pdf, page, task["todo"])
    res["timing"]["draw_page"] = t_draw
    posts = []
    for ln in lineas:
        jp = ld / f"{ln.name}.json"
        sc_ = None
        if resume and jp.is_file() and (ld / f"{ln.name}.png").is_file():
            sc_ = json.loads(jp.read_text())
            if sc_.get("version") != A.VERSION:
                sc_ = None
        wrote = sc_ is None
        if sc_ is None:
            try:
                sc_ = _read(sc, ln, seg)
            except Exception as e:  # noqa
                res["skipped"].append((ln.name, repr(e)))
                print(f"  {ln.name}: FAILED {e!r}", file=sys.stderr, flush=True)
                continue
            sc_["timing"]["draw"] = round(t_draw / max(1, len(lineas)), 3)
            res["n_read"] += 1
            for k, v in sc_["timing"].items():
                res["timing"][k] += v
        job = {"split": split, "out": str(out), "scene": sc_, "name": ln.name, "img": ln.img, "write": wrote, "pdf": pdf, "page": page, "crops": [c for c in cs if want[c] == ln.linea]}
        posts.append((H.submit("post", _h_post, job) if H else None, job))
        res["lineas"].append(ln.name)
    for fut, job in posts:
        r = fut.result() if fut else _post(job)
        if r["bad"]:
            res["n_bad"] += 1
            res["problems"].append(r["bad"])
        res["crops"].update(r["crops"])
        res["problems"] += r["problems"]
        res["skipped"] += r["skipped"]
    res["timing"] = dict(res["timing"])
    res["pid"] = os.getpid()
    res["t_begin"], res["t_end"] = t_begin, time.time()
    return res


def _worker_main(wid, tasks, results, lock, cfg):
    """One GPU worker process: a Scene, ``cfg["pages"]`` threads that take pages from ``tasks`` until the sentinel, ``cfg["helpers"]`` helper processes. Puts ("ready", wid) when it is loaded, ("page", i, result) per
    page, ("failed", i, text) for a page that failed, ("done", wid, totals) at the end."""
    import threading

    helpers = Helpers(cfg["helpers"]) if cfg["helpers"] > 0 else None
    _init_worker(cfg["device"], 1, lock, cfg["gpu_bytes"], cfg["share"], True, helpers)
    results.put(("ready", wid))

    def loop():
        while True:
            t = tasks.get()
            if t is None:
                return
            i, task = t
            try:
                results.put(("page", i, _do_page(task)))
            except Exception as e:  # noqa
                results.put(("failed", i, repr(e)))

    ths = [threading.Thread(target=loop) for _ in range(cfg["pages"])]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    if helpers:
        helpers.close()
    results.put(("done", wid, {"cpu_s": time.process_time(), **{f"helper_{k}_cpu_s": v for k, v in (helpers.cpu_s if helpers else {}).items()}, **_SC.stats}))


def _get(q, procs, timeout: float = 30.0):
    """the next message of a queue; a worker that died is an error, not a wait for ever"""
    import queue

    while True:
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            if not any(p.is_alive() for p in procs):
                raise RuntimeError("every worker is gone")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", default=str(C.ROOT))
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--threads", type=int, default=3, help="torch threads of the main process (--workers 0); a worker has one")
    ap.add_argument("--workers", type=int, default=0, help="GPU worker processes; 0: one línea after the other in this process")
    ap.add_argument("--pages-in-flight", type=int, default=3, help="pages a worker reads at the same time (threads: they wait for each other's Grupos decodes)")
    ap.add_argument("--helpers", type=int, default=4, help="CPU-only helper processes of each worker (Grupos decode, drawing, files); 0: all in the worker")
    ap.add_argument("--worker-gpu-mb", type=int, default=0, help="what a worker may hold on the card (torch allocations; one Grupos pass on the enlarged línea needs 1.5 GB): default min(3200, 4800 / workers)")
    ap.add_argument("--no-share-enlarged", action="store_true", help="Figuras' more_heads reads the enlarged image by itself, in pieces (the old way)")
    ap.add_argument("--only-pdfs", default="")
    ap.add_argument("--max-lineas", type=int, default=0)
    ap.add_argument("--crops-file", default="", help="the crops to write, one id a line (default: the crops of the granular split); needed for test and pval")
    ap.add_argument("--again", default="", help="the reason, to run a write-once step (test, pval) a second time")
    ap.add_argument("--resume", action="store_true", help="keep the líneas already written by this version of the code (their crops are cut again)")
    a = ap.parse_args(argv)
    if a.split not in C.SPLITS and not (a.split in C.EXTRA_SPLITS and a.crops_file):
        print(f"refused: split {a.split!r} (val and train; test and pval only with --crops-file, from the driver of 3B.3.5)", file=sys.stderr)
        return 2
    if a.split in C.EXTRA_SPLITS:
        from ..full import once

        try:
            once.claim(once.SPLIT_SET[a.split], "scene", a.again)
        except once.OnceRefused as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
    from aitu_ocr.segment import load_page

    from ..det.lineas_measure import find_linea
    from ..det.silencios import known as K

    out = Path(a.out)
    (out / f"lineas-{a.split}").mkdir(parents=True, exist_ok=True)
    (out / f"crops-{a.split}").mkdir(parents=True, exist_ok=True)
    rows = C.crop_rows()
    pdfs = tuple(x for x in a.only_pdfs.split(",") if x)
    if a.crops_file:
        listed = [x.strip() for x in Path(a.crops_file).read_text().splitlines() if x.strip()]
    else:
        listed = K.crops_of(a.split)
    crops = [c for c in listed if not pdfs or c.split("__p0")[0] in pdfs]
    by_page = defaultdict(list)
    for c in crops:
        by_page[(rows[c]["pdf"], rows[c]["page"])].append(c)
    print(f"{a.split}: {len(crops)} crops, {len(by_page)} pages", flush=True)
    problems, skipped = [], []
    # the plan: one task per page (the segmenter's page is read here, a few ms)
    tasks, n_plan = [], 0
    for (pdf, page), cs in sorted(by_page.items()):
        if a.max_lineas and n_plan >= a.max_lineas:
            break
        try:
            seg = load_page(pdf, page)
        except Exception as e:  # noqa
            skipped += [(c, repr(e)) for c in cs]
            continue
        want = {c: find_linea(seg, rows[c]["box_pt"], rows[c]["linea"]) for c in cs}
        todo = {v for v in want.values() if v is not None}
        if a.max_lineas:
            todo = set(sorted(todo)[: max(0, a.max_lineas - n_plan)])
        n_plan += len(todo)
        tasks.append({"split": a.split, "out": str(out), "resume": a.resume, "pdf": pdf, "page": page, "crops": cs, "want": want, "todo": sorted(todo)})
    index = {"lineas": [], "crops": {}, "version": A.VERSION, "written": None}
    t_all = Counter()
    n_lin = n_bad = n_read = 0
    totals = Counter()  # the sums of what every worker reports at its end: CPU seconds of the workers and of their helpers, seconds in the Grupos passes, seconds waiting for the lock
    results: dict = {}
    t_start = time.perf_counter()

    def save_index():
        index["lineas"], index["crops"] = [], {}
        for i in range(len(tasks)):  # the order of the pages, whatever the order they finished in
            r = results.get(i)
            if r:
                index["lineas"] += r["lineas"]
                index["crops"].update(r["crops"])
        index["written"] = time.strftime("%Y-%m-%d %H:%M:%S")
        (out / f"index-{a.split}.json").write_text(json.dumps(index))

    def take(i, r):
        nonlocal n_lin, n_bad, n_read
        results[i] = r
        n_lin += len(r["lineas"])
        n_bad += r["n_bad"]
        n_read += r["n_read"]
        problems.extend(r["problems"])
        skipped.extend(r["skipped"])
        for k, v in r["timing"].items():
            t_all[k] += v
        el = time.perf_counter() - t_start
        print(f"{r['pdf']} p{r['page']}: {len(r['lineas'])} líneas  [{n_lin} líneas, {sum(len(x['crops']) for x in results.values())} crops, {el:.0f}s, {el / max(1, n_lin):.2f} s/línea]", flush=True)
        if len(results) % 10 == 0:
            save_index()

    if a.workers > 0:
        import multiprocessing as mp

        for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
            os.environ[k] = "1"
        os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")  # the pages of the threads share the allocator: less fragmentation, less memory held
        ctx = mp.get_context("spawn")
        lock = ctx.Lock() if a.device == "cuda" else None
        tq, rq = ctx.Queue(), ctx.Queue()
        cfg = {"device": a.device, "gpu_bytes": (a.worker_gpu_mb or min(3200, GPU_TOTAL_MB // a.workers)) * 2**20, "share": not a.no_share_enlarged, "pages": a.pages_in_flight, "helpers": a.helpers}
        procs = [ctx.Process(target=_worker_main, args=(w, tq, rq, lock, cfg)) for w in range(a.workers)]
        for p in procs:
            p.start()
        ready = 0
        while ready < a.workers:  # the networks are loaded in parallel; the pages are handed out when every worker is ready
            ready += _get(rq, procs)[0] == "ready"
        for i, t in enumerate(tasks):
            tq.put((i, t))
        for _ in range(a.workers * a.pages_in_flight):
            tq.put(None)
        t_start = time.perf_counter()
        n_workers_done = 0
        while n_workers_done < a.workers:
            msg = _get(rq, procs)
            if msg[0] == "page":
                take(msg[1], msg[2])
            elif msg[0] == "failed":
                i = msg[1]
                skipped.append((f"{tasks[i]['pdf']} p{tasks[i]['page']}", msg[2]))
                print(f"  {tasks[i]['pdf']} p{tasks[i]['page']}: FAILED {msg[2]}", file=sys.stderr, flush=True)
            elif msg[0] == "done":
                n_workers_done += 1
                totals.update(msg[2])
        for p in procs:
            p.join()
    else:
        _init_worker(a.device, a.threads, None, 4 * 1024**3, not a.no_share_enlarged)
        t_start = time.perf_counter()
        for i, t in enumerate(tasks):
            take(i, _do_page(t))
        totals["cpu_s"] = time.process_time()
    save_index()
    n_new = max(1, n_read)
    wall = time.perf_counter() - t_start
    if results:  # without the loading of the networks: from the first page taken to the last one finished
        wall = max(r["t_end"] for r in results.values()) - min(r["t_begin"] for r in results.values())
    print(f"\n{n_lin} líneas ({n_read} read now), {len(index['crops'])} crops of {len(crops)}; {len(skipped)} skipped; scenes with problems: {n_bad}; {wall:.0f}s")
    print("seconds per línea (this run, summed over the steps of every línea; the steps wait for each other when pages run in parallel):", {k: round(v / n_new, 3) for k, v in t_all.items()})
    helpers_cpu = sum(v for k, v in totals.items() if k.startswith("helper_"))
    print(f"wall {wall / n_new:.3f} s per línea ({n_new / max(wall, 1e-9):.2f} líneas a second); workers {a.workers} x {a.pages_in_flight} pages x {a.helpers} helpers")
    if a.workers:
        cpu = totals["cpu_s"] + helpers_cpu
        print(f"CPU: {cpu / n_new:.2f} s per línea = {cpu / max(wall, 1e-9):.1f} cores busy on average (workers {totals['cpu_s'] / n_new:.2f}, helpers {helpers_cpu / n_new:.2f}: "
              f"{', '.join(f'{k[7:-6]} {v / n_new:.2f}' for k, v in sorted(totals.items()) if k.startswith('helper_'))}); GPU: the Grupos network passes {totals['gpu_s'] / n_new:.3f} s per línea = "
              f"{100 * totals['gpu_s'] / max(wall, 1e-9):.0f} % of the wall (the card is shared with other jobs); waiting for the lock {totals['lock_wait_s'] / n_new:.3f} s per línea")
    for x in problems[:10]:
        print("  problem", x)
    for x in skipped[:10]:
        print("  skipped", x)
    ncc = [v["ncc"] for v in index["crops"].values()]
    if ncc:
        print(f"alignment ncc: min {min(ncc):.3f}, below 0.9: {sum(1 for v in ncc if v < 0.9)}")
    if a.workers == 0 and a.device == "cuda":
        import torch

        torch.cuda.empty_cache()
    return 0


if __name__ == "__main__":
    sys.exit(main())
