"""The 09 profiler (Phase 1, task 1.2): read pages of PDFs with today's scene-9 chain and say where the time goes. It does not change the reading.

    cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src taskset -c 20-25 .venv/bin/python -m lab.fast.profile \\
        --pages "Chopin/archive/chopin_op2_variations.pdf:9-11" --device cuda --threads 4 --out /mnt/ssd2/aimpromptu/ocr/fast/profile/op2

``--pages``   a bench JSON (``{"root": dir, "pages": [{"pdf": relative path, "page": n}, ...]}``) or ``"pdf:page,page;pdf:9-11"``
              (a pdf path is absolute, or relative to ``PARTITURAS`` first, then to the current directory)
``--device``  cuda | cpu;  ``--threads`` torch threads (the CPU decoders and the nets on the CPU)
``--out``     the output folder: ``lineas.jsonl``, ``pages.jsonl``, ``summary.json``, ``summary.md``, ``anns/<pdf stem>__p<NNNN>__l<N>.ann``
``--light``   stage wall times only: no hooks, no ``torch.cuda.synchronize`` (shows the profiler's own cost against the full mode)
``--plain``   no profiler at all: the loop of ``aitu_backend/ocr/reader.py`` (the page loop), the annotations and the page seconds only
              (what the "does not change the reading" proof compares with)
``--cold``    every PDF of the page list is read in a FRESH Python process (one subprocess per set of consecutive pages of a PDF),
              imports and weights load inside; its page time is the whole process wall divided by the pages. Warm (default): the ``Chain`` is
              built once, the first page is read once more as a warm-up (not counted), then the pages
``--second-pass``   time ``second_pass`` over the annotations of each PDF (reading order); ``--write-piece`` the pure part of
                    ``pdf_piece.piece.write`` (events, ``printed.reapply``, ``f1.write``, ``sound.synthesize``), without the database

Page time (the plan's word) = wall from the PDF to the annotations of every línea of the pages, divided by the pages. The second pass and the
writing are apart. Spans, hooks and what is measured: ``timers.py``.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

PARTITURAS = Path("/mnt/ssd2/aimpromptu/ocr/partituras")
clk = time.perf_counter
HOT_C = 95.0

# names of the spans that are detectors / readers of the base read (the table "per detector")
DETECTORS = ["grupos.raw", "grupos.decode", "silencios", "claves", "octavas", "alteraciones", "figuras.more_heads", "figuras.build", "puntillos", "adornos.build", "otros",
             "assemble"]


# ------------------------------------------------------------------------------------------------------------------------------ pages


@dataclass
class Job:
    pdf: str  # absolute path
    rel: str  # as given (the name in the rows)
    page: int  # from 1

    @property
    def stem(self) -> str:
        return Path(self.pdf).stem


def _pdf_path(p: str, root: str | None = None) -> str:
    q = Path(p)
    if q.is_absolute():
        return str(q)
    for base in ([Path(root)] if root else []) + [PARTITURAS, Path.cwd()]:
        if (base / q).exists():
            return str(base / q)
    raise FileNotFoundError(f"no PDF {p!r} (looked in {root or ''} {PARTITURAS} and {Path.cwd()})")


def _pages_of(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def parse_pages(spec: str) -> list[Job]:
    """A bench JSON file or ``"pdf:9-11,14;pdf2:1"`` -> the jobs, in order."""
    if spec.endswith(".json") and Path(spec).exists():
        d = json.loads(Path(spec).read_text())
        root = d.get("root")
        return [Job(_pdf_path(x["pdf"], root), x["pdf"], int(x["page"])) for x in d["pages"]]
    jobs = []
    for group in spec.split(";"):
        group = group.strip()
        if not group:
            continue
        pdf, _, pages = group.rpartition(":")
        for n in _pages_of(pages):
            jobs.append(Job(_pdf_path(pdf), pdf, n))
    if not jobs:
        raise ValueError(f"no pages in {spec!r}")
    return jobs


def groups_of(jobs: list[Job]) -> list[list[Job]]:
    """consecutive jobs of the same PDF = a page set (the unit of a cold run and of the second pass)"""
    out: list[list[Job]] = []
    for j in jobs:
        if out and out[-1][0].pdf == j.pdf:
            out[-1].append(j)
        else:
            out.append([j])
    return out


def ann_name(job: Job, linea: int, names: dict) -> str:
    stem = job.stem
    if names.setdefault(stem, job.pdf) != job.pdf:  # two PDFs with the same file name: the parent folder is added
        stem = f"{Path(job.pdf).parent.name}_{stem}"
    return f"{stem}__p{job.page:04d}__l{linea}.ann"


# ------------------------------------------------------------------------------------------------------------------------------ machine


def cpu_temp() -> float | None:
    try:
        out = subprocess.run(["sensors"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"Package id 0:\s*\+?([\d.]+)", out)
        return float(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


def nvidia_apps() -> list[dict]:
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20).stdout
    except Exception:  # noqa: BLE001
        return []
    rows = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 3 and p[0].isdigit():
            rows.append({"pid": int(p[0]), "process": p[1], "mb": float(p[2]) if p[2].replace(".", "").isdigit() else None})
    return rows


def nvidia_total_mb() -> float | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20).stdout
        return float(out.strip().splitlines()[0])
    except Exception:  # noqa: BLE001
        return None


def meta_of(args, torch) -> dict:
    gpu = None
    if torch.cuda.is_available():
        gpu = torch.cuda.get_device_name(0)
    mine = os.getpid()
    return {"device": args.device, "threads": args.threads, "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"), "cores": sorted(os.sched_getaffinity(0)), "torch": torch.__version__,
            "gpu": gpu, "other_gpu_processes": [a for a in nvidia_apps() if a["pid"] != mine], "mode": "plain" if args.plain else ("light" if args.light else "full"),
            "cold": bool(args.cold), "python": sys.version.split()[0], "argv": sys.argv[1:], "date": time.strftime("%Y-%m-%d %H:%M:%S"), "temp_start_c": cpu_temp()}


# ------------------------------------------------------------------------------------------------------------------------------ reading a page


def plain_page(chain, job: Job):
    """The page loop of ``aitu_backend/ocr/reader.py`` with the lab functions, no profiler. -> [(linea, text | None, error, seconds, info)]"""
    from aitu_ocr.annotation import write
    from aitu_ocr.segment import segment_page

    from lab.granular.scene9 import linea as L

    seg = segment_page(job.pdf, job.page)
    out = []
    for ln in L.cut_lineas(job.pdf, job.page, seg):
        t0 = clk()
        try:
            scene, info = chain.scene(ln, seg)
            ann, _ = L.read_linea(scene)
            out.append((ln.linea, write(ann), None, clk() - t0, info))
        except Exception:  # noqa: BLE001 - one línea that fails never stops the page
            out.append((ln.linea, None, traceback.format_exc(limit=6), clk() - t0, {}))
    return out


def profiled_page(chain, job: Job, prof):
    """The same loop with spans. -> (page Node | None when paused, [(linea, text, error, seconds, info, Node | None)])"""
    from aitu_ocr.annotation import write
    from aitu_ocr.segment import segment_page

    from lab.granular.scene9 import linea as L

    out = []
    with prof.span("page", pdf=job.rel, page=job.page) as pn:
        with prof.span("segment"):
            seg = segment_page(job.pdf, job.page)
        with prof.span("cut"):
            lns = L.cut_lineas(job.pdf, job.page, seg)
        for ln in lns:
            t0, c0 = clk(), time.process_time()
            text = err = None
            info: dict = {}
            with prof.span("linea", linea=ln.linea) as ln_node:
                try:
                    with prof.span("chain_scene"):
                        scene, info = chain.scene(ln, seg)
                    with prof.span("read_linea"):
                        ann, _ = L.read_linea(scene)
                    with prof.span("ann_write"):
                        text = write(ann)
                except Exception:  # noqa: BLE001
                    err = traceback.format_exc(limit=6)
            if ln_node is not None:
                ln_node.add(cpu_s=time.process_time() - c0)
            out.append((ln.linea, text, err, clk() - t0, info, ln_node))
    return pn, out


# ------------------------------------------------------------------------------------------------------------------------------ after the pages


def second_pass_of(anns: list[str]) -> dict:
    from aitu_ocr.second_pass import second_pass

    t0 = clk()
    res = second_pass(anns)
    s = clk() - t0
    return {"s": s, "anns": len(anns), "problems": len(res.problems), "result": res}


def write_piece_pure(res, out_dir: Path) -> dict:
    """The part of ``pdf_piece.piece.write`` that needs no database: events from the result, the notes, ``printed.reapply``, ``check``,
    ``f1.write`` and the synthesized sound (the WAV is written to ``out_dir``). The writes of the app (``save_note_events``, ``store.save``,
    the piece lock, the info file) are NOT in it."""
    try:
        import numpy as np  # noqa: F401
        from scipy.io import wavfile

        from aitu_backend.matrix.keys import LOWEST_MIDI
        from aitu_backend.part_sheet import printed
        from aitu_backend.pdf_piece import piece as P
        from aitu_backend.pdf_piece import sound
        from aitu_backend.pmn import events_file
        from aitu_backend.pmn.columns import decode_hands
        from aitu_backend.sheet.sheet import f1
        from aitu_backend.sheet.sheet.frames import check
        from aitu_backend.transcription.engine import NoteEvent
    except Exception as e:  # noqa: BLE001
        return {"skipped": f"imports failed: {type(e).__name__}: {e}"}
    t0 = clk()
    sheet = res.sheet
    sheet.printed = True
    body = res.pmn
    hands = decode_hands(body["hand"]) if body["key"] else []
    events = [NoteEvent(midi_note=int(k) + LOWEST_MIDI, start=float(on) / 1000.0, end=(float(on) + float(ln)) / 1000.0, velocity=P.VELOCITY, hand={1: "right", 2: "left"}.get(int(h))) for k, on, ln, h in
              zip(body["key"], body["onMs"], body["lenMs"], hands)]
    events.sort(key=lambda e: (e.start, e.midi_note))
    t1 = clk()
    notes = events_file.notes_from_events(events)
    sheet = printed.reapply(sheet, notes)
    t2 = clk()
    check(sheet)
    text = f1.write(sheet, mode="frames")
    t3 = clk()
    audio = sound.synthesize(notes)
    out_dir.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(out_dir / "piece.wav"), sound.RATE, audio)
    t4 = clk()
    return {"s": t4 - t0, "events_s": t1 - t0, "reapply_s": t2 - t1, "check_f1_s": t3 - t2, "sound_s": t4 - t3, "notes": len(events), "f1_chars": len(text), "samples": int(len(audio)),
            "note": "no database: save_note_events, store.save, the piece lock and the info file of write() are not included"}


# ------------------------------------------------------------------------------------------------------------------------------ one run


def _write_anns(out: Path, job: Job, rows: list, names: dict) -> None:
    (out / "anns").mkdir(parents=True, exist_ok=True)
    for r in rows:
        if r[1] is not None:
            (out / "anns" / ann_name(job, r[0], names)).write_text(r[1])


def run_plain(jobs: list[Job], args, out: Path) -> int:
    """No profiler at all: the loop of reader.py, the annotations and the seconds"""
    t_imp = clk()
    import torch

    from lab.granular.scene9 import linea as L

    t_imp = clk() - t_imp
    t0 = clk()
    chain = L.Chain(device=args.device, threads=args.threads)
    t_load = clk() - t0
    if not args.cold:
        plain_page(chain, jobs[0])  # the warm-up page, not counted
    if args.device == "cuda":
        torch.cuda.synchronize()
    names: dict = {}
    pages = []
    t_loop = clk()
    done = []
    for job in jobs:
        t0 = clk()
        rows = plain_page(chain, job)
        pages.append({"pdf": job.rel, "page": job.page, "seconds": clk() - t0, "lineas": len(rows), "failed": sum(1 for r in rows if r[1] is None)})
        done.append((job, rows))
    loop = clk() - t_loop
    for job, rows in done:
        _write_anns(out, job, rows, names)
    (out / "pages.jsonl").write_text("".join(json.dumps(p) + "\n" for p in pages))
    summ = {"mode": "plain", "loop_wall_s": loop, "pages": len(jobs), "page_time_s": loop / len(jobs), "imports_s": t_imp, "load_weights_s": t_load, "meta": meta_of(args, torch)}
    (out / "summary.json").write_text(json.dumps(summ, indent=1))
    print(f"plain: {len(jobs)} pages, {loop:.1f} s ({loop / len(jobs):.2f} s a page), imports {t_imp:.1f} s, weights {t_load:.1f} s -> {out}")
    return 0


def run_profiled(jobs: list[Job], args, out: Path) -> dict:
    """Warm (or the first page of a fresh process when ``--cold``) profiled run of ``jobs``. -> the run dict (``rows``, ``pages_rows`` inside)"""
    proc0 = clk()
    spawn_t = float(os.environ.get("PROFILE_SPAWN_T", "0") or 0)
    startup_s = (time.time() - spawn_t) if spawn_t else None
    t0 = clk()
    import torch

    from lab.granular.scene9 import linea as L  # noqa: F401 - OpenCV, pymupdf, the lab

    from .timers import profiling, tree_of

    t_imp = clk() - t0
    mode = "light" if args.light else "full"
    names: dict = {}
    lineas_rows: list[dict] = []
    pages_rows: list[dict] = []
    per_set_anns: list[tuple[Job, list]] = []
    stopped_hot = False
    cuda = args.device == "cuda"
    with profiling(mode, cuda=cuda) as prof:
        t_patch = clk() - t0 - t_imp
        t0 = clk()
        chain = L.Chain(device=args.device, threads=args.threads)
        t_load = clk() - t0
        if not args.cold:
            with prof.paused():
                profiled_page(chain, jobs[0], prof)  # warm-up page, not counted
            if cuda:
                torch.cuda.synchronize()
        prof.reset()
        if cuda:
            torch.cuda.reset_peak_memory_stats()
        nv_mb_max = 0.0
        mine = os.getpid()
        t_loop = clk()
        loop_in_pages = 0.0
        for job in jobs:
            pn, rows = profiled_page(chain, job, prof)
            roots = prof.pop_roots()
            loop_in_pages += pn.s
            kids = [c for c in pn.children if c.name != "linea"]
            lns = [c for c in pn.children if c.name == "linea"]
            for r, nd in zip(rows, lns):
                lineas_rows.append({"pdf": job.rel, "page": job.page, "linea": r[0], "seconds": r[3], "cpu_s": nd.metrics.get("cpu_s", 0.0), "ok": r[1] is not None, "error": r[2], "info": r[4],
                                    "reread": any(c.name == "scene.read" for c in _chain_children(nd)), "tree": tree_of(nd.children)})
            pages_rows.append({"pdf": job.rel, "page": job.page, "seconds": pn.s, "lineas": len(rows), "failed": sum(1 for r in rows if r[1] is None), "tree": tree_of(kids),
                               "lineas_s": sum(c.s for c in lns)})
            per_set_anns.append((job, rows))
            t_after = clk()  # the bookkeeping below is outside the page's seconds
            tmp = cpu_temp()
            pages_rows[-1]["temp_c"] = tmp
            if cuda and not args.light:
                apps = {a["pid"]: a["mb"] for a in nvidia_apps()}
                nv_mb_max = max(nv_mb_max, apps.get(mine) or 0.0)
            del roots
            if tmp is not None and tmp > HOT_C:
                stopped_hot = True
                print(f"STOP: CPU package at {tmp} C", file=sys.stderr)
                break
            t_loop += clk() - t_after  # not counted in the loop wall either
        loop = clk() - t_loop
        run = {"loop_wall_s": loop, "pages_wall_s": loop_in_pages, "gpu_busy_s": prof.gpu_busy_s if (mode == "full" and cuda) else None, "forwards": prof.forward_calls,
               "d2h_bytes": prof.d2h_bytes, "d2h_s": prof.d2h_s, "imports_s": t_imp, "patch_s": t_patch, "load_weights_s": t_load, "startup_s": startup_s,
               "peak_alloc_mb": torch.cuda.max_memory_allocated() / 2**20 if cuda else None, "peak_reserved_mb": torch.cuda.max_memory_reserved() / 2**20 if cuda else None,
               "nvsmi_pid_mb_max": nv_mb_max if (cuda and not args.light) else None, "stopped_hot": stopped_hot, "wrapped": len(prof.wrapped), "skipped_patches": prof.skipped}
    names_done: dict = {}
    for job, rows in per_set_anns:
        _write_anns(out, job, rows, names_done)
    run["proc_s"] = clk() - proc0
    run["rows"], run["pages_rows"] = lineas_rows, pages_rows
    # after the pages: the second pass and the writing, per PDF
    after: dict = {}
    if args.second_pass or args.write_piece:
        order: dict[str, list[str]] = {}
        for job, rows in per_set_anns:
            order.setdefault(job.pdf, []).extend(r[1] for r in sorted(rows, key=lambda r: r[0]) if r[1] is not None)
        sp_s = wp_s = 0.0
        sp_prob = 0
        wp_parts: dict = {}
        wp_skip = None
        for pdf, anns in order.items():
            sp = second_pass_of(anns)
            sp_s += sp["s"]
            sp_prob += sp["problems"]
            if args.write_piece:
                w = write_piece_pure(sp["result"], out / "piece" / Path(pdf).stem)
                if "skipped" in w:
                    wp_skip = w["skipped"]
                else:
                    wp_s += w["s"]
                    for k in ("events_s", "reapply_s", "check_f1_s", "sound_s", "notes"):
                        wp_parts[k] = wp_parts.get(k, 0) + w[k]
        after["second_pass"] = {"s": sp_s, "pdfs": len(order), "problems": sp_prob}
        if args.write_piece:
            after["write_piece"] = {"s": wp_s, **wp_parts, **({"skipped": wp_skip} if wp_skip else {}),
                                    "note": "pure part only: no database, no save_note_events/store.save/info file"}
    run["after"] = after
    return run


def _chain_children(nd):
    """the children of the ``chain_scene`` span of a línea node"""
    for c in nd.children:
        if c.name == "chain_scene":
            return c.children
    return []


# ------------------------------------------------------------------------------------------------------------------------------ the summary


def _walk(tree: dict, prefix: str = ""):
    for name, nd in tree.items():
        path = f"{prefix}/{name}" if prefix else name
        yield path, name, nd
        yield from _walk(nd.get("children", {}), path)


def self_s(nd: dict) -> float:
    return max(0.0, nd["s"] - sum(c["s"] for c in nd.get("children", {}).values()))


def _desc_sum(nd: dict, pred) -> list[dict]:
    out = []
    for c in nd.get("children", {}).values():
        pass
    return out


def _collect(nd: dict, prefix: str, acc: dict) -> None:
    """add the forwards and copies below ``nd`` to ``acc``"""
    for name, c in nd.get("children", {}).items():
        m = c.get("metrics", {})
        if name.startswith("fwd:"):
            acc["fwd_s"] += c["s"]
            acc["gpu_s"] += m.get("gpu_s", 0.0)
            acc["n_fwd"] += c["n"]
        elif name == "d2h":
            acc["d2h_s"] += c["s"]
            acc["d2h_bytes"] += m.get("bytes", 0.0)
            acc["d2h_wait_s"] += m.get("wait_s", 0.0)
            acc["n_d2h"] += c["n"]
        else:
            _collect(c, prefix + "/" + name, acc)
            continue


def global_tree(lineas: list[dict], pages: list[dict]) -> dict:
    """The tree of the whole run: pages -> {segment, cut, lineas -> merged línea trees, other}"""
    from .timers import merge_trees

    lt: dict = {}
    for r in lineas:
        lt = merge_trees(lt, r.get("tree", {}))
    pt: dict = {}
    for p in pages:
        pt = merge_trees(pt, p.get("tree", {}))
    lineas_s = sum(r["seconds"] for r in lineas)
    wall = sum(p["seconds"] for p in pages)
    lin_children = lt
    lin = {"n": len(lineas), "s": lineas_s, "metrics": {"cpu_s": sum(r.get("cpu_s", 0.0) for r in lineas)}, "tags": {}, "children": lin_children}
    kids = dict(pt)
    kids["lineas"] = lin
    return {"pages": {"n": len(pages), "s": wall, "metrics": {}, "tags": {}, "children": kids}}


def build_summary(lineas: list[dict], pages: list[dict], meta: dict | None = None, runs: list[dict] | None = None) -> dict:
    """The summary of rows (``lineas.jsonl`` / ``pages.jsonl`` rows) and the run dicts. Pure: no torch, no files."""
    runs = runs or []
    n_pages, n_lin = len(pages), len(lineas)
    wall = sum(p["seconds"] for p in pages)
    tree = global_tree(lineas, pages)
    root = tree["pages"]
    stages = []
    for path, name, nd in _walk(tree):
        stages.append({"path": path, "name": name, "depth": path.count("/"), "n": nd["n"], "s": nd["s"], "share": nd["s"] / wall if wall else 0.0,
                       "s_per_page": nd["s"] / n_pages if n_pages else 0.0, "s_per_linea": nd["s"] / n_lin if n_lin else 0.0, "self_s": self_s(nd),
                       "metrics": nd.get("metrics", {})})
    leaves = sorted(({"path": s["path"], "n": s["n"], "self_s": s["self_s"], "share": s["self_s"] / wall if wall else 0.0} for s in stages), key=lambda x: -x["self_s"])[:15]
    # per span name (a detector appears under several paths): inclusive seconds, forwards, copies, the CPU rest
    byname: dict = {}
    for path, name, nd in _walk(tree):
        if name.startswith("fwd:") or name == "d2h":
            continue
        acc = {"fwd_s": 0.0, "gpu_s": 0.0, "n_fwd": 0, "d2h_s": 0.0, "d2h_bytes": 0.0, "d2h_wait_s": 0.0, "n_d2h": 0}
        _collect(nd, path, acc)
        b = byname.setdefault(name, {"name": name, "n": 0, "s": 0.0, "fwd_s": 0.0, "gpu_s": 0.0, "n_fwd": 0, "d2h_s": 0.0, "d2h_bytes": 0.0, "d2h_wait_s": 0.0, "n_d2h": 0})
        b["n"] += nd["n"]
        b["s"] += nd["s"]
        for k, v in acc.items():
            b[k] += v
    det_rows = []
    for name, b in byname.items():
        if name in DETECTORS or b["n_fwd"] or b["n_d2h"]:
            b = dict(b)
            b["cpu_rest_s"] = max(0.0, b["s"] - b["fwd_s"] - b["d2h_s"])
            b["share"] = b["s"] / wall if wall else 0.0
            det_rows.append(b)
    det_rows.sort(key=lambda r: -r["s"])
    fw: dict = {}
    for path, name, nd in _walk(tree):
        if name.startswith("fwd:"):
            f = fw.setdefault(name[4:], {"net": name[4:], "n": 0, "gpu_s": 0.0, "wall_s": 0.0, "items": 0.0, "shapes": {}})
            f["n"] += nd["n"]
            f["gpu_s"] += nd["metrics"].get("gpu_s", 0.0)
            f["wall_s"] += nd["s"]
            f["items"] += nd["metrics"].get("items", 0.0)
            for sh, c in nd.get("tags", {}).get("shapes", {}).items():
                f["shapes"][sh] = f["shapes"].get(sh, 0) + c
    for f in fw.values():
        f["shapes"] = dict(sorted(f["shapes"].items(), key=lambda kv: -kv[1])[:4])
    fwd_rows = sorted(fw.values(), key=lambda r: -r["wall_s"])
    busy = [r.get("gpu_busy_s") for r in runs]
    gpu_busy = sum(b for b in busy if b is not None) if any(b is not None for b in busy) else None
    loop_wall = sum(r.get("loop_wall_s", 0.0) for r in runs) if runs else None
    after: dict = {}
    for r in runs:
        for k, v in (r.get("after") or {}).items():
            a = after.setdefault(k, {})
            for kk, vv in v.items():
                a[kk] = a.get(kk, 0) + vv if isinstance(vv, (int, float)) and not isinstance(vv, bool) else vv
    peaks = [r.get("peak_alloc_mb") for r in runs if r.get("peak_alloc_mb") is not None]
    resv = [r.get("peak_reserved_mb") for r in runs if r.get("peak_reserved_mb") is not None]
    nv = [r.get("nvsmi_pid_mb_max") for r in runs if r.get("nvsmi_pid_mb_max")]
    cpu_s = sum(r.get("cpu_s", 0.0) for r in lineas)
    temps = [p["temp_c"] for p in pages if p.get("temp_c") is not None]
    return {
        "meta": meta or {}, "pages": n_pages, "lineas": n_lin, "lineas_failed": sum(1 for r in lineas if not r.get("ok", True)), "wall_s": wall, "page_time_s": wall / n_pages if n_pages else 0.0,
        "s_per_linea": wall / n_lin if n_lin else 0.0, "loop_wall_s": loop_wall, "cpu_s_in_lineas": cpu_s, "cpu_over_wall": cpu_s / sum(r["seconds"] for r in lineas) if lineas else None,
        "rereads": sum(1 for r in lineas if r.get("reread")), "temp_max_c": max(temps) if temps else None,
        "gpu": {"busy_s": gpu_busy, "idle_share": (1 - gpu_busy / wall) if (gpu_busy is not None and wall) else None, "peak_alloc_mb": max(peaks) if peaks else None,
                "peak_reserved_mb": max(resv) if resv else None, "nvsmi_pid_mb_max": max(nv) if nv else None, "d2h_s": sum(r.get("d2h_s") or 0.0 for r in runs),
                "d2h_mb": sum(r.get("d2h_bytes") or 0 for r in runs) / 2**20, "forwards": sum(r.get("forwards") or 0 for r in runs)},
        "setup": [{k: r.get(k) for k in ("startup_s", "imports_s", "patch_s", "load_weights_s", "process_wall_s", "proc_s")} for r in runs],
        "stages": stages, "top_leaf": leaves, "detectors": det_rows, "forwards": fwd_rows, "after": after,
        "slowest_lineas": [{k: r[k] for k in ("pdf", "page", "linea", "seconds", "reread")} for r in sorted(lineas, key=lambda r: -r["seconds"])[:5]],
        "pages_rows": [{k: p.get(k) for k in ("pdf", "page", "seconds", "lineas", "failed", "temp_c")} | {"segment_s": (p.get("tree", {}).get("segment") or {}).get("s", 0.0),
                                                                                                        "cut_s": (p.get("tree", {}).get("cut") or {}).get("s", 0.0)} for p in pages],
        "skipped_patches": sorted({s for r in runs for s in (r.get("skipped_patches") or [])}),
    }


def _f(x, nd=2):
    return "-" if x is None else f"{x:.{nd}f}"


def render_md(s: dict, title: str = "Profile") -> str:
    m = s["meta"]
    L = [f"# {title}", ""]
    L.append(f"- device {m.get('device')}, threads {m.get('threads')} (OMP_NUM_THREADS {m.get('OMP_NUM_THREADS')}), cores {_ranges(m.get('cores') or [])}, mode **{m.get('mode')}** "
            f"({'cold' if m.get('cold') else 'warm'}), torch {m.get('torch')}, GPU {m.get('gpu')}")
    others = m.get("other_gpu_processes") or []
    L.append("- other GPU processes at the start: " + (", ".join(f"{o['process']} (pid {o['pid']}, {o['mb']} MB)" for o in others) if others else "none"))
    L.append(f"- {s['pages']} pages, {s['lineas']} líneas ({s['lineas_failed']} failed, {s['rereads']} with a staffs re-read); CPU package at most {_f(s.get('temp_max_c'), 0)} C")
    L.append(f"- **wall {s['wall_s']:.1f} s = {s['page_time_s']:.2f} s a page = {s['s_per_linea']:.2f} s a línea** (PDF to annotations; second pass and writing apart); CPU seconds / wall seconds in the líneas: "
             f"{_f(s.get('cpu_over_wall'))}")
    g = s["gpu"]
    if g.get("busy_s") is not None:
        L.append(f"- GPU: forwards busy {g['busy_s']:.1f} s of {s['wall_s']:.1f} s wall = **idle {100 * g['idle_share']:.0f} %** ({g['forwards']} forwards); device-to-host {g['d2h_mb']:.0f} MB in {g['d2h_s']:.1f} s; "
                 f"peak allocated {_f(g['peak_alloc_mb'], 0)} MB, reserved {_f(g['peak_reserved_mb'], 0)} MB, nvidia-smi (this pid) {_f(g['nvsmi_pid_mb_max'], 0)} MB")
    elif g.get("peak_alloc_mb") is not None:
        L.append(f"- GPU: no forward timing in this mode; peak allocated {_f(g['peak_alloc_mb'], 0)} MB, reserved {_f(g['peak_reserved_mb'], 0)} MB")
    for r in s.get("setup", []):
        L.append("- setup: " + ", ".join(f"{k} {v:.1f} s" for k, v in r.items() if v is not None))
    for k, v in (s.get("after") or {}).items():
        L.append(f"- after the pages, **{k}**: " + ", ".join(f"{a} {b:.2f}" if isinstance(b, float) else f"{a} {b}" for a, b in v.items()))
    L += ["", "## Stages (inclusive seconds; the tree is the nesting of the spans)", "", "| stage | n | total s | % of wall | s / page | s / línea | self s |", "|---|---:|---:|---:|---:|---:|---:|"]
    for st in s["stages"]:
        if st["share"] < 0.004 and st["depth"] > 1:
            continue
        L.append(f"| {'&nbsp;&nbsp;' * st['depth']}{st['name']} | {st['n']} | {st['s']:.2f} | {100 * st['share']:.1f} | {st['s_per_page']:.2f} | {st['s_per_linea']:.3f} | {st['self_s']:.2f} |")
    L += ["", "## Top 15 leaf spans (self seconds: what is left after the spans inside)", "", "| span path | n | self s | % of wall |", "|---|---:|---:|---:|"]
    for x in s["top_leaf"]:
        L.append(f"| {x['path']} | {x['n']} | {x['self_s']:.2f} | {100 * x['share']:.1f} |")
    if s["detectors"]:
        L += ["", "## Per span name: forward, device-to-host, CPU rest (inclusive; names overlap their parents)", "",
              "| span | n | total s | forward wall s | GPU s (events) | d2h s | d2h MB | wait before d2h s | CPU rest s | % wall |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for r in s["detectors"]:
            L.append(f"| {r['name']} | {r['n']} | {r['s']:.2f} | {r['fwd_s']:.2f} | {r['gpu_s']:.2f} | {r['d2h_s']:.2f} | {r['d2h_bytes'] / 2**20:.0f} | {r['d2h_wait_s']:.2f} | {r['cpu_rest_s']:.2f} | {100 * r['share']:.1f} |")
    if s["forwards"]:
        L += ["", "## Forwards by network (outermost module calls)", "", "| network | n | wall s | GPU s | items | main input shapes (dtype, shape: count) |", "|---|---:|---:|---:|---:|---|"]
        for r in s["forwards"][:12]:
            L.append(f"| {r['net']} | {r['n']} | {r['wall_s']:.2f} | {r['gpu_s']:.2f} | {r['items']:.0f} | " + "; ".join(f"{k}: {v}" for k, v in r["shapes"].items()) + " |")
    L += ["", "## Pages", "", "| pdf | page | s | segment s | cut s | líneas | failed | temp C |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for p in s["pages_rows"]:
        L.append(f"| {p['pdf']} | {p['page']} | {p['seconds']:.2f} | {p['segment_s']:.2f} | {p['cut_s']:.2f} | {p['lineas']} | {p['failed']} | {_f(p.get('temp_c'), 0)} |")
    if s.get("slowest_lineas"):
        L += ["", "Slowest líneas: " + "; ".join(f"{x['pdf']} p{x['page']} l{x['linea']} {x['seconds']:.1f} s{' (re-read)' if x['reread'] else ''}" for x in s["slowest_lineas"])]
    if s.get("skipped_patches"):
        L += ["", "Patches that did not fit this checkout (not timed): " + "; ".join(s["skipped_patches"])]
    return "\n".join(L) + "\n"


def _ranges(cores: list[int]) -> str:
    out, i = [], 0
    while i < len(cores):
        j = i
        while j + 1 < len(cores) and cores[j + 1] == cores[j] + 1:
            j += 1
        out.append(f"{cores[i]}-{cores[j]}" if j > i else str(cores[i]))
        i = j + 1
    return ",".join(out)


# ------------------------------------------------------------------------------------------------------------------------------ writing, cold


def write_outputs(out: Path, summary: dict, lineas: list[dict], pages: list[dict], title: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "lineas.jsonl").write_text("".join(json.dumps(r) + "\n" for r in lineas))
    (out / "pages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in pages))
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    (out / "summary.md").write_text(render_md(summary, title))


def run_cold(jobs: list[Job], args, out: Path) -> int:
    """one subprocess per page set (consecutive pages of one PDF): a fresh Python process, imports and weights inside"""
    runs, lineas, pages, metas = [], [], [], None
    for k, grp in enumerate(groups_of(jobs)):
        sub = out / f"cold_set{k}"
        spec = f"{grp[0].pdf}:{','.join(str(j.page) for j in grp)}"
        cmd = [sys.executable, "-m", "lab.fast.profile", "--pages", spec, "--device", args.device, "--threads", str(args.threads), "--out", str(sub), "--cold", "--cold-child"]
        for flag in ("light", "second_pass", "write_piece"):
            if getattr(args, flag):
                cmd.append("--" + flag.replace("_", "-"))
        env = dict(os.environ, PROFILE_SPAWN_T=repr(time.time()))
        t0 = clk()
        r = subprocess.run(cmd, env=env, cwd=os.getcwd())
        wall = clk() - t0
        if r.returncode:
            print(f"cold set {k} failed ({r.returncode})", file=sys.stderr)
            return r.returncode
        s = json.loads((sub / "summary.json").read_text())
        run = s["_run"]
        run["process_wall_s"] = wall
        run["set_pages"] = len(grp)
        run["set"] = f"{grp[0].rel}:{grp[0].page}-{grp[-1].page}"
        runs.append(run)
        lineas += [json.loads(x) for x in (sub / "lineas.jsonl").read_text().splitlines()]
        pages += [json.loads(x) for x in (sub / "pages.jsonl").read_text().splitlines()]
        metas = metas or s["meta"]
        (out / "anns").mkdir(parents=True, exist_ok=True)
        for f in (sub / "anns").glob("*.ann"):
            shutil.copy(f, out / "anns" / f.name)
    summary = build_summary(lineas, pages, metas, runs)
    summary["cold"] = [{"set": r["set"], "pages": r["set_pages"], "process_wall_s": r["process_wall_s"], "cold_page_time_s": r["process_wall_s"] / r["set_pages"], "startup_s": r.get("startup_s"),
                        "imports_s": r.get("imports_s"), "load_weights_s": r.get("load_weights_s"), "pages_wall_s": r.get("pages_wall_s"),
                        "warm_part_page_time_s": r.get("pages_wall_s", 0) / r["set_pages"]} for r in runs]
    write_outputs(out, summary, lineas, pages, "Profile (cold: one fresh process per page set)")
    with (out / "summary.md").open("a") as f:
        f.write("\n## Cold sets (fresh Python process each: interpreter + imports + weights + the pages)\n\n| set | pages | process wall s | cold page time s | startup s | imports s | weights s | pages wall s |\n|---|---:|---:|---:|---:|---:|---:|---:|\n")
        for c in summary["cold"]:
            f.write(f"| {c['set']} | {c['pages']} | {c['process_wall_s']:.1f} | {c['cold_page_time_s']:.2f} | {_f(c['startup_s'], 1)} | {_f(c['imports_s'], 1)} | {_f(c['load_weights_s'], 1)} | {_f(c['pages_wall_s'], 1)} |\n")
    print((out / "summary.md").read_text()[:3000])
    return 0


# ------------------------------------------------------------------------------------------------------------------------------ main


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pages", required=True)
    ap.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cold", action="store_true")
    ap.add_argument("--cold-child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--light", action="store_true")
    ap.add_argument("--plain", action="store_true")
    ap.add_argument("--second-pass", action="store_true")
    ap.add_argument("--write-piece", action="store_true")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = parse_pages(args.pages)
    if args.cold and not args.cold_child:
        return run_cold(jobs, args, out)
    if args.plain:
        return run_plain(jobs, args, out)
    run = run_profiled(jobs, args, out)
    import torch

    meta = meta_of(args, torch)
    rows, prow = run["rows"], run["pages_rows"]
    summary = build_summary(rows, prow, meta, [{k: v for k, v in run.items() if k not in ("rows", "pages_rows")}])
    summary["_run"] = {k: v for k, v in run.items() if k not in ("rows", "pages_rows")}
    meta["temp_end_c"] = cpu_temp()
    write_outputs(out, summary, rows, prow, f"Profile ({'light' if args.light else 'full'}, {'cold' if args.cold else 'warm'}, {args.device})")
    print((out / "summary.md").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
