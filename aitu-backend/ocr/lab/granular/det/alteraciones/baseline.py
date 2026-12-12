"""The baseline: what the OCR of today (``load_ocr`` of a crop: ``signs`` = a point, the text read and a name, no box, no place, no armadura / nota distinction) gives for the same samples.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.alteraciones.baseline --split val [--out FILE.json]

Measured the way ``measure.py`` does as far as a point allows, on the signs of the tiles of the split and on whole crops with a truth:
- an OCR sign is ``right`` when it lies inside a known sign's box (the one the records link it to, or any), has the same kind (``#`` sostenido, ``b`` bemol, ``n`` becuadro, ``x`` doble sostenido; the OCR has
  no doble bemol: it reads two ``b``) and its place, computed from its y and the staff lines (the y of an OCR sign is the sign's middle; the offset to the head's height is the median of the TRAIN truth per kind), is the
  truth's place; classes of the others as in ``measure.py`` (``on-armadura`` = the OCR gives every sign it finds, armaduras included; ``extra`` in a complete crop, else ``unknown``).
- NOT comparable: the box (the OCR gives none: IoU, tightness, median IoU), ``small`` / ``parens``, the doble bemol (no class); and the RECALL is not independent: every sign of the truth was matched to an OCR sign
  by the matchers (``match/units`` records hold ``ocr: [signs, i]``), so the OCR 'finds' all of them by construction; what is a real measure of the OCR is the kind it read, the place its y gives, and the signs
  it reports that the truth does not hold (precision)."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter
from pathlib import Path
import numpy as np
from . import known as K, rules as R, measure as M
from ... import tiles as T

KIND_OF_TEXT = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido"}


def calibrate():
    """median (true anchor y - OCR y) in px per kind on the TRAIN truth"""
    d = {}
    for cid in K.crops_of("train"):
        o, _ = T.load_ocr(cid); kn = K.known(cid)
        for a in kn["alt"]:
            if a["si"] is None or a["si"] >= len(o["signs"]): continue
            s = o["signs"][a["si"]]; b = a["box"]; d.setdefault(a["kind"], []).append(b[1] + R.ANCHOR[a["kind"]] * (b[3] - b[1]) - s["y"])
    return {k: float(np.median(v)) for k, v in d.items()}


def pred_of(o, kn, W, H, off, staffs, tb=None):
    """the OCR signs of the crop as predictions (a point as a tiny box); in tile pixels when ``tb``"""
    out = []
    for i, s in enumerate(o["signs"]):
        kind = KIND_OF_TEXT.get(s["text"])
        if kind is None: continue
        x, y = s["x"], s["y"]; ay = y + off.get(kind, 0.0); pent = R.pentagrama_of(staffs, [x, ay, x, ay]) if staffs else None; place = None
        if pent is not None:
            st = staffs[pent]; t, b = st.top(x), st.bot(x); place = int(round((b - ay) / ((b - t) / 8.0)))
        if tb is not None:
            x, y = x - tb[0], y - tb[1]
            if not (0 <= x < tb[2] - tb[0] and 0 <= y < tb[3] - tb[1]): continue
        out.append({"box": [x - 1, y - 1, x + 1, y + 1], "kind": kind, "place": place, "score": 1.0, "si": i})
    return out


def classify_points(preds, ctx, size, complete, kn_si):
    """like ``measure.classify`` for points: right = inside a known sign's box with the same kind and place"""
    out = []; alts = ctx["alt"]
    for p in preds:
        b = p["box"]; cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        hits = [i for i, t in enumerate(alts) if t["box"][0] <= cx <= t["box"][2] and t["box"][1] <= cy <= t["box"][3]]
        link = [i for i, t in enumerate(alts) if t.get("si") == p["si"]]
        cand = link or hits
        if cand:
            t = alts[cand[0]]
            if t["kind"] != p["kind"]: out.append(("wrong-kind", f"{p['kind']} on {t['kind']}", cand[0])); continue
            out.append(("right" if p["place"] == t["place"] else "wrong-place", f"{p['place']} on {t['place']}", cand[0])); continue
        fake = {**p, "box": [cx - 6, cy - 6, cx + 6, cy + 6]}
        c = M.classify([fake], [], ctx, size, complete, None)[0]
        out.append((c[0], c[1], None))
    return out


def run(split, off, crops):
    S = {k: Counter() for k in K.KINDS}; tot = Counter(); errs = []
    if not crops:
        units = [(s["id"], s["crop"], s) for lst in K.alt_samples().values() for s in lst if s["split"] == split]
    else:
        units = [(c, c, None) for c in K.crops_of(split) if K.known(c)["has_truth"]]
    for uid, cid, s in units:
        o, _ = T.load_ocr(cid); kn = K.known(cid); st = R.staffs_from_ocr(o, o["W"]); tb = s["tile_box"] if s else None
        ctx = M.context(kn, tb); size = (tb[2] - tb[0], tb[3] - tb[1]) if tb else None
        pr = pred_of(o, kn, o["W"], o["H"], off, st, tb); cl = classify_points(pr, ctx, size, kn["complete"], None)
        taken = set()
        for p, (c, d, ti) in zip(pr, cl):
            if c == "right": S[p["kind"]]["right"] += 1; taken.add(ti)
            elif c in ("unknown", "ornament"): S[p["kind"]]["unknown"] += 1
            elif c in ("border", "unsure-truth"): pass
            else: S[p["kind"]]["err"] += 1; S[p["kind"]]["err:" + c] += 1; errs.append({"id": uid, "class": c, "detail": d, "kind": p["kind"]})
            if ti is not None and c in ("right", "wrong-place"): S[p["kind"]]["found-kind"] += 1
            if ti is not None and c == "wrong-place": S[p["kind"]]["wrong-place"] += 1
        targets = [i for i, t in enumerate(ctx["alt"]) if (s is None or s["id"] in t.get("samples", []))]
        for i in targets:
            t = ctx["alt"][i]; S[t["kind"]]["truth"] += 1
            if i in taken: S[t["kind"]]["truth-right"] += 1
            ok_link = any(p["si"] == t.get("si") for p in pr)
            S[t["kind"]]["truth-has-ocr-sign"] += ok_link
            S[t["kind"]]["truth-kind-read-right"] += any(p["si"] == t.get("si") and p["kind"] == t["kind"] for p in pr)
    return S, errs


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--split", default="val", choices=("train", "val")); ap.add_argument("--out", default="")
    a = ap.parse_args(argv); off = calibrate(); res = {"offsets_px": off}
    for name, crops in (("tiles", False), ("crops", True)):
        S, errs = run(a.split, off, crops); rows = {}
        for k in K.KINDS:
            c = S[k]; rows[k] = {**{x: v for x, v in c.items()}, "recall": c["truth-right"] / c["truth"] if c["truth"] else None, "precision": c["right"] / max(1, c["right"] + c["err"]) if (c["right"] + c["err"]) else None,
                                 "kind_read_right_of_truth": c["truth-kind-read-right"] / c["truth"] if c["truth"] else None, "place_right_of_kind_found": (c["right"] / c["found-kind"]) if c["found-kind"] else None}
        res[name] = rows
        print("==", name)
        for k, r in rows.items(): print(f"{k:16s} truth {r.get('truth', 0):4d} right {r.get('right', 0):4d} recall {r['recall'] if r['recall'] is None else round(r['recall'], 3)} prec {r['precision'] if r['precision'] is None else round(r['precision'], 3)} "
                                          f"kind-read-right {r['kind_read_right_of_truth'] if r['kind_read_right_of_truth'] is None else round(r['kind_read_right_of_truth'], 3)} place|kind {r['place_right_of_kind_found'] if r['place_right_of_kind_found'] is None else round(r['place_right_of_kind_found'], 3)} "
                                          f"{ {x: v for x, v in r.items() if x.startswith('err') or x in ('unknown', 'wrong-place')} }")
    if a.out: Path(a.out).write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
