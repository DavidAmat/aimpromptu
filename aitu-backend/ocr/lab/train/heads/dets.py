"""Run a head net on the real crops of a split (that have a truth) and cache the raw detections (threshold 0.2).

    PYTHONPATH=ocr CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m lab.train.heads.dets --model A.pt --split train val --out DIR
`val` and `train` only; the test split is refused. Detections are in 12 px/space crop pixels: [x, y, score, class].
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import torch

from . import data
from .eval import CROPS, SAMPLES, detect, load_net


def crops_of(split: str):
    if split not in ("train", "val"):
        raise SystemExit("only train and val")
    sp = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits.csv"))}
    rows = {}
    for l in open(SAMPLES / "crops.jsonl"):
        r = json.loads(l)
        rows[r["id"]] = r
    return [rows[c] for c in sorted(sp) if sp[c] == split and (SAMPLES / "ann" / f"{c}.ann").is_file()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--split", nargs="+", default=["val"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--dev", default="cpu")
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    net = load_net(a.model, a.dev)
    for split in a.split:
        out = Path(a.out) / split
        out.mkdir(parents=True, exist_ok=True)
        rows = crops_of(split)
        for n, r in enumerate(rows):
            f = out / f"{r['id']}.json"
            if f.exists():
                continue
            img = cv2.imread(str(CROPS / f"{r['id']}.png"), cv2.IMREAD_GRAYSCALE)
            f.write_text(json.dumps([[round(x, 2), round(y, 2), round(s, 4), c] for x, y, s, c in detect(net, data.to12(img), 0.2, a.dev)]))
            if n % 50 == 0:
                print(split, n, len(rows), flush=True)


if __name__ == "__main__":
    main()
