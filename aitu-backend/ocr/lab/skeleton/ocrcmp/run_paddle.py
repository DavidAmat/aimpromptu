"""PaddleOCR 3.x (PP-OCRv5 mobile detector + a recognizer) on a manifest of crops. Runs in envs/paddle, no app import.

    envs/paddle/bin/python run_paddle.py --manifest M.jsonl --out O.jsonl --threads 4 [--rec latin_PP-OCRv5_mobile_rec]
        [--det PP-OCRv5_mobile_det] [--det-side 2000]
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", "/mnt/ssd2/aimpromptu/ocr/skeleton/envs/paddle_models")
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

import runio  # noqa: E402


def main() -> None:
    ap = runio.base_parser("paddle")
    ap.add_argument("--det", default="PP-OCRv5_mobile_det")
    ap.add_argument("--rec", default="latin_PP-OCRv5_mobile_rec")
    ap.add_argument("--mkldnn", action="store_true", help="oneDNN: off by default (paddle 3.3.1 CPU fails with it: ConvertPirAttribute2RuntimeAttribute)")
    ap.add_argument("--det-side", type=int, default=2000, help="longest side the detector sees (max); bigger crops are shrunk")
    ap.add_argument("--det-thresh", type=float, default=None, help="text_det_thresh (pixel score; default of the model 0.3)")
    ap.add_argument("--box-thresh", type=float, default=None, help="text_det_box_thresh (box score; default 0.6)")
    ap.add_argument("--rec-batch", type=int, default=None, help="text_recognition_batch_size")
    args = ap.parse_args()
    os.environ["OMP_NUM_THREADS"] = str(args.threads)
    t0 = time.time()
    import paddle
    from paddleocr import PaddleOCR
    import cv2

    extra = {k: v for k, v in (("text_det_thresh", args.det_thresh), ("text_det_box_thresh", args.box_thresh),
                               ("text_recognition_batch_size", args.rec_batch)) if v is not None}
    ocr = PaddleOCR(**extra, text_detection_model_name=args.det, text_recognition_model_name=args.rec, use_doc_orientation_classify=False,
                    use_doc_unwarping=False, use_textline_orientation=False, text_det_limit_type="max",
                    text_det_limit_side_len=args.det_side, cpu_threads=args.threads, enable_mkldnn=args.mkldnn)
    load = time.time() - t0

    def read(png: str, kind: str) -> list[dict]:
        img = cv2.imread(png, cv2.IMREAD_COLOR)
        res = ocr.predict(img)
        out = []
        for r in res:
            texts, scores, boxes = r["rec_texts"], r["rec_scores"], r["rec_boxes"]
            for tx, sc, bx in zip(texts, scores, boxes):
                out.append({"text": tx, "box": [int(v) for v in bx], "conf": round(float(sc), 4)})
        out.sort(key=lambda d: (d["box"][1] // 15, d["box"][0]))  # top to bottom, then left to right
        return out

    rows = runio.read_manifest(args.manifest, args.limit)
    runio.run_all(args, rows, read, load, {"paddleocr": __import__("paddleocr").__version__, "paddle": paddle.__version__,
                                           "det": args.det, "rec": args.rec, "det_side": args.det_side, **extra})


if __name__ == "__main__":
    main()
