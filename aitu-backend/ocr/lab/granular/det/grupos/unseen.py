"""The unseen-PDF check: a model trained without some PDFs (``train.py --exclude-pdfs``) against a model that saw them, on those PDFs' crops and tiles.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.unseen --run u2 --pdfs a,b,c,d [--device cuda] [--tag ""]

Four sets per run: granular TRAIN tiles and TRAIN crops of those PDFs (pages that a model trained on all PDFs trained on; for ``u2`` the PDFs are unseen) and granular VAL tiles and
val crops of the same PDFs (pages that no run trained on). Predictions in ``<run>/unseen/<set>/pred``; measures: the official tile measure (``measure_grupos``: main grupos right,
precision, unknown), the official crop measure (``measure_grupos_crops``: exact, precision) and the palos-only crop number (``measure_crops_palos``). Granular test is never read.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from lab.granular.det import measure_grupos as MG
from lab.granular.det import measure_grupos_crops as MC

from . import data as D
from . import measure_crops_palos as MP
from . import predict as P

OUT = P.OUT
VAL_CROPS = OUT / "ocr-today" / "crops-val.txt"


def lists(pdfs: set[str]) -> dict[str, list[str]]:
    cache = D.Cache("train")
    return {"train": [c for c in cache.ids if D.pdf_of(c) in pdfs],
            "val": [c for c in MC.read_crops(VAL_CROPS) if D.pdf_of(c) in pdfs]}


def predict(run: str, out: Path, args: list[str], device: str, threads: int) -> None:
    cmd = [sys.executable, "-m", "lab.granular.det.grupos.predict", "--run", run, "--out", str(out), "--device", device, "--threads", str(threads), *args]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="a run name or an ensemble (names joined by commas)")
    ap.add_argument("--pdfs", required=True)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--tag", default="")
    ap.add_argument("--thr", type=float, default=P.SCORE_THR, help="the score threshold of the tables (default: the delivered one)")
    a = ap.parse_args(argv)
    pdfs = set(a.pdfs.split(","))
    base = OUT / a.run.replace(",", "+") / f"unseen{a.tag}"
    ls = lists(pdfs)
    res = {}
    for split in ("train", "val"):
        # tiles
        out = base / f"tiles-{split}"
        predict(a.run, out, ["--tiles", split, "--pdfs", a.pdfs], a.device, a.threads)
        samples = [s for s in MG.load_samples(split) if D.pdf_of(s["crop"]) in pdfs]
        m = MG.measure(samples, MG.pool_of, out / "pred", a.thr, 0.5)
        t = m["table"]["all"]
        res[f"tiles-{split}"] = {"n": len(samples), "grupo_right": t["figures_right"], "members_right_rate": t["members_right_rate"], "recall": t["recall"], "precision": t["precision"], "unknown": t["unknown"],
                                 "missing_pred": m["missing_pred"]}
        # crops
        cl = ls[split]
        lf = base / f"crops-{split}.txt"
        lf.parent.mkdir(parents=True, exist_ok=True)
        lf.write_text("\n".join(cl) + "\n")
        outc = base / f"crops-{split}"
        predict(a.run, outc, ["--crops", str(lf)], a.device, a.threads)
        pd_ = outc / "pred"
        for f in pd_.glob("*.json"):  # the delivered threshold on the grupo score
            d = json.loads(f.read_text())
            d["grupos"] = [g for g in d["grupos"] if g["score"] >= a.thr]
            f.write_text(json.dumps(d))
        s = MC.run(pd_, cl, outc / "measure", quiet=True)
        p = MP.run(pd_, cl)
        res[f"crops-{split}"] = {"crops": s["crops"], "truth_grupos": s["all"]["truth_grupos"], "exact": s["all"]["exact"], "precision": s["predicted"]["precision"], "predicted": s["predicted"]["total"],
                                 "palos_only": p["palos"], "palos_figures": p["palos_figures"]}
    (base / "summary.json").write_text(json.dumps(res, indent=1))
    for k, v in res.items():
        print(a.run, k, json.dumps(v))
    return 0


if __name__ == "__main__":
    sys.exit(main())
