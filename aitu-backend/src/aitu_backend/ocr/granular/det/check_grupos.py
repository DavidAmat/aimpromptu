# Copied from aitu-backend/ocr/lab/granular/det/check_grupos.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The check of the rule of ``lab/granular/det/README.md`` section 2.1 on EVERY predicted grupo of a folder of predictions (the user, 2026-12-10: the red box of a
grupo took líneas gruesas of another pentagrama: "inaceptable").

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.check_grupos --pred DIR [--out FILE.json] [--draw DIR] [--list 30]

``DIR`` holds ``<name>.json``: ``name`` is a crop id (image ``/mnt/ssd2/aimpromptu/ocr/crops/dataset/<name>.png``, pentagramas from ``granular/ocr/<name>.json``) or a granular tile
id (``<crop>#<categoria>-<n>``: image in ``granular/tiles``, the pentagramas of its crop moved by the tile's box). A folder with no image or no pentagramas still gets
the checks that need none (a, b, c, e). Only the five lines of each pentagrama of the OCR JSON are read, never its notes.

What fails (a grupo may fail several):

- ``a``  a poly that no palo of the grupo touches (the ink of the palo, a band 1 px wider than its box, within 3 px of the poly; a stub that hangs from a palo counts);
- ``b``  white of more than 14 px between two neighbour polys of one grupo, measured on the column of each palo (the beams may be inclined), or polys that do not
         form one pack (no two within 14 px);
- ``c``  a palo of the grupo that touches no poly of it;
- ``d``  a poly lying inside the five lines of a pentagrama where the grupo has no head (``d-staff``); a grupo with heads in two pentagramas where the palos of one do not
         reach any poly that the palos of the other reach (``d-shared``);
- ``e``  the bounding box of the polys much taller than its pack: once the slope is taken out, more than 0.75 spaces above the tallest column of the pack.

Also reported (not failures): grupos with no polys at all (``n``), counted apart.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from aitu_backend.ocr.granular.det.grupos.staffs import Staffs, item_inputs, tile_info  # noqa: F401

SP = 24.0
INK = 140  # a dark pixel
TOUCH = 3  # px: a poly touches a palo when they are at most this far apart
WHITE = 14  # px: the widest white inside a pack
TALL = 0.75 * SP
OCR = Path(__file__).resolve().parents[3]
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")


# ------------------------------------------------------------------------------------------------ the pieces of a grupo


class PolyMask:
    """One poly drawn in a window of its own: ``m`` (bool), ``x0``, ``y0`` its corner in image pixels."""

    def __init__(self, points, pad: int = 0):
        pts = np.asarray(points, float)
        self.pts = pts
        self.x0, self.y0 = int(np.floor(pts[:, 0].min())) - pad, int(np.floor(pts[:, 1].min())) - pad
        w, h = int(np.ceil(pts[:, 0].max())) - self.x0 + pad + 2, int(np.ceil(pts[:, 1].max())) - self.y0 + pad + 2
        m = np.zeros((max(h, 1), max(w, 1)), np.uint8)
        cv2.fillPoly(m, [np.rint((pts - [self.x0, self.y0]) * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
        self.m = m > 0

    def column(self, x: float):
        """The rows (image pixels) of the poly on the column ``x`` (empty when the poly is not there)."""
        c = int(np.floor(x)) - self.x0
        if not (0 <= c < self.m.shape[1]):
            return np.array([], int)
        return np.flatnonzero(self.m[:, c]) + self.y0

    def centroid(self):
        return self.pts.mean(0)


def palo_band(palo, shape, widen: int = 1):
    """The box of a palo, 1 px wider, clipped to the image (``shape``); a palo of a tile may lie outside it: ``shape`` None keeps it whole."""
    x0, y0, x1, y1 = int(np.floor(palo[0])) - widen, int(np.floor(palo[1])), int(np.ceil(palo[2])) + widen, int(np.ceil(palo[3]))
    if shape is None:
        return x0, y0, x1, y1
    return max(x0, 0), max(y0, 0), min(x1, shape[1]), min(y1, shape[0])


def touches(ink: np.ndarray | None, palo, pm: PolyMask) -> bool:
    """The ink of the palo (its band) within ``TOUCH`` px of the poly. Without an image, or when the palo leaves the image (a tile cuts a grupo): the palo's box within ``TOUCH`` px
    of the poly."""
    if ink is not None and (palo[1] < -2 or palo[3] > ink.shape[0] + 2 or palo[0] < -2 or palo[2] > ink.shape[1] + 2):
        ink = None
    bx0, by0, bx1, by1 = palo_band(palo, ink.shape if ink is not None else None)
    if bx1 <= bx0 or by1 <= by0:
        return False
    k = 2 * TOUCH + 1
    big = cv2.dilate(pm.m.astype(np.uint8), np.ones((k, k), np.uint8)) > 0  # the window of ``pm`` (padded by TOUCH), grown by TOUCH
    ox0, oy0 = pm.x0, pm.y0
    x0, y0, x1, y1 = max(bx0, ox0), max(by0, oy0), min(bx1, ox0 + big.shape[1]), min(by1, oy0 + big.shape[0])
    if x1 <= x0 or y1 <= y0:
        return False
    sub = big[y0 - oy0:y1 - oy0, x0 - ox0:x1 - ox0]
    if ink is None:
        return bool(sub.any())
    return bool((sub & (ink[y0:y1, x0:x1] > 0)).any())


def merged_intervals(rows_list):
    """The union of the row sets, as [(first, last)] sorted."""
    rows = np.unique(np.concatenate(rows_list)) if rows_list else np.array([], int)
    if rows.size == 0:
        return []
    cuts = np.flatnonzero(np.diff(rows) > 1)
    starts, ends = np.r_[0, cuts + 1], np.r_[cuts, rows.size - 1]
    return [(int(rows[a]), int(rows[b])) for a, b in zip(starts, ends)]


def slope_of(pms) -> float:
    """The slope of the pack: that of the longest edge of every poly, weighted by the edge's length."""
    sl, wt = [], []
    for pm in pms:
        p = pm.pts
        best = None
        for i in range(len(p)):
            a, b = p[i], p[(i + 1) % len(p)]
            if abs(b[0] - a[0]) > 1e-6 and (best is None or abs(b[0] - a[0]) > best[0]):
                best = (abs(b[0] - a[0]), (b[1] - a[1]) / (b[0] - a[0]))
        if best:
            sl.append(best[1])
            wt.append(best[0])
    if not sl:
        return 0.0
    o = np.argsort(sl)
    c = np.cumsum(np.array(wt)[o])
    return float(np.array(sl)[o][np.searchsorted(c, c[-1] / 2)])


# ------------------------------------------------------------------------------------------------ the check of one grupo


def check_grupo(g: dict, ink: np.ndarray | None, staffs: Staffs | None) -> list[tuple[str, str]]:
    """[(code, what)] of the rules a predicted grupo breaks; [] when it keeps them all."""
    out: list[tuple[str, str]] = []
    pms = [PolyMask(p["points"], pad=TOUCH) for p in g.get("polys", [])]
    palos = [m["palo"] for m in g["members"]]
    if not pms:
        return [("n", "no polys")]
    T = np.zeros((len(palos), len(pms)), bool)  # palo i touches poly j
    for j, pm in enumerate(pms):
        for i, p in enumerate(palos):
            T[i, j] = touches(ink, p, pm)
    for j in range(len(pms)):
        if not T[:, j].any():
            c = pms[j].centroid()
            out.append(("a", f"poly {j} (level {g['polys'][j].get('level')}, centre {c[0]:.0f},{c[1]:.0f}) is touched by no palo"))
    for i in range(len(palos)):
        if not T[i].any():
            out.append(("c", f"palo {i} (x {np.mean(palos[i][::2]):.0f}) touches no poly"))
    # b: white between neighbour polys at the x of each palo; one pack
    worst = (0, None)
    for i, p in enumerate(palos):
        xc = 0.5 * (p[0] + p[2])
        iv = merged_intervals([pm.column(xc) for pm in pms])
        for (a0, a1), (b0, b1) in zip(iv, iv[1:]):
            if b0 - a1 - 1 > worst[0]:
                worst = (b0 - a1 - 1, xc)
    if worst[0] > WHITE:
        out.append(("b", f"{worst[0]} px of white between two polys at x {worst[1]:.0f}"))
    else:
        n = len(pms)
        par = list(range(n))

        def find(a):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a

        grown = [PolyMask(p["points"], pad=WHITE // 2 + 1) for p in g["polys"]]
        k = np.ones((WHITE + 1, WHITE + 1), np.uint8)
        dil = [cv2.dilate(q.m.astype(np.uint8), k) > 0 for q in grown]
        for i in range(n):
            for j in range(i + 1, n):
                x0, y0 = max(grown[i].x0, grown[j].x0), max(grown[i].y0, grown[j].y0)
                x1 = min(grown[i].x0 + dil[i].shape[1], grown[j].x0 + dil[j].shape[1])
                y1 = min(grown[i].y0 + dil[i].shape[0], grown[j].y0 + dil[j].shape[0])
                if x1 > x0 and y1 > y0:
                    a = dil[i][y0 - grown[i].y0:y1 - grown[i].y0, x0 - grown[i].x0:x1 - grown[i].x0]
                    b = dil[j][y0 - grown[j].y0:y1 - grown[j].y0, x0 - grown[j].x0:x1 - grown[j].x0]
                    if (a & b).any():
                        par[find(i)] = find(j)
        if len({find(i) for i in range(n)}) > 1:
            out.append(("b", f"the polys are {len({find(i) for i in range(n)})} separate packs (more than {WHITE} px apart)"))
    # e: the box of the polys against the pack (a grupo with palos up and down, shared by two pentagramas, may step: each run of palos of one direction is judged by its own polys)
    ups = [bool(m.get("up")) for m in g["members"]]
    runs, cur = [], [0]
    for i in range(1, len(ups)):
        if ups[i] == ups[i - 1]:
            cur.append(i)
        else:
            runs.append(cur)
            cur = [i]
    runs.append(cur)
    for run_ in runs if len(runs) > 1 else [list(range(len(palos)))]:
        js = [j for j in range(len(pms)) if T[run_, j].any()]
        if not js:
            continue
        allp = np.vstack([pms[j].pts for j in js])
        s = slope_of([pms[j] for j in js])
        desk = allp[:, 1] - s * allp[:, 0]
        h_box = float(desk.max() - desk.min())
        h_col = 0.0
        for i in run_:
            xc = 0.5 * (palos[i][0] + palos[i][2])
            rows = np.concatenate([pms[j].column(xc) for j in js] or [np.array([], int)])
            if rows.size:
                h_col = max(h_col, float(rows.max() - rows.min() + 1))
        if h_box > h_col + TALL:
            out.append(("e", f"the polys span {h_box:.0f} px (slope removed), the tallest column of the pack {h_col:.0f}"))
            break
    # d: pentagramas
    if staffs is not None and len(staffs):
        head_staffs = {}
        for i, m in enumerate(g["members"]):
            for h in m["heads"]:
                hs = staffs.of_point(0.5 * (h[0] + h[2]), 0.5 * (h[1] + h[3]))
                if hs is not None:
                    head_staffs.setdefault(i, set()).add(hs)
        HS = set().union(*head_staffs.values()) if head_staffs else set()
        if HS:
            for j, pm in enumerate(pms):
                c = pm.centroid()
                ins = staffs.inside(c[0], c[1])
                bad = [b for b in ins if b not in HS]
                if bad:
                    out.append(("d", f"d-staff: poly {j} (centre {c[0]:.0f},{c[1]:.0f}) lies inside pentagrama {bad[0]}, where the grupo has no head (heads in {sorted(HS)})"))
            if len(HS) >= 2:
                touched = {s_: set() for s_ in HS}
                for i, st in head_staffs.items():
                    for s_ in st:
                        touched[s_] |= {j for j in range(len(pms)) if T[i, j]}
                ss = sorted(HS)
                for a in range(len(ss)):
                    for b in range(a + 1, len(ss)):
                        if not (touched[ss[a]] & touched[ss[b]]):
                            out.append(("d", f"d-shared: the palos of pentagrama {ss[a]} and of {ss[b]} reach no common poly"))
    return out


# ------------------------------------------------------------------------------------------------ images and pentagramas


def check_pred(pred: dict, img: np.ndarray | None, staffs: Staffs | None) -> list[dict]:
    ink = (img < INK).astype(np.uint8) if img is not None else None
    res = []
    for gi, g in enumerate(pred.get("grupos", [])):
        fl = check_grupo(g, ink, staffs)
        if fl:
            res.append({"grupo": gi, "failures": [{"code": c, "what": w} for c, w in fl], "refused": g.get("refused", ""), "score": g.get("score")})
    return res


def run(pred_dir: Path, staffs: bool = True, out: Path | None = None, names=None, quiet: bool = False) -> dict:
    files = sorted(Path(pred_dir).glob("*.json"))
    if names is not None:
        files = [f for f in files if f.stem in names]
    total, cnt, nfail, rows = 0, Counter(), 0, []
    for f in files:
        pred = json.loads(f.read_text())
        if "grupos" not in pred:
            continue
        name = pred.get("image") or f.stem
        img, st = item_inputs(f.stem, staffs)
        total += len(pred["grupos"])
        res = check_pred(pred, img, st)
        for r in res:
            codes = {x["code"] for x in r["failures"]}
            for c in codes:
                cnt[c] += 1
            if codes - {"n"}:
                nfail += 1
            rows.append({"name": f.stem, **r})
    summary = {"images": len(files), "grupos": total, "failing": nfail, "by_rule": {c: cnt[c] for c in "abcden" if cnt[c]}, "n_no_polys": cnt["n"]}
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps({"summary": summary, "failures": rows}, indent=1))
    if not quiet:
        print(json.dumps(summary))
    return {"summary": summary, "failures": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The check of README section 2.1 on every predicted grupo of a folder")
    ap.add_argument("--pred", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--no-staffs", action="store_true", help="skip rule d (no pentagramas)")
    ap.add_argument("--list", type=int, default=0, help="print the first N failures")
    ap.add_argument("--draw", type=Path, default=None, help="draw every failing grupo (zoomed) into this folder")
    a = ap.parse_args(argv)
    r = run(a.pred, not a.no_staffs, a.out)
    for row in r["failures"][:a.list]:
        print(row["name"], row["grupo"], row["refused"][:40], "|", "; ".join(f"{x['code']}: {x['what']}" for x in row["failures"]))
    if a.draw:
        from aitu_backend.ocr.granular.det.grupos.sheet import draw_failures

        draw_failures(a.pred, r["failures"], a.draw)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, "ocr")
    raise SystemExit(main())
