"""The baselines of the Notas de adorno detector, in the contract of ``det/README.md`` section 11 (measured by ``measure.py``).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.adornos.baseline --which ocr|finished --tiles val|--crops-of val [--out DIR]

``ocr``: the OCR of today (``granular/ocr/<crop>.json``): a stem whose heads are all marked ``small`` is a nota de adorno (the figure from its flags; the stems of an OCR grupo whose heads are all small are one grupo).
``finished``: the finished detectors as they are, with no enlarged read and no unit rules: every head the Figuras detector calls ``small`` (``figuras/final``, figure 8, one head per figura) and every grupo of the
Grupos detector (``g234``, cached) whose heads are 0.75 of the p75 head width of the image or less. Neither reads a slash or the alteraciones."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import numpy as np
from . import known as K, common as C, cache_g as CG
from ... import tiles as T

FIG = {0: 4, 1: 8, 2: 16, 3: 32, 4: 64}


def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def ocr_adornos(o: dict) -> list:
    hs = o["heads"]; out = []; used = set()
    for g in o.get("grupos", []):
        st = [o["stems"][i] for i in g["stems"]]
        if all(hs[h]["small"] for s in st for h in s["heads"]) and st:
            cnt = [int(c) for c in str(g["counts"]).split("/")] if g.get("counts") else [1] * len(st)
            ms = [{"heads": [h for h in s["heads"]], "figure": 8 * 2 ** (max(1, c) - 1)} for s, c in zip(st, cnt + [1] * len(st))]
            out.append(("grupo", ms)); used |= {h for s in st for h in s["heads"]}
    for s in o.get("stems", []):
        if s["heads"] and all(hs[h]["small"] for h in s["heads"]) and not (set(s["heads"]) & used):
            out.append(("figura", [{"heads": list(s["heads"]), "figure": FIG.get(min(4, int(s.get("flags", 0))), 4)}])); used |= set(s["heads"])
    for i, h in enumerate(hs):
        if h["small"] and i not in used: out.append(("figura", [{"heads": [i], "figure": 2 if h["kind"] == "hollow" else 4}]))
    res = []
    for kind, ms in out:
        mem = [{"heads": [{"box": [hs[i]["x"] - hs[i]["w"] / 2, hs[i]["y"] - hs[i]["h"] / 2, hs[i]["x"] + hs[i]["w"] / 2, hs[i]["y"] + hs[i]["h"] / 2], "place": hs[i]["place"]} for i in m["heads"]], "palo": None, "up": None, "ganchos": 0, "figure": m["figure"]} for m in ms]
        bs = [h["box"] for m in mem for h in m["heads"]]
        res.append({"box": [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)], "kind": kind, "slash": None, "members": mem, "polys": [], "alteraciones": [], "pentagrama": None, "in_time": False, "score": 0.9})
    return res


def finished_adornos(cid_or_img, G0: dict, small: list, ic) -> list:
    ws = [c["box"][2] - c["box"][0] for c in G0["cabezas"] if c["score"] >= 0.5]; ref = float(np.percentile(ws, 75)) if len(ws) >= 8 else 30.0
    res = []
    for s in small:
        b = s["box"]; p = ic.place(*ctr(b), True, 0.5 * (b[2] - b[0]))
        res.append({"box": b, "kind": "figura", "slash": None, "members": [{"heads": [{"box": b, "place": int(p[1])}], "palo": None, "up": None, "ganchos": 1, "figure": 8}], "polys": [], "alteraciones": [], "pentagrama": p[0], "in_time": False, "score": 0.9})
    for g in G0.get("grupos", []):
        if g["score"] < 0.3: continue
        hb = [h for m in g["members"] for h in m["heads"]]
        if np.median([h[2] - h[0] for h in hb]) > 0.75 * ref: continue
        mem = []
        for m in g["members"]:
            mem.append({"heads": [{"box": h, "place": int(ic.place(*ctr(h), True, 0.5 * (h[2] - h[0]))[1])} for h in m["heads"]], "palo": m["palo"], "up": m.get("up"), "ganchos": 1, "figure": m["figure"]})
        res.append({"box": g["box"], "kind": "grupo", "slash": None, "members": mem, "polys": g.get("polys", []), "alteraciones": [], "pentagrama": None, "in_time": False, "score": g["score"]})
    return res


def shift(a: dict, dx, dy) -> dict:
    mv = lambda b: [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy] if b else None
    return {**a, "box": mv(a["box"]), "members": [{**m, "palo": mv(m.get("palo")), "heads": [{**h, "box": mv(h["box"])} for h in m["heads"]]} for m in a["members"]],
            "polys": [{**p, "points": [[q[0] + dx, q[1] + dy] for q in p["points"]]} for p in a.get("polys", [])]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--which", required=True, choices=("ocr", "finished")); ap.add_argument("--tiles", default=""); ap.add_argument("--crops-of", default="")
    ap.add_argument("--out", default=""); ap.add_argument("--read-test-once", action="store_true")
    a = ap.parse_args(argv)
    if "test" in (a.tiles, a.crops_of) and not a.read_test_once: print("refused: granular test is read once, by the orchestrator", file=sys.stderr); return 2
    base = Path(a.out) if a.out else C.OUT / "baseline" / a.which
    items = [(s["id"], s) for s in K.tile_samples(a.tiles)] if a.tiles else []
    items += [(c, "crop") for c in K.crops_of(a.crops_of)] if a.crops_of else []
    for name, src in items:
        cid = name if src == "crop" else src["crop"]; o, _ = T.load_ocr(cid); tb = (0, 0) if src == "crop" else src["tile_box"][:2]
        if a.which == "ocr": ads = ocr_adornos(o) if o else []
        else:
            from ..figuras import ink as I
            from ..claves import rules as CR
            im, st, _ = C.inputs_of_crop(cid); ic = I.Ink(im, st); G0 = json.loads((CG.cache_dir("g234", 1.0) / f"{cid}.json").read_text()); fj = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/final/crops-val") / f"{cid}.json"
            ads = finished_adornos(cid, G0, json.loads(fj.read_text())["small"] if fj.is_file() else [], ic)
        ads = [shift(x, -tb[0], -tb[1]) for x in ads]
        d = base / (("tiles-" + a.tiles) if src != "crop" else ("crops-" + a.crops_of)); d.mkdir(parents=True, exist_ok=True); (d / f"{name}.json").write_text(json.dumps({"adornos": ads}))
    print("wrote", base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
