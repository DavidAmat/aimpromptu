# Copied from aitu-backend/ocr/lab/granular/det/otros/known.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""What is known of a crop for the Trinos detector (used by ``measure.py``, ``baseline.py``, the tests, the training data and the review; the detector itself never calls this).

``scene(cid)`` -> {"trinos": [trino], "units": [unit], "staffs", "W", "H", "ocr"}; a trino is one unit of the ``.ann`` truth with a ``tr`` / ``zz`` / ``trzz`` tag:
  {"key": "otros:U:c3u0:trzz", "tag": "tr" | "zz" | "trzz", "kind": "tr" | "zigzag" | "tr-zigzag", "staff": "U", "pent": 0, "ci", "ui", "x": x of the column (px of the crop; the OCR head's
   when it has one, else the column's estimate), "exact": the x is an OCR head's, "heads": [{"place", "x", "y", "box" or None, "name"}], "sign": "sostenido" | "bemol" | "becuadro" | None (printed over the sign),
   "box": box of the sign on the ink (the granular sample's, crop px) or None, "zzend_ci": column index of the last column the wavy line covers (``zzend``) or None, "zzend_x": [right edge of that column's heads, left edge of the next], "sample": id or None}
``units``: every other unit of the crop (the normal notes), used to know what a prediction without a trino explains.
Boxes in the pixels of the crop. ``samples_of(split)`` -> the granular tiles of ``otros`` / ``trino-tr`` and ``trino-zigzag``. Pure reading of the truth."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import json
from functools import lru_cache
from ..silencios import known as SK
from ... import match as M, tiles as T

G, DS = T.GRAN, T.GRAN_DS
crops_of, crop_split = SK.crops_of, SK.crop_split
SP = 24.0
OUT = G / "det" / "otros"
WEIGHTS = _weights("otros")
KIND = {"tr": "tr", "zz": "zigzag", "trzz": "tr-zigzag"}
SIGN = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol"}
KINDS = ("tr", "zigzag", "tr-zigzag")


@lru_cache(maxsize=1)
def tiles_by_crop() -> dict:
    out: dict = {}
    for line in open(DS / "samples.jsonl"):
        s = json.loads(line)
        if s["categoria"] == "otros" and s["subgrupo"] in ("trino-tr", "trino-zigzag"): out.setdefault(s["crop"], []).append(s)
    return out


def tile_samples(split: str) -> list[dict]:
    return [s for ss in tiles_by_crop().values() for s in ss if s["split"] == split]


def sample_box(s: dict) -> list:
    """the box of the sign of a granular tile, in the pixels of the CROP"""
    b = next(b for b in s["boxes"] if b["main"] and b["label"] == "trino"); tb = s["tile_box"]
    return [b["x0"] + tb[0], b["y0"] + tb[1], b["x1"] + tb[0], b["y1"] + tb[1]]


def _col_x(t, o, ci):
    """x of a truth column: mean of the OCR heads aligned to it, else the matcher's estimate"""
    xs = [o["heads"][th.ocr]["x"] for th in t.heads if th.ci == ci and th.ocr is not None]
    if xs: return sum(xs) / len(xs), True
    return t.est_col.get(ci), False


def _col_edges(t, o, ci):
    """(left edge of the heads of column ci, right edge) in px, or None"""
    hs = [o["heads"][th.ocr] for th in t.heads if th.ci == ci and th.ocr is not None]
    if hs: return min(h["x"] - h["w"] / 2 for h in hs), max(h["x"] + h["w"] / 2 for h in hs)
    x = t.est_col.get(ci)
    return (x - 0.6 * SP, x + 0.6 * SP) if x is not None else None


@lru_cache(maxsize=4096)
def scene(cid: str) -> dict | None:
    t = M.load_truth(cid); o = M.load_ocr(cid)
    if t is None or o is None or "heads" not in o or "staffs" not in o: return None
    M.align_heads(t, o); names = [s["name"] for s in o["staffs"]]; trinos, units = [], []
    for tu in t.units:
        u = tu.unit
        if u.trill is None:
            units.append({"staff": tu.staff, "ci": tu.ci, "heads": [(h.staff, h.place) for h in tu.heads]}); continue
        tag, sign = u.trill; x, exact = _col_x(t, o, tu.ci); heads = []
        for th in tu.heads:
            if th.place == 999 or th.again: continue
            if th.ocr is not None:
                h = o["heads"][th.ocr]; heads.append({"place": th.place, "x": h["x"], "y": h["y"], "box": [h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2], "name": th.name})
            else: heads.append({"place": th.place, "x": t.est_col.get(th.ci), "y": None, "box": None, "name": th.name})
        if x is None: continue
        trinos.append({"key": f"otros:{tu.staff}:c{tu.ci}u{tu.ui}:{tag}", "tag": tag, "kind": KIND[tag], "staff": tu.staff, "pent": names.index(tu.staff) if tu.staff in names else None, "ci": tu.ci, "ui": tu.ui, "x": x, "exact": exact,
                       "heads": heads, "sign": SIGN.get(sign) if sign else None, "box": None, "zzend_ci": None, "zzend_x": None, "sample": None})
    # zzend: the last column before the mark covers the line
    ci = -1; last = {}
    for line in t.ann.lines:
        if type(line).__name__ == "Column": ci += 1; continue
        if getattr(line, "kind", None) == "zzend" and line.staff is not None:
            cand = [tr for tr in trinos if tr["staff"] == line.staff and tr["tag"] in ("zz", "trzz") and tr["ci"] <= ci and tr["zzend_ci"] is None]
            if cand:
                tr = max(cand, key=lambda r: r["ci"]); tr["zzend_ci"] = ci
                a = _col_edges(t, o, ci); b = _col_edges(t, o, ci + 1) if ci + 1 < t.ncol else None
                tr["zzend_x"] = [a[1] if a else None, b[0] if b else None]
    for s in tiles_by_crop().get(cid, []):   # the box of the sign (the granular sample): the trino of the same kind, staff and heads, the nearest x
        b = sample_box(s); tag = s["fields"]["trill"]; kind = KIND[tag[:4].rstrip("#bn") if tag[:4].rstrip("#bn") in KIND else ("trzz" if tag.startswith("trzz") else "tr" if tag.startswith("tr") else "zz")]
        names_h = sorted(s["fields"]["heads"]); pen = s["fields"]["pentagramas"][0] if s["fields"].get("pentagramas") else None
        c = [tr for tr in trinos if tr["kind"] == kind and tr["box"] is None and sorted(h["name"] for h in tr["heads"]) == names_h and (pen is None or tr["staff"] == pen)]
        if not c: c = [tr for tr in trinos if tr["kind"] == kind and tr["box"] is None and (pen is None or tr["staff"] == pen)]
        if c:
            tr = min(c, key=lambda r: abs(r["x"] - 0.5 * (b[0] + b[2]))); tr["box"] = b; tr["sample"] = s["id"]
    return {"trinos": trinos, "units": units, "staffs": o["staffs"], "W": o["W"], "H": o["H"], "ocr": o}


# ------------------------------------------------------------------------------------------------ the truth as a prediction (tests of the measure)
def truth_pred(sc: dict, shift=(0, 0), only=None) -> dict:
    """the trinos of the truth in the contract of ``det/README.md`` section 12 (crop pixels, moved by ``-shift``); a trino with no box on the ink gets a box above its note; ``only``: the keys to keep"""
    dx, dy = shift; out = []; names = [s["name"] for s in sc["staffs"]]
    for tr in sc["trinos"]:
        if only is not None and tr["key"] not in only: continue
        hb = [h for h in tr["heads"] if h["box"] is not None]
        if tr["box"] is not None: b = list(tr["box"])
        else:
            st = sc["staffs"][tr["pent"]]; ytop = min(l[1] for l in st["lines"]) if "lines" in st else 0
            y1 = (min(h["box"][1] for h in hb) if hb else ytop) - 0.5 * SP; b = [tr["x"] - 0.8 * SP, y1 - 1.6 * SP, tr["x"] + 0.8 * SP, y1]
        wave = None
        zx = tr["zzend_x"]; xe = (zx[0] + 0.5 * (zx[1] - zx[0]) if zx[1] is not None else zx[0] + 0.5 * SP) if zx and zx[0] is not None else None
        if tr["kind"] == "tr-zigzag": wave = [b[2] if tr["box"] is None else b[0] + 0.5 * (b[2] - b[0]), b[1], xe if xe else b[2] + 3 * SP, b[3]]
        if tr["kind"] == "zigzag": wave = [b[0], b[1], xe if xe else b[2], b[3]]
        mv = lambda q: [q[0] - dx, q[1] - dy, q[2] - dx, q[3] - dy] if q else None
        head = {"box": mv(hb[0]["box"]), "x": hb[0]["x"] - dx} if hb else {"box": None, "x": tr["x"] - dx}
        out.append({"box": mv(b), "kind": tr["kind"], "wave": mv(wave), "note": head, "alteracion": {"box": None, "kind": tr["sign"]} if tr["sign"] else None, "pentagrama": tr["pent"], "score": 0.99, "_key": tr["key"]})
    return {"trinos": out}


def truth_pred_tile(s: dict) -> dict:
    sc = scene(s["crop"]); tb = s["tile_box"]; W, H = tb[2] - tb[0], tb[3] - tb[1]; p = truth_pred(sc, (tb[0], tb[1])); keep = []
    for a in p["trinos"]:
        cx, cy = 0.5 * (a["box"][0] + a["box"][2]), 0.5 * (a["box"][1] + a["box"][3])
        if 0 <= cx < W and 0 <= cy < H: keep.append(a)
    return {"trinos": keep}
