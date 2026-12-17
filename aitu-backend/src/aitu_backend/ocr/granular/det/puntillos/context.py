# Copied from aitu-backend/ocr/lab/granular/det/puntillos/context.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The finished detectors the puntillos detector may use (allowed input: ``det/README.md`` section 9): heads of ``grupos`` (g234), silencios (r3+r5+r6) and the grupos' boxes, of an image. Image only.

    Python:  ctx = Context("cuda"); c = ctx.of(grey_image, staffs=None)   # {"cabezas": [box...], "silencios": [{box, score, kind}], "grupos": [box...]}
    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m aitu_backend.ocr.granular.det.puntillos.context --tiles val | --crops-of val | --images x.png ...  [--out DIR]
        -> DIR/<name>.json   (default /mnt/ssd2/aimpromptu/ocr/granular/det/puntillos/context/<kind>/); the finished predictions saved for the val crops are read by ``saved_crop``.
At most 3 GB of the GPU."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import cv2, numpy as np
from ... import tiles as T

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/puntillos/context")
SAVED_GRUPOS = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/grupos/fix-polys/val-crops-final/pred")
SAVED_SIL = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/silencios/r3+r5+r6/crops-val")


class Context:
    def __init__(self, device="cuda", grupos="g234", silencios="r3,r5,r6", sil_min=0.2, octavas="final"):
        import torch
        from ..grupos import predict as GP
        from ..silencios import predict as SPD
        if device == "cuda": torch.cuda.set_per_process_memory_fraction(3.0 / 24.0)
        self.GP, self.SPD, self.device, self.sil_min = GP, SPD, device, sil_min
        from ..octavas import predict as OP
        self.odet = OP.Detector(octavas, device) if octavas else None
        self.gdet = GP.Detector(GP.weights_of(grupos), device); self.snet = SPD.load(silencios, device)

    def of(self, img, staffs=None) -> dict:
        g = self.gdet.predict(img)
        sil = self.SPD.predict_image(self.snet, img, self.device, 6_000_000, self.device == "cuda", self.sil_min)
        o = self.odet.detect(img, staffs) if self.odet else {"octavas": [], "dropped": []}   # the boxes of an octava (its number, its dotted line, its hook), of the octavas it is sure of
        oct_ = [[[float(v) for v in b] for b in (q.get("numero"), q.get("linea"), q.get("hook_box")) if b] for q in o["octavas"] if q["score"] >= 0.5]
        return {"cabezas": [c["box"] for c in g["cabezas"] if c["score"] >= 0.3], "grupos": [grupo_of(x) for x in g["grupos"]], "octavas": oct_,
                "silencios": [{"box": s["box"], "score": s["score"], "kind": s["kind"]} for s in sil]}


def grupo_of(x: dict) -> dict:
    """a grupo of the grupos detector as the numeros need it: box, the side of its líneas gruesas (``up`` = stems up, beams at the top), its members, the tips of its palos, its polys"""
    ms = x.get("members", [])
    ups = [bool(m.get("up")) for m in ms]
    return {"box": [float(v) for v in x["box"]], "up": (sum(ups) * 2 >= len(ups)) if ups else None, "members": len(ms), "tips": [[float(v) for v in m["tip"]] for m in ms if m.get("tip")],
            "palos": [[float(v) for v in m["palo"]] for m in ms if m.get("palo")], "polys": [[[float(a) for a in q] for q in p["points"]] for p in x.get("polys", [])]}


def saved_crop(cid: str):
    p, q = SAVED_GRUPOS / f"{cid}.json", SAVED_SIL / f"{cid}.json"
    if not (p.is_file() and q.is_file()): return None
    g = json.load(open(p)); s = json.load(open(q))
    return {"cabezas": [c["box"] for c in g["cabezas"] if c["score"] >= 0.3], "grupos": [grupo_of(x) for x in g["grupos"]],
            "silencios": [{"box": x["box"], "score": x["score"], "kind": x["kind"]} for x in s["silencios"] if x["score"] >= 0.3]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default=""); ap.add_argument("--images", nargs="*", default=[]); ap.add_argument("--out", default="")
    ap.add_argument("--device", default="cuda"); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--only-pdfs", default="")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    import torch
    torch.set_num_threads(2); cv2.setNumThreads(1)
    from . import known as K
    ctx = Context(a.device); items = []
    if a.tiles:
        items = [(s["id"], T.TILES / s["tile"], f"tiles-{a.tiles}") for lst in K.samples_by_crop().values() for s in lst if s["split"] == a.tiles and s["categoria"] == "puntillos"]
    if a.crops_of:
        only = tuple(x for x in a.only_pdfs.split(",") if x)
        items += [(c, T.CROPS / T._crop_rows()[c]["image"], f"crops-{a.crops_of}") for c in K.crops_of(a.crops_of) if (saved_crop(c) is None or a.out) and (not only or c.split("__p0")[0] in only)]
    items += [(Path(p).stem, p, "images") for p in a.images]
    for name, p, kind in items:
        d = (Path(a.out) if a.out else OUT) / kind; d.mkdir(parents=True, exist_ok=True)
        img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        (d / f"{name}.json").write_text(json.dumps(ctx.of(img)))
    print(len(items), "images")
    return 0


if __name__ == "__main__":
    sys.exit(main())
