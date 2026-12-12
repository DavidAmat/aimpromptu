"""The OCR of today as a Figuras sueltas prediction (the baseline of the measure): ``granular/ocr/<crop>.json`` -> ``figuras``.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.figuras.baseline --split val [--out DIR]   # crops; and the tiles of the split (the OCR of the tile's crop, shifted)

A stem the OCR does not put in one of its grupos, with its heads, is one figura: hollow head -> 2 (blanca), filled with no flag -> 4, ``flags`` ganchos -> 8 / 16 / 32 / 64. A head on no stem:
hollow -> 1 (redonda), filled -> 4. Small heads are left out. The OCR reads the image only (this is the code's reading of its JSON; no truth is read)."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import cv2
from . import known as K
from ... import match as M, tiles as T

OUT = K.G / "det" / "figuras" / "ocr-today"
FIG = {1: 8, 2: 16, 3: 32, 4: 64}


def from_ocr(o: dict) -> dict:
    hs = o.get("heads", []); stems = o.get("stems", []); gr = o.get("grupos", [])
    in_g = {k for g in gr for k in g.get("stems", [])}; on_stem = set()
    names = [s["name"] for s in o.get("staffs", [])]; out = []

    def head(h):
        return {"box": [h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2], "place": h["place"], "hollow": h["kind"] != "filled"}

    for si, s in enumerate(stems):
        idx = [i for i in s.get("heads", []) if not hs[i].get("small")]
        on_stem.update(s.get("heads", []))
        if si in in_g or not idx or s.get("left", 0) > 0 or s.get("right", 0) > 0: continue
        hh = [hs[i] for i in idx]; hollow = sum(h["kind"] != "filled" for h in hh) > len(hh) / 2
        fl = int(s.get("flags", 0)); fig = 2 if hollow else (4 if fl == 0 else FIG.get(min(fl, 4), 64))
        heads = [head(h) for h in hh]; palo = [s["x"] - 2, s["y0"], s["x"] + 2, s["y1"]]
        box = [min(min(h["box"][0] for h in heads), palo[0]), min(min(h["box"][1] for h in heads), palo[1]), max(max(h["box"][2] for h in heads), palo[2]), max(max(h["box"][3] for h in heads), palo[3])]
        out.append({"box": box, "heads": heads, "palo": palo, "up": bool(s.get("up")), "ganchos": fl, "gancho": None, "figure": fig, "subgrupo": None, "same_note": False,
                    "pentagrama": names.index(hh[0]["staff"]) if hh[0]["staff"] in names else None, "score": 0.9})
    for i, h in enumerate(hs):
        if i in on_stem or h.get("small"): continue
        fig = 1 if h["kind"] != "filled" else 4
        hd = head(h)
        out.append({"box": hd["box"], "heads": [hd], "palo": None, "up": None, "ganchos": 0, "gancho": None, "figure": fig, "subgrupo": None, "same_note": False,
                    "pentagrama": names.index(h["staff"]) if h["staff"] in names else None, "score": 0.9})
    return {"figuras": out}


def shift(d: dict, dx: float, dy: float) -> dict:
    mv = lambda b: [b[0] - dx, b[1] - dy, b[2] - dx, b[3] - dy] if b else None
    return {"figuras": [{**p, "box": mv(p["box"]), "palo": mv(p["palo"]), "heads": [{**h, "box": mv(h["box"])} for h in p["heads"]]} for p in d["figuras"]]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", default="val"); ap.add_argument("--out", type=Path, default=OUT); ap.add_argument("--read-test-once", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    (a.out / f"crops-{a.split}").mkdir(parents=True, exist_ok=True); (a.out / f"tiles-{a.split}").mkdir(parents=True, exist_ok=True)
    for cid in K.crops_of(a.split):
        o = M.load_ocr(cid)
        if o is None or "heads" not in o: continue
        (a.out / f"crops-{a.split}" / f"{cid}.json").write_text(json.dumps(from_ocr(o)))
    for s in K.tile_samples(a.split):
        o = M.load_ocr(s["crop"]); tb = s["tile_box"]
        if o is None or "heads" not in o: continue
        (a.out / f"tiles-{a.split}" / f"{s['id']}.json").write_text(json.dumps(shift(from_ocr(o), tb[0], tb[1])))
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
