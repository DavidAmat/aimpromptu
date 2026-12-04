"""Image tools of the dataset workers (implementation 08, task 3.1): línea images for the pattern finder, crops and
context strips for the transcriber, zoom, grid and size.

Run from ``aitu-backend``::

    PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m lab.prompts.images <command> ...

Commands:

    linea <pdf_id> <page> <linea> <out.png> [--space 13] [--max-width 1800]
        the whole línea, compás numbers above the left end of each compás, a tick at each bar line found,
        the context zone tinted yellow; `key_hint` = the segmenter's armadura of the línea (the finder's KEY HINT)
    crop <pdf_id> <page> <linea> <A>[-<B>] <out.png> [--space 24] [--margin 1.0] [--context CTX.png]
         [--linea-image LINEA.png] [--ctx "ctx ..."]
        a compás or a pack (at most 3), its context strip (clefs and armadura at the start of the línea, plus 3 staff
        spaces so a long armadura is not cut) and the
        whole línea with the crop framed in green (to compare head sizes with the normal heads of the línea)
    zoom <image.png> <x0> <y0> <x1> <y1> <out.png> [--scale 3]
        a piece of an image enlarged; x0 y0 x1 y1 are pixels of the input image
    grid <image.png> <out.png> [--step 100]
        the image with a light grid every --step px, labelled with the pixels of the input image
    size <image.png>
        the width and height of an image
    lines <image.png> [--ctx "ctx ..."] [--x0 X --x1 X]
        the y of the 5 lines of each pentagrama found in a crop (and, with --ctx, the note of each line and space
        for the clef at the left edge)
    extent <image.png> <x0> <y0> <x1> <y1>
        the left and right x of the one head inside a box (pixels of the image): to measure the overlap of two heads
    ontology [--out lab/prompts/ontology-compact.txt]
        the compact ontology: one line `section/slug: def` per subsection

Every command prints one line of JSON on stdout (paths, sizes, token estimates) and exits 0; on an error it prints
``{"error": "..."}`` and exits 1. Pages are read from the stored JSON of ``dataset/segments`` (``load_page``); when no
JSON is stored, the page is segmented fresh and the JSON says ``"fresh": true``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
LINEA_SPACE_PX = 13.0
LINEA_MAX_WIDTH = 1800
CROP_SPACE_PX = 24.0
BAND_PX = 30  # the band above a línea image that holds the compás numbers
MAX_PACK = 3
EXTRA_NAMES = ("X", "Y")
TINT = np.array([200, 245, 255], np.float32) / 255.0  # BGR pale yellow, multiplied: black stays black


class ToolError(Exception):
    pass


def tokens(w: int, h: int) -> int:
    """Image tokens of a Claude request (about width x height / 750; at most about 4 800 per image)."""
    return min(4784, round(w * h / 750))


# ---------------------------------------------------------------- segments


def load(pdf_id: str, page: int):
    """The stored page JSON (``load_page``) and whether it was segmented fresh."""
    import os

    from aitu_ocr.segment import SEGMENTS, PageSegments, load_page

    # AITU_SEGMENTS_DIR: a frozen copy of the page JSONs (one segmenter version for the finder, the crops and the samples).
    frozen = os.environ.get("AITU_SEGMENTS_DIR")
    folder = Path(frozen) if frozen else SEGMENTS
    f = folder / pdf_id / f"p{page:04d}.json"
    fresh = not f.exists()
    if frozen and fresh:
        raise ToolError(f"{pdf_id} p{page}: not in the frozen segments {folder}")
    try:
        seg = PageSegments.load(f) if frozen else load_page(pdf_id, page)
    except Exception as exc:  # noqa: BLE001
        raise ToolError(f"cannot load {pdf_id} p{page}: {exc}") from None
    if seg.status != "ok" or not seg.lineas:
        raise ToolError(f"{pdf_id} p{page}: status {seg.status} {seg.message}".strip())
    return seg, fresh


def linea_of(seg, index: int):
    ln = next((x for x in seg.lineas if x.index == index), None)
    if ln is None:
        raise ToolError(f"no línea {index} on p{seg.page} (it has {len(seg.lineas)})")
    return ln


def pentagrama_names(ln) -> list[str]:
    """The names of the ctx line, top to bottom (format section 3): the pentagramas of the piano (not small) are U, L,
    X from top to bottom whatever their segmenter role (Debussy writes the piano on three); a small one (an ossia) takes
    the next free name of X, Y."""
    piano = iter(("U", "L", "X", "Y"))  # a fourth one of the same size (rare: a misread) gets Y
    names: list[str] = []
    for p in ln.pentagramas:
        if not p.small:
            names.append(next(piano, None) or f"extra{len(names) + 1}")
    small = iter(n for n in EXTRA_NAMES if n not in names)
    out, k = [], 0
    for p in ln.pentagramas:
        if p.small:
            out.append(next(small, None) or f"extra{len(out) + 1}")
        else:
            out.append(names[k])
            k += 1
    return out


def pentagramas_text(ln) -> str:
    """`U L`, `U L X` or `X(ossia,small) U L`: the names, and what a small pentagrama is."""
    out = []
    for name, p in zip(pentagrama_names(ln), ln.pentagramas):
        if p.small:
            out.append(f"{name}({p.extra or 'unknown'},small)")
        else:
            out.append(name)
    return " ".join(out)


def render_box(seg, box, z: float) -> np.ndarray:
    """A grey image of a box (PDF points) at ``z`` pixels per point."""
    import pymupdf
    from aitu_ocr.pdfs import pdf_path
    from aitu_ocr.segment.render import open_doc

    page = open_doc(str(pdf_path(seg.pdf_id)))[seg.page - 1]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=pymupdf.Rect(*box), colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()


def write_png(path: str | Path, img: np.ndarray) -> Path:
    import cv2

    path = Path(path)
    if path.suffix.lower() != ".png":
        raise ToolError(f"the output is a .png file, not {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), img):
        raise ToolError(f"cannot write {path}")
    return path


def read_png(path: str) -> np.ndarray:
    import cv2

    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ToolError(f"cannot read the image {path}")
    return img


def parse_compases(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", text.strip())
    if not m:
        raise ToolError(f"compases are `3` or `3-4`, not {text!r}")
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    if a < 1 or b < a:
        raise ToolError(f"compases {text!r}: the first is 1 or more and the last not before the first")
    if b - a + 1 > MAX_PACK:
        raise ToolError(f"a pack holds at most {MAX_PACK} compases, not {b - a + 1}")
    return a, b


def crop_id(pdf_id: str, page: int, linea: int, a: int, b: int) -> str:
    return f"{pdf_id}__p{page:04d}__l{linea}__c{a}" + (f"-{b}" if b != a else "")


# ---------------------------------------------------------------- linea


def linea_image(seg, ln, space_px: float = LINEA_SPACE_PX, max_width: int = LINEA_MAX_WIDTH) -> tuple[np.ndarray, float]:
    """The línea image for a pattern finder and its pixels per staff space."""
    import cv2
    from aitu_ocr.segment import crop_box

    box = crop_box(seg, ln.index, "all", margin=0.5)
    z = space_px / seg.space
    if (box[2] - box[0]) * z > max_width:
        z = max_width / (box[2] - box[0])
    gray = render_box(seg, box, z)
    img = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR).astype(np.float32)
    h, w = gray.shape

    def px(x: float) -> int:
        return int(round((x - box[0]) * z))

    # the context zone, lightly tinted over the staff lines
    cx0, cx1 = max(0, px(ln.context[0])), min(w, px(ln.context[2]))
    cy0, cy1 = max(0, int((ln.box[1] - box[1]) * z) - 4), min(h, int((ln.box[3] - box[1]) * z) + 4)
    if cx1 > cx0:
        img[cy0:cy1, cx0:cx1] *= TINT
    img = img.clip(0, 255).astype(np.uint8)

    band = np.full((BAND_PX, w, 3), 255, np.uint8)
    out = np.vstack([band, img])
    tick = (200, 90, 0)  # blue
    red = (0, 0, 210)
    xs = []
    for c in ln.compases:
        if c.index == 1 and c.left.kind not in ("start", "none"):
            xs.append(c.left.x)
        if c.right.kind != "none":
            xs.append(c.right.x)
    for x in xs:
        p = px(x)
        if 0 <= p < w:
            cv2.line(out, (p, 4), (p, BAND_PX + 6), tick, 1)
    for c in ln.compases:
        left = px(c.box[0]) if c.index > 1 else max(0, px(ln.box[0]))
        width = px(c.box[2]) - left
        text = str(c.index)
        scale = 0.65 if width >= 30 else 0.45
        cv2.putText(out, text, (left + 4, BAND_PX - 9), cv2.FONT_HERSHEY_SIMPLEX, scale, red, 2, cv2.LINE_AA)
    return out, z * seg.space


def key_hint(ln) -> str | None:
    """The segmenter's armadura of a línea as a ctx key (`2b`, `3#`, `0`), or None when it has none (before seg-3)."""
    k = getattr(ln, "key", None)
    if k is None:
        return None
    return "0" if k == 0 else f"{abs(k)}{'#' if k > 0 else 'b'}"


def cmd_linea(args) -> dict:
    seg, fresh = load(args.pdf_id, args.page)
    ln = linea_of(seg, args.linea)
    img, sp = linea_image(seg, ln, args.space, args.max_width)
    path = write_png(args.out, img)
    h, w = img.shape[:2]
    out = {"linea": f"{args.pdf_id}__p{args.page:04d}__l{args.linea}", "image": str(path), "size": [w, h],
           "tokens": tokens(w, h), "px_per_space": round(sp, 1), "compases": len(ln.compases),
           "pentagramas": pentagramas_text(ln), "seg_version": seg.version}
    if key_hint(ln) is not None:
        out["key_hint"] = key_hint(ln)
    if ln.flags:
        out["flags"] = ln.flags
    if fresh:
        out["fresh"] = True
    return out


# ---------------------------------------------------------------- crop


def cmd_crop(args) -> dict:
    from aitu_ocr.segment import crop, crop_box

    a, b = parse_compases(args.compases)
    seg, fresh = load(args.pdf_id, args.page)
    ln = linea_of(seg, args.linea)
    if b > len(ln.compases):
        raise ToolError(f"línea {args.linea} has compases 1 to {len(ln.compases)}")
    which = a if a == b else (a, b)
    img = crop(seg, args.linea, which, margin=args.margin, space_px=args.space)
    path = write_png(args.out, img)
    h, w = img.shape[:2]
    cid = crop_id(args.pdf_id, args.page, args.linea, a, b)
    cs = [c for c in ln.compases if a <= c.index <= b]
    out = {"id": cid, "image": str(path), "size": [w, h], "tokens": tokens(w, h), "px_per_space": args.space,
           "pentagramas": pentagramas_text(ln), "first_of_linea": a == 1,
           "bars": [cs[0].left.kind] + [c.right.kind for c in cs],
           "box_pt": [round(v, 1) for v in crop_box(seg, args.linea, which, margin=args.margin)],
           "seg_version": seg.version}
    if key_hint(ln) is not None:
        out["key_hint"] = key_hint(ln)
    if cs[0].cont_prev:
        out["cont_prev"] = True
    if cs[-1].cont_next:
        out["cont_next"] = True
    if args.ctx:
        out["ctx"] = check_ctx(args.ctx, pentagrama_names(ln))
    if args.context:
        cbox = list(crop_box(seg, args.linea, "context", margin=args.margin))
        # the zone can stop before the last signs of a long armadura (seen: 2 of 5 bemoles in the zone)
        cbox[2] = min(seg.width, cbox[2] + 3.0 * seg.space)
        strip = render_box(seg, cbox, args.space / seg.space)
        cpath = write_png(args.context, strip)
        ch, cw = strip.shape[:2]
        out.update({"context_image": str(cpath), "context_size": [cw, ch], "context_tokens": tokens(cw, ch)})
    if args.linea_out:
        import cv2

        limg, lsp = linea_image(seg, ln)
        lbox = crop_box(seg, args.linea, "all", margin=0.5)
        z = lsp / seg.space
        xa = int(round((cs[0].box[0] - lbox[0]) * z)) if a > 1 else 0
        xb = int(round((cs[-1].box[2] - lbox[0]) * z))
        cv2.rectangle(limg, (max(0, xa), BAND_PX), (min(limg.shape[1] - 1, xb), limg.shape[0] - 1), (0, 170, 0), 2)
        lpath = write_png(args.linea_out, limg)
        lh, lw = limg.shape[:2]
        out.update({"linea_image": str(lpath), "linea_size": [lw, lh], "linea_tokens": tokens(lw, lh)})
    if fresh:
        out["fresh"] = True
    return out


def check_ctx(ctx: str, names: list[str]) -> str:
    """A ctx line that parses and names the pentagramas of the línea (top to bottom)."""
    from aitu_ocr.annotation import parse_all

    ctx = " ".join(ctx.split())
    if not ctx.startswith("ctx "):
        ctx = "ctx " + ctx
    ann, errors = parse_all(f"ann 1\n{ctx}\n")
    if errors or ann is None:
        raise ToolError(f"the ctx line does not parse: {errors[0] if errors else 'no context'}")
    if list(ann.staff_names) != names:
        raise ToolError(f"the ctx line names {' '.join(ann.staff_names)} but the línea has {' '.join(names)} (top to bottom)")
    return ctx


# ---------------------------------------------------------------- zoom, grid, size


def cmd_zoom(args) -> dict:
    import cv2

    img = read_png(args.image)
    h, w = img.shape[:2]
    if not 1 <= args.scale <= 12:
        raise ToolError("--scale is between 1 and 12")
    x0, y0, x1, y1 = (int(round(v)) for v in (args.x0, args.y0, args.x1, args.y1))
    x0, x1 = sorted((max(0, min(w, x0)), max(0, min(w, x1))))
    y0, y1 = sorted((max(0, min(h, y0)), max(0, min(h, y1))))
    if x1 - x0 < 4 or y1 - y0 < 4:
        raise ToolError(f"the box is empty or too small inside the image ({w}x{h})")
    part = img[y0:y1, x0:x1]
    big = cv2.resize(part, (round((x1 - x0) * args.scale), round((y1 - y0) * args.scale)), interpolation=cv2.INTER_CUBIC)
    path = write_png(args.out, big)
    bh, bw = big.shape[:2]
    out = {"image": str(path), "size": [bw, bh], "tokens": tokens(bw, bh), "box": [x0, y0, x1, y1]}
    if max(bw, bh) > 2000:
        out["note"] = "large: a smaller box or scale costs fewer tokens"
    return out


def cmd_grid(args) -> dict:
    import cv2

    img = read_png(args.image)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    h, w = img.shape[:2]
    step = int(args.step)
    if step < 20:
        raise ToolError("--step is 20 px or more")
    m = 34  # margins that hold the labels, outside the image
    out = np.full((h + m, w + m, 3), 255, np.uint8)
    pic = img.astype(np.float32)
    colour = np.array([255, 190, 120], np.float32)  # light blue lines, mixed with the ink
    dots = (np.arange(max(w, h)) % 6) < 3  # dotted lines, so a grid line never looks like a staff or ledger line
    for x in range(step, w, step):
        on = dots[:h]
        pic[on, x] = pic[on, x] * 0.4 + colour * 0.6
    for y in range(step, h, step):
        on = dots[:w]
        pic[y, on] = pic[y, on] * 0.4 + colour * 0.6
    out[m:, m:] = pic.clip(0, 255).astype(np.uint8)
    blue = (180, 80, 0)
    for x in range(0, w, step):
        cv2.putText(out, str(x), (m + x + 2, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45, blue, 1, cv2.LINE_AA)
    for y in range(0, h, step):
        cv2.putText(out, str(y), (1, m + y + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, blue, 1, cv2.LINE_AA)
    path = write_png(args.out, out)
    return {"image": str(path), "size": [w + m, h + m], "tokens": tokens(w + m, h + m),
            "note": f"labels are pixels of {Path(args.image).name} ({w}x{h}); the margins are not part of it"}


CLEF_LINES = {  # the 5 lines of a pentagrama, top to bottom, and the spaces between them
    "treble": (["F5", "D5", "B4", "G4", "E4"], ["E5", "C5", "A4", "F4"]),
    "bass": (["A3", "F3", "D3", "B2", "G2"], ["G3", "E3", "C3", "A2"]),
    "alto": (["G4", "E4", "C4", "A3", "F3"], ["F4", "D4", "B3", "G3"]),
    "tenor": (["E4", "C4", "A3", "F3", "D3"], ["D4", "B3", "G3", "E3"]),
}


def _row_runs(rows: np.ndarray) -> list[list[int]]:
    runs: list[list[int]] = []
    for r in rows:
        if runs and r - runs[-1][-1] <= 1:
            runs[-1].append(int(r))
        else:
            runs.append([int(r)])
    return runs


def _five_windows(cands: list[tuple[float, int, float]], bonus: float) -> list[tuple[float, list[float]]]:
    """(score, 5 y) of every 5 consecutive candidates that look like a pentagrama: even gaps, thin lines, and no line
    much fainter than the others (a row of ledger lines under many heads is fainter than the staff lines)."""
    out = []
    for i in range(len(cands) - 4):
        five = cands[i : i + 5]
        ys = [c[0] for c in five]
        gaps = np.diff(ys)
        peaks = [c[2] for c in five]
        if (gaps.min() > 4 and gaps.max() < 1.25 * gaps.min() and max(c[1] for c in five) <= 0.4 * gaps.mean()
                and min(peaks) >= 0.5 * max(peaks)):
            out.append((bonus + sum(peaks) - 10 * float(gaps.std() / gaps.mean()), ys))
    return out


def find_lines(gray: np.ndarray, x0: int = 0, x1: int | None = None) -> tuple[list[tuple[float, int]], list[list[float]]]:
    """(candidates (y centre, thickness), pentagramas (5 y centres each, top to bottom)) of the horizontal lines that
    cross most of the columns x0..x1 of a grey image.

    Staff lines are the peaks of the rows dark over about 80 % of the width: a línea gruesa that touches a staff line
    then never makes it one thick run (that line was dropped), and a row of ledger lines under many heads (about 60 %)
    is never one of the five. Faint or slanted prints have no such peaks: then the runs over 45 % are used, and of
    the sets of five evenly spaced runs the darkest and most even win (not the first from the top)."""
    band = gray[:, x0:x1] if x1 else gray[:, x0:]
    dark = (band < 140).mean(axis=1)

    def cand(r: list[int]) -> tuple[float, int, float]:
        return float(np.mean(r)), len(r), float(dark[r].max())

    strict = [cand(r) for r in _row_runs(np.flatnonzero(dark > 0.80))]
    loose = [cand(r) for r in _row_runs(np.flatnonzero(dark > 0.45))]
    merged = sorted(strict + [c for c in loose if not any(abs(c[0] - s[0]) <= c[1] / 2 + 1 for s in strict)])
    staffs: list[list[float]] = []
    for _, ys in sorted(_five_windows(strict, 10.0) + _five_windows(merged, 0.0), reverse=True):
        sp = (ys[-1] - ys[0]) / 4
        if all(ys[-1] + sp / 2 < s[0] or s[-1] < ys[0] - sp / 2 for s in staffs):
            staffs.append([round(y, 1) for y in ys])
    staffs.sort()
    return [(y, t) for y, t, _ in loose], staffs


def cmd_lines(args) -> dict:
    import cv2

    img = read_png(args.image)
    gray = img if img.ndim == 2 else cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
    cands, staffs = find_lines(gray, args.x0 or 0, args.x1)
    out: dict = {"image": args.image, "pentagramas": []}
    clefs: list[str] = []
    names: list[str] = []
    if args.ctx:
        for tok in args.ctx.split()[1:]:
            if "=" in tok and not tok.startswith("key="):
                n, v = tok.split("=", 1)
                names.append(n)
                clefs.append(v.split(",")[0])
    for k, ys in enumerate(staffs):
        space = round(float(np.mean(np.diff(ys))), 1)
        p: dict = {"lines_y": ys, "space_px": space}
        if k < len(clefs) and clefs[k] in CLEF_LINES and len(staffs) == len(clefs):
            ln, sp = CLEF_LINES[clefs[k]]
            p["name"] = names[k]
            p["lines"] = {nm: y for nm, y in zip(ln, ys)}
            p["spaces"] = {nm: round((a + b) / 2, 1) for nm, a, b in zip(sp, ys, ys[1:])}
        out["pentagramas"].append(p)
    if args.ctx and len(staffs) != len(clefs):
        out["note"] = f"found {len(staffs)} pentagramas, the ctx names {len(clefs)}: names not given"
    if not staffs:
        out["note"] = "no pentagrama found; try --x0/--x1 on a part with few notes"
    out["other_lines_y"] = [round(y, 1) for y, t in cands if not any(abs(y - s) < 2 for st in staffs for s in st)]
    # A beam or a ledger line next to a pentagrama can be taken for its outer line, and the true outer line is then left
    # out: one space beyond the five lines found. Every head would then be read a line off (seen on a real crop).
    for k, ys in enumerate(staffs):
        sp = (ys[-1] - ys[0]) / 4
        for o in out["other_lines_y"]:
            if abs(o - (ys[-1] + sp)) < 0.15 * sp or abs(o - (ys[0] - sp)) < 0.15 * sp:
                out.setdefault("warnings", []).append(
                    f"pentagrama {k + 1}: a line at y {o} is one space beyond the five found ({ys[0]}..{ys[-1]}): zoom and check "
                    "which five are the thin, long, evenly spaced lines; a thick or slanted one is a beam, not a line")
    return out


def cmd_extent(args) -> dict:
    """The left and right edges of the one head inside a box (for the rule of the same vertical line)."""
    import cv2

    img = read_png(args.image)
    gray = img if img.ndim == 2 else cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    x0, x1 = sorted((max(0, int(args.x0)), min(w, int(args.x1))))
    y0, y1 = sorted((max(0, int(args.y0)), min(h, int(args.y1))))
    if x1 - x0 < 4 or y1 - y0 < 4:
        raise ToolError("the box is too small")
    dark = gray[y0:y1, x0:x1] < 140
    counts = dark.sum(axis=0).astype(float)
    counts -= counts.min()  # staff and ledger lines add the same to every column
    if counts.max() < 3:
        raise ToolError("no head in the box")
    on = counts >= 0.4 * counts.max()
    runs, start = [], None
    for c, v in enumerate(list(on) + [False]):
        if v and start is None:
            start = c
        elif not v and start is not None:
            runs.append((start, c))
            start = None
    a0, b0 = max(runs, key=lambda t: t[1] - t[0])
    left, right = x0 + a0, x0 + b0
    edge = a0 == 0 or b0 == x1 - x0
    return {"image": args.image, "box": [x0, y0, x1, y1], "head_x": [left, right], "width": right - left,
            "centre_x": round((left + right) / 2, 1),
            "note": ("the head touches the box edge: make the box larger" if edge else
                     "one head per box, no other head in it; a stem that touches the head adds 1 to 3 px")}


def cmd_size(args) -> dict:
    img = read_png(args.image)
    h, w = img.shape[:2]
    return {"image": args.image, "size": [w, h], "tokens": tokens(w, h)}


# ---------------------------------------------------------------- ontology


def compact_ontology(path: Path | None = None) -> str:
    import yaml
    from aitu_ocr.pdfs import DATASET

    path = path or DATASET / "ontology.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    lines = [f"# ontology version {data.get('version')}: section/slug: what the crop must show ([rare] = a rare case)"]
    for section, subs in data["sections"].items():
        for slug, spec in subs.items():
            rare = " [rare]" if spec.get("rare") else ""
            lines.append(f"{section}/{slug}: {' '.join(str(spec['def']).split())}{rare}")
    return "\n".join(lines) + "\n"


def ontology_slugs(path: Path | None = None) -> dict[str, bool]:
    """Every `section/slug` of the ontology -> rare."""
    import yaml
    from aitu_ocr.pdfs import DATASET

    data = yaml.safe_load((path or DATASET / "ontology.yaml").read_text(encoding="utf-8"))
    return {f"{s}/{k}": bool(v.get("rare")) for s, subs in data["sections"].items() for k, v in subs.items()}


def cmd_ontology(args) -> dict:
    text = compact_ontology()
    out = Path(args.out)
    out.write_text(text, encoding="utf-8")
    return {"file": str(out), "subsections": text.count("\n") - 1, "words": len(text.split())}


# ---------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="lab.prompts.images", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("linea")
    p.add_argument("pdf_id")
    p.add_argument("page", type=int)
    p.add_argument("linea", type=int)
    p.add_argument("out")
    p.add_argument("--space", type=float, default=LINEA_SPACE_PX)
    p.add_argument("--max-width", type=int, default=LINEA_MAX_WIDTH)
    p = sub.add_parser("crop")
    p.add_argument("pdf_id")
    p.add_argument("page", type=int)
    p.add_argument("linea", type=int)
    p.add_argument("compases")
    p.add_argument("out")
    p.add_argument("--space", type=float, default=CROP_SPACE_PX)
    p.add_argument("--margin", type=float, default=1.0)
    p.add_argument("--context")
    p.add_argument("--linea-image", dest="linea_out")
    p.add_argument("--ctx")
    p = sub.add_parser("zoom")
    p.add_argument("image")
    for k in ("x0", "y0", "x1", "y1"):
        p.add_argument(k, type=float)
    p.add_argument("out")
    p.add_argument("--scale", type=float, default=3.0)
    p = sub.add_parser("grid")
    p.add_argument("image")
    p.add_argument("out")
    p.add_argument("--step", type=int, default=100)
    p = sub.add_parser("size")
    p.add_argument("image")
    p = sub.add_parser("extent")
    p.add_argument("image")
    for k in ("x0", "y0", "x1", "y1"):
        p.add_argument(k, type=float)
    p = sub.add_parser("lines")
    p.add_argument("image")
    p.add_argument("--ctx")
    p.add_argument("--x0", type=int)
    p.add_argument("--x1", type=int)
    p = sub.add_parser("ontology")
    p.add_argument("--out", default=str(HERE / "ontology-compact.txt"))
    return ap


COMMANDS = {"linea": cmd_linea, "crop": cmd_crop, "zoom": cmd_zoom, "grid": cmd_grid, "size": cmd_size,
            "lines": cmd_lines, "extent": cmd_extent, "ontology": cmd_ontology}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out = COMMANDS[args.command](args)
    except ToolError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
