"""What is known of a crop for the Claves and Armadura detector (used by ``prep.py`` for the training targets and by ``measure.py``).

``known(cid)`` -> {"clefs":  [{box, kind, small, src}]                 the clefs of the crop (``src`` = "sample" box of ``dataset/granular``, "record" = the uncapped
                                                                       record of ``match/marks``, a box measured by the matcher on the ink)
                   "keys":   [{box, kind, count, signs: [{box, kind}], pent, src}]   the armaduras (one per pentagrama) with a final box per sign (samples only);
                                                                       kind = sostenidos / bemoles / cambio-con-becuadros, count = number of sign boxes (naturals included)
                   "neutral": [{box}]                                  armaduras of a record that no sample holds (no final boxes): never an error, never counted
                   "alt":    [{box, kind}]                            alteraciones of notes, confirmed by the truth (samples + records of ``match/units``): the negatives that matter most
                   "staff_names": [..]}
Boxes in pixels of the crop. Pure reading: the detector itself never calls this."""
from __future__ import annotations
import json
from functools import lru_cache
from ..silencios import known as SK
from ... import tiles as T

G, DS = T.GRAN, T.GRAN_DS
MATCH = G / "match"
crops_of, crop_split = SK.crops_of, SK.crop_split
SIGN_OF_KEY = {"#": "sostenido", "b": "bemol"}
CLEF_KINDS = ("clave-de-sol", "clave-de-fa")
SIGN_KINDS = ("sostenido", "bemol", "becuadro")


def _iou(a, b):
    return T._iou(a, b)


@lru_cache(maxsize=1)
def samples_by_crop() -> dict:
    out: dict = {}
    for line in open(DS / "samples.jsonl"):
        s = json.loads(line)
        if s["categoria"] in ("claves", "armadura", "alteraciones"):
            out.setdefault(s["crop"], []).append(s)
    return out


@lru_cache(maxsize=1)
def staff_names_of(cid: str) -> tuple:
    o, _ = T.load_ocr(cid)
    return tuple(s["name"] for s in o["staffs"]) if o and "staffs" in o else ()


def sign_kinds(fields: dict, signs: list) -> list[str]:
    """kind of each sign box of an armadura sample, in order"""
    key = fields.get("key", "0"); k = SIGN_OF_KEY.get(key[-1]) if key != "0" else None
    out = []
    for b in signs:
        out.append("becuadro" if b.get("natural") else (k or "sostenido"))
    return out


@lru_cache(maxsize=4096)
def known(cid: str) -> dict:
    clefs, keys, neutral, alt = [], [], [], []
    names = staff_names_of(cid)
    pent = lambda n: names.index(n) if n in names else None
    for s in samples_by_crop().get(cid, []):
        tb = s["tile_box"]; mv = lambda b: [float(tb[0] + b["x0"]), float(tb[1] + b["y0"]), float(tb[0] + b["x1"]), float(tb[1] + b["y1"])]
        if s["categoria"] == "claves":
            b = next(b for b in s["boxes"] if b["label"] == "clave" and b["main"])
            clefs.append({"box": mv(b), "kind": s["subgrupo"], "small": "pequena" in s["rasgos"], "src": "sample", "pent": pent(b.get("pentagrama")), "sample": s["id"]})
        elif s["categoria"] == "armadura":
            a = next(b for b in s["boxes"] if b["label"] == "armadura" and b["main"])
            sg = [b for b in s["boxes"] if b["label"] == "signo-armadura" and b["main"]]
            kinds = sign_kinds(s["fields"], sg)
            keys.append({"box": mv(a), "kind": s["subgrupo"], "count": len(sg), "signs": [{"box": mv(b), "kind": k} for b, k in zip(sg, kinds)],
                         "pent": pent(a.get("pentagrama")), "src": "sample", "sample": s["id"], "line_start": bool(s["fields"].get("line_start"))})
        else:
            for b in s["boxes"]:
                if b["label"] == "alteracion":
                    alt.append({"box": mv(b), "kind": s["subgrupo"]})
    p = MATCH / "marks" / f"{cid}.json"
    if p.is_file():
        for r in json.load(open(p)):
            if r["categoria"] == "claves":
                b = [float(v) for v in r["parts"][0]["box"]]
                if not any(_iou(b, c["box"]) > 0.4 for c in clefs):
                    clefs.append({"box": b, "kind": r["subgrupo"], "small": "pequena" in r["rasgos"], "src": "record", "pent": pent(r["parts"][0].get("staff")), "sample": None})
            elif r["categoria"] == "armadura":
                a = [float(v) for v in next(q for q in r["parts"] if q["label"] == "armadura")["box"]]
                if not any(_iou(a, k["box"]) > 0.2 for k in keys):
                    neutral.append({"box": a})
    p = MATCH / "units" / f"{cid}.json"
    if p.is_file():
        for r in json.load(open(p)):
            for q in r["parts"]:
                if q["label"] == "alteracion":
                    alt.append({"box": [float(v) for v in q["box"]], "kind": r.get("subgrupo") or "?"})
    return {"clefs": clefs, "keys": keys, "neutral": neutral, "alt": alt, "staff_names": list(names)}
