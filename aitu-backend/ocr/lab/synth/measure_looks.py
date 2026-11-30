"""The look of the real prints, measured on real crops (08, Phase 4, task 4.4).

`measure_image(gray, ps)` gives the numbers of one grey crop (see README.md of this folder for how each is measured);
the command measures up to 30 crops per print and writes `looks.json`:

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.synth.measure_looks build
    cd aitu-backend && PYTHONPATH=ocr uv run python -m lab.synth.measure_looks image A.png B.png    # numbers of any image

Lengths are in staff spaces (ps); the crops are at 24 px per staff space. A number that cannot be measured on a crop is NaN.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage

OCR = Path(__file__).resolve().parents[2]
CROPS_DIR = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
MAX_PER_PRINT = 30

METRICS = [
    "line", "stem", "beam", "ramp", "line_jitter", "edge_jitter", "ink_level", "paper_level", "paper_noise", "paper_blot",
    "grey_per_ink", "speck_density", "speck_size", "hole_density", "gap_fraction", "gap_rate", "skew_deg", "curve",
    "ink_ratio",
]

NAN = float("nan")


def _runs(mask1d: np.ndarray):
    """(start, end exclusive) of the True runs of a 1-D bool array."""
    m = np.concatenate([[False], mask1d, [False]]).astype(np.int8)
    d = np.diff(m)
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def _nanmedian(a) -> float:
    a = np.asarray(a, dtype=float)
    a = a[np.isfinite(a)]
    return float(np.median(a)) if len(a) else NAN


def _mad_std(a) -> float:
    """Spread of a high-passed signal: the std of the values between its 5th and 95th percentile (a few columns where
    a stem or a head joins the line must not count)."""
    a = np.asarray(a, dtype=float)
    a = a[np.isfinite(a)]
    if len(a) < 5:
        return NAN
    lo, hi = np.percentile(a, [5, 95])
    return float(a[(a >= lo) & (a <= hi)].std())


def staff_lines(gray: np.ndarray, ps: float) -> list[dict]:
    """The staff lines: a horizontal opening of the ink (1.5 ps wide) keeps the long thin strokes; the rows where at
    least half of the width is kept and that make a cluster at most 0.35 ps high are lines. Each has `y` (centre row),
    `x0`, `x1` (its extent) and `rows`."""
    h, w = gray.shape
    b = (gray < 128).astype(np.uint8)
    k = max(3, int(round(1.5 * ps))) | 1
    opened = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((1, k), np.uint8))
    proj = opened.sum(1)
    rows = proj >= 0.5 * w
    out = []
    for r0, r1 in _runs(rows):
        if r1 - r0 > 0.35 * ps:
            continue
        cols = np.nonzero(opened[r0:r1].any(0))[0]
        yc = float(np.average(np.arange(r0, r1), weights=proj[r0:r1]))
        out.append({"y": yc, "x0": int(cols.min()), "x1": int(cols.max()), "rows": (r0, r1)})
    return out


def _line_columns(gray: np.ndarray, ln: dict, ps: float):
    """Per column of a staff line: thickness (px, the ink coverage summed over a band), centroid (px), clean flag, ramp
    pixels, and the columns where the line is absent (gap)."""
    h, w = gray.shape
    yc = int(round(ln["y"]))
    half = max(4, int(round(0.3 * ps)))
    y0, y1 = max(0, yc - half), min(h, yc + half + 1)
    cov = 1.0 - gray[y0:y1, ln["x0"]:ln["x1"] + 1].astype(np.float64) / 255.0
    ys = np.arange(y0, y1)[:, None]
    thick = cov.sum(0)
    cent = (cov * (ys + 0.5)).sum(0) / np.maximum(thick, 1e-9)
    clean = (cov[:2].max(0) < 0.1) & (cov[-2:].max(0) < 0.1) & (thick > 1.0)
    mid = ((cov > 0.1) & (cov < 0.9)).sum(0) / 2.0
    c = len(ys) // 2
    present = (cov[max(0, c - 2):c + 3] > 0.5).any(0)
    return thick, cent, clean, mid, present


def measure_lines(gray: np.ndarray, ps: float) -> dict:
    """Staff line thickness, edge ramp, jitters, gaps, skew and curve of one crop."""
    lines = staff_lines(gray, ps)
    res = {k: NAN for k in ("line", "ramp", "line_jitter", "edge_jitter", "gap_fraction", "gap_rate", "skew_deg", "curve")}
    res["n_lines"] = len(lines)
    if not lines:
        return res
    th, rp, lj, ej, gf, gr, sk, cu = [], [], [], [], [], [], [], []
    for ln in lines:
        thick, cent, clean, mid, present = _line_columns(gray, ln, ps)
        n = len(thick)
        if n < 2 * ps:
            continue
        # gaps: columns of the extent where no ink is at the centre of the line
        gaps = _runs(~present)
        gf.append(float(sum(e - s for s, e in gaps)) / n)
        gr.append(len(gaps) / (n / ps) * 10.0)
        if clean.sum() < 0.3 * ps:
            continue
        xs = np.nonzero(clean)[0].astype(float)
        t, c, m = thick[clean], cent[clean], mid[clean]
        th.append(float(np.median(t)))
        rp.append(float(np.mean(m)))
        # skew and curve: fit of the centroid, a second pass without the outliers
        if len(xs) > 2 * ps:
            p = np.polyfit(xs, c, 1)
            ok = np.abs(c - np.polyval(p, xs)) < 1.5
            if ok.sum() > 2 * ps:
                p = np.polyfit(xs[ok], c[ok], 1)
                sk.append(math.degrees(math.atan(p[0])))
                q = np.polyfit(xs[ok], c[ok], 2)
                span = xs[ok].max() - xs[ok].min()
                lin = np.polyval(np.polyfit(xs[ok], np.polyval(q, xs[ok]), 1), xs[ok])
                cu.append(float(np.ptp(np.polyval(q, xs[ok]) - lin)) / ps if span > 6 * ps else NAN)
        # jitter: spread of the high-pass of thickness and of centroid (15 columns median)
        if len(t) > 30:
            lj.append(_mad_std(t - ndimage.median_filter(t, 15, mode="nearest")))
            ej.append(_mad_std(c - ndimage.median_filter(c, 15, mode="nearest")))
    res["line"] = _nanmedian(th) / ps
    res["ramp"] = _nanmedian(rp) / ps
    res["line_jitter"] = _nanmedian(lj) / ps
    res["edge_jitter"] = _nanmedian(ej) / ps
    res["gap_fraction"] = float(np.mean(gf)) if gf else NAN
    res["gap_rate"] = float(np.mean(gr)) if gr else NAN
    res["skew_deg"] = _nanmedian(sk)
    res["curve"] = _nanmedian(cu)
    return res


def measure_stem(gray: np.ndarray, ps: float, lines: list[dict]) -> float:
    """Stem thickness: vertical strokes at least 2 ps long (a vertical opening) that are not a bar line (not from the
    top line to the bottom line of a staff, nor longer than 5 ps); the median over rows of the coverage of a 16 px window
    around the stroke, only where the window ends on paper and not on a staff line row."""
    h, w = gray.shape
    b = (gray < 128).astype(np.uint8)
    k = max(3, int(round(2.0 * ps))) | 1
    op = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((k, 1), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(op, connectivity=8)
    ys = np.array([ln["y"] for ln in lines])
    tops = []
    if len(ys) >= 5:
        # five lines apart by about one staff space
        for i in range(len(ys) - 4):
            d = np.diff(ys[i:i + 5])
            if np.all(np.abs(d - ps) < 0.25 * ps):
                tops.append((ys[i], ys[i + 4]))
    cov = 1.0 - gray.astype(np.float64) / 255.0
    W = max(6, int(round(0.35 * ps)))
    meds = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if bw > 0.6 * ps or bh > 5.0 * ps:
            continue
        if any(abs(y - t) < 0.4 * ps and abs(y + bh - bt) < 0.4 * ps for t, bt in tops):
            continue
        vals = []
        for r in range(y + int(0.15 * bh), y + int(0.85 * bh)):
            if any(abs(r - yy) <= 3 for yy in ys):
                continue
            xs = np.nonzero(lab[r] == i)[0]
            if not len(xs):
                continue
            cx = int(round(xs.mean()))
            a, z = cx - W, cx + W + 1
            if a < 0 or z > w:
                continue
            seg = cov[r, a:z]
            if seg[0] > 0.1 or seg[-1] > 0.1:
                continue
            vals.append(seg.sum())
        if len(vals) >= 4:
            meds.append(float(np.median(vals)))
    return _nanmedian(meds) / ps


def measure_beam(gray: np.ndarray, ps: float) -> float:
    """Beam thickness: horizontal strokes at least 1.8 ps long and at least 0.3 ps thick (two openings); the median
    over columns of the coverage of the column window around the stroke (clean ends only), divided by the cosine of
    the slope. NaN when the crop has no beam."""
    h, w = gray.shape
    b = (gray < 128).astype(np.uint8)
    kx = max(3, int(round(1.8 * ps))) | 1
    ky = max(3, int(round(0.3 * ps))) | 1
    op = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((1, kx), np.uint8))
    op = cv2.morphologyEx(op, cv2.MORPH_OPEN, np.ones((ky, 1), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(op, connectivity=8)
    cov = 1.0 - gray.astype(np.float64) / 255.0
    meds = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if bw < 1.8 * ps or bh > 2.5 * ps:
            continue
        vals = []
        for c in range(x + int(0.15 * bw), x + int(0.85 * bw)):
            rr = np.nonzero(lab[:, c] == i)[0]
            if not len(rr):
                continue
            a, z = max(0, rr.min() - 3), min(h, rr.max() + 4)
            seg = cov[a:z, c]
            if seg[0] > 0.1 or seg[-1] > 0.1:
                continue
            vals.append(seg.sum())
        if len(vals) >= 6:
            cs = np.arange(x, x + bw, 3)
            mid = np.array([np.nonzero(lab[:, c] == i)[0].mean() for c in cs])
            slope = float(np.polyfit(cs, mid, 1)[0]) if len(cs) > 3 else 0.0
            meds.append(float(np.median(vals)) * math.cos(math.atan(slope)))
    return _nanmedian(meds) / ps


def measure_grey(gray: np.ndarray) -> dict:
    """Grey levels of ink and paper, paper texture, grey pixels per ink pixel."""
    b = gray < 128
    core = cv2.erode(b.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    ink = float(np.median(gray[core])) if core.any() else NAN
    paper_mask = gray > 155
    paper = float(np.median(gray[paper_mask])) if paper_mask.any() else NAN
    far = ~cv2.dilate((gray < 200).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    pn = float(gray[far].std()) if far.sum() > 100 else NAN
    blot = NAN
    pm = far.astype(np.float64)
    if pm.mean() > 0.3:
        num = cv2.GaussianBlur(gray.astype(np.float64) * pm, (0, 0), 8)
        den = cv2.GaussianBlur(pm, (0, 0), 8)
        ok = den > 0.6
        if ok.sum() > 100:
            blot = float((num[ok] / den[ok]).std())
    grey = float(((gray > 30) & (gray < 225)).mean() / max(b.mean(), 1e-9))
    return {"ink_level": ink, "paper_level": paper, "paper_noise": pn, "paper_blot": blot, "grey_per_ink": grey,
            "ink_ratio": float(b.mean()), "levels": int(len(np.unique(gray)))}


def measure_specks(gray: np.ndarray, ps: float) -> dict:
    """Isolated ink dots of at most 0.04 ps2 (density per 100 000 px, size = mean sqrt(area) in ps) and white holes
    inside the ink of at most 0.04 ps2 (per 1 000 ink px)."""
    b = (gray < 128).astype(np.uint8)
    amax = 0.04 * ps * ps
    n, _, st, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    a = st[1:, cv2.CC_STAT_AREA]
    bw, bh = st[1:, cv2.CC_STAT_WIDTH], st[1:, cv2.CC_STAT_HEIGHT]
    sp = (a <= amax) & (bw <= 0.35 * ps) & (bh <= 0.35 * ps)
    size = float(np.mean(np.sqrt(a[sp]))) / ps if sp.any() else NAN
    dens = float(sp.sum()) / gray.size * 1e5
    n2, _, st2, _ = cv2.connectedComponentsWithStats(1 - b, connectivity=4)
    h, w = gray.shape
    x, y = st2[1:, cv2.CC_STAT_LEFT], st2[1:, cv2.CC_STAT_TOP]
    a2 = st2[1:, cv2.CC_STAT_AREA]
    inside = (x > 0) & (y > 0) & (x + st2[1:, cv2.CC_STAT_WIDTH] < w) & (y + st2[1:, cv2.CC_STAT_HEIGHT] < h)
    holes = int(((a2 <= amax) & inside).sum())
    return {"speck_density": dens, "speck_size": size, "hole_density": holes / max(int(b.sum()), 1) * 1e3}


def coarse_skew(g: np.ndarray, ps: float) -> float:
    """The angle (degrees, -1.2 to 1.2, step 0.1) that makes the staff lines sharpest: the one that maximises the sum of
    squares of the row projection of the long horizontal strokes after a rotation. Only used when it is large enough to
    spread a line over several rows (then the crop is straightened before measuring)."""
    b = (g < 128).astype(np.uint8)
    k = max(3, int(round(1.5 * ps))) | 1
    op = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((1, k), np.uint8))
    h, w = op.shape
    best, ba = -1.0, 0.0
    for a in np.arange(-1.2, 1.21, 0.1):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), float(a), 1.0)
        r = cv2.warpAffine(op, M, (w, h), flags=cv2.INTER_NEAREST)
        sc = float((r.sum(1).astype(np.float64) ** 2).sum())
        if sc > best:
            best, ba = sc, float(a)
    return ba


def measure_image(gray: np.ndarray, ps: float = 24.0) -> dict:
    """All the numbers of one grey crop (uint8, white 255). Lengths in staff spaces. A crop whose lines slope by more than
    0.15 degrees is straightened first (nearest-neighbour rotation about the centre, border replicated; no jitter then) so that each line is found."""
    g = np.asarray(gray)
    if g.ndim == 3:
        g = np.asarray(cv2.cvtColor(g[..., :3], cv2.COLOR_RGB2GRAY))
    g = g.astype(np.uint8)
    g0, pre = g, 0.0
    if not staff_lines(g, ps) or abs(coarse_skew(g, ps)) > 0.15:
        a = coarse_skew(g, ps)
        if abs(a) > 0.15:
            h, w = g.shape
            M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
            g = cv2.warpAffine(g, M, (w, h), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_REPLICATE)
            pre = a
    out = measure_lines(g, ps)
    if pre and math.isfinite(out["skew_deg"]):
        out["skew_deg"] = out["skew_deg"] - pre  # cv2 angle > 0 turns the image counter-clockwise
    if pre:  # a straightened crop keeps its grey values (nearest) but its edges step by half a pixel: no jitter number
        out["line_jitter"] = out["edge_jitter"] = NAN
    lines = staff_lines(g, ps)
    out["stem"] = measure_stem(g, ps, lines)
    out["beam"] = measure_beam(g, ps)
    out.update(measure_grey(g0))
    out.update(measure_specks(g, ps))
    return out


def _quant(v: list[float]) -> dict | None:
    a = np.asarray([x for x in v if x is not None and math.isfinite(x)], dtype=float)
    if not len(a):
        return None
    p10, med, p90 = np.percentile(a, [10, 50, 90])
    return {"median": round(float(med), 4), "p10": round(float(p10), 4), "p90": round(float(p90), 4), "n": int(len(a))}


def _kind(pdf: dict, levels: int) -> str:
    if pdf["kind"] == "vector" or (pdf["kind"] == "mixed" and pdf["bpc"] != "1"):
        return "vector"
    return {"1": "bit1"}.get(pdf["bpc"], "grey")


def real_crops(include_test: bool = False):
    """(row of crops.jsonl, row of pdfs.csv, row of prints.csv) for every crop whose PDF is not a test PDF."""
    pdfs = {r["pdf_id"]: r for r in csv.DictReader(open(OCR / "dataset/inventory/pdfs.csv"))}
    test = {r["pdf_id"] for r in csv.DictReader(open(OCR / "dataset/test-pdfs.csv"))}
    for line in open(OCR / "dataset/samples/crops.jsonl"):
        r = json.loads(line)
        if not include_test and r["pdf_id"] in test:
            continue
        if r.get("synthetic"):
            continue
        yield r, pdfs[r["pdf_id"]]


def build(out: Path, per_print: int = MAX_PER_PRINT) -> dict:
    by_print: dict[str, list] = defaultdict(list)
    for r, p in real_crops():
        by_print[p["print_id"]].append((r, p))
    prints, pooled = {}, defaultdict(list)
    for pid, rows in sorted(by_print.items()):
        rows = sorted(rows, key=lambda t: t[0]["id"])
        step = max(1, math.ceil(len(rows) / per_print))
        rows = rows[::step][:per_print]
        meas = []
        for r, p in rows:
            ps = float(r.get("px_per_space") or 24.0)
            from PIL import Image
            g = np.asarray(Image.open(CROPS_DIR / r["image"]).convert("L"))
            m = measure_image(g, ps)
            m["id"] = r["id"]
            meas.append(m)
        kind = _kind(rows[0][1], 0)
        stats = {k: _quant([m[k] for m in meas]) for k in METRICS}
        prints[pid] = {"kind": kind, "bpc": rows[0][1]["bpc"], "pdfs": sorted({p["pdf_id"] for _, p in rows}),
                       "n_crops": len(meas), "n_crops_in_dataset": len(by_print[pid]),
                       "staff_space_px_native": rows[0][1]["staff_space_px"], "stats": stats}
        for m in meas:
            for k in METRICS:
                pooled[k].append(m[k])
    pooled_out = {}
    for k in METRICS:
        a = np.asarray([x for x in pooled[k] if math.isfinite(x)])
        if not len(a):
            continue
        medians = [prints[p]["stats"][k]["median"] for p in prints if prints[p]["stats"][k]]
        pooled_out[k] = {**_quant(a), "min": round(float(a.min()), 4), "max": round(float(a.max()), 4),
                         "print_median_min": round(min(medians), 4), "print_median_max": round(max(medians), 4),
                         "n_prints": len(medians)}
    doc = {
        "version": 1, "px_per_space": 24.0,
        "note": "lengths in staff spaces, grey levels 0..255, skew in degrees; see README.md; stats per print over up to 30 crops",
        "prints": prints, "pooled": pooled_out,
        "renderer": {  # the ranges the renderer (G1) draws its clean shapes with (p10 to p90 pooled, thickness before noise)
            "staff_line": [pooled_out["line"]["p10"], pooled_out["line"]["p90"]],
            "stem": [pooled_out["stem"]["p10"], pooled_out["stem"]["p90"]],
            "beam": [pooled_out["beam"]["p10"], pooled_out["beam"]["p90"]] if "beam" in pooled_out else None,
        },
    }
    out.write_text(json.dumps(doc, indent=1, sort_keys=False))
    return doc


def main(argv: list[str]) -> None:
    if argv and argv[0] == "image":
        from PIL import Image
        for f in argv[1:]:
            m = measure_image(np.asarray(Image.open(f).convert("L")))
            print(f, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()})
        return
    out = Path(__file__).with_name("looks.json")
    doc = build(out)
    print("wrote", out, len(doc["prints"]), "prints")
    for k, v in doc["pooled"].items():
        print(f"{k:14s} p10 {v['p10']:9.4f} med {v['median']:9.4f} p90 {v['p90']:9.4f} min {v['min']:9.4f} max {v['max']:9.4f} n {v['n']}")


if __name__ == "__main__":
    main(sys.argv[1:])
