# Copied from aitu-backend/ocr/lab/granular/fix/figuras/ganchos.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.12 ganchos over-counted on loose figuras: a post hoc step ``scene JSON in -> scene JSON out`` (family "figuras").

A loose figura with a palo and ganchos (flags) reads one gancho too many (16 -> 32, 8 -> 16) when its flag crosses a line of the pentagrama or a ledger line: ``det.figuras.read.stroke_count`` counts the runs of ink that a column a
few px right of the stem crosses between the free end and 4.4 spaces toward the heads, and a staff line or a ledger line that the flag crosses is one more run.

The step counts again, on the same columns (3 to 7 px right of the stem), the runs that are not horizontal lines. A run is a line when it is thin (``LINE_THICK`` px or less) and either has ink on the other side of the stem at the
same y (``>= LEFT_MIN`` of the 4 columns 8, 10, 12, 14 px left of the stem edge: a line goes on across the stem, a gancho does not) or is centred within ``LINE_TOL`` px of a line of a pentagrama of the scene or of its
ledger lines (the staff's lines go on above and below at the staff's spacing). The most common count of the columns is the new count when at least ``AGREE`` columns have it, the count with the lines in is the figura's own (a figura that the network or ``readnet.recount`` raised on a count the ink does not give is left alone) and it is one gancho fewer than the figura's; ``ganchos`` and ``figure`` of the figura are updated (``params.figuras_ganchos`` lists them: figura, old, new). Grupos, adornos, figuras of two heads or more (a trémolo) and figuras with no gancho are never touched.
``ON = False`` (or ``on=False``) returns a deep copy of the scene; the input is never changed.

    new, info = ganchos.step(scene, img)          # ``run7 --step aitu_backend.ocr.granular.fix.figuras.ganchos:step``
"""

from __future__ import annotations

import copy

import numpy as np

ON = True
ONE_HEAD = True  # loose figuras of one head only (two heads with strokes between them: a trémolo)
VERSION = "figuras-ganchos-1"
SP = 24.0
FIGURE = {1: 8, 2: 16, 3: 32, 4: 64}
COLS = (3, 4, 5, 6, 7)  # px right of the stem's edge
LEFT = (8, 10, 12, 14)  # px left of the stem's edge: the other side of the stem
LEFT_MIN = 2
LINE_THICK = 8  # px: a run thicker than this is no line
LINE_TOL = 3.5  # px: the run's centre within this of a line's y
AGREE = 4  # columns that must give the same count
L = 4.4 * SP


def step(scene: dict, img=None):
    return apply(scene, img)


def off(scene: dict, img=None):
    return apply(scene, img, on=False)


def _line_ys(scene: dict, x: float) -> list:
    """y of every line of every pentagrama at x, and of the ledger lines above and below it (the staff's spacing), up to 7 each way"""
    out = []
    for st in scene["staffs"]:
        r = np.asarray(st["lines"], float)
        if len(r) < 2 or not (r[0, 0] - 4 <= x <= r[-1, 0] + 4):
            continue
        ys = [float(np.interp(x, r[:, 0], r[:, 1 + k])) for k in range(r.shape[1] - 1)]
        sp = (ys[-1] - ys[0]) / (len(ys) - 1)
        out += ys + [ys[0] - sp * k for k in range(1, 8)] + [ys[-1] + sp * k for k in range(1, 8)]
    return out


def _mode(v: list) -> int:
    vals, cnt = np.unique(v, return_counts=True)
    return int(vals[int(np.argmax(cnt))])


def count(scene: dict, ic, f: dict, boxes: list):
    """(ganchos, [count of every column], ganchos with the lines) of the loose figura ``f`` without the runs that are lines (the last: ``det.figuras.read.stroke_count``'s count)"""
    from ...det.figuras.read import stem_edge

    palo, up = f["palo"], bool(f["up"])
    edge = stem_edge(ic, palo)
    tip = palo[1] if up else palo[3]
    y0, y1 = (int(tip - 0.3 * SP), int(min(tip + L, palo[3]))) if up else (int(max(tip - L, palo[1])), int(tip + 0.3 * SP))
    y0, y1 = max(0, y0), min(ic.H, y1)
    lines = _line_ys(scene, edge)
    ink = ic.nll
    res, res_all = [], []
    for d in COLS:
        x = int(round(edge)) + d
        if not 0 <= x < ic.W or y1 <= y0:
            continue
        col = ink[y0:y1, x].copy()
        for b in boxes:
            if b[0] - 6 <= x <= b[2] + 6:
                col[max(0, int(b[1] - 3) - y0):max(0, int(b[3] + 3) - y0)] = False
        n, n_all, st = 0, 0, None
        for i, v in enumerate(list(col) + [False]):
            if v and st is None:
                st = i
            elif not v and st is not None:
                a, b = y0 + st, y0 + i - 1
                st = None
                if b - a + 1 < 3:
                    continue
                n_all += 1
                if b - a + 1 <= LINE_THICK:
                    ym = (a + b) // 2
                    left = sum(bool(ink[ym, int(round(edge)) - k]) for k in LEFT if 0 <= int(round(edge)) - k < ic.W)
                    if left >= LEFT_MIN or any(abs(ym - y) <= LINE_TOL for y in lines):
                        continue
                n += 1
        res.append(n)
        res_all.append(n_all)
    if not res:
        return 0, [], 0
    return _mode(res), res, _mode(res_all)


def apply(scene: dict, img=None, on: bool | None = None, debug: bool = False):
    """-> (the scene with the ganchos recounted, info {"changes": n}); the input is never changed"""
    s = copy.deepcopy(scene)
    if not (ON if on is None else on) or img is None:
        return s, {}
    cand = [f for f in s["figuras"] if f.get("palo") and f.get("up") is not None and (f.get("ganchos") or 0) >= 1 and (not ONE_HEAD or len(f["heads"]) == 1)]
    if not cand:
        return s, {}
    from ...det.figuras.ink import Ink
    from ...scene.ledger_posthoc import staffs_of

    ic = Ink(img, staffs_of(s, img.shape[1]))
    boxes = [h["box"] for h in s["heads"]]
    changes = []
    for f in cand:
        n, cols, n_all = count(s, ic, f, boxes)
        old = int(f["ganchos"])
        if len(cols) < AGREE or sum(c == n for c in cols) < AGREE or n_all != old:
            continue  # (the figura's count is the ink's count with the lines in: that is the one that may be too high)
        if n == old - 1 and n >= 1:
            f["ganchos"], f["figure"] = n, FIGURE[n]
            changes.append({"figura": f["id"], "heads": list(f["heads"]), "old": old, "new": n, "cols": cols})
    if changes:
        s["params"] = dict(s.get("params") or {}, figuras_ganchos={"version": VERSION, "changes": changes})
    return s, {"changes": len(changes)}
