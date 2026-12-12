"""Drawings of predicted grupos for the eyes: polys filled red, palos green, heads blue, the pentagramas' lines faint.

    render(img_grey, grupo, staffs, margin=40) -> BGR image (the area of the grupo, 1:1)
    contact_sheet(images, out_png, width=1600, cols=2, labels=None)
    draw_failures(pred_dir, failures, out_dir)       # one PNG per failing grupo of ``check_grupos.run(...)["failures"]``
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np


def extent(g: dict):
    pts = [[x, y] for p in g.get("polys", []) for x, y in p["points"]]
    for m in g["members"]:
        pts += [[m["palo"][0], m["palo"][1]], [m["palo"][2], m["palo"][3]]]
        for h in m["heads"]:
            pts += [[h[0], h[1]], [h[2], h[3]]]
    a = np.array(pts, float)
    return a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()


def render(img: np.ndarray, g: dict, staffs=None, margin: int = 40, alpha: float = 0.5, others: bool = False) -> np.ndarray:
    H, W = img.shape
    x0, y0, x1, y1 = extent(g)
    X0, Y0, X1, Y1 = max(int(x0 - margin), 0), max(int(y0 - margin), 0), min(int(x1 + margin), W), min(int(y1 + margin), H)
    col = cv2.cvtColor(img[Y0:Y1, X0:X1], cv2.COLOR_GRAY2BGR)
    if staffs is not None:
        for s in staffs.lines:
            for (a, b, c, d) in s:
                xa, xb = max(a, X0), min(c, X1)
                if xb <= xa:
                    continue
                ya, yb = b + (d - b) * (xa - a) / max(c - a, 1e-6), b + (d - b) * (xb - a) / max(c - a, 1e-6)
                cv2.line(col, (int(xa - X0), int(round(ya - Y0))), (int(xb - X0), int(round(yb - Y0))), (230, 150, 60), 1)
    ov = col.copy()
    for p in g.get("polys", []):
        cv2.fillPoly(ov, [np.rint(np.array(p["points"]) - [X0, Y0]).astype(np.int32)], (0, 0, 255))
    col = cv2.addWeighted(ov, alpha, col, 1 - alpha, 0)
    for m in g["members"]:
        a, b, c, d = [int(round(v)) for v in m["palo"]]
        cv2.rectangle(col, (a - X0, b - Y0), (c - X0, d - Y0), (0, 170, 0), 1)
        for h in m["heads"]:
            cv2.rectangle(col, (int(h[0]) - X0, int(h[1]) - Y0), (int(h[2]) - X0, int(h[3]) - Y0), (255, 0, 0), 1)
    return col


def contact_sheet(images: list, out: Path, width: int = 1600, cols: int = 2, labels=None, gap: int = 8) -> None:
    cw = (width - gap * (cols + 1)) // cols
    cells = []
    for i, im in enumerate(images):
        sc = cw / im.shape[1]
        if im.shape[0] * sc > cw * 0.75:
            sc = cw * 0.75 / im.shape[0]
        r = cv2.resize(im, (max(int(im.shape[1] * sc), 1), max(int(im.shape[0] * sc), 1)), interpolation=cv2.INTER_AREA)
        cell = np.full((int(cw * 0.75) + 18, cw, 3), 255, np.uint8)
        cell[18:18 + r.shape[0], :r.shape[1]] = r
        if labels:
            cv2.putText(cell, labels[i], (2, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 1, cv2.LINE_AA)
        cells.append(cell)
    rows = []
    for r0 in range(0, len(cells), cols):
        row = cells[r0:r0 + cols]
        while len(row) < cols:
            row.append(np.full_like(cells[0], 255))
        line = np.full((row[0].shape[0], width, 3), 255, np.uint8)
        for k, c in enumerate(row):
            line[:, gap + k * (cw + gap):gap + k * (cw + gap) + cw] = c
        rows.append(line)
    sheet = np.vstack([np.full((gap, width, 3), 255, np.uint8)] + [np.vstack([r, np.full((gap, width, 3), 255, np.uint8)]) for r in rows])
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), sheet)


def draw_failures(pred_dir: Path, failures: list, out_dir: Path) -> None:
    from lab.granular.det.check_grupos import item_inputs

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in failures:
        pred = json.loads((Path(pred_dir) / f"{r['name']}.json").read_text())
        img, st = item_inputs(r["name"])
        if img is None:
            continue
        codes = "".join(sorted({x["code"] for x in r["failures"]}))
        cv2.imwrite(str(out_dir / f"{r['name'].replace('#', '@')}__g{r['grupo']}__{codes}.png"), render(img, pred["grupos"][r["grupo"]], st))


def sheet_of_faults(before_check: Path, pred_dir: Path, out: Path, n: int = 12, width: int = 1600, cols: int = 2) -> list:
    """The contact sheet of ``n`` grupos that broke the rule in ``before_check`` (the JSON of ``check_grupos`` on the old predictions), drawn from the predictions of ``pred_dir`` (the new ones):
    one per image, spread evenly over the list. Returns [(image, grupo index)]. Grupos of the new predictions are the ones whose palos are the same (matched by the x of their first palo)."""
    from lab.granular.det.check_grupos import item_inputs

    old = json.loads(Path(before_check).read_text())["failures"]
    one = {}
    for r in old:
        one.setdefault(r["name"], r)
    names = sorted(one)
    pick = [names[int(i * len(names) / n)] for i in range(n)] if len(names) >= n else names
    ims, labs, used = [], [], []
    for nm in pick:
        r = one[nm]
        pred = json.loads((Path(pred_dir) / f"{nm}.json").read_text())
        img, st = item_inputs(nm)
        old_pred = json.loads((Path(before_check).parent / "val-crops" / "pred" / f"{nm}.json").read_text()) if (Path(before_check).parent / "val-crops" / "pred" / f"{nm}.json").is_file() else None
        x0 = old_pred["grupos"][r["grupo"]]["members"][0]["tip"][0] if old_pred else None
        gi = min(range(len(pred["grupos"])), key=lambda k: abs(pred["grupos"][k]["members"][0]["tip"][0] - x0) if x0 is not None else k)
        g = pred["grupos"][gi]
        ims.append(render(img, g, st))
        tag = "closed-ink" if g.get("repaired") else ("palo-polys" if g.get("refused") else "ok")
        labs.append(f"{nm} g{gi} ({tag}; was: {r['refused'][:28] or 'accepted'})")
        used.append((nm, gi))
    contact_sheet(ims, out, width=width, cols=cols, labels=labs)
    return used
