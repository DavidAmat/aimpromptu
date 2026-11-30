"""Crops of the start of each línea, to check the context fields of the segmenter (clefs, key, time signature, zone end).

For every línea of the pages of a check set, one PNG: the start of the línea (from its left end to the end of the context zone plus 6
staff spaces) at 40 px per staff space, with a red vertical line at the end of the context zone. A CSV lists each crop with what the
segmenter found (``clefs``, ``key``, ``time_sig``), so a checker can answer per línea what is printed, and the orchestrator compares.

CLI (from ``aitu-backend``): ``PYTHONPATH=ocr uv run python ocr/lab/context_crops.py round-c /mnt/ssd2/aimpromptu/ocr/runs/context-c``
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr.pdfs import DATASET, pdf_path
from aitu_ocr.segment import load_page
from aitu_ocr.segment.render import open_doc, render

PX_PER_SPACE = 40.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("set")
    ap.add_argument("out")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pages = [r for r in csv.DictReader(open(DATASET / "segments/check-pages.csv")) if r["set"] == a.set]
    rows = []
    for r in pages:
        seg = load_page(r["pdf_id"], int(r["page"]))
        if seg.status != "ok" or not seg.lineas:
            continue
        z = PX_PER_SPACE / seg.space
        doc = open_doc(str(pdf_path(r["pdf_id"])))
        gray = render(doc, seg.page - 1, z)
        h, w = gray.shape[:2]
        for li in seg.lineas:
            x0, y0, x1, y1 = li.box
            cx1 = li.context[2]
            a0 = max(0, int((x0 - 1.0 * seg.space) * z))
            b0 = min(w, int((cx1 + 6.0 * seg.space) * z))
            c0 = max(0, int((y0 - 3.0 * seg.space) * z))
            d0 = min(h, int((y1 + 3.0 * seg.space) * z))
            pic = cv2.cvtColor(np.ascontiguousarray(gray[c0:d0, a0:b0]), cv2.COLOR_GRAY2BGR)
            xe = int(cx1 * z) - a0
            cv2.line(pic, (xe, 0), (xe, pic.shape[0] - 1), (0, 0, 255), 2)
            name = f"{r['pdf_id']}-p{seg.page:04d}-l{li.index:02d}.png"
            cv2.imwrite(str(out / name), pic)
            roles = [p.role for p in li.pentagramas]
            rows.append({"crop": name, "pdf_id": r["pdf_id"], "page": seg.page, "linea": li.index,
                         "roles": json.dumps(roles), "found_clefs": json.dumps(li.clefs), "found_key": li.key,
                         "found_time_sig": li.time_sig})
    with open(out / "crops.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    print(len(rows), "crops ->", out)


if __name__ == "__main__":
    main()
