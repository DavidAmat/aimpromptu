"""What is known of a crop for the Alteraciones detector (``measure.py``, ``prep.py``).

``known(cid)`` -> {"alt":     [{box, kind, sign, place, staff, pent, rasgos, small, parens, samples (the samples whose main sign it is)}]   the signs of notes WITH a final box (``match/units`` records through the segmentation of
                                                  ``lab/granular/alteraciones.py``: the box the dataset's truth has; ``rasgos`` of the sample that holds it, else of the record)
                   "unsure":  [{box, kind, sign, place, staff, pent, why}]  signs the records hold but whose box the segmenter was not sure of (rough matcher box: never an error, never counted)
                   "missing": [(staff, place, sign)]                        signs the annotation prints that no record matched (their place in the crop is not known)
                   "complete": bool       every sign of the annotation has a record (so a prediction that nothing explains is a real error); else it is ``unknown``
                   "ornament": [{box}]    trinos / mordentes: a sharp or natural over them is an ornament's, not a note's (``unknown`` by the measure)
                   "text": [{box}]        words, dynamics, digits read by the text matcher: a sign that sits on one is an error (``on-text``)
                   "other":   [{box, label}]  heads, palos, ganchos, puntillos, silencios of the records (a sign that sits on one is an error)
                   "keys": [{box, signs: [{box, kind}]}], "neutral": [{box}], "clefs": [{box}]   from ``det/claves/known`` (armaduras and claves: never an alteración)
                   "staff_names": [...]}
Boxes in pixels of the crop. Pure reading: the detector never calls this."""
from __future__ import annotations
import json
from functools import lru_cache
from ..claves import known as CK
from ..silencios import known as SK
from ... import tiles as T, match as MT, alteraciones as AL

G, DS = T.GRAN, T.GRAN_DS
SIGN_KIND = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol"}
KIND_SIGN = {v: k for k, v in SIGN_KIND.items()}
KINDS = tuple(SIGN_KIND.values())
crops_of, crop_split = SK.crops_of, SK.crop_split
iou = T._iou


@lru_cache(maxsize=1)
def samples_by_crop() -> dict:
    out: dict = {}
    for line in open(DS / "samples.jsonl"):
        s = json.loads(line)
        out.setdefault(s["crop"], []).append(s)
    return out


@lru_cache(maxsize=1)
def alt_samples() -> dict:
    """{crop: [sample]} of the categoría alteraciones"""
    return {c: [s for s in L if s["categoria"] == "alteraciones"] for c, L in samples_by_crop().items() if any(s["categoria"] == "alteraciones" for s in L)}


def _rd(p):
    return json.load(open(p)) if p.is_file() else []


@lru_cache(maxsize=4096)
def known(cid: str) -> dict:
    ck = CK.known(cid); names = ck["staff_names"]; pent = lambda n: names.index(n) if n in names else None
    recs = _rd(G / "match" / "units" / f"{cid}.json"); alt, unsure, other, seen = [], [], [], set()
    # the sample of every final box (rasgos); the sample's other boxes are signs of its tile
    by_box: dict = {}
    for s in alt_samples().get(cid, []):
        tb = s["tile_box"]
        for b in s["boxes"]:
            if b["label"] == "alteracion":
                by_box.setdefault((tb[0] + b["x0"], tb[1] + b["y0"], tb[0] + b["x1"], tb[1] + b["y1"]), []).append((s, b))
    for r in recs:
        for q in r["parts"]:
            lab = q["label"]
            if lab == "alteracion":
                si = q["ocr"][1] if q.get("ocr") else None; key = (q["sign"], si)
                if key in seen: continue
                seen.add(key)
                box, why = AL.box(cid, AL.key_of(q["sign"], si)) if si is not None else (None, "no-ocr")
                rasgos = [x for x in r.get("rasgos", []) if x in ("pequena", "dentro-de-grupo", "en-acorde")]
                if box is None:
                    unsure.append({"box": [float(v) for v in q["box"]], "kind": SIGN_KIND[q["sign"]], "sign": q["sign"], "place": q.get("place"), "staff": q.get("staff"), "pent": pent(q.get("staff")), "why": why, "si": si}); continue
                box = [float(v) for v in box]; ss = [x for x in by_box.get(tuple(int(v) for v in box), []) if x[1].get("main")]
                if ss: rasgos = list(ss[0][0]["rasgos"])
                alt.append({"box": box, "kind": SIGN_KIND[q["sign"]], "sign": q["sign"], "place": q.get("place"), "staff": q.get("staff"), "pent": pent(q.get("staff")), "rasgos": rasgos,
                            "small": "pequena" in rasgos, "parens": "entre-parentesis" in rasgos, "samples": [x[0]["id"] for x in ss], "ornament": q.get("staff") is None, "si": si})
            elif lab in ("cabeza", "palo", "gancho", "puntillo", "picado", "octava-numero", "octava-linea", "silencio", "linea-gruesa", "ligadura"):
                other.append({"box": [float(v) for v in q["box"]], "label": lab})
    # the annotation's signs that no record explains
    missing = []
    tr = MT.load_truth(cid)
    if tr is not None:
        from collections import Counter
        ann = Counter((h.staff, h.place, h.sign) for h in tr.heads if h.sign and not h.again)
        got = Counter((a["staff"], a["place"], a["sign"]) for a in alt + unsure if a["staff"] is not None)
        missing = list((ann - got).elements())
    ornament, text = [], []
    p = G / "match" / "texto" / f"{cid}.json"
    for t in _rd(p) if p.is_file() else []:
        if isinstance(t, dict) and "box" in t: text.append({"box": [float(v) for v in t["box"]]})
    p = G / "match" / "trino" / f"{cid}.json"
    if p.is_file():
        for v in json.load(open(p)).values():
            if v and len(v) == 4: ornament.append({"box": [float(x) for x in v]})
    for r in _rd(G / "match" / "marks" / f"{cid}.json"):
        for q in r["parts"]:
            if q["label"] == "trino": ornament.append({"box": [float(v) for v in q["box"]]})
            elif q["label"] == "texto": text.append({"box": [float(v) for v in q["box"]]})
    return {"alt": alt, "unsure": unsure, "missing": missing, "complete": tr is not None and not missing and bool(recs), "has_truth": tr is not None and bool(recs), "ornament": ornament, "text": text, "other": other,
            "keys": ck["keys"], "neutral": ck["neutral"], "clefs": ck["clefs"], "staff_names": names}
