# Copied from aitu-backend/ocr/lab/granular/det/silencios/known.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""What is known of a crop for the Silencios detector (used by ``measure.py`` and, for the weights of the loss, by ``data.py``).

``known(cid)`` -> {"sil": [{box, kind, main}]  silencios with a final box (samples of ``dataset/granular``; kind None when the sample box is not main),
                   "neutral": [{box, kind}]    silencios labelled but with no sample (their candidate box is not final: never an error, never counted),
                   "neg": [{box, what, weak?}]  things that are no silencio ("weak": from the raw OCR or the text reader, which can be wrong): ligadura / otro labels, OCR heads, stems, signs, dots, digits, clefs, bars,
                                               the parts of the matchers' records (cabeza, palo, gancho, alteracion, clave, signo-armadura, texto...)}
Boxes in pixels of the crop. Pure reading: the detector itself never calls this."""
from __future__ import annotations
import csv, json
from functools import lru_cache
from pathlib import Path
from ... import tiles as T

G = T.GRAN
MATCH = G / "match"
DS = T.GRAN_DS
SP = 24.0
NEG_LABELS = {"cabeza", "palo", "gancho", "puntillo", "picado", "alteracion", "clave", "signo-armadura", "armadura", "texto",
              "octava-numero", "octava-linea", "trino", "ligadura"}


@lru_cache(maxsize=1)
def split_of_group() -> dict:
    return {r["group"]: r["split"] for r in csv.DictReader(open(DS / "splits.csv"))}


def crop_split(cid: str) -> str | None:
    r = T._crop_rows().get(cid)
    return split_of_group().get(T.group_of(r["pdf"], r["page"])) if r else None


@lru_cache(maxsize=1)
def samples_by_crop() -> dict:
    out: dict = {}
    for line in open(DS / "samples.jsonl"):
        s = json.loads(line)
        if s["categoria"] == "silencios":
            out.setdefault(s["crop"], []).append(s)
    return out


@lru_cache(maxsize=1)
def labels_by_crop() -> dict:
    out: dict = {}
    for line in open(MATCH / "silencio-labels.jsonl"):
        r = json.loads(line)
        out.setdefault(r["crop"], []).append(r)
    return out


@lru_cache(maxsize=1)
def extra_labels() -> dict:
    """Sol's labels of the unknown predictions (``new-labels.jsonl``), by crop: {crop: [{box, label}]}; empty before round 4."""
    out: dict = {}
    for name in ("new-labels.jsonl", "user-labels.jsonl"):  # Sol's labels; the user's (apply_review.py)
        p = G / "det" / "silencios" / name
        if p.is_file():
            for line in open(p):
                r = json.loads(line)
                out.setdefault(r["crop"], []).append(r)
    return out


@lru_cache(maxsize=1)
def ignore_unknowns() -> dict:
    """``ignore-train.jsonl``: the unknown predictions of the previous model on TRAIN crops (score >= 0.5): unlabelled, mostly real silencios; weight 0 when training"""
    p = G / "det" / "silencios" / "ignore-train.jsonl"
    out: dict = {}
    if p.is_file():
        for line in open(p):
            r = json.loads(line)
            out.setdefault(r["crop"], []).append(r)
    return out


def crops_of(split: str) -> list[str]:
    """Crops with a usable OCR whose page group is ``split``."""
    out = []
    for cid, r in T._crop_rows().items():
        if split_of_group().get(T.group_of(r["pdf"], r["page"])) == split and (G / "ocr" / f"{cid}.json").is_file():
            out.append(cid)
    return sorted(out)


def _box(x0, y0, x1, y1):
    return [float(x0), float(y0), float(x1), float(y1)]


def ocr_negs(o: dict) -> list[dict]:
    n = []
    for h in o.get("heads", []):
        n.append({"box": _box(h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2), "what": "head"})
    for s in o.get("stems", []):
        n.append({"box": _box(s["x"] - 3, s["y0"], s["x"] + 3, s["y1"]), "what": "stem"})
    for g in o.get("signs", []):
        r = 0.4 if g.get("small") else 0.6
        n.append({"box": _box(g["x"] - r * SP, g["y"] - 1.92 * r * SP, g["x"] + r * SP, g["y"] + 1.92 * r * SP), "what": "sign"})
    for g in o.get("dots", []):
        n.append({"box": _box(g["x"] - 0.25 * SP, g["y"] - 0.25 * SP, g["x"] + 0.25 * SP, g["y"] + 0.25 * SP), "what": "dot"})
    for g in o.get("digits", []):
        n.append({"box": _box(g["x"] - 0.5 * SP, g["y"] - 0.7 * SP, g["x"] + 0.5 * SP, g["y"] + 0.7 * SP), "what": "digit"})
    for g in o.get("clefs", []):
        n.append({"box": _box(g["x"] - 1.2 * SP, g["y0"], g["x"] + 1.2 * SP, g["y1"]), "what": "clef"})
    for b in o.get("bars", []):
        n.append({"box": _box(b["x"] - 3, 0, b["x"] + 3, 100000), "what": "bar"})
    return n


@lru_cache(maxsize=2048)
def known(cid: str) -> dict:
    sil, neutral, neg = [], [], []
    have = set()
    for s in samples_by_crop().get(cid, []):
        tb = s["tile_box"]
        for b in s["boxes"]:
            if b["label"] == "silencio":
                sil.append({"box": _box(tb[0] + b["x0"], tb[1] + b["y0"], tb[0] + b["x1"], tb[1] + b["y1"]),
                            "kind": s["subgrupo"] if b["main"] else None, "main": bool(b["main"]), "sample": s["id"]})
    for r in labels_by_crop().get(cid, []):
        lab = r.get("label")
        if lab in (None, "ligadura") or r.get("que") != "silencio":
            neg.append({"box": [float(v) for v in r["box"]], "what": "ligadura" if lab == "ligadura" else "otro"})
        else:
            c = [float(v) for v in r["box"]]
            if not any(_iou(c, s["box"]) > 0.3 for s in sil):
                neutral.append({"box": c, "kind": lab})
    for r in ignore_unknowns().get(cid, []):
        if not any(_iou(r["box"], s["box"]) > 0.3 for s in sil):
            neutral.append({"box": [float(v) for v in r["box"]], "kind": None})
    for r in extra_labels().get(cid, []):  # Sol's labels of the unknowns (round 4)
        if r.get("label") and r.get("unsure"):
            neutral.append({"box": r["box"], "kind": r["label"]})
        elif r.get("label"):
            sil.append({"box": r["box"], "kind": r["label"], "main": True, "sample": "sol"})
        else:
            neg.append({"box": r["box"], "what": r.get("what", "otro")})
    o, _ = T.load_ocr(cid)
    if o:   # the raw OCR of today (heads, stems, signs, dots, digits, clefs, bars) and the text boxes are WEAK: they are sometimes wrong (a real fusa read as a clef)
        neg += [{**n, "weak": True} for n in ocr_negs(o)]
    for d in ("units", "marks"):
        p = MATCH / d / f"{cid}.json"
        if p.is_file():
            for r in json.load(open(p)):
                for part in r["parts"]:
                    if part["label"] in NEG_LABELS:
                        neg.append({"box": [float(v) for v in part["box"]], "what": part["label"]})   # confirmed by the truth: STRONG
    p = MATCH / "texto" / f"{cid}.json"
    if p.is_file():
        for t in json.load(open(p)):
            neg.append({"box": [float(v) for v in t["box"]], "what": "texto", "weak": True})
    return {"sil": sil, "neutral": neutral, "neg": neg}


def _iou(a, b) -> float:
    return T._iou(a, b)
