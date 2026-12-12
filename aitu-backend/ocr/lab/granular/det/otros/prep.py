"""Builds the cache of the training data of the Trinos detector (own code; train pages only).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.otros.prep

Writes ``/mnt/ssd2/aimpromptu/ocr/models/det/otros/cache/``:
- ``real.pkl``: every crop of the granular ``train`` split with an OCR: ``{"cid", "pdf", "img" (uint8), "staffs": [(top y per column, bottom y per column)], "heads": [(x, y)], "pos": [{"kind", "letters", "wave"}]  the trinos whose sign box is
  known on the ink (the box of the granular sample: ``tr`` letters; ``zz`` the wave; ``trzz`` the box split at 1.25 x its height: letters, then wave), "ignore": [rect]  where a trino of the truth has no box on the ink (a window around
  and above its note: no loss there), "patches": real signs cut out for pasting}``;
- ``syn.pkl``: the images of ``set-e01-damaged`` (Verovio, damaged like a scan; a synthetic set: allowed) whose source crop is a granular TRAIN crop: ``{"id", "pdf", "tr": [boxes], "wave": [boxes], "staffs": [(top, bottom, x0, x1)], "size"}``
  (4 800 images, 700 with a trino; the labels of a trino are complete: the ``.ann`` of the set has every one).
The granular val and test splits and the pasajes val / test crops are never read."""
from __future__ import annotations
import glob, json, pickle, sys
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ..claves import rules as CR
from ... import tiles as T

CACHE = K.WEIGHTS / "cache"; SYN = Path("/mnt/ssd2/aimpromptu/ocr/synth/set-e01-damaged"); SP = 24.0


def pdf_of(cid: str) -> str: return cid.split("__p0")[0]


def split_box(t: dict) -> dict:
    """the boxes of the parts of a trino whose sign box is known: ``letters`` and ``wave`` (either may be None)"""
    b = t["box"]; w, h = b[2] - b[0], b[3] - b[1]
    if t["kind"] == "tr": return {"letters": b, "wave": None}
    if t["kind"] == "zigzag": return {"letters": None, "wave": b}
    lw = min(w, 1.25 * h)
    return {"letters": [b[0], b[1], b[0] + lw, b[3]], "wave": [b[0] + lw, b[1], b[2], b[3]] if w - lw > 0.6 * SP else None}


def build_real() -> list:
    out = []
    for cid in K.crops_of("train"):
        sc = K.scene(cid)
        if sc is None: continue
        r = T._crop_rows()[cid]; img = cv2.imread(str(T.CROPS / r["image"]), cv2.IMREAD_GRAYSCALE)
        o = sc["ocr"]; st = CR.staffs_from_ocr(o, img.shape[1]); xs = np.arange(img.shape[1])
        staffs = [(np.array([s.top(x) for x in xs], np.float32), np.array([s.bot(x) for x in xs], np.float32)) for s in st]
        pos, ign, patches = [], [], []
        for t in sc["trinos"]:
            ys = [h["y"] for h in t["heads"] if h["y"] is not None]; ytop = min(ys) if ys else (sc["staffs"][t["pent"]]["lines"][0][1] if t["pent"] is not None else 0)
            if t["box"] is not None:
                sb = split_box(t); pos.append({"kind": t["kind"], **sb})
                x0, y0, x1, y1 = [int(round(v)) for v in t["box"]]
                if x1 - x0 >= 20 and y1 - y0 >= 12 and x1 - x0 <= 10 * SP: patches.append({"kind": t["kind"], "img": img[max(0, y0 - 2):y1 + 3, max(0, x0 - 2):x1 + 3].copy(), "letters": sb["letters"], "wave": sb["wave"], "origin": (max(0, x0 - 2), max(0, y0 - 2)), "cid": cid})
            else: ign.append([t["x"] - 3 * SP, ytop - 9 * SP, t["x"] + (45 * SP if t["tag"] != "tr" else 4 * SP), ytop + 0.5 * SP])
        out.append({"cid": cid, "pdf": pdf_of(cid), "img": img, "staffs": staffs, "heads": [(h["x"], h["y"]) for h in o["heads"]], "pos": pos, "ignore": ign, "has_trino": bool(sc["trinos"]), "patches": patches})
    return out


def build_syn() -> list:
    out = []
    for f in sorted(glob.glob(str(SYN / "labels" / "*.json"))):
        d = json.load(open(f)); src = d.get("source_crop")
        if not src or K.crop_split(src) != "train": continue
        ob = d["objects"]
        out.append({"id": d["id"], "pdf": pdf_of(src), "tr": [o["box"] for o in ob if o["cls"] == "trill_tr"], "wave": [o["box"] for o in ob if o["cls"] == "trill_wavy"],
                    "staffs": [(s["lines"][0], s["lines"][4], s["x0"], s["x1"]) for s in d["staves"]], "size": d["size"]})
    return out


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    real = build_real(); pickle.dump(real, open(CACHE / "real.pkl", "wb"))
    print(len(real), "real crops,", sum(c["has_trino"] for c in real), "with a trino,", sum(len(c["pos"]) for c in real), "boxes,", sum(len(c["ignore"]) for c in real), "ignore zones,", sum(len(c["patches"]) for c in real), "patches")
    syn = build_syn(); pickle.dump(syn, open(CACHE / "syn.pkl", "wb")); print(len(syn), "synthetic images,", sum(bool(s["tr"] or s["wave"]) for s in syn), "with a trino")


if __name__ == "__main__":
    main()
