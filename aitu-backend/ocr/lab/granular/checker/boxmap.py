"""The box file of a crop (README section 2): every head of an annotation with a box in the pixels of the crop.

``boxmap(ann_text, ocr) -> dict`` aligns the heads of the annotation (a truth, a planted text or a reading) to the heads of the OCR of the
crop: the OCR heads are clustered into x columns, the columns of the annotation are aligned to them in order (dynamic programming), then
the heads inside an aligned column are matched one to one (same pentagrama, nearest place, at most 2 steps). A head with no partner gets an
estimated box (``est: true``) at its column and place. A head with ``=`` (again) has the box of the earlier head of the same name.

CLI (from ``aitu-backend/`` with ``PYTHONPATH=ocr``)::

    python -m lab.granular.checker.boxmap --split val            # the 190 granular val crops
    python -m lab.granular.checker.boxmap --crops crops.txt --out DIR
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from aitu_ocr.annotation import Column, parse, placed_heads

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular")
OCR_DIR = ROOT / "ocr"
BOX_DIR = ROOT / "checker" / "boxes"
ANN_DIR = Path(__file__).resolve().parents[3] / "dataset" / "samples" / "ann"
HEAD_W, HEAD_H = 30.0, 24.0
MAX_STEP = 2
INF = 1e9


def _staff_geom(staffs: list[dict]) -> dict:
    return {s["name"]: s for s in staffs}


def _line_y(line: list[float], x: float) -> float:
    x0, y0, x1, y1 = line
    if x1 == x0:
        return (y0 + y1) / 2
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def place_y(staff: dict, place: int, x: float) -> float:
    """y of the centre of a head at `place` (0 on the bottom line) of the staff, at x."""
    top, bottom = _line_y(staff["lines"][0], x), _line_y(staff["lines"][-1], x)
    return bottom - place * (bottom - top) / 8.0


def _clusters(heads: list[dict]) -> list[list[dict]]:
    """OCR heads into x columns: single linkage with a gap of 14 px (heads of one vertical line)."""
    out: list[list[dict]] = []
    for h in sorted(heads, key=lambda h: h["x"]):
        if out and h["x"] - max(m["x"] for m in out[-1]) <= 14:
            out[-1].append(h)
        else:
            out.append([h])
    return out


def _is_second_pair(c1: list[dict], c2: list[dict]) -> bool:
    """Two neighbour clusters that are one column: a second printed on both sides of a stem (same staff, place +-1, at most 34 px apart)."""
    return any(
        a["staff"] == b["staff"] and abs(a["place"] - b["place"]) == 1 and abs(a["x"] - b["x"]) <= 34 for a in c1 for b in c2
    )


def _match_heads(ann_heads: list, ocr_heads: list[dict]) -> list[tuple[int, int, int]]:
    """One to one: (index in ann_heads, index in ocr_heads, |place difference|), same staff, difference <= MAX_STEP, exact places first."""
    out = []
    for staff in {a.staff for a in ann_heads}:
        ai = [i for i, a in enumerate(ann_heads) if a.staff == staff and a.place is not None]
        oi = [j for j, o in enumerate(ocr_heads) if o["staff"] == staff]
        if not ai or not oi:
            continue
        cost = np.full((len(ai), len(oi)), INF)
        for r, i in enumerate(ai):
            for c, j in enumerate(oi):
                d = abs(ann_heads[i].place - ocr_heads[j]["place"])
                if d <= MAX_STEP:
                    cost[r, c] = d * d + 0.01 * abs(r - c)
        rows, cols = linear_sum_assignment(cost)
        for r, c in zip(rows, cols):
            if cost[r, c] < INF / 2:
                out.append((ai[r], oi[c], abs(ann_heads[ai[r]].place - ocr_heads[oi[c]]["place"])))
    return out


_PAIR_SCORE = {0: 3.0, 1: 2.0, 2: 1.4}


def _pair_score(ann_heads: list, ocr_heads: list[dict]) -> float:
    m = _match_heads(ann_heads, ocr_heads)
    s = sum(_PAIR_SCORE[d] for _, _, d in m)
    s -= 1.0 * (len(ann_heads) - len(m)) + 0.7 * (len(ocr_heads) - len(m))
    return s if m else -1.0


def _align(ann_cols: list[list], clusters: list[list[dict]]) -> list[tuple[int, tuple[int, ...]]]:
    """Monotonic alignment (ann column index, cluster indices) maximising the summed pair score. An annotation column takes one cluster, or
    two neighbour clusters that form one column (seconds on both sides of a stem)."""
    n, m = len(ann_cols), len(clusters)
    one = [[_pair_score(ann_cols[i], clusters[j]) if ann_cols[i] else -1.0 for j in range(m)] for i in range(n)]
    two = {}
    for i in range(n):
        for j in range(m - 1):
            if ann_cols[i] and _is_second_pair(clusters[j], clusters[j + 1]):
                two[i, j] = _pair_score(ann_cols[i], clusters[j] + clusters[j + 1]) - 0.5
    dp = np.zeros((n + 1, m + 1))
    back = np.zeros((n + 1, m + 1), dtype=np.int8)  # 0 skip ann, 1 skip cluster, 2 match one, 3 match two
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best, b = dp[i - 1][j], 0
            if dp[i][j - 1] > best:
                best, b = dp[i][j - 1], 1
            s = one[i - 1][j - 1]
            if s > 0 and dp[i - 1][j - 1] + s > best:
                best, b = dp[i - 1][j - 1] + s, 2
            if j >= 2 and (i - 1, j - 2) in two:
                s = two[i - 1, j - 2]
                if s > 0 and dp[i - 1][j - 2] + s > best:
                    best, b = dp[i - 1][j - 2] + s, 3
            dp[i][j], back[i][j] = best, b
    i, j, out = n, m, []
    while i > 0 and j > 0:
        b = back[i][j]
        if b == 2:
            out.append((i - 1, (j - 1,)))
            i, j = i - 1, j - 1
        elif b == 3:
            out.append((i - 1, (j - 2, j - 1)))
            i, j = i - 1, j - 2
        elif b == 0:
            i -= 1
        else:
            j -= 1
    return out[::-1]


def _col_x(cluster: list[dict], staff: str | None = None) -> float:
    xs = [h["x"] for h in cluster if staff is None or h["staff"] == staff] or [h["x"] for h in cluster]
    return float(statistics.fmean(xs))


def boxmap(ann_text: str, ocr: dict, stats: list | None = None) -> dict:
    """The box file (README section 2) of an annotation text for the OCR of its crop. `stats`, when given, gets one string per
    head, in file order: "exact", "near1", "near2", "est" or "again"."""
    ann = parse(ann_text)
    ph = placed_heads(ann)
    staffs = _staff_geom(ocr.get("staffs", []))
    oheads = ocr.get("heads", [])
    W = float(ocr.get("W") or 0)
    clusters = _clusters(oheads)
    ncols = len(ann.columns)
    cols: list[list] = [[] for _ in range(ncols)]  # the heads that are new printed heads (not `=`) of each column
    for p in ph:
        if not p.head.again:
            cols[p.column].append(p)
    pairs = _align(cols, clusters)

    # match the heads inside the aligned columns
    match: dict[int, tuple[dict, int]] = {}  # id(PlacedHead) -> (ocr head, diff)
    colx: dict[int, float] = {}  # ann column -> x of its aligned cluster
    for ci, cjs in pairs:
        cl = [h for j in cjs for h in clusters[j]]
        colx[ci] = _col_x(cl)
        for ai, oi, d in _match_heads(cols[ci], cl):
            match[id(cols[ci][ai])] = (cl[oi], d)

    # x of a column with no aligned cluster: between the aligned columns around it
    known = sorted(colx)
    edge_r = max([W - 40.0] + [max(h["x"] for h in oheads)] if oheads else [W - 40.0])

    def est_x(ci: int) -> float:
        if ci in colx:
            return colx[ci]
        lo = max((k for k in known if k < ci), default=None)
        hi = min((k for k in known if k > ci), default=None)
        if lo is not None and hi is not None:
            return colx[lo] + (colx[hi] - colx[lo]) * (ci - lo) / (hi - lo)
        if lo is not None:
            return min(colx[lo] + 50.0 * (ci - lo), max(edge_r, colx[lo] + 30.0))
        if hi is not None:
            return max(colx[hi] - 50.0 * (hi - ci), 40.0)
        return 40.0 + 50.0 * ci

    def est_box(p) -> list[float]:
        x = est_x(p.column)
        st = staffs.get(p.staff)
        if st is not None and p.place is not None:
            y = place_y(st, p.place, x)
        elif st is not None:
            y = (_line_y(st["lines"][0], x) + _line_y(st["lines"][-1], x)) / 2
        else:
            y = float(ocr.get("H") or 0) / 2
        return [x - HEAD_W / 2, y - HEAD_H / 2, x + HEAD_W / 2, y + HEAD_H / 2]

    heads_out: list[dict] = []
    box_of: dict[int, tuple[list[float], object, bool, str]] = {}
    last_by_name: dict[tuple[str, str], int] = {}  # (staff, letter+octave) -> id(PlacedHead) of the latest printed head
    for p in ph:
        key = (p.staff, p.head.name)
        if p.head.again:
            src = last_by_name.get(key)
            if src is not None:
                box, oid, est, how = box_of[src]
            else:  # an `=` with no earlier head of that name: an estimated box
                box, oid, est, how = est_box(p), None, True, "est"
            box_of[id(p)] = (box, oid, est, how)
            stat = "again"
        else:
            if id(p) in match:
                o, d = match[id(p)]
                box = [o["x"] - o["w"] / 2, o["y"] - o["h"] / 2, o["x"] + o["w"] / 2, o["y"] + o["h"] / 2]
                oid, est = o["i"], False
                how = "exact" if d == 0 else f"near{d}"
            else:
                box, oid, est, how = est_box(p), None, True, "est"
            box_of[id(p)] = (box, oid, est, how)
            last_by_name[key] = id(p)
            stat = how
        heads_out.append(
            {
                "line": (p.line - 1) if p.line is not None else None,
                "part": p.staff,
                "unit": p.unit_index,
                "head": p.unit.heads.index(p.head),
                "name": (p.head.sign or "") + p.head.name,
                "box": [round(v, 1) for v in box_of[id(p)][0]],
                "id": box_of[id(p)][1],
                "est": box_of[id(p)][2],
            }
        )
        if stats is not None:
            stats.append(stat)

    # marks: a bar is matched to the OCR bar between its neighbouring aligned columns
    bars = sorted(ocr.get("bars", []), key=lambda b: b["x"])
    y_top = min((_line_y(s["lines"][0], 0.0) for s in staffs.values()), default=0.0)
    y_bot = max((_line_y(s["lines"][-1], 0.0) for s in staffs.values()), default=float(ocr.get("H") or 0))
    used: set[int] = set()
    marks_out: list[dict] = []
    ci = -1
    for ln in ann.lines:
        if isinstance(ln, Column):
            ci += 1
            continue
        box, oid = None, None
        if ln.kind == "bar":
            prev = max((k for k in known if k <= ci), default=None)
            nxt = min((k for k in known if k > ci), default=None)
            x_lo = colx[prev] if prev is not None else 0.0
            x_hi = colx[nxt] if nxt is not None else (W or 1e9)
            cand = [(k, b) for k, b in enumerate(bars) if k not in used and x_lo < b["x"] < x_hi]
            if cand:
                mid = (x_lo + x_hi) / 2
                k, b = min(cand, key=lambda kb: abs(kb[1]["x"] - mid))
                used.add(k)
                box, oid = [round(b["x"] - 3, 1), round(y_top, 1), round(b["x"] + 3, 1), round(y_bot, 1)], k
        marks_out.append({"line": (ln.line - 1) if ln.line is not None else None, "kind": ln.kind, "box": box, "id": oid})
    return {"crop": ocr.get("id"), "heads": heads_out, "marks": marks_out}


def load_ocr(crop: str) -> dict:
    return json.load(open(OCR_DIR / f"{crop}.json"))


def load_ann(crop: str) -> str:
    return (ANN_DIR / f"{crop}.ann").read_text()


def boxmap_of(crop: str, ann_text: str | None = None) -> dict:
    d = boxmap(ann_text if ann_text is not None else load_ann(crop), load_ocr(crop))
    d["crop"] = crop
    return d


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--crops", help="a file with one crop id per line")
    g.add_argument("--split", choices=["val"], help="the granular crops of a split (only val here)")
    ap.add_argument("--out", default=str(BOX_DIR))
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    if a.split:
        from lab.granular.det.silencios.known import crops_of

        crops = crops_of(a.split)
    else:
        crops = [c.strip() for c in open(a.crops) if c.strip()]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tot: dict[str, int] = {}
    t0 = time.time()
    n_est_crops = 0
    for c in crops:
        st: list[str] = []
        d = boxmap(load_ann(c), load_ocr(c), st)
        d["crop"] = c
        if not a.no_write:
            (out / f"{c}.boxes.json").write_text(json.dumps(d))
        for s in st:
            tot[s] = tot.get(s, 0) + 1
        n_est_crops += "est" in st
    dt = time.time() - t0
    printed = sum(v for k, v in tot.items() if k != "again")
    print(f"{len(crops)} crops, {printed} printed heads (+{tot.get('again', 0)} `=` heads), {dt:.1f} s ({1000 * dt / max(1, len(crops)):.0f} ms per crop)")
    for k in ("exact", "near1", "near2", "est"):
        print(f"  {k:6s} {tot.get(k, 0):6d}  {100 * tot.get(k, 0) / max(1, printed):5.1f} %")
    print(f"  crops with at least one est head: {n_est_crops}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
