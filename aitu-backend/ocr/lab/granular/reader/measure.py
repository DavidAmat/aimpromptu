"""Run the reader on a set of crops and compare its annotations with the truth (Phase 3B.3.2, reader README).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 23-25 .venv/bin/python -m lab.granular.reader.measure \\
        --split val --scenes perfect --name <run> [--crops a,b] [--workers 2] [--identity]

For every crop: its scene (`/mnt/ssd2/aimpromptu/ocr/granular/reader/<scenes>/<crop>.scene.json`; a missing perfect one is
built), `read(scene, ctx, lo, hi)` of `lab.granular.reader.read` (ctx = the crop's ctx line of `crops.jsonl`, lo and hi = the
crop's `xr`), the reading written to `<crop>.ann` and `<crop>.boxes.json` beside the scene, the comparison with the truth
(`aitu_ocr.metrics`). A crop where `read` raises is an empty reading and its traceback goes to `errors.txt`.

`--identity` skips `read` and uses the truth itself as the reading: it must give 1.0 everywhere and no row in `diffs.csv`
(the proof that this tool does not invent differences). Nothing is written beside the scenes in that mode.

Outputs in `/mnt/ssd2/aimpromptu/ocr/granular/reader/runs/<name>/`:
  summary.json  the three main numbers (accuracy, accuracy (intra-muestra), accuracy (notas)) and the strict ones, for all
                crops and for the complete crops only (a perfect scene with no estimated box), the counts, the errors
  diffs.csv     one row per difference: crop, complete, severity, kind, truth_line, read_line, detail
  by_kind.csv   counts by (kind, severity), the crops behind them, up to 5 example crops each
  errors.txt    the tracebacks of the crops where `read` raised
Kinds: `head:missing`, `head:extra`, `head:<field>` (sign, figure, puntillos, size, tie, adorno, column, stems, grupo...),
`<mark>:wrong|missing|extra` (bar, clef, key, octava, trino, zzend, number, rest), `ctx:clef`, `ctx:key`, `unreadable`.
`truth_line` and `read_line` are 1-based lines of the truth `.ann` and of the written reading.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import traceback
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from aitu_ocr.annotation import Annotation, Staff, parse, write
from aitu_ocr.metrics import ALL_METRICS, METRICS, METRICS_STRICT, aggregate, compare
from aitu_ocr.metrics.compare import CRITICAL, NONE

from . import perfect as P
from .causes import Causes

DATA = P.DATA
RUNS = DATA / "reader" / "runs"
MAX_WORKERS = 3
EXAMPLES = 5


def scenes_dir(scenes) -> Path:
    """`scenes` is a folder name under granular/reader/ (perfect, real) or an absolute path (tests)."""
    p = Path(scenes)
    return p if p.is_absolute() else DATA / "reader" / scenes


def _empty_reading(truth: Annotation) -> Annotation:
    return Annotation(staves=[Staff(s.name, s.clef, s.small) for s in truth.staves], key=truth.key)


def _load_scene(crop: str, scenes: str) -> dict:
    path = scenes_dir(scenes) / f"{crop}.scene.json"
    if path.exists():
        return json.loads(path.read_text())
    if not scenes_dir(scenes).name.startswith("perfect"):
        raise FileNotFoundError(path)
    scene = P.perfect_scene(crop)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scene))
    return scene


def _range_of(crop: str, scene: dict) -> tuple[float, float]:
    p = P.OCRDIR / f"{crop}.json"
    if p.exists():
        xr = json.loads(p.read_text())["xr"]
        return float(xr[0]), float(xr[1])
    comp = scene["compases"]
    return float(comp[0]["x0"]), float(comp[-1]["x1"])


def _default_reader():
    from lab.granular.reader.read import read  # written by another agent; imported late on purpose

    return read


# ------------------------------------------------------------------ the differences of one comparison

_SIGNS = "~=#bnx"


def _name(text: str) -> str:
    return text.lstrip(_SIGNS)


def diff_rows(c, crop: str, complete) -> list[dict]:
    """One dict per difference of the comparison `c` (see the module doc for the kinds). Keys that start with `_` are for `causes.py`."""
    rows: list[dict] = []

    def add(severity, kind, tl, rl, detail="", **extra):
        rows.append({"crop": crop, "complete": "" if complete is None else int(bool(complete)), "severity": severity,
                     "kind": kind, "truth_line": "" if tl is None else tl, "read_line": "" if rl is None else rl, "detail": detail, **extra})

    if c.unreadable:
        add(CRITICAL, "unreadable", None, None, (c.read_error or "")[:120])
    if c.context_clef_differs:
        add(CRITICAL, "ctx:clef", None, None)
    if c.context_key_differs:
        add(CRITICAL, "ctx:key", None, None)
    for h in c.heads:
        t = h.truth
        ex = {"_t_staff": t.staff, "_t_place": t.place}
        if h.partner is None:
            add(CRITICAL, "head:missing", t.line, None, t.text, **ex)
            continue
        rl = h.partner.line
        for f in h.critical:
            add(CRITICAL, f"head:{f}", t.line, rl, f"{t.text} -> {h.partner.text}", **ex)
        for f in h.minor:
            add("minor", f"head:{f}", t.line, rl, f"{t.text} -> {h.partner.text}", **ex)
    for col, staff, unit in c.grupo_units:
        line = c.truth.columns[col].line
        add("minor", "head:grupo", line, None, f"{staff} unit {unit}", _t_staff=staff, _t_place=None)
    for h in c.extra_heads_critical:
        add(CRITICAL, "head:extra", None, h.line, h.text, _r_staff=h.staff, _r_name=_name(h.text))
    for i in c.items:
        if i.severity == NONE:
            continue
        tl = i.truth.lines[0] if i.truth is not None and i.truth.lines else None
        rl = i.read.lines[0] if i.read is not None and i.read.lines else None
        detail = " | ".join(x for x in (i.truth.text if i.truth else "", i.read.text if i.read else "", i.reason or "") if x)
        add(i.severity, f"{i.kind}:{i.state}", tl, rl, detail,
            _tlines=[x for x in (i.truth.lines if i.truth else ()) if x is not None])
    return rows


# ------------------------------------------------------------------ the real scenes of 3B.3.1

DEFAULT_SCENE_ROOT = DATA / "scene"
SCENE_ROOT = DEFAULT_SCENE_ROOT  # kept for old callers; `scene_root` arguments win


def resolve_scene_root(flag=None) -> Path:
    """`--scene-root`, else the env AITU_SCENE_ROOT, else the default root (holds index-<split>.json, lineas-<split>/, crops-<split>/)."""
    import os

    return Path(flag or os.environ.get("AITU_SCENE_ROOT") or DEFAULT_SCENE_ROOT)


class MissingScene(Exception):
    """The real scene of a crop is not written (yet)."""


def _index(split: str, root=None) -> dict:
    p = Path(root or DEFAULT_SCENE_ROOT) / f"index-{split}.json"
    if not p.exists():
        raise MissingScene(f"{p} does not exist")
    return json.loads(p.read_text())


def _shift_boxes(o, dx, dy):
    """The boxes of a boxes.json moved from línea pixels to crop pixels."""
    if isinstance(o, dict):
        return {k: (_shift_box(v, dx, dy) if k == "box" else _shift_boxes(v, dx, dy)) for k, v in o.items()}
    if isinstance(o, list):
        return [_shift_boxes(v, dx, dy) for v in o]
    return o


def _shift_box(v, dx, dy):
    if isinstance(v, list) and len(v) == 4 and all(isinstance(t, (int, float)) for t in v):
        return [round(v[0] - dx, 1), round(v[1] - dy, 1), round(v[2] - dx, 1), round(v[3] - dy, 1)]
    return v


def real_inputs(crop: str, split: str, root=None) -> dict:
    """The línea scene, the crop's box and shift, and the crop scene (the línea cut to the crop) of a val crop; MissingScene when not written."""
    root = Path(root or DEFAULT_SCENE_ROOT)
    e = _index(split, root)["crops"].get(crop)
    if e is None:
        raise MissingScene("not in the index")
    lp = root / f"lineas-{split}" / f"{e['linea']}.json"
    if not lp.exists():
        raise MissingScene(f"{lp.name} not written")
    linea = json.loads(lp.read_text())
    box, shift = e["box"], e["shift"]
    from lab.granular.scene.crop import cut_scene

    size = [box[2] - box[0], box[3] - box[1]]
    # cut_scene (3B.3.1) reads n["members"] and n["heads"] of every numero, which the línea scenes do not carry: defaults, on a copy
    lin2 = dict(linea, numeros=[dict(n, members=n.get("members", []), heads=n.get("heads", [])) for n in linea.get("numeros", [])])
    cs = cut_scene(lin2, crop, shift, size)
    return {"linea": linea, "box": box, "shift": shift, "crop_scene": cs}


# ------------------------------------------------------------------ one crop


def run_crop(args):
    """(crop, scenes, identity, reader, split) -> a result dict; the Comparison is returned too (it pickles)."""
    crop, scenes, identity, reader, split, root, out_scenes = args
    truth_text = (P.ANN / f"{crop}.ann").read_text()
    truth = parse(truth_text)
    row = P._crops()[crop]
    real = Path(str(scenes)).name == "real"
    perfect = _load_scene(crop, "perfect" if real else scenes)
    complete = perfect.get("perfect", {}).get("complete")
    error = None
    boxes = None
    t0 = time.time()
    crop_scene, bar_x = perfect, None
    if real:
        try:
            ri = real_inputs(crop, split, root)
        except MissingScene as e:
            return {"crop": crop, "missing": str(e)}
        crop_scene = ri["crop_scene"]
        dx, dy = ri["shift"]
        lbars = ri["linea"]["bars"]
        bar_x = lambda i: (lbars[i]["x"] - dx) if i is not None and 0 <= i < len(lbars) else None  # noqa: E731
    else:
        pbars = perfect["bars"]
        bar_x = lambda i: pbars[i]["x"] if i is not None and 0 <= i < len(pbars) else None  # noqa: E731
    if identity:
        reading_text = truth_text
    else:
        try:
            if reader is None:
                from lab.granular.reader import read as read_mod

                read_fn = read_mod.read
            else:
                read_fn = reader
            if real:
                from lab.granular.reader.read import crop_bounds

                lo, hi = crop_bounds(ri["linea"], ri["box"])
                ann, boxes = read_fn(ri["linea"], row["ctx"], lo, hi)
                if boxes is not None:
                    boxes = _shift_boxes(boxes, dx, dy)
            else:
                lo, hi = _range_of(crop, perfect)
                ann, boxes = read_fn(perfect, row["ctx"], lo, hi)
            reading_text = write(ann)
        except Exception:  # noqa: BLE001 - a crash is an empty reading, never a stop
            error = traceback.format_exc()
            reading_text = write(_empty_reading(truth))
            boxes = None
        d = Path(out_scenes)
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{crop}.ann").write_text(reading_text)
        if boxes is not None:
            (d / f"{crop}.boxes.json").write_text(json.dumps(boxes))
        else:
            (d / f"{crop}.boxes.json").unlink(missing_ok=True)
    c = compare(truth_text, reading_text)
    rows = diff_rows(c, crop, complete)
    if not identity and rows:
        cz = Causes(crop_scene, perfect, boxes, bar_x)
        for r in rows:
            r["cause"], r["why"] = cz.of(r)
    else:
        for r in rows:
            r["cause"], r["why"] = "reader", ""
    return {"crop": crop, "complete": complete, "comparison": c, "error": error, "seconds": time.time() - t0, "rows": rows}


# ------------------------------------------------------------------ the run

CSV_FIELDS = ["crop", "complete", "severity", "kind", "truth_line", "read_line", "cause", "detail"]
CAUSE_FIELDS = ["crop", "complete", "severity", "kind", "truth_line", "read_line", "cause", "why"]


def _scores(results) -> dict:
    rows = [(r["crop"], "all", "all", r["comparison"]) for r in results]
    s = aggregate(rows)["global"]
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in s.items()}


def run(crops: list[str], scenes: str = "perfect", name: str = "run", identity: bool = False, reader=None,
        workers: int = 1, split: str = "val", out_root: Path = RUNS, scene_root=None) -> dict:
    """Measure `crops`; write the run folder; return the summary dict. `reader` replaces `read` (tests)."""
    workers = max(1, min(int(workers), MAX_WORKERS))
    out = out_root / name
    out.mkdir(parents=True, exist_ok=True)
    root = resolve_scene_root(scene_root)
    is_real = Path(str(scenes)).name == "real"
    # the shared reader/real/ files (read by 3B.3.4) change only on the default scene root
    out_scenes = out / "real" if (is_real and root != DEFAULT_SCENE_ROOT) else scenes_dir(scenes)
    out_scenes.mkdir(parents=True, exist_ok=True)
    jobs = [(c, scenes, identity, reader, split, str(root), str(out_scenes)) for c in crops]
    t0 = time.time()
    if workers == 1 or reader is not None:
        raw = [run_crop(j) for j in jobs]
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            raw = list(ex.map(run_crop, jobs, chunksize=4))
    missing = [(r["crop"], r["missing"]) for r in raw if "missing" in r]
    results = [r for r in raw if "missing" not in r]
    all_rows = [row for r in results for row in r["rows"]]
    with open(out / "diffs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_rows)
    with open(out / "causes.csv", "w", newline="") as f:
        w = csv.DictWriter(f, CAUSE_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_rows)
    by = defaultdict(list)
    for row in all_rows:
        by[(row["kind"], row["severity"])].append(row["crop"])
    with open(out / "by_kind.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["kind", "severity", "count", "crops", "examples"])
        for (kind, sev), cs in sorted(by.items(), key=lambda kv: (kv[0][1] != CRITICAL, -len(kv[1]), kv[0][0])):
            distinct = list(dict.fromkeys(cs))
            w.writerow([kind, sev, len(cs), len(distinct), ";".join(distinct[:EXAMPLES])])
    errors = [(r["crop"], r["error"]) for r in results if r["error"]]
    (out / "errors.txt").write_text("".join(f"=== {c}\n{tb}\n" for c, tb in errors))
    complete = [r for r in results if r["complete"]]
    kind_cause: dict = {}
    cause_total: dict = defaultdict(int)
    crit_cause: dict = defaultdict(int)
    reader_crit = defaultdict(int)
    reader_crit_in = defaultdict(int)  # without the marks the reader wrote from outside the crop
    for row in all_rows:
        kind_cause.setdefault(row["kind"], {}).setdefault(row["cause"], 0)
        kind_cause[row["kind"]][row["cause"]] += 1
        cause_total[row["cause"]] += 1
        if row["severity"] == CRITICAL:
            crit_cause[row["cause"]] += 1
            if row["cause"] == "reader":
                reader_crit[row["crop"]] += 1
                if "outside the crop" not in row.get("why", ""):
                    reader_crit_in[row["crop"]] += 1
    summary = {
        "name": name, "split": split, "scenes": str(scenes), "scene_root": str(root), "scenes_out": str(out_scenes), "identity": identity, "crops": len(results),
        "missing_scenes": len(missing), "missing_crops": [m[0] for m in missing[:400]],
        "complete_crops": len(complete), "read_errors": len(errors), "differences": len(all_rows),
        "critical_rows": sum(1 for r in all_rows if r["severity"] == CRITICAL),
        "minor_rows": sum(1 for r in all_rows if r["severity"] == "minor"),
        "all": _scores(results), "complete": _scores(complete),
        "main_metrics": list(METRICS), "strict_metrics": list(METRICS_STRICT),
        "causes": dict(cause_total), "causes_critical": dict(crit_cause), "kind_by_cause": kind_cause,
        "top_reader_crops": sorted(reader_crit.items(), key=lambda kv: -kv[1])[:10],
        "top_reader_crops_inside": sorted(reader_crit_in.items(), key=lambda kv: -kv[1])[:10],
        "seconds": round(time.time() - t0, 1),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def format_summary(s: dict) -> str:
    lines = [f"run {s['name']}: {s['crops']} crops ({s['complete_crops']} complete, {s['missing_scenes']} without a scene), "
             f"{s['read_errors']} read errors, {s['differences']} differences ({s['critical_rows']} critical, {s['minor_rows']} minor), {s['seconds']} s"]
    for part in ("all", "complete"):
        sc = s[part]
        lines.append(f"  {part:9s} " + "  ".join(f"{k.replace('accuracy', 'acc')}={sc[k]:.4f}" for k in ALL_METRICS))
    lines.append("  causes (all): " + ", ".join(f"{k} {v}" for k, v in sorted(s["causes"].items())))
    lines.append("  causes (critical): " + ", ".join(f"{k} {v}" for k, v in sorted(s["causes_critical"].items())))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", required=True, choices=P.ALLOWED)
    ap.add_argument("--scenes", default="perfect", help="perfect, or real (the línea scenes of 3B.3.1); also a folder under granular/reader/")
    ap.add_argument("--name", required=True)
    ap.add_argument("--crops", default=None, help="comma separated crop ids")
    ap.add_argument("--workers", type=int, default=2, help=f"processes, at most {MAX_WORKERS}")
    ap.add_argument("--scene-root", default=None, help="the root of the real scenes (index-<split>.json, lineas-<split>/, crops-<split>/); "
                    "default: env AITU_SCENE_ROOT, else the shared root. A non-default root writes the readings to runs/<name>/real/")
    ap.add_argument("--identity", action="store_true", help="the truth as the reading: must give 1.0 and no differences")
    a = ap.parse_args(argv)
    crops = a.crops.split(",") if a.crops else P.crops_of(a.split)
    for c in crops:
        if P.split_of(c) != a.split:
            print(f"{c}: split is {P.split_of(c)!r}, not {a.split}", file=sys.stderr)
            return 2
    s = run(crops, a.scenes, a.name, a.identity, workers=a.workers, split=a.split, scene_root=a.scene_root)
    print(format_summary(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
