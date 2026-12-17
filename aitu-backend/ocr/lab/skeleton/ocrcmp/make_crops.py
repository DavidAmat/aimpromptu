"""Make the crops the text OCR engines read: the space above the top staff line of the first línea of a page (tempo and opus included), or a whole page with no staffs.

Runs with the app venv (it uses the segmenter)::

    cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src taskset -c 24-27 .venv/bin/python -m lab.skeleton.ocrcmp.make_crops \
        --pages pages.jsonl --dpi 200 300 --out /mnt/ssd2/aimpromptu/ocr/skeleton/ocr/chopin1 [--also-page]

``pages.jsonl``: one JSON per line ``{"pdf": "<path or id>", "page": 1, "id": "optional"}`` (a JSON list works too).
Output, per dpi ``D``: ``<out>/dD/png/<id>.png`` and ``<out>/dD/manifest.jsonl`` with
``{"id", "png", "kind": "heading|page", "pdf", "page", "dpi", "box", "note"}`` (box in PDF points, ``note`` says why a
crop is a whole page or is thin). With ``--also-page`` each page also gets a ``<id>#page`` entry (kind ``page``, whole page).
The segmentation of each page runs once and is saved in ``<out>/segs.jsonl`` (its seconds too).
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

import pymupdf

from aitu_backend.ocr.core.segment import segment_page

HEADING_MARGIN = 0.0  # staff spaces below the top staff line of the first línea kept in the crop (0: the crop ends at the line)
MIN_HEIGHT_SPACES = 4.0  # a heading space thinner than this (in staff spaces) is "thin"


def safe_id(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.#-]+", "-", s)


def load_pages(path: str) -> list[dict]:
    txt = Path(path).read_text().strip()
    if txt.startswith("["):
        rows = json.loads(txt)
    else:
        rows = [json.loads(ln) for ln in txt.splitlines() if ln.strip()]
    out = []
    for r in rows:
        pdf, page = str(r["pdf"]), int(r.get("page", 1))
        out.append({"pdf": pdf, "page": page, "id": r.get("id") or safe_id(f"{Path(pdf).stem}_p{page}")})
    return out


def heading_box(seg) -> tuple[tuple[float, float, float, float], str]:
    """The box above the first línea (PDF points) and a note ('' | 'no-staff' | 'thin')."""
    if seg.status != "ok" or not seg.lineas:
        return (0.0, 0.0, seg.width, seg.height), "no-staff"
    # the box of a línea is its staff lines: the tempo word and the opus of many editions sit just above the top staff
    # line, inside the "ink" box, so the crop runs down to the top staff line, not to the top of the ink
    first = min(seg.lineas, key=lambda ln: ln.box[1])
    space = seg.space or 5.0
    y1 = min(seg.height, first.box[1] + HEADING_MARGIN * space)
    note = "thin" if first.box[1] < MIN_HEIGHT_SPACES * space else ""
    return (0.0, 0.0, seg.width, max(y1, 8.0)), note


def render_box(doc: pymupdf.Document, page: int, box, dpi: int, out: Path) -> tuple[int, int]:
    zoom = dpi / 72.0
    pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(*box), colorspace=pymupdf.csGRAY, alpha=False)
    pix.save(str(out))
    return pix.width, pix.height


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pages", required=True)
    ap.add_argument("--dpi", type=int, nargs="+", default=[200, 300])
    ap.add_argument("--out", required=True)
    ap.add_argument("--also-page", action="store_true", help="also write the whole page of each entry (kind page)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = load_pages(a.pages)
    segs: dict[str, dict] = {}
    t_all = time.time()
    with open(out / "segs.jsonl", "w") as fs:
        for r in rows:
            t = time.time()
            seg = segment_page(r["pdf"], r["page"])
            sec = time.time() - t
            box, note = heading_box(seg)
            segs[r["id"]] = {"box": box, "note": note, "seconds": sec, "status": seg.status, "lineas": len(seg.lineas),
                             "size": [seg.width, seg.height]}
            fs.write(json.dumps({"id": r["id"], **segs[r["id"]]}) + "\n")
    print(f"segmented {len(rows)} pages in {time.time() - t_all:.1f} s")
    for dpi in a.dpi:
        d = out / f"d{dpi}"
        (d / "png").mkdir(parents=True, exist_ok=True)
        n = 0
        with open(d / "manifest.jsonl", "w") as fm:
            for r in rows:
                doc = pymupdf.open(r["pdf"]) if Path(r["pdf"]).exists() else None
                if doc is None:
                    from aitu_backend.ocr.core.pdfs import pdf_path
                    doc = pymupdf.open(str(pdf_path(r["pdf"])))
                try:
                    s = segs[r["id"]]
                    entries = [(r["id"], tuple(s["box"]), "page" if s["note"] == "no-staff" else "heading", s["note"])]
                    if a.also_page:
                        w, h = s["size"]
                        entries.append((r["id"] + "#page", (0.0, 0.0, w, h), "page", "whole-page"))
                    for eid, box, kind, note in entries:
                        png = d / "png" / f"{eid}.png"
                        w, h = render_box(doc, r["page"], box, dpi, png)
                        fm.write(json.dumps({"id": eid, "png": str(png), "kind": kind, "pdf": r["pdf"], "page": r["page"], "dpi": dpi,
                                             "box": [round(x, 1) for x in box], "note": note, "size": [w, h]}) + "\n")
                        n += 1
                finally:
                    doc.close()
        print(f"dpi {dpi}: {n} crops -> {d}")


if __name__ == "__main__":
    main()
