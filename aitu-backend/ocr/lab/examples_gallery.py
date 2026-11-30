"""The gallery of the worked examples (implementation 08, Phase 2, task 2.8): each crop above the drawing of its
ground truth, for the user (one HTML page, labels in Spanish) and for vision agents (``<id>.pair.png``).

Run from ``aitu-backend``::

    CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python ocr/lab/examples_gallery.py \\
        --dataset ocr/dataset/examples --images /mnt/ssd2/aimpromptu/ocr/crops/phase2-examples \\
        --out /mnt/ssd2/aimpromptu/ocr/renders/examples

The page links the crop images by a path relative to ``--out``, so it works on disk and through the server when
the two folders are served side by side (``/08/renders/examples/`` and ``/08/crops/phase2-examples/``).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from aitu_ocr.drawing import PX_PER_SPACE, draw, pair, staff_space

CSS = """
body { font: 15px/1.45 system-ui, sans-serif; margin: 0 auto; max-width: 1200px; padding: 16px; color: #222;
       background: #fff; }
h1 { font-size: 22px; } h2 { font-size: 17px; margin: 0 0 6px; font-family: ui-monospace, monospace; }
section.crop { border-top: 1px solid #ccc; padding: 18px 0 26px; }
.meta { margin: 0 0 8px; } .meta b { font-weight: 600; } .shows { color: #444; margin: 2px 0 6px; }
.label { font-size: 12px; color: #777; text-transform: lowercase; margin: 10px 0 2px; }
.img, .svg { max-width: 100%; overflow-x: auto; } .img img { display: block; max-width: 100%; }
.svg svg { display: block; max-width: 100%; height: auto; }
pre { background: #f6f6f6; padding: 8px 10px; font-size: 13px; overflow-x: auto; margin: 0; }
.problems { font-size: 12px; color: #666; margin: 6px 0 0; padding-left: 18px; }
.problems .error { color: #b00; } .error-box { color: #b00; }
nav a { margin-right: 8px; font-family: ui-monospace, monospace; font-size: 13px; }
"""


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def scaled_svg(svg: str, factor: float) -> str:
    """The SVG with its width and height attributes times `factor` (the viewBox keeps the drawing)."""

    def mul(m: re.Match) -> str:
        return f'{m[1]}="{float(m[2]) * factor:.1f}"'

    head, _, rest = svg.partition(">")
    head = re.sub(r'\b(width|height)="([\d.]+)"', mul, head, count=2)
    return head + ">" + rest


def build(dataset: Path, images: Path, out: Path) -> int:
    crops = read_jsonl(dataset / "crops.jsonl")
    samples: dict[str, list[dict]] = {}
    for s in read_jsonl(dataset / "samples.jsonl"):
        samples.setdefault(s["crop"], []).append(s)
    out.mkdir(parents=True, exist_ok=True)
    rel = os.path.relpath(images, out)
    parts, nav = [], []
    failed = 0
    for crop in sorted(crops, key=lambda c: c["id"]):
        cid = crop["id"]
        ann_path = dataset / "ann" / f"{cid}.ann"
        image = images / crop["image"]
        text = ann_path.read_text(encoding="utf-8") if ann_path.exists() else ""
        d = draw(text) if text else None
        space = 20.0
        if image.exists():
            space = staff_space(np.asarray(Image.open(image).convert("L"))) or 20.0
            if d is not None and not d.error:
                (out / f"{cid}.pair.png").write_bytes(pair(image, d.svg))
        rows = []
        for s in samples.get(cid, []):
            rows.append(
                f'<p class="meta"><b>sección</b> {html.escape(s["section"])} · <b>subsección</b> '
                f'{html.escape(s["subsection"])}</p><p class="shows">{html.escape(s.get("shows", ""))}</p>'
            )
        if d is None:
            drawing = '<p class="error-box">sin anotación</p>'
        elif d.error:
            failed += 1
            drawing = f'<p class="error-box">{html.escape(d.error)}</p>'
        else:
            drawing = f'<div class="svg">{scaled_svg(d.svg, space / PX_PER_SPACE)}</div>'
        problems = ""
        if d is not None and d.problems:
            items = "".join(f'<li class="{p.level}">{html.escape(str(p))}</li>' for p in d.problems)
            problems = f'<p class="label">avisos</p><ul class="problems">{items}</ul>'
        pair_link = (
            f' · <a href="{cid}.pair.png">pair.png</a>'
            if (out / f"{cid}.pair.png").exists()
            else ""
        )
        parts.append(
            f'<section class="crop" id="{cid}"><h2>{html.escape(cid)}</h2>{"".join(rows)}'
            f'<p class="label">pasaje{pair_link}</p>'
            f'<div class="img"><img src="{html.escape(rel)}/{html.escape(crop["image"])}" alt="{cid}"></div>'
            f'<p class="label">dibujo de la anotación</p>{drawing}'
            f'<p class="label">anotación</p><pre>{html.escape(text)}</pre>{problems}</section>'
        )
        nav.append(f'<a href="#{cid}">{cid[:2]}</a>')
    page = (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Ejemplos: pasaje y dibujo</title><style>{CSS}</style></head><body>"
        f"<h1>Ejemplos del formato: el pasaje y el dibujo de su anotación</h1><nav>{''.join(nav)}</nav>"
        + "".join(parts)
        + "</body></html>\n"
    )
    (out / "index.html").write_text(page, encoding="utf-8")
    print(f"{len(crops)} crops, {failed} drawings failed -> {out / 'index.html'}")
    return failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dataset", type=Path, required=True)
    ap.add_argument("--images", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    return 1 if build(args.dataset, args.images.resolve(), args.out.resolve()) else 0


if __name__ == "__main__":
    sys.exit(main())
