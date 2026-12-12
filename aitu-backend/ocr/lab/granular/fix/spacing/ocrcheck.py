"""Our OCR on our own rendering (3B.4.6): a rendering whose note heads stand elsewhere than in the original shows a rendering error.

    cd aitu-backend && PYTHONPATH=ocr:src OMP_NUM_THREADS=3 taskset -c 28-31 .venv/bin/python -m lab.granular.fix.spacing.ocrcheck \
        --readings DIR --out DIR --name NAME [--limit N] [--modes today,layout] [--device cpu] [--looks 5]

For every crop of ``--readings`` (``<crop>.ann`` + ``<crop>.boxes.json``) the reading is drawn (``today``: the engine's own gaps,
``layout``: the layout built from the boxes, drawn at the original's x), the drawing is made a PNG at 24 px a staff space (the SVG of the
engine has 10 px a space: scale 2.4) and the heads are detected on it with the head peaks of the Grupos network (``g234``, the delivered
ensemble; the ``cabezas`` of ``det/grupos/predict.py``, at score 0.3 or more).

* Each drawn head (the engine's x, y; PNG px = (x + 3.0) * 24, y * 24) takes the nearest detection (one detection a head) within
  ``TOL`` staff spaces; a drawn head with none is "not found", a detection no drawn head took is "extra".
* ``eng`` = detected x - the engine's x of that head (staff spaces): what an OCR sees against what we measure (``measure.py``).
* The reading's heads (the reader's boxes) are compared with the detections that took their drawn head: d = detected x - the
  original's box centre; offset = median of d over the crop; error = |d - offset| (staff spaces).

Written to ``<out>/<name>/``: ``crops.jsonl`` (a row a crop, one entry a mode), ``summary.md``, ``look/<crop>.<mode>.png`` (the drawing with the
detections as red boxes and the original's x after the offset as green boxes, for ``--looks`` crops: the worst 3 of the last mode and
crops around its median).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr import drawing as D
from aitu_ocr.annotation import parse
from aitu_ocr.second_pass import second_pass

from . import layout as LY

SPACE = LY.SPACE
PX_SCALE = SPACE / D.PX_PER_SPACE  # the PNG scale: 2.4 -> 24 px a staff space
MARGIN = 3.0  # the engine's margin (staff spaces), added to every x of the SVG
TOL = 0.6  # a detection takes a drawn head within this many staff spaces
HEAD_THR = 0.3  # the head peak threshold of the Grupos decode
RUN = "g234"
MODES = ("today", "layout")


# ------------------------------------------------------------------ pure parts (tested without the network)

def match(drawn: list[tuple[float, float]], dets: list[tuple[float, float]], tol: float) -> list[int | None]:
    """For each drawn head (x, y) the index of the detection (x, y) it takes, or None: the pairs within ``tol`` (same unit), the closest
    pairs first, one detection a head."""
    pairs = sorted(((np.hypot(dx - ex, dy - ey), i, j) for i, (dx, dy) in enumerate(drawn) for j, (ex, ey) in enumerate(dets)), key=lambda t: t[0])
    took: list[int | None] = [None] * len(drawn)
    used: set[int] = set()
    for d, i, j in pairs:
        if d > tol:
            break
        if took[i] is None and j not in used:
            took[i] = j
            used.add(j)
    return took


def offset_errors(pairs: list[tuple[float, float]]) -> tuple[float, list[float]]:
    """(offset, errors) of (original x, detected x) pairs: offset = median of detected - original, errors = |detected - original - offset|."""
    if not pairs:
        return 0.0, []
    off = statistics.median(d - o for o, d in pairs)
    return off, [abs(d - o - off) for o, d in pairs]


def crop_numbers(rows: list[dict], n_drawn: int, n_extra: int) -> dict:
    """The numbers of one crop: ``rows`` = the reading's heads {"orig", "drawn" (engine x or None), "det" (detected x or None)} in staff spaces;
    ``n_drawn`` = every head drawn, ``n_extra`` = detections that no drawn head took."""
    ok = [r for r in rows if r["det"] is not None]
    off, errs = offset_errors([(r["orig"], r["det"]) for r in ok])
    eng = [r["det"] - (r["drawn"] + MARGIN) for r in ok if r["drawn"] is not None]
    a = np.asarray(errs)
    return {
        "heads": len(rows), "matched": len(ok), "not_found": len(rows) - len(ok), "n_drawn": n_drawn, "extra": n_extra,
        "offset": round(off, 4) if ok else None,
        "mean": round(float(a.mean()), 4) if len(a) else None, "p90": round(float(np.percentile(a, 90)), 4) if len(a) else None, "max": round(float(a.max()), 4) if len(a) else None,
        "eng_mean": round(float(np.mean(np.abs(eng))), 4) if eng else None, "eng_max": round(float(np.max(np.abs(eng))), 4) if eng else None,
        "eng_bias": round(float(np.mean(eng)), 4) if eng else None,
    }


# ------------------------------------------------------------------ the drawing and the detection

def render_png(ann_text: str, layout: dict | None):
    """(grey PNG array at 24 px a space, {(frame, midi, staff): [(x, y)]} the drawn heads in staff spaces (engine x, y from the top of the SVG), note_of, ann)."""
    from aitu_backend.sheet.engrave import frames as E
    from aitu_backend.sheet.engrave.glyphs import box
    from aitu_backend.sheet.engrave.svg import to_svg

    res = second_pass([ann_text])
    places = ({}, {}, {}) if layout is None else D.places_of([ann_text], res.note_of, res.sheet, layout)
    width = min(D.MAX_WIDTH, D.natural_width(res.sheet, places) + D.SLACK)
    width = D._one_line_width(res.sheet, places, width)
    eng = E.draw(E.plan(res.sheet, D._options(width, places)))
    svg = to_svg(eng, px_per_space=D.PX_PER_SPACE, note_ids=False)
    heads: dict[tuple[int, int, int], list[tuple[float, float]]] = {}
    for sysm in eng.systems:
        top = sysm.top
        off = {0: top, 1: top, 2: top + sysm.bass_top}
        if sysm.extra_top is not None:
            off[3] = top + sysm.extra_top
        if sysm.extra2_top is not None:
            off[4] = top + sysm.extra2_top
        for p in sysm.prims:
            if p.kind != "g" or not p.ref or not p.data[0].startswith("notehead"):
                continue
            name, x, y, sc, _ = p.data
            b = box(name)
            cx, cy = x + (b.left + b.right) * sc / 2, y + off[p.staff] - (b.top + b.bottom) * sc / 2  # glyph y is up from the baseline
            for ref in p.ref.split():
                parts = ref.split(":")
                staff = int(parts[2]) if len(parts) > 2 else p.staff
                heads.setdefault((int(parts[0]), int(parts[1]), staff), []).append((cx, cy))
    grey = cv2.imdecode(np.frombuffer(D.to_png(svg, scale=PX_SCALE), np.uint8), cv2.IMREAD_GRAYSCALE)
    return grey, heads, res.note_of, parse(ann_text)


class HeadDetector:
    """The head peaks of the Grupos network (the ``cabezas`` of ``predict.decode``) without the grupos' decode: [(cx, cy, score, box)] in px."""

    def __init__(self, run: str = RUN, device: str = "cpu", threads: int = 3):
        import torch

        from lab.granular.det.grupos import predict as GP

        torch.set_num_threads(threads)
        self.GP = GP
        self.det = GP.Detector(GP.weights_of(run), device)
        self.weights = [str(w) for w in GP.weights_of(run)]

    def heads(self, grey: np.ndarray) -> list[tuple[float, float, float, list[float]]]:
        GP = self.GP
        m = self.det.raw(grey)
        out = []
        for iy, ix in GP.peaks(m["head"], HEAD_THR):
            dx, dy, bw, bh = m["head_reg"][:, iy, ix]
            cx, cy = (ix + 0.5) * GP.STRIDE + dx * GP.SP, (iy + 0.5) * GP.STRIDE + dy * GP.SP
            bw, bh = max(bw, 0.3) * GP.SP, max(bh, 0.3) * GP.SP
            out.append((float(cx), float(cy), float(m["head"][iy, ix]), [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]))
        return out


def read_rows(boxes: dict, ann, note_of, heads: dict) -> list[dict]:
    """The reading's heads (boxes without ``est``): {"line", "part", "unit", "head", "name", "orig" (box centre x, staff spaces), "cands" [(x, y)] drawn}."""
    col_of = {(c.line or 0) - 1: ci for ci, c in enumerate(ann.columns)}
    rows = []
    for h in boxes.get("heads", []):
        if h.get("est") or not h.get("box"):
            continue
        ci = col_of.get(h["line"])
        n = note_of.get((0, ci, h["part"], h["unit"], h["head"])) if ci is not None else None
        if n is None or n.frame is None:
            continue
        x0, _, x1, _ = h["box"]
        rows.append({"line": h["line"], "part": h["part"], "unit": h["unit"], "head": h["head"], "name": h.get("name"), "grace": bool(n.grace),
                     "orig": (x0 + x1) / 2 / SPACE, "key": (n.frame, n.midi, n.staff), "cands": heads.get((n.frame, n.midi, n.staff)) or []})
    return rows


def check_crop(ann_text: str, boxes: dict, layout: dict | None, det: HeadDetector, keep: bool = False) -> dict:
    """The numbers of one crop and mode (+ the picture data when ``keep``). Raises when the drawing fails."""
    t0 = time.time()
    grey, heads, note_of, ann = render_png(ann_text, layout)
    t_draw = time.time() - t0
    t1 = time.time()
    dets = det.heads(grey)
    t_det = time.time() - t1
    rows = read_rows(boxes, ann, note_of, heads)
    drawn = [(k, x, y) for k, v in heads.items() for x, y in v]  # every drawn head
    took = match([((x + MARGIN) * SPACE, y * SPACE) for _, x, y in drawn], [(d[0], d[1]) for d in dets], TOL * SPACE)
    took_of = {(k, x, y): took[i] for i, (k, x, y) in enumerate(drawn)}
    # the offset first from the original and the drawn x of the heads (as ``measure`` picks the drawn head of a note drawn twice)
    ds = [statistics.fmean(x for x, _ in r["cands"]) - r["orig"] for r in rows if r["cands"]]
    off0 = statistics.median(ds) if ds else 0.0
    out_rows = []
    for r in rows:
        if not r["cands"]:
            out_rows.append({**{k: r[k] for k in ("line", "part", "unit", "head", "name", "grace", "orig")}, "drawn": None, "det": None, "det_box": None, "y": None})
            continue
        cx, cy = min(r["cands"], key=lambda c: abs(c[0] - r["orig"] - off0))
        j = took_of[(r["key"], cx, cy)]
        out_rows.append({**{k: r[k] for k in ("line", "part", "unit", "head", "name", "grace", "orig")}, "drawn": cx, "det": None if j is None else dets[j][0] / SPACE,
                         "det_box": None if j is None else dets[j][3], "y": cy * SPACE})
    n_extra = len(dets) - sum(t is not None for t in took)
    res = crop_numbers(out_rows, len(drawn), n_extra)
    res["not_found_drawn"] = sum(t is None for t in took)  # drawn heads (of the reading or not) with no detection
    res["seconds_draw"], res["seconds_detect"] = round(t_draw, 3), round(t_det, 3)
    res["worst"] = [
        {k: r[k] for k in ("line", "part", "unit", "head", "name", "grace")} | {"err": round(e, 3), "orig": round(r["orig"], 3), "det": round(r["det"], 3)}
        for e, r in sorted(((abs(r["det"] - r["orig"] - (res["offset"] or 0.0)), r) for r in out_rows if r["det"] is not None), key=lambda t: -t[0])[:3]
    ]
    if keep:
        used = {t for t in took if t is not None}
        res["_pic"] = {"grey": grey, "dets": dets, "rows": out_rows, "extra": [j for j in range(len(dets)) if j not in used], "offset": res["offset"] or 0.0}
    return res


def look(pic: dict, path: Path) -> None:
    """The drawing with the detections (red boxes; the extra ones with a thick line) and the original's x after the offset (green: the detection's
    box moved to orig + offset, at the detection's y)."""
    img = cv2.cvtColor(pic["grey"], cv2.COLOR_GRAY2BGR)
    for j, (_, _, _, b) in enumerate(pic["dets"]):
        cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), (0, 0, 255), 3 if j in pic["extra"] else 1)
    for r in pic["rows"]:
        if r["det"] is None or r["det_box"] is None:
            if r["drawn"] is not None:  # not found: a green cross at the drawn head
                x, y = int((r["drawn"] + MARGIN) * SPACE), int(r["y"])
                cv2.drawMarker(img, (x, y), (0, 160, 0), cv2.MARKER_TILTED_CROSS, 18, 2)
            continue
        b = r["det_box"]
        shift = (r["orig"] + pic["offset"] - r["det"]) * SPACE
        cv2.rectangle(img, (int(b[0] + shift), int(b[1])), (int(b[2] + shift), int(b[3])), (0, 170, 0), 1)
    cv2.imwrite(str(path), img)


# ------------------------------------------------------------------ the summary

def _mode_summary(rows: list[dict], mode: str) -> dict:
    ok = [r[mode] for r in rows if mode in r and "error" not in r[mode] and r[mode]["mean"] is not None]
    means = [s["mean"] for s in ok]
    fl = lambda key: [s[key] for s in ok if s[key] is not None]
    done = [r[mode] for r in rows if mode in r and "error" not in r[mode]]
    return {
        "crops": len(rows), "measured": len(ok), "errors": sum(mode in r and "error" in r[mode] for r in rows),
        "heads": sum(s["heads"] for s in done), "matched": sum(s["matched"] for s in done), "not_found": sum(s["not_found"] for s in done),
        "n_drawn": sum(s["n_drawn"] for s in done), "not_found_drawn": sum(s["not_found_drawn"] for s in done), "extra": sum(s["extra"] for s in done),
        "mean_of_means": statistics.fmean(means) if means else None, "median_mean": statistics.median(means) if means else None,
        "share_mean": sum(m <= 0.5 for m in means) / len(means) if means else None,
        "mean_max": statistics.fmean(fl("max")) if ok else None, "median_max": statistics.median(fl("max")) if ok else None,
        "eng_mean": statistics.fmean(fl("eng_mean")) if fl("eng_mean") else None, "eng_median": statistics.median(fl("eng_mean")) if fl("eng_mean") else None,
        "eng_max": max(fl("eng_max")) if fl("eng_max") else None, "eng_bias": statistics.fmean(fl("eng_bias")) if fl("eng_bias") else None,
        "seconds_draw": statistics.fmean(s["seconds_draw"] for s in done) if done else None, "seconds_detect": statistics.fmean(s["seconds_detect"] for s in done) if done else None,
    }


def summarize(rows: list[dict], name: str, modes: tuple[str, ...], meta: dict) -> str:
    S = {m: _mode_summary(rows, m) for m in modes}
    fmt = lambda v, p=3: "-" if v is None else (f"{v:.{p}f}" if isinstance(v, float) else str(v))
    pct = lambda v: "-" if v is None else f"{100 * v:.1f}%"
    L = [f"# ocr check: {name}", "", f"{len(rows)} crops. Detector: {meta['run']} ({', '.join(meta['weights'])}), device {meta['device']}, heads at score >= {HEAD_THR}; a drawn head takes the nearest detection within {TOL} staff spaces.",
         "Error = |detected x - original x - crop offset| of each head of the reading, in staff spaces (24 px). `eng` = detected x - the engine's x of the same head (no offset).", "",
         "| | " + " | ".join(modes) + " |", "|---" * (len(modes) + 1) + "|"]
    lines = [
        ("crops measured", "measured", str), ("crops with a drawing / detection error", "errors", str), ("heads of the reading (with a drawn head)", "heads", str),
        ("heads found by the OCR", "matched", str), ("heads of the reading not found", "not_found", str), ("heads drawn (all)", "n_drawn", str),
        ("drawn heads with no detection", "not_found_drawn", str), ("detections with no drawn head", "extra", str),
        ("mean of the crop means", "mean_of_means", fmt), ("median crop mean", "median_mean", fmt), ("crops with mean <= 0.5", "share_mean", pct),
        ("mean of the crop max", "mean_max", fmt), ("median crop max", "median_max", fmt),
        ("eng: mean of the crop mean |detected - engine|", "eng_mean", fmt), ("eng: median crop mean", "eng_median", fmt), ("eng: largest |detected - engine|", "eng_max", fmt), ("eng: mean signed bias", "eng_bias", fmt),
        ("drawing seconds a crop", "seconds_draw", fmt), ("detector seconds a crop", "seconds_detect", fmt),
    ]
    for label, key, fn in lines:
        L.append(f"| {label} | " + " | ".join(fn(S[m][key]) for m in modes) + " |")
    if len(modes) == 2:
        both = [r for r in rows if all(m in r and "error" not in r[m] and r[m]["mean"] is not None for m in modes)]
        delta = [r[modes[1]]["mean"] - r[modes[0]]["mean"] for r in both]
        L += ["", f"Of {len(both)} crops measured in both modes: {modes[1]} better by more than 0.05 of mean in {sum(d < -0.05 for d in delta)}, worse in {sum(d > 0.05 for d in delta)}, within 0.05 in {sum(abs(d) <= 0.05 for d in delta)}."]
    for m in modes:
        ok = sorted((r for r in rows if m in r and "error" not in r[m] and r[m]["mean"] is not None), key=lambda r: -r[m]["mean"])[:10]
        L += ["", f"## 10 worst crops, {m}", "", "| crop | heads | found | extra | mean | max | eng mean |", "|---|---|---|---|---|---|---|"]
        for r in ok:
            s = r[m]
            L.append(f"| {r['crop']} | {s['heads']} | {s['matched']} | {s['extra']} | {s['mean']:.3f} | {s['max']:.3f} | {fmt(s['eng_mean'])} |")
    errs = [(r["crop"], m, r[m]["error"]) for r in rows for m in modes if m in r and "error" in r[m]]
    if errs:
        L += ["", "## errors", ""] + [f"- {c} ({m}): {e}" for c, m, e in errs[:30]]
    return "\n".join(L) + "\n"


def run(readings: Path, out: Path, name: str, limit: int | None = None, modes: tuple[str, ...] = MODES, device: str = "cpu", threads: int = 3, looks: int = 5) -> list[dict]:
    names = sorted(p.name[: -len(".ann")] for p in readings.glob("*.ann"))
    if limit:
        names = names[:limit]
    dest = out / name
    (dest / "look").mkdir(parents=True, exist_ok=True)
    det = HeadDetector(RUN, device, threads)
    rows, absent = [], []
    texts: dict[str, tuple[str, dict, dict | None]] = {}
    with open(dest / "crops.jsonl", "w") as f:
        for i, crop in enumerate(names):
            ap, bp = readings / f"{crop}.ann", readings / f"{crop}.boxes.json"
            if not ap.is_file() or not bp.is_file():
                absent.append(crop)
                continue
            text, boxes = ap.read_text(encoding="utf-8"), json.loads(bp.read_text())
            try:
                lay = LY.build(text, boxes, None, crop)
            except Exception as e:  # noqa: BLE001
                lay = None
                row = {"crop": crop, **{m: {"error": f"layout: {type(e).__name__}: {str(e)[:150]}"} for m in modes if m == "layout"}}
            else:
                row = {"crop": crop}
            texts[crop] = (text, boxes, lay)
            for m in modes:
                if m in row:
                    continue
                try:
                    row[m] = {k: v for k, v in check_crop(text, boxes, lay if m == "layout" else None, det).items() if not k.startswith("_")}
                except Exception as e:  # noqa: BLE001 - a crop whose drawing or detection fails is counted
                    row[m] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            if (i + 1) % 20 == 0:
                print(f"{i + 1}/{len(names)}", file=sys.stderr, flush=True)
    meta = {"run": RUN, "weights": det.weights, "device": device}
    summary = summarize(rows, name, modes, meta)
    if absent:
        summary += f"\n{len(absent)} crops without a reading or boxes in {readings}: " + ", ".join(absent[:8]) + "\n"
    (dest / "summary.md").write_text(summary, encoding="utf-8")
    # the pictures: the worst 3 and the crops around the median of the last mode, drawn again in every mode
    last = modes[-1]
    ranked = sorted((r for r in rows if last in r and "error" not in r[last] and r[last]["mean"] is not None), key=lambda r: -r[last]["mean"])
    chosen = [r["crop"] for r in ranked[:3]]
    mid = len(ranked) // 2
    chosen += [r["crop"] for r in ranked[mid : mid + max(0, looks - 3)]]
    for crop in chosen[:looks]:
        text, boxes, lay = texts[crop]
        for m in modes:
            if m == "layout" and lay is None:
                continue
            try:
                look(check_crop(text, boxes, lay if m == "layout" else None, det, keep=True)["_pic"], dest / "look" / f"{crop}.{m}.png")
            except Exception as e:  # noqa: BLE001
                print(f"look {crop} {m}: {e}", file=sys.stderr)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--readings", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--modes", default=",".join(MODES), help="today, layout or both (the last one picks the look crops)")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--looks", type=int, default=5)
    a = ap.parse_args(argv)
    run(a.readings, a.out, a.name, a.limit, tuple(a.modes.split(",")), a.device, a.threads, a.looks)
    print((a.out / a.name / "summary.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
