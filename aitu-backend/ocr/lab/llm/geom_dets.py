"""Run the dense network D2 (e05b) on the clean crops of a list and write one detections JSON per crop (as `lab/train/dense/eval.py` does for val).

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.geom_dets [--crops lab/llm/trials/crops20.txt] [--out DIR] [--dev cpu]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import torch

D2 = Path("/mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials/dets-d2")


def run(cids: list[str], out: Path = OUT, dev: str = "cpu", threads: int = 4) -> None:
    from lab.llm import trials as T
    from lab.train.dense.dets import decode, infer, load_net
    from lab.train.heads import data as hd

    torch.set_num_threads(threads)
    out.mkdir(parents=True, exist_ok=True)
    net = load_net(D2, dev)
    for cid in cids:
        row = T.crop_row(cid)
        img = cv2.imread(str(T.IMAGES / row["image"]), cv2.IMREAD_GRAYSCALE)
        d = decode(infer(net, hd.to12(img)), {"head": 0.2, "tip": 0.3, "obj": 0.3})
        d.update(id=cid, size=[img.shape[1], img.shape[0]])
        (out / f"{cid}.json").write_text(json.dumps(d))
        print(cid, {k: len(v) for k, v in d.items() if isinstance(v, list) and k not in ("size",)}, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--crops", type=Path)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--dev", default="cpu")
    a = ap.parse_args()
    from lab.llm import trials as T

    run(T.read_crops(a.crops or T.CROPS20), a.out, a.dev)
