"""docTR (PyTorch, CPU) on a manifest of crops. Runs in envs/doctr, no app import.

    envs/doctr/bin/python run_doctr.py --manifest M.jsonl --out O.jsonl --threads 4 [--det db_resnet50] [--reco crnn_vgg16_bn]
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DOCTR_CACHE_DIR", "/mnt/ssd2/aimpromptu/ocr/skeleton/envs/doctr_models")
import runio  # noqa: E402


def main() -> None:
    ap = runio.base_parser("doctr")
    ap.add_argument("--det", default="db_resnet50")
    ap.add_argument("--reco", default="crnn_vgg16_bn")
    ap.add_argument("--natural", action="store_true", help="the detector sees each crop at its own size (rounded up to 32 px, at most "
                    "--max-side on the long side) instead of the 1024x1024 square: much faster and no up-scaling of small crops")
    ap.add_argument("--max-side", type=int, default=1536)
    args = ap.parse_args()
    os.environ["OMP_NUM_THREADS"] = str(args.threads)
    t0 = time.time()
    import numpy as np
    import torch
    from PIL import Image
    import doctr
    from doctr.models import ocr_predictor

    torch.set_num_threads(args.threads)
    pred = ocr_predictor(det_arch=args.det, reco_arch=args.reco, pretrained=True, assume_straight_pages=True, export_as_straight_boxes=True)
    pred.eval()
    load = time.time() - t0

    def read(png: str, kind: str) -> list[dict]:
        im = np.array(Image.open(png).convert("RGB"))
        h, w = im.shape[:2]
        if args.natural:
            k = min(1.0, args.max_side / max(h, w))
            c32 = lambda v: max(64, int(-(-v * k // 32) * 32))  # noqa: E731
            pred.det_predictor.pre_processor.resize.size = (c32(h), c32(w))
        with torch.inference_mode():
            doc = pred([im])
        out = []
        for page in doc.pages:
            for block in page.blocks:
                for line in block.lines:
                    (x0, y0), (x1, y1) = line.geometry
                    txt = " ".join(wd.value for wd in line.words)
                    conf = sum(wd.confidence for wd in line.words) / max(1, len(line.words))
                    out.append({"text": txt, "box": [int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)], "conf": round(float(conf), 4)})
        out.sort(key=lambda d: (d["box"][1] // 15, d["box"][0]))
        return out

    rows = runio.read_manifest(args.manifest, args.limit)
    runio.run_all(args, rows, read, load, {"doctr": doctr.__version__, "torch": torch.__version__, "det": args.det, "reco": args.reco, "natural": args.natural})


if __name__ == "__main__":
    main()
