"""What is known of a crop for the Octavas detector (used by ``measure.py`` and by ``prep.py``).

``known(cid)`` -> {"octavas": [{kind, numero [box], linea [box], has_start, has_end, hook, staff, src}]   the packs (number AND line) the matcher of Phase 3B.1 found on the ink (``match/marks``, categoria octavas)
                   "n_marks": marks "8va U start" / "end" of the truth ``.ann`` of the crop; "n_explained": the marks the packs explain (a pack with start and end = 2, an open one = 1)
                   "open": True when the truth has octava marks that no pack explains (a failed match: a line with no number in the crop, a number or a line the matcher did not find): the place of that
                           octava is not known, so a prediction that nothing known explains is ``unknown`` there, never an error, and the crop is not used to train the "no octava" background}
Boxes in pixels of the crop. Pure reading: the detector itself never calls this."""
from __future__ import annotations
import glob, json, re
from functools import lru_cache
from ..silencios import known as SK
from ... import tiles as T

G = T.GRAN
MATCH = G / "match"
ANN = T.GRAN_DS.parent / "samples" / "ann"
crops_of, crop_split = SK.crops_of, SK.crop_split
KIND_OF = {"8va": "8va", "8vb": "8vb", "15ma": "15ma", "15mb": "15mb"}


@lru_cache(maxsize=1)
def marks_by_crop() -> dict:
    out: dict = {}
    for f in glob.glob(str(ANN / "*.ann")):
        t = open(f).read(); n = re.findall(r"^((?:8v|15m)\w*) (\w) (start|end)\b", t, re.M)
        if n: out[f.split("/")[-1][:-4]] = n
    return out


@lru_cache(maxsize=4096)
def known(cid: str) -> dict:
    recs = []
    p = MATCH / "marks" / f"{cid}.json"
    if p.is_file():
        for r in json.load(open(p)):
            if r["categoria"] != "octavas": continue
            num = next((q for q in r["parts"] if q["label"] == "octava-numero"), None); lin = next(q for q in r["parts"] if q["label"] == "octava-linea"); f = r["fields"]
            recs.append({"kind": f.get("kind") or r["subgrupo"], "numero": [float(v) for v in num["box"]] if num else None, "linea": [float(v) for v in lin["box"]], "has_start": bool(f.get("has_start", True)),
                         "has_end": bool(f.get("has_end", True)), "hook": bool(f.get("hook")), "staff": lin.get("staff"), "src": "record"})
    nm = len(marks_by_crop().get(cid, [])); ne = sum(int(r["has_start"]) + int(r["has_end"]) for r in recs)
    return {"octavas": recs, "n_marks": nm, "n_explained": ne, "open": nm > ne}
