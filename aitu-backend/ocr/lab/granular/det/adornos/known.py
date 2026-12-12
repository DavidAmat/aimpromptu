"""What is known of a crop for the Notas de adorno detector (used by ``measure.py``, the tests and the review; the detector itself never calls this).

``scene(cid)`` -> {"units": [unit], "staffs", "W", "H", "ocr"}; a unit is one stem (or one stemless head group) of the ``.ann`` truth:
  {"key", "kind": "figura" | "grupo" | "adorno" | "small", "staff", "ci", "ui", "figure", "grupo" (id or None), "size": None | "gr" | "gr/" | "sm", "up",
   "heads": [{"staff", "place", "x", "y", "box" or None, "name", "sign" ("#", "b", "n", "x", "bb" or None), "again", "ocr"}], "x": mean x of the heads}
``kind``: ``adorno`` = a unit with ``size`` ``gr`` / ``gr/``; ``small`` = ``sm`` (small notes in time: neutral); a unit with a grupo is ``grupo``, else ``figura``.
``adornos(sc)`` -> [{"key", "kind": "figura" | "grupo", "staff", "units": [unit left to right], "heads", "slash", "signs": [(staff, place, sign)], "x", "box", "exact"}]: the truth
adornos of a crop (a grace figura = one unit; a grace grupo = all the grace units of one ``b<id>``). Boxes in the pixels of the crop. Pure reading of the truth."""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path
from ..figuras import known as FK
from ... import match as M, tiles as T

G, DS = T.GRAN, T.GRAN_DS
crops_of, crop_split = FK.crops_of, FK.crop_split
SP = 24.0
OUT = G / "det" / "adornos"
GR = ("gr", "gr/")


def _union(bs):
    bs = [b for b in bs if b]
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)] if bs else None


@lru_cache(maxsize=4096)
def scene(cid: str) -> dict | None:
    t = M.load_truth(cid); o = M.load_ocr(cid)
    if t is None or o is None or "heads" not in o or "staffs" not in o: return None
    M.align_heads(t, o); oh = o["heads"]; units = []
    for tu in t.units:
        u = tu.unit; heads = []
        for th in tu.heads:
            if th.place == 999: continue
            if th.ocr is not None:
                h = oh[th.ocr]; box = [h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2]; x, y = h["x"], h["y"]
            else: box, x, y = None, t.est_col.get(th.ci), None
            heads.append({"staff": th.staff, "place": th.place, "x": x, "y": y, "box": box, "name": th.name, "sign": th.sign, "again": bool(th.again), "ocr": th.ocr})
        if not heads: continue
        kind = "adorno" if u.size in GR else "small" if u.size else "grupo" if u.grupo is not None else "figura"
        xs = [h["x"] for h in heads if h["x"] is not None]
        units.append({"key": f"{kind}:{tu.staff}:c{tu.ci}u{tu.ui}", "kind": kind, "staff": tu.staff, "ci": tu.ci, "ui": tu.ui, "figure": u.figure, "grupo": u.grupo, "size": u.size,
                      "up": (u.stem == "up") if u.stem else None, "heads": heads, "x": sum(xs) / len(xs) if xs else None, "box": _union([h["box"] for h in heads])})
    return {"units": units, "staffs": o["staffs"], "W": o["W"], "H": o["H"], "ocr": o}


def adornos(sc: dict) -> list[dict]:
    """the truth adornos of a scene"""
    out, byg = [], {}
    for u in sc["units"]:
        if u["kind"] != "adorno": continue
        if u["grupo"] is None: out.append({"kind": "figura", "units": [u]})
        else: byg.setdefault(u["grupo"], []).append(u)
    for g, us in byg.items(): out.append({"kind": "grupo", "units": us})
    res = []
    for a in out:
        us = sorted(a["units"], key=lambda u: (u["ci"], u["ui"])); hs = [h for u in us for h in u["heads"] if not h["again"]]
        xs = [h["x"] for h in hs if h["x"] is not None]
        res.append({"key": us[0]["key"] + (f"+{len(us)}" if a["kind"] == "grupo" else ""), "kind": a["kind"], "staff": us[0]["staff"], "units": us, "heads": hs, "slash": any(u["size"] == "gr/" for u in us),
                    "signs": [(h["staff"], h["place"], h["sign"]) for h in hs if h["sign"]], "x": sum(xs) / len(xs) if xs else None, "box": _union([u["box"] for u in us]),
                    "exact": all(h["ocr"] is not None for h in hs)})
    return sorted(res, key=lambda a: (a["x"] if a["x"] is not None else 1e9))


# ------------------------------------------------------------------------------------------------ the granular tiles
@lru_cache(maxsize=1)
def tiles_by_crop() -> dict:
    out: dict = {}
    for line in open(DS / "samples.jsonl"):
        s = json.loads(line)
        if s["categoria"] == "notas-de-adorno": out.setdefault(s["crop"], []).append(s)
    return out


def tile_samples(split: str) -> list[dict]:
    return [s for ss in tiles_by_crop().values() for s in ss if s["split"] == split]


def adorno_of_sample(sc: dict, s: dict) -> dict | None:
    """the truth adorno (``adornos(sc)``) that a granular tile is about: the same head names and kind, the nearest x"""
    tb = s["tile_box"]; names = sorted(b["name"] for b in s["boxes"] if b["label"] == "cabeza" and b["main"])
    hb = [b for b in s["boxes"] if b["label"] == "cabeza" and b["main"]]
    x = sum((b["x0"] + b["x1"]) / 2 for b in hb) / len(hb) + tb[0]; kind = "grupo" if s["subgrupo"] == "grupos" else "figura"
    c = [a for a in adornos(sc) if a["kind"] == kind and sorted(h["name"] for h in a["heads"]) == names and a["x"] is not None]
    if not c: c = [a for a in adornos(sc) if sorted(h["name"] for h in a["heads"]) == names and a["x"] is not None]
    return min(c, key=lambda a: abs(a["x"] - x)) if c else None


# ------------------------------------------------------------------------------------------------ the truth as a prediction (tests of the measure)
FIG_GANCHOS = {8: 1, 16: 2, 32: 3, 64: 4}


def truth_pred(sc: dict, shift=(0, 0), only=None) -> dict:
    """the adornos of the truth in the contract of ``det/README.md`` section 11 (crop pixels, moved by ``-shift``); ``only``: the keys to keep"""
    dx, dy = shift; names = [s["name"] for s in sc["staffs"]]; out = []
    for a in adornos(sc):
        if only is not None and a["key"] not in only: continue
        if any(h["box"] is None for h in a["heads"]): continue
        members = []
        for u in a["units"]:
            hs = [{"box": [h["box"][0] - dx, h["box"][1] - dy, h["box"][2] - dx, h["box"][3] - dy], "place": h["place"]} for h in u["heads"] if not h["again"]]
            members.append({"heads": hs, "palo": None, "up": u["up"], "ganchos": FIG_GANCHOS.get(u["figure"], 0), "figure": u["figure"]})
        bs = [h["box"] for m in members for h in m["heads"]]
        out.append({"box": _union(bs), "kind": a["kind"], "slash": a["slash"], "members": members, "polys": [],
                    "alteraciones": [{"box": None, "kind": {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol"}[sg], "place": pl} for st, pl, sg in a["signs"]],
                    "pentagrama": names.index(a["staff"]) if a["staff"] in names else None, "in_time": False, "score": 0.99})
    return {"adornos": out}


def truth_pred_tile(s: dict) -> dict:
    sc = scene(s["crop"]); tb = s["tile_box"]; W, H = tb[2] - tb[0], tb[3] - tb[1]; p = truth_pred(sc, (tb[0], tb[1]))
    keep = []
    for a in p["adornos"]:
        cx, cy = 0.5 * (a["box"][0] + a["box"][2]), 0.5 * (a["box"][1] + a["box"][3])
        if 0 <= cx < W and 0 <= cy < H: keep.append(a)
    return {"adornos": keep}
