"""Leave-PDF-group-out check of the ganchos reader (TipNet) on ALL real units of the granular train + val crops (the palos of the figuras sueltas: negra 0, corchea 1, semicorchea 2, fusa 3 / 4, and the palos of grupos 5).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.figuras.lopo run --recipe real --tag r1 [--folds 6]     # trains the folds through gpu_b.sh, one after the other
    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.figuras.lopo report --tags old1,r1

The PDFs are cut in ``--folds`` groups (a stable hash of the name); fold k is trained on the ``train`` patches of the other PDFs only and read on every patch (train and val splits) of its own PDFs. The report is the confusion
among 8 / 16 / 32+ (ganchos 1, 2, 3 and 4 together) and the 0 / 8 / grupo errors, summed over the folds."""
from __future__ import annotations
import argparse, hashlib, json, re, subprocess, sys
from pathlib import Path
import numpy as np, torch
from .model import TipNet
from . import train as TR

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/lopo")
GPU = "/mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh"


def fold_of(pdf: str, n: int) -> int: return int(hashlib.md5(pdf.encode()).hexdigest(), 16) % n


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=("run", "report", "eval")); ap.add_argument("--recipe", default="real"); ap.add_argument("--tag", default="r1"); ap.add_argument("--tags", default="")
    ap.add_argument("--folds", type=int, default=6); ap.add_argument("--steps", type=int, default=4000); ap.add_argument("--fold", type=int, default=-1)
    a = ap.parse_args(argv); d = dict(np.load(TR.DATA / "tips.npz")); pdfs = sorted({TR.pdf_of(c) for c in d["crop"]})
    if a.cmd == "run":
        for k in range(a.folds):
            ex = ",".join(p for p in pdfs if fold_of(p, a.folds) == k)
            subprocess.run([GPU, sys.executable, "-m", "lab.granular.det.figuras.train", "--out", f"lopo-{a.tag}-{k}", "--steps", str(a.steps), "--recipe", a.recipe, "--only", "tip", "--exclude-pdfs", ex], check=True)
            subprocess.run([sys.executable, "-m", "lab.granular.det.figuras.lopo", "eval", "--tag", a.tag, "--folds", str(a.folds), "--fold", str(k)], check=True)
    elif a.cmd == "eval":
        k = a.fold; net = TipNet(); net.load_state_dict(torch.load(TR.WEIGHTS / f"lopo-{a.tag}-{k}" / "weights.pt", map_location="cpu")["tip"]); net.eval()
        sel = np.array([fold_of(TR.pdf_of(c), a.folds) == k for c in d["crop"]]); x, y = d["x"][sel], d["y"][sel]; crop = d["crop"][sel]; sp = d["split"][sel]; p = []
        with torch.no_grad():
            for i in range(0, len(x), 256): p.append(net(torch.from_numpy(1.0 - x[i:i + 256].astype(np.float32) / 255.0)[:, None]).argmax(1).numpy())
        p = np.concatenate(p); OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{a.tag}-{k}.json").write_text(json.dumps({"y": y.tolist(), "p": p.tolist(), "crop": crop.tolist(), "split": sp.tolist()}))
    else:
        for tag in a.tags.split(","):
            Y, P, C = [], [], []
            for f in sorted(OUT.glob(f"{tag}-*.json")):
                r = json.loads(f.read_text()); Y += r["y"]; P += r["p"]; C += r["crop"]
            Y, P = np.array(Y), np.array(P); print(tag, "units", len(Y), "folds", len(list(OUT.glob(f'{tag}-*.json'))))
            names = {0: "0 (negra)", 1: "8", 2: "16", 3: "32", 4: "64", 5: "grupo"}
            print("  rows = truth, cols = read:", [names[k] for k in range(6)])
            for k in range(6):
                m = Y == k; print(f"  {names[k]:10s} n={int(m.sum()):5d}", [int(((P == j) & m).sum()) for j in range(6)], "right", round(float((P[m] == k).mean()), 3) if m.any() else None)
            ok = np.isin(Y, (1, 2, 3, 4)); print("  8/16/32+ only: figure right", round(float((np.minimum(P[ok], 3) == np.minimum(Y[ok], 3)).mean()), 3), "of", int(ok.sum()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
