# Copied from aitu-backend/ocr/lab/granular/scene/crop.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Crop scenes (``README.md`` section 5) and the files of a scene (section 2): ``crop_scene``, ``load_scene``, ``align_crop``, ``write_scene``.

The detectors always run on the whole línea; a crop scene is the línea scene cut to the box of a pasajes crop, found inside the línea by the pixel grids and checked by the normalised correlation
(``det.lineas_measure.check_alignment``). Keep rules: an item stays when its box centre lies in the crop; a grupo, an adorno or an octava only when its box lies wholly inside (± 2 px), and its heads with it.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

import cv2

from . import assemble as A

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene")
CROPS_DIR = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
TOL = 2.0
SPLITS = ("val", "train")
EXTRA_SPLITS = ("test", "pval", "pdev")  # test, pval: written only by 3B.3.5's driver (``full/run.py``), through its write-once guard, from an explicit crop list; pdev (pasajes dev, 3B.4.0): a tuning set, no guard


def linea_path(split: str, name: str, root: Path = ROOT) -> Path:
    return Path(root) / f"lineas-{split}" / f"{name}.json"


def load_scene(split: str, linea_name: str, root: Path = ROOT) -> dict:
    """``load_scene("val", "beethoven__sonatas_32__p0010__l3")`` -> the scene dict"""
    return json.loads(linea_path(split, linea_name, root).read_text())


def write_scene(scene: dict, path: Path, img=None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scene))
    if img is not None:
        cv2.imwrite(str(path.with_suffix(".png")), img)


@lru_cache(maxsize=1)
def crop_rows() -> dict:
    from ..det.lineas_measure import crop_rows as cr

    return cr()


def _find_png(name: str, root: Path = ROOT):
    for sp in SPLITS + EXTRA_SPLITS:
        p = linea_path(sp, name, root).with_suffix(".png")
        if p.is_file():
            return cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
    return None


def align_crop(scene: dict, crop_id: str, img=None, seg=None, root: Path = ROOT) -> dict:
    """Where a pasajes crop lies inside the línea of ``scene``: {"shift": [dx, dy], "size": [w, h], "ncc": correlation at the shift used, "ncc_nominal", "ncc_best", "box_pt"}.
    ``img``: the línea image the detectors saw (default: the .png beside the línea's JSON)."""
    import pymupdf
    from aitu_backend.ocr.core.segment import crop_box, load_page

    from ..det import lineas as L
    from ..det.lineas_measure import check_alignment

    r = crop_rows()[crop_id]
    im = scene["image"]
    line_img = img if img is not None else _find_png(im["id"], root)
    if line_img is None:
        raise FileNotFoundError(f"no image of the línea {im['id']}: give img=")
    crop_img = cv2.imread(str(CROPS_DIR / r["image"]), cv2.IMREAD_GRAYSCALE)
    cb = r["box_pt"]
    seg = seg or load_page(im["pdf"], im["page"])
    comp = r["compases"]
    try:
        ex = crop_box(seg, im["linea"], comp[0] if len(comp) == 1 else (comp[0], comp[-1]), 1.0)
        if max(abs(a - b) for a, b in zip(ex, cb)) < 0.15:
            cb = ex
    except IndexError:
        pass
    crop_origin = tuple((pymupdf.Rect(*cb) * pymupdf.Matrix(im["zoom"], im["zoom"])).irect[:2])
    nominal = L.shift_of(tuple(im["origin"]), crop_origin)
    at_nom, best, bo = check_alignment(crop_img, line_img, nominal)
    used = nominal if (at_nom is not None and at_nom >= best - 1e-3) else bo
    return {"shift": [int(used[0]), int(used[1])], "size": [int(crop_img.shape[1]), int(crop_img.shape[0])], "ncc": float(at_nom if used == nominal else best), "ncc_nominal": None if at_nom is None else float(at_nom),
            "ncc_best": float(best), "box_pt": [round(float(v), 2) for v in cb]}


# ------------------------------------------------------------------------------------------------------------------------------ the cut


def cut_scene(scene: dict, crop_id: str, shift, size, box_pt=None, ncc=None) -> dict:
    """The scene cut to the box [dx, dy, dx + w, dy + h] (línea pixels); every coordinate moved by -shift. Pure: no image."""
    s = copy.deepcopy(scene)
    dx, dy = shift
    W, H = size
    X0, Y0, X1, Y1 = 0.0, 0.0, float(W), float(H)  # the crop in its own pixels
    sh = lambda b: None if b is None else [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]  # noqa: E731
    shp = lambda p: [round(p[0] - dx, 1), round(p[1] - dy, 1)]  # noqa: E731
    centre_in = lambda b: X0 <= A.ctr(b)[0] < X1 and Y0 <= A.ctr(b)[1] < Y1  # noqa: E731
    whole_in = lambda b: b[0] >= X0 - TOL and b[1] >= Y0 - TOL and b[2] <= X1 + TOL and b[3] <= Y1 + TOL  # noqa: E731

    # boxes first moved into the crop's pixels
    def mv_all(o):
        if isinstance(o, dict):
            return {k: (sh(v) if k in BOX_KEYS and _is_box(v) else shp(v) if k == "tip" and v else mv_all(v)) for k, v in o.items()}
        if isinstance(o, list):
            return [mv_all(v) for v in o]
        return o

    keep_head = {}
    for lst in ("grupos", "adornos"):
        s[lst] = [mv_all(u) for u in s[lst]]
    for lst in ("figuras", "silencios", "alteraciones", "puntillos", "numeros", "claves", "armaduras", "octavas", "trinos", "heads", "dropped"):
        s[lst] = [mv_all(u) for u in s[lst]]
    for g in s["grupos"]:
        for p in g.get("polys", []):
            p["points"] = [shp(q) for q in p["points"]]
    for a in s["adornos"]:
        for p in a.get("polys", []):
            p["points"] = [shp(q) for q in p["points"]]
    for o in s["octavas"]:
        o["line"] = [shp(q) for q in o["line"]]
        o["x0"], o["x1"] = round(o["x0"] - dx, 1), round(o["x1"] - dx, 1)

    grupos = [g for g in s["grupos"] if whole_in(g["box"])]
    adornos = [a for a in s["adornos"] if whole_in(a["box"])]
    figuras = [f for f in s["figuras"] if centre_in(f["box"])]
    owner_ok = {("grupo", g["id"]) for g in grupos} | {("adorno", a["id"]) for a in adornos} | {("figura", f["id"]) for f in figuras}
    heads = []
    for h in s["heads"]:
        if h["owner"] == "orphan":
            if centre_in(h["box"]):
                heads.append(h)
        elif (h["owner"], h["of"]) in owner_ok:
            heads.append(h)
    hid = {h["id"] for h in heads}
    s["heads"], s["grupos"], s["adornos"], s["figuras"] = heads, grupos, adornos, figuras
    s["orphans"] = [h["id"] for h in heads if h["owner"] == "orphan"]
    s["silencios"] = [x for x in s["silencios"] if centre_in(x["box"])]
    sid = {x["id"] for x in s["silencios"]}
    s["alteraciones"] = [dict(a, head=a["head"] if a["head"] in hid else None) for a in s["alteraciones"] if centre_in(a["box"])]
    s["puntillos"] = [dict(p, head=p["head"] if p["head"] in hid else None, silencio=p["silencio"] if p["silencio"] in sid else None) for p in s["puntillos"] if centre_in(p["box"])]
    gid = {g["id"] for g in grupos}
    s["numeros"] = [dict(n, grupo=n.get("grupo"), members=n.get("members", []), heads=[h for h in n.get("heads", []) if h in hid]) if n.get("grupo") in gid else dict(n, grupo=None, members=[], heads=[]) for n in s["numeros"] if centre_in(n["box"])]
    s["claves"] = [c for c in s["claves"] if centre_in(c["box"])]
    s["armaduras"] = [a for a in s["armaduras"] if centre_in(a["box"])]
    s["octavas"] = [o for o in s["octavas"] if whole_in(o["linea"]) and (o["numero"] is None or whole_in(o["numero"]))]
    s["trinos"] = [dict(t, head=t["head"] if t["head"] in hid else None) for t in s["trinos"] if centre_in(t["box"])]
    s["dropped"] = [d for d in s["dropped"] if d["box"] is None or centre_in(d["box"])]

    # staffs: the lines cut to the crop's x range, y moved; indexes stay those of the línea
    staffs = []
    for st in s["staffs"]:
        x0, x1 = max(st["x0"] - dx, 0), min(st["x1"] - dx, W - 1)
        if x1 <= x0:
            continue
        lines = [[round(r[0] - dx, 1)] + [round(v - dy, 1) for v in r[1:]] for r in st["lines"]]
        pts = [r for r in lines if x0 <= r[0] <= x1]
        for xe in (x0, x1):  # the cut ends: interpolated between the neighbouring samples
            a = [r for r in lines if r[0] <= xe][-1:] or [lines[0]]
            b = [r for r in lines if r[0] >= xe][:1] or [lines[-1]]
            f = 0.0 if b[0][0] == a[0][0] else (xe - a[0][0]) / (b[0][0] - a[0][0])
            pts.append([float(xe)] + [round(a[0][k] + (b[0][k] - a[0][k]) * f, 1) for k in range(1, 6)])
        pts = sorted({r[0]: r for r in pts}.values(), key=lambda r: r[0])
        staffs.append(dict(st, x0=int(x0), x1=int(x1), lines=pts))
    s["staffs"] = staffs
    # compases and bars: a compás stays when its centre lies in the crop; the bars it names (and those inside the crop) stay, re-indexed
    comp = [c for c in s["compases"] if X0 <= 0.5 * (c["x0"] + c["x1"]) - dx < X1]
    old_bars = s["bars"]
    keep = sorted({c["left"] for c in comp} | {c["right"] for c in comp} | {i for i, b in enumerate(old_bars) if X0 <= b["x"] - dx < X1})
    new = {o: n for n, o in enumerate(keep)}
    s["bars"] = [dict(old_bars[o], x=round(old_bars[o]["x"] - dx, 1)) for o in keep]
    s["compases"] = [dict(c, x0=round(c["x0"] - dx, 1), x1=round(c["x1"] - dx, 1), left=new[c["left"]], right=new[c["right"]]) for c in comp]
    im = dict(s["image"])
    im.update({"kind": "crop", "id": crop_id, "size": [int(W), int(H)], "origin": [im["origin"][0] + int(dx), im["origin"][1] + int(dy)], "crop": crop_id, "shift": [int(dx), int(dy)], "ncc": ncc})
    if box_pt is not None:
        im["box_pt"] = box_pt
    im["linea_id"] = scene["image"]["id"]
    s["image"] = im
    return s


BOX_KEYS = {"box", "palo", "gancho", "numero", "linea", "wave", "bracket", "puntillo", "hook_box"}


def _is_box(v):
    return isinstance(v, list) and len(v) == 4 and all(isinstance(x, (int, float)) for x in v)


def crop_scene(scene: dict, crop_id: str, img=None, align: dict | None = None, seg=None, root: Path = ROOT) -> dict:
    """The línea ``scene`` cut to the pasajes crop ``crop_id`` (README section 5). ``align`` = the output of ``align_crop`` when already known; else it is computed (needs the línea image: ``img``, or the .png beside the JSON)."""
    al = align or align_crop(scene, crop_id, img, seg, root)
    return cut_scene(scene, crop_id, al["shift"], al["size"], al.get("box_pt"), al.get("ncc"))
