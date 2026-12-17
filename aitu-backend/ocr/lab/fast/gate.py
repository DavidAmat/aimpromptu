"""The accuracy gate of implementation 09 (Phase 1, task 1.3): the full chain from the PDF on gval, pdev and gtrain, scored with the 08 rules, compared with scene-9.

    cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src taskset -c 26-31 .venv/bin/python -m lab.fast.gate run --set gval|pdev|gtrain|all --device cuda|cpu --out DIR \\
        [--name N] [--workers K] [--threads T] [--limit n] [--chain module:factory] [--set-flag module:ATTR=value]... [--segments stored|live] [--resume] [--lineas a,b]
    ... score --out DIR [--set ...]       # score again the readings already written (no chain): measure.json, gate.md
    ... same DIR_A DIR_B [--strict]       # two folders of ``.ann`` files (same names): equal / format only / box noise / differs

What ``run`` does. For every línea that holds benchmark crops (the crops are those of ``lab.granular.base4``; the crop box and shift in the línea come from scene-9's own index
``round4/scene9/<set>/final/scenes/index-<split>.json``, which holds locations, not readings) it cuts the línea from the PDF (``scene9.linea.cut_lineas``, once per línea), runs the chain
(``--chain``, default today's ``lab.granular.scene9.linea:Chain``; the contract is ``factory(device=, threads=)`` -> an object with ``scene(ln, seg) -> (scene, info)``), then reads
the whole línea (``<out>/<set>/anns/<pdf stem>__p<NNNN>__l<N>.ann``) and every crop of it exactly as ``full.read.read_crop`` does (``crop_bounds``, ``read``, boxes shifted to the crop).
Written under ``<out>/<set>/``: ``reader/<crop>.ann|.boxes.json`` (the layout ``base4.measure`` reads), ``anns/``, ``lineas/<línea>.json`` (seconds, info, errors; the resume marker), ``run.json``,
``measure.json``, ``measure.md``; ``<out>/gate.md`` is the table of all the sets run.

The reference is scene-9's stored result: ``round4/scene9/<set>/final/reader`` (measured again here, never written). The small-loss rule of the plan (``small_loss``):
critical rows at most +10 % of scene-9's and notas at most 0.002 lower.
"""

from __future__ import annotations

import argparse
import functools
import importlib
import json
import math
import multiprocessing
import re
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

S9 = Path("/mnt/ssd2/aimpromptu/ocr/granular/round4/scene9")
SPLIT = {"gval": "val", "gtrain": "train", "pdev": "pdev"}
SETS = tuple(SPLIT)
DEFAULT_CHAIN = "lab.granular.scene9.linea:Chain"
MAX_RISE = 0.10  # critical rows: at most +10 % of the reference
MAX_NOTAS_DROP = 0.002
BOX_TOL = 0.5  # pixels: the boxes of a reading that moved by less are float noise
LINEA = re.compile(r"^(?P<pdf>.+)__p(?P<page>\d+)__l(?P<linea>\d+)$")


# ------------------------------------------------------------------------------------------------------------------------------ pure helpers (tested)


def critical_limit(base_critical: int) -> int:
    """the most critical rows the small-loss rule allows for a reference of ``base_critical`` (+10 %, rounded down: 20 -> 22, 22 -> 24, 140 -> 154)"""
    return int(base_critical) + int(base_critical) // 10


def small_loss(base: dict, new: dict) -> dict:
    """the small-loss rule of the plan on two score dicts (``{"critical": int, "notas": float}``) -> ``{"ok", "limit_critical", "notas_floor", "reasons"}``"""
    lim = critical_limit(base["critical"])
    floor = round(float(base["notas"]) - MAX_NOTAS_DROP, 6)
    why = []
    if int(new["critical"]) > lim:
        why.append(f"critical {new['critical']} > {lim}")
    if round(float(new["notas"]), 6) < floor:
        why.append(f"notas {float(new['notas']):.4f} < {floor:.4f}")
    return {"ok": not why, "limit_critical": lim, "notas_floor": floor, "reasons": why}


def scores(m: dict) -> dict:
    """the four numbers of a ``measure_set`` result (or its ``clean`` form)"""
    g = m["all"]["global"]
    return {"critical": int(m["all"]["critical"]), "accuracy": g["accuracy"], "intra": g["accuracy (intra-muestra)"], "notas": g["accuracy (notas)"]}


def _num_diff(a, b, tol: float, acc: list) -> bool:
    """True when ``a`` and ``b`` have the same structure and the same non-numbers; the largest numeric gap goes to ``acc[0]``"""
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        d = abs(float(a) - float(b))
        acc[0] = max(acc[0], d)
        return d <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_num_diff(a[k], b[k], tol, acc) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_num_diff(x, y, tol, acc) for x, y in zip(a, b))
    return a == b


def boxes_relation(a_text: str | None, b_text: str | None, tol: float = BOX_TOL) -> tuple[str, float]:
    """two ``.boxes.json`` texts -> ("equal" | "noise" | "differs" | "absent", largest gap in pixels); "noise" = same structure and names, every number within ``tol``"""
    if a_text is None and b_text is None:
        return "absent", 0.0
    if a_text is None or b_text is None:
        return "differs", math.inf
    if a_text == b_text:
        return "equal", 0.0
    acc = [0.0]
    try:
        ok = _num_diff(json.loads(a_text), json.loads(b_text), tol, acc)
    except ValueError:
        return "differs", math.inf
    return ("noise" if ok else "differs"), acc[0]


def _norm_ann(text: str) -> str:
    return "\n".join(" ".join(ln.split()) for ln in text.strip().splitlines())


def reading_relation(new_ann: str | None, ref_ann: str | None, new_boxes: str | None = None, ref_boxes: str | None = None, tol: float = BOX_TOL) -> dict:
    """one crop reading against the reference: ``kind`` is "equal" (``.ann`` byte-equal; ``boxes`` says how the boxes compare), "format" (equal after whitespace), "differs" or "missing";
    ``kind == "equal"`` with ``boxes in ("noise", "differs")`` is a reading whose notes are equal and whose boxes moved"""
    if new_ann is None:
        return {"kind": "missing", "boxes": "absent", "gap": 0.0}
    if ref_ann is None:
        return {"kind": "no-reference", "boxes": "absent", "gap": 0.0}
    if new_ann == ref_ann:
        b, gap = boxes_relation(new_boxes, ref_boxes, tol)
        return {"kind": "equal", "boxes": b, "gap": gap}
    if _norm_ann(new_ann) == _norm_ann(ref_ann):
        return {"kind": "format", "boxes": "absent", "gap": 0.0}
    return {"kind": "differs", "boxes": "absent", "gap": 0.0}


def _read(p: Path) -> str | None:
    return p.read_text() if p.is_file() else None


def compare_readings(new_dir: Path, ref_dir: Path, crops: list[str], tol: float = BOX_TOL) -> dict:
    """every crop of ``crops``: the reading in ``new_dir`` against the one in ``ref_dir`` -> ``{"relations": {crop: relation}, "counts": {...}, "not_equal": [crop, ...], "box_noise": [...], "boxes_differ": [...]}``;
    ``not_equal`` = crops whose ``.ann`` is not byte-equal"""
    rel = {}
    for c in crops:
        rel[c] = reading_relation(_read(Path(new_dir) / f"{c}.ann"), _read(Path(ref_dir) / f"{c}.ann"), _read(Path(new_dir) / f"{c}.boxes.json"), _read(Path(ref_dir) / f"{c}.boxes.json"), tol)
    counts: dict = {}
    for r in rel.values():
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    return {"relations": rel, "counts": counts, "not_equal": sorted(c for c, r in rel.items() if r["kind"] != "equal"),
            "box_noise": sorted(c for c, r in rel.items() if r["kind"] == "equal" and r["boxes"] == "noise"),
            "boxes_differ": sorted(c for c, r in rel.items() if r["kind"] == "equal" and r["boxes"] == "differs"),
            "max_box_gap": max([r["gap"] for r in rel.values() if r["kind"] == "equal" and r["boxes"] in ("noise", "equal") and math.isfinite(r["gap"])] or [0.0])}


def same_folders(a: Path, b: Path, tol: float = BOX_TOL) -> dict:
    """two folders of ``.ann`` files (a folder with an ``anns/`` subfolder stands for it) -> the names in each class: equal, box_noise, format, differs, only_a, only_b"""
    a, b = _anns_dir(Path(a)), _anns_dir(Path(b))
    na, nb = {p.stem for p in a.glob("*.ann")}, {p.stem for p in b.glob("*.ann")}
    out = {"equal": [], "box_noise": [], "format": [], "differs": [], "only_a": sorted(na - nb), "only_b": sorted(nb - na), "a": str(a), "b": str(b)}
    for n in sorted(na & nb):
        r = reading_relation(_read(a / f"{n}.ann"), _read(b / f"{n}.ann"), _read(a / f"{n}.boxes.json"), _read(b / f"{n}.boxes.json"), tol)
        if r["kind"] == "equal":
            out["box_noise" if r["boxes"] == "noise" else "equal"].append(n)  # "differs" boxes with equal notes are not a finding of ``same`` (it compares the readings)
        elif r["kind"] == "format":
            out["format"].append(n)
        else:
            out["differs"].append(n)
    return out


def _anns_dir(p: Path) -> Path:
    return p / "anns" if not list(p.glob("*.ann")) and (p / "anns").is_dir() else p


# ------------------------------------------------------------------------------------------------------------------------------ the work


def parse_linea(name: str) -> tuple[str, int, int]:
    m = LINEA.match(name)
    if not m:
        raise ValueError(f"not a línea name: {name!r}")
    return m["pdf"], int(m["page"]), int(m["linea"])


@functools.cache
def _pdf_path(pid: str) -> str:
    from aitu_ocr.pdfs import pdf_path

    return str(pdf_path(pid))


def load_index(set_name: str) -> dict:
    return json.loads((S9 / set_name / "final" / "scenes" / f"index-{SPLIT[set_name]}.json").read_text())


def crops_by_linea(set_name: str) -> dict[str, list[tuple[str, dict]]]:
    """{línea name: [(crop, index entry {"box", "shift"}), ...]} of the crops of the set (``base4.crops_of``) in the order of the scene-9 index"""
    from lab.granular.base4 import crops_of

    idx = load_index(set_name)
    want = set(crops_of(set_name))
    out: dict = {}
    for c, v in idx["crops"].items():
        if c in want:
            out.setdefault(v["linea"], []).append((c, v))
    for ln in idx["lineas"]:
        out.setdefault(ln, [])
    return {k: v for k, v in out.items() if v}


def page_jobs(set_name: str, limit: int | None = None, only: set | None = None) -> list[dict]:
    """one job per page: ``{"set", "pdf", "page", "lineas": {linea name: [(crop, entry)]}}`` in the order of the index; ``limit`` keeps the first n líneas"""
    by_l = crops_by_linea(set_name)
    names = [n for n in load_index(set_name)["lineas"] if n in by_l and (only is None or n in only)]
    if limit:
        names = names[:limit]
    jobs: dict = {}
    for n in names:
        pdf, page, _ = parse_linea(n)
        j = jobs.setdefault((pdf, page), {"set": set_name, "pdf": pdf, "page": page, "lineas": {}})
        j["lineas"][n] = by_l[n]
    return list(jobs.values())


_W: dict = {}


def _flag(spec: str) -> None:
    from lab.granular.scene8.run8 import _flag as f

    f(spec)


def _make_chain(chain: str, device: str, threads: int):
    mod, _, fn = chain.partition(":")
    factory = getattr(importlib.import_module(mod), fn)
    try:
        return factory(device=device, threads=threads)
    except TypeError:
        return factory(device=device)


def _init(chain: str, device: str, threads: int, flags: list[str], out: str, segments: str, keep_scenes: bool, gpu_gb: float = 0.0) -> None:
    _W["chain"] = _make_chain(chain, device, threads)
    sc = getattr(_W["chain"], "sc", None)
    if gpu_gb and device == "cuda" and hasattr(sc, "_cap"):  # the Scene caps itself at 4 GB; a few big líneas need more (an OOM is a crash of the línea, not a reading)
        sc.gpu_bytes = int(gpu_gb * 1024**3)
        sc._cap(sc.gpu_bytes)
    for f in flags:
        _flag(f)
    _W.update(out=Path(out), segments=segments, keep_scenes=keep_scenes)


def run_page(job: dict) -> dict:
    """read every línea of a page job with the worker's chain; write the files; -> {"page": ..., "lineas": [{"name", "seconds", "info", "error", "crops": n}]}"""
    from aitu_ocr.annotation import write
    from aitu_ocr.segment import load_page, segment_page
    from lab.granular.full import read as FR
    from lab.granular.reader import measure as M
    from lab.granular.reader import perfect as P
    from lab.granular.reader import read as R
    from lab.granular.scene9.linea import cut_lineas, read_linea

    ch, out = _W["chain"], _W["out"]
    set_name, pdf, page = job["set"], job["pdf"], job["page"]
    root = out / set_name
    rd, an = root / "reader", root / "anns"
    for d in (rd, an, root / "lineas", root / "scenes"):
        d.mkdir(parents=True, exist_ok=True)
    t_page = time.perf_counter()
    res: dict = {"set": set_name, "pdf": pdf, "page": page, "lineas": []}
    try:
        seg = load_page(pdf, page) if _W["segments"] == "stored" else segment_page(_pdf_path(pdf), page)
        cuts = {ln.name: ln for ln in cut_lineas(_pdf_path(pdf), page, seg)}
        page_error = None
    except Exception:  # noqa: BLE001 - a page that does not cut is a finding, not a stop
        seg, cuts, page_error = None, {}, traceback.format_exc()
    for name, crops in job["lineas"].items():
        t0 = time.perf_counter()
        rec: dict = {"name": name, "crops": len(crops), "error": page_error, "info": {}}
        s9 = None
        if name not in cuts and not page_error:
            rec["error"] = f"the PDF page has no línea {name}"
        if name in cuts:
            try:
                try:
                    s9, info = ch.scene(cuts[name], seg)
                except Exception as e:  # noqa: BLE001
                    if "OutOfMemoryError" not in type(e).__name__ or not hasattr(getattr(ch, "sc", None), "_cap"):
                        raise
                    sc, cap = ch.sc, ch.sc.gpu_bytes  # a big línea over the Scene's own cap: once more with three times the cap (the same numbers, only memory)
                    import torch

                    torch.cuda.empty_cache()
                    sc._cap(3 * cap)
                    try:
                        s9, info = ch.scene(cuts[name], seg)
                    finally:
                        sc._cap(cap)
                    rec["oom_retry"] = True
                rec["info"] = info
            except Exception:  # noqa: BLE001
                rec["error"] = traceback.format_exc()
        if s9 is not None:
            try:
                ann, _ = read_linea(s9)
                (an / f"{name}.ann").write_text(write(ann))
            except Exception:  # noqa: BLE001
                rec["linea_ann_error"] = traceback.format_exc()
            if _W["keep_scenes"]:
                (root / "scenes" / f"{name}.json").write_text(json.dumps(s9))
        for crop, v in crops:
            ctx = P._crops()[crop]["ctx"]
            dx, dy = v["shift"]
            boxes = None
            try:
                if s9 is None:
                    raise RuntimeError("no scene")
                lo, hi = R.crop_bounds(s9, v["box"])
                a, boxes = R.read(s9, ctx, lo, hi)
                if boxes is not None:
                    boxes = M._shift_boxes(boxes, dx, dy)
                text = write(a)
            except Exception:  # noqa: BLE001 - as ``full.read.read_crop``: a crash is an empty reading
                rec.setdefault("crop_errors", {})[crop] = traceback.format_exc()
                text = write(R._empty(ctx, {}, "crash")[0])
                boxes = None
            (rd / f"{crop}.ann").write_text(text)
            if boxes is not None:
                (rd / f"{crop}.boxes.json").write_text(json.dumps(boxes))
            else:
                (rd / f"{crop}.boxes.json").unlink(missing_ok=True)
        rec["seconds"] = round(time.perf_counter() - t0, 2)
        (root / "lineas" / f"{name}.json").write_text(json.dumps(rec))
        res["lineas"].append(rec)
    res["seconds"] = round(time.perf_counter() - t_page, 2)
    return res


def run_set(set_name: str, a: argparse.Namespace) -> dict:
    out = Path(a.out)
    root = out / set_name
    only = set(a.lineas.split(",")) if a.lineas else None
    jobs = page_jobs(set_name, a.limit, only)
    if a.resume:
        done = {p.stem for p in (root / "lineas").glob("*.json") if not json.loads(p.read_text()).get("error")} if (root / "lineas").is_dir() else set()
        for j in jobs:
            j["lineas"] = {k: v for k, v in j["lineas"].items() if k not in done}
        jobs = [j for j in jobs if j["lineas"]]
    n_l = sum(len(j["lineas"]) for j in jobs)
    print(f"[{set_name}] {n_l} líneas on {len(jobs)} pages, {a.workers} worker(s), device {a.device}", flush=True)
    t0 = time.time()
    initargs = (a.chain, a.device, a.threads, a.set_flag, str(out), a.segments, a.keep_scenes, a.gpu_gb)
    results: list = []
    done_l = 0

    def note(r):
        nonlocal done_l
        done_l += len(r["lineas"])
        bad = sum(1 for x in r["lineas"] if x.get("error"))
        el = time.time() - t0
        print(f"[{set_name}] {done_l}/{n_l} líneas, {el / 60:.1f} min, eta {el / done_l * (n_l - done_l) / 60:.1f} min; p{r['page']:04d} {r['pdf']} {r['seconds']} s" + (f" ERRORS {bad}" if bad else ""), flush=True)

    if a.workers <= 1:
        _init(*initargs)
        for j in jobs:
            r = run_page(j)
            results.append(r)
            note(r)
    else:
        with ProcessPoolExecutor(max_workers=a.workers, mp_context=multiprocessing.get_context("spawn"), initializer=_init, initargs=initargs) as ex:
            futs = [ex.submit(run_page, j) for j in jobs]
            for f in as_completed(futs):
                r = f.result()
                results.append(r)
                note(r)
    wall = time.time() - t0
    prev = json.loads((root / "run.json").read_text()) if a.resume and (root / "run.json").is_file() else {}
    meta = {"set": set_name, "name": a.name, "chain": a.chain, "device": a.device, "workers": max(a.workers, prev.get("workers", 0)), "threads": a.threads, "flags": a.set_flag, "segments": a.segments,
            "seconds": round(prev.get("seconds", 0) + wall, 1), "lineas_run": n_l + prev.get("lineas_run", 0), "pages_run": len(jobs) + prev.get("pages_run", 0),
            "linea_seconds": round(prev.get("linea_seconds", 0) + sum(x["seconds"] for r in results for x in r["lineas"]), 1),
            "errors": sorted(json.loads(p.read_text())["name"] for p in (root / "lineas").glob("*.json") if json.loads(p.read_text()).get("error"))}
    (root / "run.json").write_text(json.dumps(meta, indent=1))
    return meta


# ------------------------------------------------------------------------------------------------------------------------------ the scoring


def score_set(set_name: str, out: Path) -> dict:
    """measure ``<out>/<set>/reader`` and the scene-9 reader, compare; write ``measure.json|md`` -> the record of the set"""
    from lab.granular.base4 import crops_of
    from lab.granular.base4 import measure as BM

    root = Path(out) / set_name
    ref_dir = S9 / set_name / "final" / "reader"
    base = BM.measure_set(set_name, ref_dir)
    new = BM.measure_set(set_name, root / "reader")
    cmp_ = BM.compare_with(base, new)
    rel = compare_readings(root / "reader", ref_dir, crops_of(set_name))
    b, n = scores(base), scores(new)
    loss = small_loss({"critical": b["critical"], "notas": b["notas"]}, {"critical": n["critical"], "notas": n["notas"]})
    run = json.loads((root / "run.json").read_text()) if (root / "run.json").is_file() else {}
    rec = {"set": set_name, "device": run.get("device"), "workers": run.get("workers"), "minutes": round(run.get("seconds", 0) / 60, 1), "chain": run.get("chain"), "flags": run.get("flags", []),
           "reference": b, "new": n, "d_critical": n["critical"] - b["critical"], "better": cmp_["better"], "worse": cmp_["worse"], "crops": new["all"]["crops"],
           "missing_readings": new["missing_readings"], "readings": rel["counts"], "not_equal": rel["not_equal"], "box_noise": len(rel["box_noise"]), "boxes_differ": rel["boxes_differ"],
           "max_box_gap": rel["max_box_gap"], "small_loss": loss, "run_errors": run.get("errors", []), "critical_by_group": cmp_["d_critical_by_group"],
           "per_crop_critical": {"reference": base["all"]["per_crop_critical"], "new": new["all"]["per_crop_critical"]}}
    (root / "measure.json").write_text(json.dumps({**rec, "measure_new": BM.clean(new), "measure_reference": BM.clean(base)}, indent=1, default=str))
    (root / "measure.md").write_text(set_md(rec, rel))
    return rec


def set_md(r: dict, rel: dict) -> str:
    b, n = r["reference"], r["new"]
    ne = r["not_equal"]
    lines = [f"# gate on {r['set']} ({r['crops']} crops, chain {r['chain']}, device {r['device']})", "",
             "| | critical | accuracy | intra | notas |", "|---|---|---|---|---|",
             f"| scene-9 (stored) | {b['critical']} | {b['accuracy']:.4f} | {b['intra']:.4f} | {b['notas']:.4f} |",
             f"| this run | {n['critical']} | {n['accuracy']:.4f} | {n['intra']:.4f} | {n['notas']:.4f} |", "",
             f"Crops better {len(r['better'])}, worse {len(r['worse'])}; readings byte-equal {r['readings'].get('equal', 0)} of {r['crops']}; not equal {len(ne)}; "
             f"equal with box noise (<= {BOX_TOL} px, notes equal) {r['box_noise']}; equal notes, boxes differ {len(r['boxes_differ'])}; missing readings {len(r['missing_readings'])}.",
             f"Small-loss rule (critical <= {r['small_loss']['limit_critical']}, notas >= {r['small_loss']['notas_floor']:.4f}): {'PASS' if r['small_loss']['ok'] else 'FAIL ' + '; '.join(r['small_loss']['reasons'])}.", ""]
    if r["worse"]:
        lines.append("Worse: " + ", ".join(f"{c} ({r['per_crop_critical']['reference'][c]}->{r['per_crop_critical']['new'].get(c)})" for c in r["worse"]))
    if r["better"]:
        lines.append("Better: " + ", ".join(f"{c} ({r['per_crop_critical']['reference'][c]}->{r['per_crop_critical']['new'].get(c)})" for c in r["better"]))
    if ne:
        lines += ["", "Not byte-equal to scene-9:"] + [f"- {c}: {rel['relations'][c]['kind']}" for c in ne]
    if r["boxes_differ"]:
        lines += ["", "Notes equal, boxes differ more than the noise tolerance: " + ", ".join(r["boxes_differ"])]
    if r["run_errors"]:
        lines += ["", "Línea errors: " + ", ".join(r["run_errors"])]
    return "\n".join(lines) + "\n"


def gate_md(recs: list[dict], name: str = "") -> str:
    head = "| set | critical (ref) | notas | accuracy | intra | better | worse | not-equal crops | box noise | small loss | minutes | device | workers | línea errors |"
    rows = [f"# accuracy gate{(' ' + name) if name else ''}", "", head, "|" + "---|" * 14]
    for r in recs:
        n, b = r["new"], r["reference"]
        rows.append(f"| {r['set']} | {n['critical']} ({b['critical']}) | {n['notas']:.4f} ({b['notas']:.4f}) | {n['accuracy']:.4f} ({b['accuracy']:.4f}) | {n['intra']:.4f} ({b['intra']:.4f}) | "
                    f"{len(r['better'])} | {len(r['worse'])} | {len(r['not_equal'])} of {r['crops']} | {r['box_noise']} | {'PASS' if r['small_loss']['ok'] else 'FAIL'} | {r['minutes']} | {r['device']} | {r['workers']} | {len(r.get('run_errors', []))} |")
    return "\n".join(rows) + "\n"


def write_gate(out: Path, recs: list[dict], name: str = "") -> None:
    keep = {r["set"]: r for r in recs}
    for s in SETS:  # a set scored in an earlier command stays in the table
        p = Path(out) / s / "measure.json"
        if s not in keep and p.is_file():
            keep[s] = json.loads(p.read_text())
    order = [keep[s] for s in SETS if s in keep]
    (Path(out) / "gate.md").write_text(gate_md(order, name))
    (Path(out) / "gate.json").write_text(json.dumps({r["set"]: {k: r[k] for k in ("device", "workers", "minutes", "reference", "new", "d_critical", "small_loss", "not_equal", "box_noise", "boxes_differ")} for r in order}, indent=1))


def print_recs(recs: list[dict]) -> None:
    for r in recs:
        b, n = r["reference"], r["new"]
        print(f"[{r['set']}] critical {n['critical']} (scene-9 {b['critical']}), notas {n['notas']:.4f} ({b['notas']:.4f}), accuracy {n['accuracy']:.4f} ({b['accuracy']:.4f}), intra {n['intra']:.4f} ({b['intra']:.4f}); "
              f"better {len(r['better'])} worse {len(r['worse'])}; byte-equal {r['readings'].get('equal', 0)}/{r['crops']}, not equal {len(r['not_equal'])}, box noise {r['box_noise']}; "
              f"small loss {'PASS' if r['small_loss']['ok'] else 'FAIL ' + '; '.join(r['small_loss']['reasons'])}; {r['minutes']} min" + (f"; LÍNEA ERRORS {len(r['run_errors'])}: {', '.join(r['run_errors'])}" if r.get("run_errors") else ""))
        if r["not_equal"]:
            print("   not equal:", ", ".join(r["not_equal"][:40]) + (" ..." if len(r["not_equal"]) > 40 else ""))


# ------------------------------------------------------------------------------------------------------------------------------ commands


def cmd_run(a) -> int:
    sets = SETS if a.set == "all" else (a.set,)
    out = Path(a.out)
    if out.resolve() == Path("/mnt/ssd2/aimpromptu/ocr/granular").resolve() or Path("/mnt/ssd2/aimpromptu/ocr/granular").resolve() in out.resolve().parents:
        raise SystemExit(f"refused: {out} is inside the scene-9 data")
    out.mkdir(parents=True, exist_ok=True)
    recs = []
    for s in sets:
        run_set(s, a)
        if a.limit or (a.lineas and not a.resume):  # a trial: no score (the crops not read would count as empty readings), only the equality with scene-9 on the crops read
            from lab.granular.base4 import crops_of

            read = [c for c in crops_of(s) if (out / s / "reader" / f"{c}.ann").is_file()]
            rel = compare_readings(out / s / "reader", S9 / s / "final" / "reader", read)
            print(f"[{s}] trial: {len(read)} crops read, byte-equal {rel['counts'].get('equal', 0)}, box noise {len(rel['box_noise'])}, not equal {len(rel['not_equal'])}: {', '.join(rel['not_equal'][:20])}")
            continue
        recs.append(score_set(s, out))
    if not recs:
        return 0
    write_gate(out, recs, a.name)
    print_recs(recs)
    print(f"-> {out}/gate.md")
    return 0 if all(r["small_loss"]["ok"] for r in recs) else 1


def cmd_score(a) -> int:
    sets = SETS if a.set == "all" else (a.set,)
    recs = [score_set(s, Path(a.out)) for s in sets if (Path(a.out) / s / "reader").is_dir()]
    write_gate(Path(a.out), recs, a.name)
    print_recs(recs)
    return 0 if recs and all(r["small_loss"]["ok"] for r in recs) else 1


def cmd_same(a) -> int:
    r = same_folders(Path(a.a), Path(a.b), a.tol)
    n = len(r["equal"]) + len(r["box_noise"]) + len(r["format"]) + len(r["differs"])
    print(f"A {r['a']}\nB {r['b']}\ncompared {n} files: equal {len(r['equal'])}, equal with box noise {len(r['box_noise'])}, format only {len(r['format'])}, differs {len(r['differs'])}; only in A {len(r['only_a'])}, only in B {len(r['only_b'])}")
    for k in ("differs", "format", "box_noise", "only_a", "only_b"):
        for x in r[k][:a.show]:
            print(f"  {k}: {x}")
        if len(r[k]) > a.show:
            print(f"  {k}: ... {len(r[k]) - a.show} more")
    bad = r["differs"] or r["only_a"] or r["only_b"] or (a.strict and (r["format"] or r["box_noise"]))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="read the sets from the PDF with the chain, score, compare with scene-9")
    r.add_argument("--set", default="all", choices=[*SETS, "all"])
    r.add_argument("--device", default="cuda")
    r.add_argument("--out", required=True)
    r.add_argument("--name", default="")
    r.add_argument("--workers", type=int, default=1)
    r.add_argument("--threads", type=int, default=4, help="torch threads of each worker's chain")
    r.add_argument("--limit", type=int, default=0, help="the first n líneas of each set (a trial)")
    r.add_argument("--lineas", default="", help="comma separated línea names")
    r.add_argument("--chain", default=DEFAULT_CHAIN, help="module:factory(device=, threads=) -> an object with scene(ln, seg) -> (scene, info)")
    r.add_argument("--set-flag", action="append", default=[], help="module:ATTR=value, set in every worker after the chain is built (as run8)")
    r.add_argument("--segments", default="stored", choices=["stored", "live"], help="stored: the page segmentation of the base (as scene9.linea check); live: run the segmenter")
    r.add_argument("--gpu-gb", type=float, default=0.0, help="the GPU memory cap of each worker's Scene in GB (0: the chain's own, 4 GB); for a retry of the big líneas that ran out of memory")
    r.add_argument("--resume", action="store_true", help="skip the líneas already read without error under --out")
    r.add_argument("--keep-scenes", action="store_true", help="write each línea's scene JSON under <out>/<set>/scenes")
    s = sub.add_parser("score", help="score the readings already under --out (no chain)")
    s.add_argument("--set", default="all", choices=[*SETS, "all"])
    s.add_argument("--out", required=True)
    s.add_argument("--name", default="")
    m = sub.add_parser("same", help="compare two folders of .ann files")
    m.add_argument("a")
    m.add_argument("b")
    m.add_argument("--strict", action="store_true", help="format-only and box-noise count as a difference")
    m.add_argument("--tol", type=float, default=BOX_TOL)
    m.add_argument("--show", type=int, default=50)
    a = ap.parse_args(argv)
    return {"run": cmd_run, "score": cmd_score, "same": cmd_same}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
