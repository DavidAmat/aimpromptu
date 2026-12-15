"""Tesseract 5 (tesserocr, in-process, the tessdata of the conda package) on a manifest of crops. Runs in envs/tesseract.

    envs/tesseract/bin/python run_tesseract.py --manifest M.jsonl --out O.jsonl --threads 4 [--lang eng+deu+fra+ita+pol]
        [--psm-heading 6] [--psm-page 11]

``--psm`` values: 3 auto, 6 one block, 7 one line, 11 sparse text, 13 raw line. Lines come from the TSV level "line".
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runio  # noqa: E402


def main() -> None:
    ap = runio.base_parser("tesseract")
    ap.add_argument("--lang", default="eng+deu+fra+ita+pol")
    ap.add_argument("--psm-heading", type=int, default=6)
    ap.add_argument("--psm-page", type=int, default=11)
    ap.add_argument("--psm-box", type=int, default=11, help="a crop of one text box (kind box)")
    ap.add_argument("--psm-strip", type=int, default=11, help="a strip between two staves (kind strip)")
    ap.add_argument("--var", action="append", default=[], help="a Tesseract variable, key=value (for example tessedit_do_invert=0)")
    ap.add_argument("--tessdata", default="/mnt/ssd2/aimpromptu/ocr/skeleton/envs/tesseract/share/tessdata")
    args = ap.parse_args()
    os.environ["OMP_THREAD_LIMIT"] = str(args.threads)  # tesseract's own thread use
    os.environ["OMP_NUM_THREADS"] = str(args.threads)
    t0 = time.time()
    import tesserocr
    from PIL import Image

    api = tesserocr.PyTessBaseAPI(path=args.tessdata, lang=args.lang, psm=tesserocr.PSM.AUTO, oem=tesserocr.OEM.LSTM_ONLY)
    for kv in args.var:
        k, v = kv.split("=", 1)
        assert api.SetVariable(k, v), f"unknown variable {k}"
    load = time.time() - t0
    psm_of = {3: tesserocr.PSM.AUTO, 4: tesserocr.PSM.SINGLE_COLUMN, 6: tesserocr.PSM.SINGLE_BLOCK, 7: tesserocr.PSM.SINGLE_LINE,
              11: tesserocr.PSM.SPARSE_TEXT, 12: tesserocr.PSM.SPARSE_TEXT_OSD, 13: tesserocr.PSM.RAW_LINE}

    def read(png: str, kind: str) -> list[dict]:
        psm = {"page": args.psm_page, "box": args.psm_box, "strip": args.psm_strip}.get(kind, args.psm_heading)
        api.SetPageSegMode(psm_of[psm])
        api.SetImage(Image.open(png).convert("L"))
        api.Recognize()
        out = []
        ri = api.GetIterator()
        level = tesserocr.RIL.TEXTLINE
        if ri is None:
            return out
        while True:
            txt = (ri.GetUTF8Text(level) or "").strip()
            if txt:
                bb = ri.BoundingBox(level)
                out.append({"text": txt, "box": list(bb) if bb else [0, 0, 0, 0], "conf": round(ri.Confidence(level) / 100.0, 4)})
            if not ri.Next(level):
                break
        return out

    rows = runio.read_manifest(args.manifest, args.limit)
    runio.run_all(args, rows, read, load, {"tesseract": tesserocr.tesseract_version().splitlines()[0], "lang": args.lang,
                                           "psm_heading": args.psm_heading, "psm_page": args.psm_page,
                                           "psm_box": args.psm_box, "psm_strip": args.psm_strip})
    api.End()


if __name__ == "__main__":
    main()
