# Copied from aitu-backend/ocr/lab/granular/det/figuras/known.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""What is known of a crop for the Figuras sueltas detector (used by ``measure.py``, ``baseline.py`` and the training data; the detector itself never calls this).

``scene(cid)`` -> {"units": [unit], "staffs": [...], "W", "H"}; a unit is one stem (or one stemless head group) of the ``.ann`` truth:
  {"key": "figuras-sueltas:U:c3u0", "kind": "figura" | "grupo" | "adorno" | "small", "staff", "ci", "figure", "sub" (subgrupo of a figura), "dots", "up" (True / False / None),
   "heads": [{"staff", "place", "x", "y", "box" or None, "name", "ocr": index or None}], "x": mean x of the heads (None when unknown), "xexact": every head has an OCR head,
   "rec": the full record of ``match/units`` (parts with boxes) or None, "fail": the reason of a failed match or None, "box": [x0, y0, x1, y1] approx. of the unit or None}
``kind``: a unit with a grupo is "grupo"; a nota de adorno ``gr``, ``gr/`` is "adorno"; ``sm`` is "small"; any other one is a "figura" (a figura suelta).
Boxes in the pixels of the crop. Pure reading of the truth and of the matcher's records.
"""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path
from ..silencios import known as SK
from ... import match as M, tiles as T

G, DS = T.GRAN, T.GRAN_DS
crops_of, crop_split = SK.crops_of, SK.crop_split
SP = 24.0
UNITS = G / "match" / "units"
FAIL = G / "match" / "failures-units.jsonl"


@lru_cache(maxsize=1)
def failures() -> dict:
    out: dict = {}
    if FAIL.is_file():
        for line in open(FAIL):
            r = json.loads(line)
            if r.get("key"): out.setdefault(r["crop"], {})[r["key"]] = r
    return out


def _union(bs):
    bs = [b for b in bs if b]
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)] if bs else None


@lru_cache(maxsize=4096)
def scene(cid: str) -> dict | None:
    t = M.load_truth(cid); o = M.load_ocr(cid)
    if t is None or o is None or "heads" not in o or "staffs" not in o: return None
    M.align_heads(t, o); oh = o["heads"]
    recs = {}
    p = UNITS / f"{cid}.json"
    if p.is_file():
        for r in json.load(open(p)): recs[r["key"]] = r
    fails = failures().get(cid, {})
    units = []
    for tu in t.units:
        u = tu.unit
        heads = []
        for th in tu.heads:
            if th.place == 999: continue
            if th.ocr is not None:
                h = oh[th.ocr]; box = [h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2]; x, y = h["x"], h["y"]
            else: box, x, y = None, t.est_col.get(th.ci), None
            heads.append({"staff": th.staff, "place": th.place, "x": x, "y": y, "box": box, "name": th.name, "ocr": th.ocr, "again": bool(th.again)})
        if not heads: continue
        kind = "grupo" if u.grupo is not None else "adorno" if M._is_gr(u) else "small" if u.size else "figura"
        key = f"figuras-sueltas:{tu.staff}:c{tu.ci}u{tu.ui}" if kind == "figura" else f"{'notas-de-adorno' if kind == 'adorno' else 'x'}:{tu.staff}:c{tu.ci}u{tu.ui}"
        rec = recs.get(key) if kind == "figura" else None
        fl = fails.get(key) if kind == "figura" else None
        xs = [h["x"] for h in heads if h["x"] is not None]
        sub = M.figura_subgrupo(u, M._same_pitch(tu, t.units)) if kind == "figura" else None
        box = None
        if rec: box = _union([q["box"] for q in rec["parts"] if q["label"] in ("cabeza", "palo")])
        elif fl and fl.get("region"): box = [float(v) for v in fl["region"]]
        else: box = _union([h["box"] for h in heads])
        units.append({"key": key, "kind": kind, "staff": tu.staff, "ci": tu.ci, "ui": tu.ui, "figure": u.figure, "sub": sub, "dots": u.dots, "up": (u.stem == "up") if u.stem else None,
                      "grupo": u.grupo, "size": u.size, "heads": heads, "x": sum(xs) / len(xs) if xs else None, "xexact": all(h["ocr"] is not None for h in heads), "rec": rec, "fail": fl["reason"] if fl else None, "box": box})
    return {"units": units, "staffs": o["staffs"], "W": o["W"], "H": o["H"], "ocr": o}


@lru_cache(maxsize=1)
def tiles_by_crop() -> dict:
    out: dict = {}
    for line in open(DS / "samples.jsonl"):
        s = json.loads(line)
        if s["categoria"] == "figuras-sueltas": out.setdefault(s["crop"], []).append(s)
    return out


def tile_samples(split: str) -> list[dict]:
    return [s for ss in tiles_by_crop().values() for s in ss if s["split"] == split]


def unit_of_sample(sc: dict, s: dict) -> dict | None:
    """the scene unit (kind figura) that a granular tile is about: the same head names, the nearest x"""
    tb = s["tile_box"]; names = sorted(s["fields"]["heads"])
    hb = [b for b in s["boxes"] if b["label"] == "cabeza" and b["main"]]
    x = sum((b["x0"] + b["x1"]) / 2 for b in hb) / len(hb) + tb[0]
    c = [u for u in sc["units"] if u["kind"] == "figura" and sorted(h["name"] for h in u["heads"] if not h["again"]) == names and u["figure"] == s["fields"]["figure"]]
    if not c: c = [u for u in sc["units"] if u["kind"] == "figura" and sorted(h["name"] for h in u["heads"] if not h["again"]) == names]
    c = [u for u in c if u["x"] is not None]
    return min(c, key=lambda u: abs(u["x"] - x)) if c else None


# ------------------------------------------------------------------------------------------------ the truth as a prediction (tests of the measure)
def _fig_pred(u: dict, staffs: list, tb=None, palo=None, gancho=None) -> dict:
    """a prediction in the contract from a scene unit (crop pixels; tile pixels when ``tb``)"""
    dx, dy = (tb[0], tb[1]) if tb else (0, 0)
    mv = lambda b: [b[0] - dx, b[1] - dy, b[2] - dx, b[3] - dy]
    hs = []
    for h in u["heads"]:
        b = h["box"] or [h["x"] - 15, 0, h["x"] + 15, 0]
        hs.append({"box": mv(b), "place": h["place"], "hollow": u["figure"] <= 2})
    box = [min(h["box"][0] for h in hs), min(h["box"][1] for h in hs), max(h["box"][2] for h in hs), max(h["box"][3] for h in hs)]
    if palo: box = [min(box[0], palo[0]), min(box[1], palo[1]), max(box[2], palo[2]), max(box[3], palo[3])]
    names = [s["name"] for s in staffs]
    return {"box": box, "heads": hs, "palo": palo, "up": u["up"], "ganchos": {8: 1, 16: 2, 32: 3, 64: 4}.get(u["figure"], 0), "gancho": gancho, "figure": u["figure"], "subgrupo": u["sub"], "same_note": False,
            "pentagrama": names.index(u["staff"]) if u["staff"] in names else None, "score": 0.99}


def truth_pred_crop(cid: str) -> dict:
    sc = scene(cid); out = []
    for u in sc["units"]:
        if u["kind"] != "figura" or any(h["box"] is None for h in u["heads"]): continue
        palo = next((q["box"] for q in u["rec"]["parts"] if q["label"] == "palo"), None) if u["rec"] else None
        out.append(_fig_pred(u, sc["staffs"], None, palo))
    return {"figuras": out}


def truth_pred_tile(s: dict) -> dict:
    """the main figura of a granular tile and every other figura of the crop that lies inside the tile (tile pixels)"""
    sc = scene(s["crop"]); tb = s["tile_box"]; main = unit_of_sample(sc, s); out = []
    hs = [b for b in s["boxes"] if b["label"] == "cabeza" and b["main"]]; pa = [b for b in s["boxes"] if b["label"] == "palo" and b["main"]]; ga = [b for b in s["boxes"] if b["label"] == "gancho" and b["main"]]
    bx = lambda b: [b["x0"], b["y0"], b["x1"], b["y1"]]
    out.append({"box": [min(b["x0"] for b in hs), min(b["y0"] for b in hs), max(b["x1"] for b in hs), max(b["y1"] for b in hs)],
                "heads": [{"box": bx(b), "place": b["place"], "hollow": s["fields"]["figure"] <= 2} for b in hs], "palo": bx(pa[0]) if pa else None, "up": None,
                "ganchos": {8: 1, 16: 2, 32: 3, 64: 4}.get(s["fields"]["figure"], 0), "gancho": bx(ga[0]) if ga else None, "figure": s["fields"]["figure"], "subgrupo": s["subgrupo"], "same_note": False,
                "pentagrama": None, "score": 0.99})
    W, H = tb[2] - tb[0], tb[3] - tb[1]
    for u in sc["units"]:
        if u["kind"] != "figura" or u is main or any(h["box"] is None for h in u["heads"]): continue
        palo = next((q["box"] for q in u["rec"]["parts"] if q["label"] == "palo"), None) if u["rec"] else None
        p = _fig_pred(u, sc["staffs"], tb, palo)
        if 0 <= cx_(p["box"]) < W and 0 <= cy_(p["box"]) < H: out.append(p)
    return {"figuras": out}


def cx_(b): return 0.5 * (b[0] + b[2])
def cy_(b): return 0.5 * (b[1] + b[3])
