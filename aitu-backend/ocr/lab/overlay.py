"""Draw the segments of a page over its image: one PNG of the page and one strip per línea at a larger scale.

What is drawn (colours chosen so that an error shows at once):

* each pentagrama: its five lines as thin lines, **blue** for the hands (upper, lower, single), **magenta** for an
  extra (with its kind written at its left: ossia, third, other-instrument);
* each línea: its staff box in **green**, its ink box in thin **grey-green**, its number at the left margin
  (``L3 s2``: línea 3 of the page, system 2, and the running number in the PDF after ``#``);
* the context zone: a **yellow** wash;
* each compás: a light wash, alternately **light blue** and **light orange**, with its number in **red** at the top
  left (``2`` = the second of the línea; ``#57`` = the running number in the PDF when known), and an arrow mark when it
  continues from the línea before (``<``) or into the next (``>``);
* each bar line, by kind: normal **blue**, double **purple**, final **black**, repeat-start **green**, repeat-end
  **orange**, repeat-both **brown**, start **grey**, none (open end) **red dashed**.

Usage (from ``aitu-backend``)::

    PYTHONPATH=ocr uv run python ocr/lab/overlay.py <pdf_id> <page> [--out DIR] [--width 2000] [--strip-space 24]

It reads ``dataset/segments/<pdf_id>/p<NNNN>.json`` and draws the page again from the PDF.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr.pdfs import DATASET, RUNS, pdf_path
from aitu_ocr.segment.model import PageSegments
from aitu_ocr.segment.render import open_doc, render

BAR_COLOURS = {  # BGR
    "normal": (220, 60, 0), "double": (200, 0, 160), "final": (0, 0, 0), "repeat-start": (0, 160, 0),
    "repeat-end": (0, 140, 255), "repeat-both": (20, 70, 140), "start": (140, 140, 140), "none": (0, 0, 255),
}
MAIN = (230, 120, 0)
EXTRA = (200, 0, 220)
STAFF_BOX = (0, 170, 0)
INK_BOX = (120, 170, 120)
CONTEXT = (0, 230, 255)
WASH = [(255, 220, 170), (170, 215, 255)]
NUMBER = (0, 0, 220)


def _dashed_v(img: np.ndarray, x: int, y0: int, y1: int, colour, th: int) -> None:
    for y in range(y0, y1, 12):
        cv2.line(img, (x, y), (x, min(y1, y + 6)), colour, th)


def draw(seg: PageSegments, gray: np.ndarray, zoom: float, debug: dict | None = None, debug_zoom: float | None = None) -> np.ndarray:
    """The page image (grey, drawn at ``zoom`` px per point) with the segments, as BGR."""
    img = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    wash = img.copy()
    z = zoom
    th = max(1, int(round(z * seg.space * 0.12))) if seg.space else 1
    font = max(0.4, z * seg.space * 0.09) if seg.space else 0.6
    P = lambda v: int(round(v * z))  # noqa: E731
    for ln in seg.lineas:
        x0, y0, x1, y1 = ln.box
        for c in ln.compases:
            cv2.rectangle(wash, (P(c.box[0]), P(c.box[1])), (P(c.box[2]), P(c.box[3])), WASH[c.index % 2], -1)
        cx0, cy0, cx1, cy1 = ln.context
        cv2.rectangle(wash, (P(cx0), P(cy0)), (P(cx1), P(cy1)), CONTEXT, -1)
    img = cv2.addWeighted(wash, 0.35, img, 0.65, 0)
    for ln in seg.lineas:
        x0, y0, x1, y1 = ln.box
        for p in ln.pentagramas:
            col = EXTRA if p.role == "extra" else MAIN
            xs = np.linspace(p.x0, p.x1, 24)
            for k in range(5):
                pts = np.array([[P(x), P(p.y(k, x))] for x in xs], np.int32)
                cv2.polylines(img, [pts], False, col, 1)
            if p.role == "extra":
                cv2.putText(img, (p.extra or "?") + (" small" if p.small else ""), (max(0, P(p.x0) - P(9 * p.space)), P(p.y(2, p.x0))),
                            cv2.FONT_HERSHEY_SIMPLEX, font * 0.8, EXTRA, max(1, th // 2))
        cv2.rectangle(img, (P(ln.ink[0]), P(ln.ink[1])), (P(ln.ink[2]), P(ln.ink[3])), INK_BOX, 1)
        cv2.rectangle(img, (P(x0), P(y0)), (P(x1), P(y1)), STAFF_BOX, max(1, th // 2))
        label = f"L{ln.index} s{ln.system}" + (f" #{ln.number}" if ln.number else "")
        cv2.putText(img, label, (2, P(0.5 * (y0 + y1))), cv2.FONT_HERSHEY_SIMPLEX, font, STAFF_BOX, max(1, th))
        cv2.putText(img, ln.joined_by, (2, P(0.5 * (y0 + y1)) + int(28 * font)), cv2.FONT_HERSHEY_SIMPLEX, font * 0.7, STAFF_BOX, 1)
        for c in ln.compases:
            for b in (c.left, c.right):
                col = BAR_COLOURS.get(b.kind, (0, 0, 255))
                if b.kind == "none":
                    _dashed_v(img, P(b.x), P(y0) - 4, P(y1) + 4, col, th)
                else:
                    cv2.line(img, (P(b.x), P(y0) - th * 3), (P(b.x), P(y1) + th * 3), col, th)
            txt = f"{c.index}" + (f" #{c.number}" if c.number else "") + (" <" if c.cont_prev else "") + (" >" if c.cont_next else "")
            cv2.putText(img, txt, (P(c.box[0]) + 3, P(y0) - 4), cv2.FONT_HERSHEY_SIMPLEX, font, NUMBER, max(1, th))
            if c.right.kind not in ("normal", "none"):
                cv2.putText(img, c.right.kind, (P(c.right.x) - int(60 * font), P(y1) + int(26 * font)), cv2.FONT_HERSHEY_SIMPLEX,
                            font * 0.6, BAR_COLOURS.get(c.right.kind, (0, 0, 255)), 1)
            if c.left.kind not in ("normal", "none", "start") and c.index == 1:
                cv2.putText(img, c.left.kind, (P(c.left.x) + 2, P(y1) + int(26 * font)), cv2.FONT_HERSHEY_SIMPLEX,
                            font * 0.6, BAR_COLOURS.get(c.left.kind, (0, 0, 255)), 1)
    if debug and debug_zoom:
        f = zoom / debug_zoom  # debug coordinates are pixels of the segmenter's image
        for sts, bars in zip(debug.get("strokes", []), debug.get("bars", [])):
            ok = {id(b) for b in bars}
            for st in sts:
                col = (0, 200, 0) if id(st) in ok else (0, 0, 255)
                x = int(st.x * f)
                cv2.line(img, (x, int(st.top_y * f) - 10), (x, int(st.top_y * f) - 3), col, 2)
    return img


def strips(seg: PageSegments, pdf: str, space_px: float = 24.0, debug: dict | None = None) -> list[np.ndarray]:
    """One image per línea: its ink box drawn at ``space_px`` px per staff space, with the segments."""
    out = []
    if not seg.space:
        return out
    z = space_px / seg.space
    doc = open_doc(pdf)
    full = render(doc, seg.page - 1, z)
    pic = draw(seg, full, z, debug, (debug or {}).get("zoom"))
    h, w = pic.shape[:2]
    for ln in seg.lineas:
        x0, y0, x1, y1 = ln.ink
        a = max(0, int((x0 - 2 * seg.space) * z) - 200)
        b = min(w, int((x1 + 1 * seg.space) * z) + 10)
        c = max(0, int((y0 - 1.5 * seg.space) * z))
        d = min(h, int((y1 + 1.5 * seg.space) * z))
        out.append(pic[c:d, a:b])
    return out


def write_overlays(seg: PageSegments, pdf: str, out_dir: Path, width: int = 2000, strip_space: float = 24.0,
                   debug: dict | None = None, stem: str | None = None) -> list[Path]:
    """The page PNG (``width`` px wide) and the strips of its líneas; returns the paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = stem or f"{seg.pdf_id}-p{seg.page:04d}"
    doc = open_doc(pdf)
    z = width / seg.width if seg.width else 1.0
    gray = render(doc, seg.page - 1, z)
    pic = draw(seg, gray, z, debug, (debug or {}).get("zoom"))
    head = f"{seg.pdf_id} p{seg.page} {seg.status} {seg.message[:80]} lineas={len(seg.lineas)} compases={seg.n_compases} {seg.seconds:.2f}s"
    cv2.putText(pic, head, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 200), 2)
    paths = [out_dir / f"{stem}.png"]
    cv2.imwrite(str(paths[0]), pic)
    for k, st in enumerate(strips(seg, pdf, strip_space, debug), 1):
        p = out_dir / f"{stem}-l{k:02d}.png"
        cv2.imwrite(str(p), st)
        paths.append(p)
    return paths


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pdf_id")
    ap.add_argument("page", type=int)
    ap.add_argument("--out", type=Path, default=RUNS / "segment-dev" / "overlays")
    ap.add_argument("--width", type=int, default=2000)
    ap.add_argument("--strip-space", type=float, default=24.0)
    args = ap.parse_args()
    seg = PageSegments.load(DATASET / "segments" / args.pdf_id / f"p{args.page:04d}.json")
    for p in write_overlays(seg, str(pdf_path(args.pdf_id)), args.out, args.width, args.strip_space):
        print(p)


if __name__ == "__main__":
    main()
