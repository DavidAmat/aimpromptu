"""The overlay gallery of the segmenter (task 1.6 of 08-plan): 30 pages across the prints, served for the notes and for later phases.

The pages come from the round-c check set (``dataset/segments/check-pages.csv``), one or two per print, with Op. 2, a concerto, a
three-pentagrama página and a cut scan when they are there. The page images go to the 08 gallery folder (``gallery/segmenter/``, images
are ignored by git); ``index.html`` lists them with the segmenter version and the counts of the page.

CLI (from ``aitu-backend``): ``PYTHONPATH=ocr uv run python ocr/lab/segment_gallery.py`` -> http://192.168.0.112:8099/08/segmenter/
"""

from __future__ import annotations

import csv
import html
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from overlay import write_overlays  # noqa: E402

from aitu_ocr.pdfs import DATASET, GALLERY, GALLERY_URL, pdf_path  # noqa: E402
from aitu_ocr.segment import load_page  # noqa: E402

N = 30
SEED = 8


def pick() -> list[dict]:
    rows = [r for r in csv.DictReader(open(DATASET / "segments/check-pages.csv")) if r["set"] == "round-c" and r["page_kind"] == "music"]
    rng = random.Random(SEED)
    rng.shuffle(rows)
    by = defaultdict(list)
    for r in rows:
        by[r["print_id"]].append(r)
    chosen: list[dict] = []
    wanted = ["unknown-20"]  # Op. 2 first
    for p in wanted + sorted(by):
        if by[p] and len(chosen) < N:
            chosen.append(by[p].pop())
    while len(chosen) < N and any(by.values()):
        for p in sorted(by):
            if by[p] and len(chosen) < N:
                chosen.append(by[p].pop())
    return chosen


def main() -> None:
    out = GALLERY / "segmenter"
    out.mkdir(parents=True, exist_ok=True)
    items = []
    for r in pick():
        seg = load_page(r["pdf_id"], int(r["page"]))
        write_overlays(seg, str(pdf_path(r["pdf_id"])), out)
        stem = f"{r['pdf_id']}-p{int(r['page']):04d}"
        strips = sorted(p.name for p in out.glob(f"{stem}-l*.png"))
        n_c = sum(len(li.compases) for li in seg.lineas)
        items.append((r, seg, stem, strips, n_c))
    version = items[0][1].version if items else "?"
    parts = [f"<!doctype html><meta charset='utf-8'><title>Segmenter gallery</title>",
             "<style>body{font-family:sans-serif;margin:16px;max-width:1400px}img{max-width:100%;border:1px solid #ccc}"
             "details{margin:8px 0}h2{font-size:1.1em;margin-top:28px}</style>",
             f"<h1>Segmenter overlays ({html.escape(version)}), {len(items)} pages of the round-c check set</h1>",
             "<p>Green: línea boxes. Yellow: context zone. Blue/orange washes: compases with their numbers in red. "
             "Bar lines by kind: normal blue, double purple, final black, repeat-start green, repeat-end orange, start grey, open end red dashed. "
             "Magenta: extra pentagramas.</p>"]
    for r, seg, stem, strips, n_c in items:
        parts.append(f"<h2>{html.escape(r['pdf_id'])}, page {r['page']} ({html.escape(r['print_id'])}): "
                     f"{len(seg.lineas)} líneas, {n_c} compases</h2>")
        parts.append(f"<a href='{stem}.png'><img loading='lazy' src='{stem}.png'></a>")
        parts.append("<details><summary>strips</summary>" + "".join(f"<img loading='lazy' src='{s}'>" for s in strips) + "</details>")
    (out / "index.html").write_text("\n".join(parts), encoding="utf-8")
    print(f"{len(items)} pages -> {GALLERY_URL}/segmenter/index.html")


if __name__ == "__main__":
    main()
