"""Cross-validation of the numeros over the PDFs of the TRAIN crops (the number to trust: val has 18 numbers, the train truth 138): 5 folds of PDFs, balanced by their numbers; for each fold the digit reader and the
classifier are trained WITHOUT its PDFs, and every crop of those PDFs is run through ``numeros.find_clf`` (the grupos of the matcher's records stand for the detector's: the train crops have no saved detection), the numbers
compared with the truth (box IoU >= 0.5 and the same n = right), every other digit that is kept (score >= 0.35) counted as a fingering (it lies on a text digit 1 to 5 of the matcher's texto that the truth does not explain)
or unknown (anything else).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.puntillos.cv --folds            # writes the folds
    ... --eval K [--tag cv]                                                                              # fold K with the models dcvK / ccvK
    ... --summary                                                                                        # the five folds together
Training of a fold: ``digits --train --run dcvK --hold-pdfs ...``, ``numclf --prep --reader dcvK --cands cands-cvK.pkl``, ``numclf --train --run ccvK --hold-pdfs ... --cands cands-cvK.pkl``."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import numpy as np, torch
from . import known as K, digits as DG, numclf as NC, numeros as NU, rules as R

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/puntillos/cv")
SP = 24.0


def folds(k: int = 5):
    cnt: dict = {}
    for cid in K.crops_of("train"):
        p = cid.split("__p0")[0]; cnt.setdefault(p, 0); cnt[p] += len(K.known(cid)["numeros"]) * 4 + 1
    out = [[] for _ in range(k)]; load = [0] * k
    for p, n in sorted(cnt.items(), key=lambda x: -x[1]):
        i = load.index(min(load)); out[i].append(p); load[i] += n
    return out


def iou(a, b): return K._iou(a, b)


def evaluate(f: int, device: str = "cuda", ctx: str = "detector", tag: str = ""):
    fl = json.load(open(OUT / "folds.json"))[f]; reader = (DG.load(f"dcv{f}", device), device); clf = (NC.load(f"ccv{f}", device), device)
    res = {"fold": f, "pdfs": fl, "truth": 0, "right": 0, "wrong_n": 0, "missed": [], "fingering": [], "unknown": [], "kept": 0}
    from .rules import Staff
    for cid in K.crops_of("train"):
        if cid.split("__p0")[0] not in fl: continue
        try: c = K.crop_of(cid)
        except Exception: continue
        kn = K.known(cid); staffs = [Staff(cols) for cols in c.lines]; gr = NC.truth_grupos(kn)
        cp = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/puntillos/context/crops-train") / f"{cid}.json"
        if ctx == "detector" and cp.is_file(): gr = [g for g in json.load(open(cp))["grupos"] if isinstance(g, dict)]   # the grupos detector's, as in use (it was trained on these pages: the truth's are the fallback)
        out, dropped = NU.find_clf(c.img, c.nl, gr, reader, staffs, c.lw, c.ink, clf, 0.35, None)
        taken = set(); res["truth"] += len(kn["numeros"])
        for p in out:
            m = [i for i, t in enumerate(kn["numeros"]) if iou(p["box"], t["box"]) >= 0.4]
            if m:
                i = m[0]
                if kn["numeros"][i]["n"] == p["n"] and i not in taken: taken.add(i); res["right"] += 1
                elif kn["numeros"][i]["n"] != p["n"]: res["wrong_n"] += 1
                continue
            res["kept"] += 1
            on_fing = any(K._iou(p["box"], t["box"]) >= 0.3 or (t["box"][0] <= (p["box"][0] + p["box"][2]) / 2 <= t["box"][2] and t["box"][1] <= (p["box"][1] + p["box"][3]) / 2 <= t["box"][3]) for t in kn["texto"] if t["text"].strip() in list("12345") and "truth" not in t["src"])
            (res["fingering"] if on_fing else res["unknown"]).append({"cid": cid, "box": p["box"], "n": p["n"], "score": p["score"]})
        for i, t in enumerate(kn["numeros"]):
            if i not in taken: res["missed"].append({"cid": cid, "box": t["box"], "n": t["n"]})
    json.dump(res, open(OUT / f"eval{tag}-{f}.json", "w"))
    print(f"fold {f}: truth {res['truth']} right {res['right']} wrong-n {res['wrong_n']} missed {len(res['missed'])} fingering {len(res['fingering'])} unknown {len(res['unknown'])}")
    return res


def summary():
    T = R_ = W = Fg = U = 0
    for f in range(5):
        p = OUT / f"eval-{f}.json"
        if not p.is_file(): continue
        r = json.load(open(p)); T += r["truth"]; R_ += r["right"]; W += r["wrong_n"]; Fg += len(r["fingering"]); U += len(r["unknown"])
    print(f"5 folds over the PDFs: numbers right {R_} / {T} = {R_ / max(1, T):.3f}; wrong n {W}; fingering kept {Fg}; unknown kept {U}")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--folds", action="store_true"); ap.add_argument("--eval", type=int, default=-1); ap.add_argument("--summary", action="store_true"); ap.add_argument("--device", default="cuda"); ap.add_argument("--ctx", default="detector")
    a = ap.parse_args(); OUT.mkdir(parents=True, exist_ok=True)
    if a.folds: json.dump(folds(), open(OUT / "folds.json", "w"), indent=1); print([len(x) for x in json.load(open(OUT / "folds.json"))])
    if a.eval >= 0: torch.set_num_threads(2); evaluate(a.eval, a.device, a.ctx)
    if a.summary: summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
