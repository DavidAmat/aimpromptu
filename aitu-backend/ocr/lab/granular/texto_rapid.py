"""Phase 3B.1 (texto), step 1: the raw text detections of RapidOCR (Apache 2.0) on the crops. Used only to label the granular dataset.

Runs in its OWN virtual environment, never in the project's .venv (no import of the project here):

    /mnt/ssd2/aimpromptu/ocr/tools/rapid-venv/bin/python texto_rapid.py <crop ids file or '-'> [--shard K N]

(created with ``python3 -m venv rapid-venv && rapid-venv/bin/pip install rapidocr-onnxruntime opencv-python-headless``). Reads
``/mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop image>`` (named in ``dataset/samples/crops.jsonl``), writes
``/mnt/ssd2/aimpromptu/ocr/granular/match/texto-raw/<crop>.json`` = ``[{"box": [[x, y] * 4], "text": str, "conf": float}]``. The filtering
against the OCR and the truth is ``lab/granular/texto.py`` (project venv). Crops are given as ids, one per line.
"""
import json
import os
import sys
from pathlib import Path

CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
RAW = Path("/mnt/ssd2/aimpromptu/ocr/granular/match/texto-raw")
ROWS = Path(__file__).resolve().parents[2] / "dataset" / "samples" / "crops.jsonl"


def verify(todo_path: str, done_name: str = "truth-done.json") -> None:
    """Read the numbers the matcher located by itself (no detection on them): ``{crop: [{"box": [x0, y0, x1, y1], "n": "3", "k": "x0,y0,x1,y1"}]}``; write
    ``match/texto-raw/truth-done.json`` = ``{crop: {k: recognised string}}`` (the recogniser alone, on the box + 6 px of white)."""
    import cv2
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR

    todo = json.load(open(todo_path))
    rows = {}
    for line in open(ROWS):
        r = json.loads(line)
        rows[r["id"]] = r["image"]
    eng = RapidOCR(intra_op_num_threads=int(os.environ.get("OMP_NUM_THREADS", "2")))
    done = {}
    for cid, boxes in todo.items():
        img = cv2.imread(str(CROPS / rows[cid]), cv2.IMREAD_GRAYSCALE)
        res = {}
        for b in boxes:
            x0, y0, x1, y1 = [int(v) for v in b["box"]]
            crop = img[max(0, y0 - 2):y1 + 2, max(0, x0 - 2):x1 + 2]
            crop = cv2.copyMakeBorder(crop, 8, 8, 8, 8, cv2.BORDER_CONSTANT, value=255)
            out, _ = eng(cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR), use_det=False, use_cls=False, use_rec=True)
            res[b["k"]] = out[0][0] if out else ""
        done[cid] = res
    (RAW / done_name).write_text(json.dumps(done))
    print(len(done), "crops verified")


def windows(todo_path: str, done_name: str) -> None:
    """Detect and read text inside windows of a crop: ``{crop: [{"k": key, "win": [x0, y0, x1, y1]}]}`` -> ``{crop: {k: [{"box": [x0, y0, x1, y1]
    (crop px), "text", "conf"}]}}``. The window is cut out, padded with white and enlarged x2 (a sign among few things is detected better than
    in the whole crop)."""
    import cv2
    from rapidocr_onnxruntime import RapidOCR

    todo = json.load(open(todo_path))
    rows = {}
    for line in open(ROWS):
        r = json.loads(line)
        rows[r["id"]] = r["image"]
    eng = RapidOCR(intra_op_num_threads=int(os.environ.get("OMP_NUM_THREADS", "2")))
    done = {}
    for cid, items in todo.items():
        img = cv2.imread(str(CROPS / rows[cid]), cv2.IMREAD_GRAYSCALE)
        H, W = img.shape
        done[cid] = {}
        for it in items:
            x0, y0, x1, y1 = [int(v) for v in it["win"]]
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
            if x1 - x0 < 10 or y1 - y0 < 10:
                done[cid][it["k"]] = []
                continue
            sub = img[y0:y1, x0:x1]
            pad = 20
            sub = cv2.copyMakeBorder(sub, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
            big = cv2.resize(sub, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            res, _ = eng(cv2.cvtColor(big, cv2.COLOR_GRAY2BGR), box_thresh=0.3, text_score=0.3)
            out = []
            for b, tx, cf in res or []:
                xs = [p[0] / 2 - pad + x0 for p in b]
                ys = [p[1] / 2 - pad + y0 for p in b]
                out.append({"box": [min(xs), min(ys), max(xs), max(ys)], "text": tx, "conf": float(cf)})
            done[cid][it["k"]] = out
    (RAW / done_name).write_text(json.dumps(done))
    print(len(done), "crops read")


def main(argv):
    if argv[1] == "--windows":
        return windows(argv[2], argv[3])
    if argv[1] == "--verify":
        return verify(argv[2], argv[3] if len(argv) > 3 else "truth-done.json")
    import cv2
    from rapidocr_onnxruntime import RapidOCR

    ids = [x.strip() for x in (sys.stdin if argv[1] == "-" else open(argv[1])).read().split() if x.strip()]
    k, n = 0, 1
    if "--shard" in argv:
        k, n = int(argv[argv.index("--shard") + 1]), int(argv[argv.index("--shard") + 2])
    rows = {}
    for line in open(ROWS):
        r = json.loads(line)
        rows[r["id"]] = r["image"]
    RAW.mkdir(parents=True, exist_ok=True)
    eng = RapidOCR(intra_op_num_threads=int(os.environ.get("OMP_NUM_THREADS", "2")))
    for i, cid in enumerate(ids):
        if i % n != k:
            continue
        out = RAW / f"{cid}.json"
        if out.is_file():
            continue
        img = cv2.imread(str(CROPS / rows[cid]))
        res, _ = eng(img, box_thresh=0.3, text_score=0.3)
        res = [{"box": [[float(a) for a in pt] for pt in b], "text": tx, "conf": float(cf)} for b, tx, cf in (res or [])]
        out.write_text(json.dumps(res))
        print(i, cid, len(res), flush=True)


if __name__ == "__main__":
    main(sys.argv)
