# Copied from aitu-backend/ocr/lab/granular/det/puntillos/known.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""What is known of a crop for the Puntillos y numeros detector (used by ``prep.py`` for the training targets and by ``measure.py``). Pure reading: the detector never calls this.

``known(cid)`` -> {"W", "H",
    "heads":   [{box, staff, name, small, unit}]   the heads the matcher confirmed (records of figuras-sueltas, grupos, notas-de-adorno), ``unit`` = index in ``units``
    "units":   [{heads: [idx], dots: 0|1|2, kind}]  one unit = the heads of one stem (a figura suelta: all the heads of the record); ``dots`` = the truth's
    "dots":    [{box, head: idx|None, order: 1|2, src}]  every truth puntillo of a note (the boxes are tight on the ink; ``src`` record|sample)
    "sil":     [{box, kind, dot: box|None}]         silencios of the samples of ``dataset/granular`` (a dot box = a puntillo of that silencio, the only ones that are written)
    "picados": [{box}]                              dots above or below a head that the truth explains as picados (record) or derived (a dot-like blob over / under a head)
    "claves":  [{box, kind}]                        the clefs (the two dots of a clave de fa are never puntillos)
    "numeros": [{box, n, src}]                      the numbers of tuplets of the truth (tight boxes on the ink)
    "texto":   [{box, text, src}]                   text boxes the matcher found (fingering digits, dynamics...): the hard negatives of a numero
    "complete": bool}                               every dotted unit of the truth has its record: a head with no dot then has 0 dots for sure
A crop of a granular page group that is not ``train`` is never used to train: ``crop_split``."""
from __future__ import annotations
import json
from functools import lru_cache
import cv2, numpy as np
from ..silencios import known as SK
from ... import tiles as T

G, DS = T.GRAN, T.GRAN_DS
MATCH = G / "match"
SP = 24.0
crops_of, crop_split = SK.crops_of, SK.crop_split
ANN = T.OCR_ROOT / "dataset" / "samples" / "ann"


def _iou(a, b):
    return T._iou(a, b)


@lru_cache(maxsize=1)
def samples_by_crop() -> dict:
    out: dict = {}
    for line in open(DS / "samples.jsonl"):
        s = json.loads(line)
        if s["categoria"] in ("puntillos", "figuras-sueltas", "silencios"):
            out.setdefault(s["crop"], []).append(s)
    return out


@lru_cache(maxsize=256)
def crop_of(cid: str):
    return T.Crop(cid)


def tight_dot(c, cx: float, cy: float):
    """The box of the dot of the ink near (cx, cy) (the matcher's box centre is right to 1 px, its size is not): None when there is none."""
    return T.dot_on_ink(c.ink, c.nl, cx, cy, c.lw)


def tight_number(c, box, sp: float = SP, pad: int = 4, join: float = 0.35):
    """The box of the digits of a number whose matcher's box is ``box`` (an OCR digit box, 24 x 29 px): the union of the blobs of the ink without lines inside the box, a little
    grown, that are not a bar or a stem (taller than 1.8 spaces) nor a thin long stroke (the line of a bracket). None when there is none."""
    from .digits import clean_for_digits
    nl = clean_for_digits(c.nl, getattr(c, "ink", None), int(getattr(c, "lw", 3)))   # a digit on a staff line is cut in two by the removal of the line: the real ink between the pieces is put back
    H, W = nl.shape
    b = [box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad]
    cs, lab, _ = T.comps(nl, b, min_area=6)
    from .digits import merge_pieces
    cs = [{"x0": q[0], "y0": q[1], "x1": q[2], "y1": q[3]} for q in merge_pieces([(k["x0"], k["y0"], k["x1"], k["y1"], k.get("lab", 0)) for k in cs])]
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2; keep = []
    for k in cs:
        w, h = k["x1"] - k["x0"], k["y1"] - k["y0"]
        mx, my = (k["x0"] + k["x1"]) / 2, (k["y0"] + k["y1"]) / 2
        if h > 1.8 * sp or (h < 0.22 * sp and w > 0.5 * sp) or h < 0.3 * sp: continue
        if not (box[0] - 1 <= mx <= box[2] + 1 and box[1] - 1 <= my <= box[3] + 1): continue
        keep.append(k)
    if not keep: return None
    # one number = blobs of the same text line (the digits of 10, 17 are 2 blobs); the ones near the centre
    keep.sort(key=lambda k: abs((k["x0"] + k["x1"]) / 2 - cx))
    base = keep[0]; grp = [base]
    for k in keep[1:]:
        if min(abs(k["x0"] - max(g["x1"] for g in grp)), abs(min(g["x0"] for g in grp) - k["x1"])) <= join * sp and abs((k["y0"] + k["y1"]) / 2 - (base["y0"] + base["y1"]) / 2) <= 0.5 * sp: grp.append(k)
    return [float(min(g["x0"] for g in grp)), float(min(g["y0"] for g in grp)), float(max(g["x1"] for g in grp)), float(max(g["y1"] for g in grp))]


def _unit_partition(rec: dict, o: dict) -> list[list[int]]:
    """the heads (indexes of ``rec['parts']`` of label cabeza) of a record, split by stem"""
    parts = rec["parts"]; hi = [i for i, p in enumerate(parts) if p["label"] == "cabeza"]
    if rec["categoria"] == "figuras-sueltas": return [hi] if hi else []
    by_ocr = {}
    for i in hi:
        p = parts[i]
        if p.get("ocr") and p["ocr"][0] == "heads": by_ocr[p["ocr"][1]] = i
    done, out = set(), []
    for p in parts:
        if p["label"] != "palo": continue
        st = p.get("ocr_stem")
        if st is None or st >= len(o.get("stems", [])): continue
        mem = [by_ocr[h] for h in o["stems"][st].get("heads", []) if h in by_ocr and by_ocr[h] not in done]
        if mem: out.append(mem); done.update(mem)
    for i in hi:
        if i not in done: out.append([i])
    return out


@lru_cache(maxsize=2048)
def known(cid: str) -> dict:
    c = crop_of(cid); o = c.o; H, W = c.img.shape
    heads, units, dots, picados, numeros, texto, sil, claves = [], [], [], [], [], [], [], []
    recs = json.load(open(MATCH / "units" / f"{cid}.json")) if (MATCH / "units" / f"{cid}.json").is_file() else []
    for r in recs:
        if r["categoria"] not in ("figuras-sueltas", "grupos", "notas-de-adorno"): continue
        small = r["categoria"] == "notas-de-adorno" or bool(r["fields"].get("size"))
        part_unit = {}
        for ui, mem in enumerate(_unit_partition(r, o)):
            idxs = []
            for pi in mem:
                p = r["parts"][pi]
                heads.append({"box": [float(v) for v in p["box"]], "staff": p.get("staff"), "name": p.get("name"), "place": p.get("place"), "small": small, "unit": len(units), "ocr": p["ocr"][1] if p.get("ocr") and p["ocr"][0] == "heads" else None})
                idxs.append(len(heads) - 1)
            units.append({"heads": idxs, "dots": r["fields"].get("dots", 0) if r["categoria"] == "figuras-sueltas" else 0, "kind": r["categoria"], "small": small, "figure": r["fields"].get("figure"), "dotrec": r["categoria"] == "figuras-sueltas"})
    # the boxes of the samples (final, measured on the ink by ``tiles.py``) beat the ones found here
    sdots = []
    for s in samples_by_crop().get(cid, []):
        tb = s["tile_box"]
        if s["categoria"] in ("puntillos", "figuras-sueltas"):
            for b in s["boxes"]:
                if b["label"] == "puntillo": sdots.append([float(tb[0] + b["x0"]), float(tb[1] + b["y0"]), float(tb[0] + b["x1"]), float(tb[1] + b["y1"])])
    grupos = []
    for r in recs:
        if r["categoria"] != "grupos": continue
        gp = next((q for q in r["parts"] if q["label"] == "grupo"), None)
        if gp is None: continue
        ups = [bool(q["stem"]["up"]) for q in r["parts"] if q["label"] == "palo" and q.get("stem")]
        lg = [q for q in r["parts"] if q["label"] == "linea-gruesa"]
        grupos.append({"box": [float(v) for v in gp["box"]], "up": (sum(ups) * 2 >= len(ups)) if ups else None, "members": r["fields"].get("members"), "staves": r["staves"],
                       "beam": [float(v) for v in lg[0]["box"]] if lg else None, "heads": [[float(v) for v in q["box"]] for q in r["parts"] if q["label"] == "cabeza"]})
    # the dots of the records
    for r in recs:
        if r["categoria"] != "puntillos": continue
        names = r["fields"].get("heads") or ([r["fields"]["head"]] if r["fields"].get("head") else [])
        for p in r["parts"]:
            bx = p["box"]; cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
            tb = tight_dot(c, cx, cy)
            if tb is None: tb = [cx - 5.0, cy - 5.0, cx + 5.0, cy + 5.0]; src = "record-box"
            else: src = "record"
            tb = [float(v) for v in tb]
            sm = [q for q in sdots if abs((q[0] + q[2]) / 2 - cx) <= 4 and abs((q[1] + q[3]) / 2 - cy) <= 4]
            if sm: tb = min(sm, key=lambda q: abs((q[0] + q[2]) / 2 - cx) + abs((q[1] + q[3]) / 2 - cy)); src = "sample"
            if p["label"] == "picado": picados.append({"box": tb}); continue
            best = None
            for hi, h in enumerate(heads):
                if h["small"] or h["staff"] not in r["staves"] or (names and h["name"] not in names): continue
                hb = h["box"]; dx = tb[0] - hb[2]; dy = (tb[1] + tb[3]) / 2 - (hb[1] + hb[3]) / 2
                if -0.35 * SP <= dx <= 3.0 * SP and abs(dy) <= 1.1 * SP:
                    d = abs(dx) + 1.5 * abs(dy)
                    if any(abs((q["box"][1] + q["box"][3]) / 2 - (tb[1] + tb[3]) / 2) > 5 for q in dots if q["head"] == hi): d += 200   # a head's second dot is level with its first: a dot on another level is another head's
                    if best is None or d < best[0]: best = (d, hi)
            dots.append({"box": tb, "head": best[1] if best else None, "order": 1, "src": src, "n": r["fields"].get("dots", 1), "staff": r["staves"][0] if r["staves"] else None})
    # orders: the dots of one head, left to right
    byh: dict = {}
    for i, d in enumerate(dots):
        if d["head"] is not None: byh.setdefault(d["head"], []).append(i)
    for hi, L in byh.items():
        L.sort(key=lambda i: dots[i]["box"][0])
        for k, i in enumerate(L): dots[i]["order"] = k + 1
    # the dots of the unit: the most dots on one of its heads (a record gives the truth's count; both agree where the match is right)
    for hi, L in byh.items():
        u = units[heads[hi]["unit"]]; u["dots"] = max(u["dots"], len(L))
    # is every dotted unit of the truth in a record? (a missing one makes the heads without dots unsure)
    complete = True
    try:
        from aitu_backend.ocr.core.annotation import parse_all
        ann, errs = parse_all((ANN / f"{cid}.ann").read_text())
        n_ann = sum(1 for col in (ann.columns if ann else []) for us in col.parts.values() for u in us if u.dots and not u.size)
        n_rec = sum(1 for r in recs if r["categoria"] == "puntillos")
        complete = ann is not None and n_rec >= n_ann and all(d["head"] is not None for d in dots)
    except Exception:  # noqa
        complete = False
    for s in samples_by_crop().get(cid, []):
        tb = s["tile_box"]; mv = lambda b: [float(tb[0] + b["x0"]), float(tb[1] + b["y0"]), float(tb[0] + b["x1"]), float(tb[1] + b["y1"])]
        if s["categoria"] == "silencios":
            sb = [b for b in s["boxes"] if b["label"] == "silencio"]; pb = [b for b in s["boxes"] if b["label"] == "puntillo"]
            for b in sb:
                m = mv(b); dd = None
                for q in pb:
                    qb = mv(q)
                    if m[2] - 8 <= qb[0] <= m[2] + 1.6 * SP and m[1] - 0.4 * SP <= (qb[1] + qb[3]) / 2 <= m[3] + 0.2 * SP and not any(_iou(qb, d_["box"]) > 0.2 for d_ in dots): dd = qb
                if not any(_iou(m, x["box"]) > 0.6 for x in sil): sil.append({"box": m, "kind": s["subgrupo"], "dot": dd, "main": bool(b["main"])})
    # the numbers of tuplets and the texts
    tx_truth = []
    p = MATCH / "texto" / f"{cid}.json"
    if p.is_file(): tx_truth = [t for t in json.load(open(p)) if "truth" in t.get("source", "")]
    for r in recs:
        if r["categoria"] == "otros" and r["subgrupo"] == "texto" and r["fields"].get("n"):
            bx = r["parts"][0]["box"]; cxn, cyn = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
            tm = [t for t in tx_truth if t["box"][0] - 4 <= cxn <= t["box"][2] + 4 and t["box"][1] - 4 <= cyn <= t["box"][3] + 4 and str(t.get("text", "")).strip().isdigit()]
            tb = None
            if tm:   # the texto box of the truth is padded: the digits' own box (the same ink, tight)
                tb = tight_number(c, tm[0]["box"], pad=1, join=0.5)
                if tb is None: tb = [float(v) for v in tm[0]["box"]]
            else: tb = tight_number(c, bx)
            if tb is None: continue
            numeros.append({"box": tb, "n": int(r["fields"]["n"]), "src": r["fields"].get("located", "?"), "members": r["fields"].get("members")})
    p = MATCH / "texto" / f"{cid}.json"
    if p.is_file():
        for t in json.load(open(p)):
            texto.append({"box": [float(v) for v in t["box"]], "text": t.get("text", ""), "src": t.get("source", "")})
    # the same number in two records (the crops overlap) or in the texto of the truth: one number
    out, seen = [], []
    for nmb in numeros:
        if any(_iou(nmb["box"], s_) > 0.5 for s_ in seen): continue
        seen.append(nmb["box"]); out.append(nmb)
    numeros = out
    # clefs (the two dots of a clave de fa)
    try:
        from ..claves import known as CK
        for cl in CK.known(cid)["clefs"]: claves.append({"box": cl["box"], "kind": cl["kind"]})
    except Exception:  # noqa
        pass
    return {"W": W, "H": H, "heads": heads, "units": units, "dots": dots, "sil": sil, "picados": picados, "claves": claves, "grupos": grupos, "numeros": numeros, "texto": texto, "complete": complete,
            "staff_names": list(c.names)}
