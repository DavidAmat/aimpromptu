"""What the LLM gets for one crop (README section 4): the prompt text, the whole crop at 16 px per staff space, and zoomed patches
(one per compás and pentagrama, 40 px per staff space) with every head boxed in red and numbered.

``build(crop, ann_text, boxes, out_dir, variant="v1", doubts=None, ocr=None) -> {"prompt", "images", "ids"}``

``ids`` is {"h1": {"column": c, "pentagrama": "U", "unit": k, "head": j, "line": i}, ...}: `column` the 0-based index among the column
lines only (as `placed_heads` gives it), `line` the 0-based line of the `.ann` text, `unit` and `head` the indices as written. A head
with `=` (again) has no id: it is the same printed head as an earlier one.

CLI (from ``aitu-backend/`` with ``PYTHONPATH=ocr``)::

    python -m lab.granular.checker.inputs --crops crops.txt --out DIR [--variant v1]
    python -m lab.granular.checker.inputs --crops crops.txt --out DIR --truth   # boxes from boxmap on the truth (the default source)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr.annotation import Column, parse, placed_heads

from .boxmap import BOX_DIR, boxmap_of, load_ann, load_ocr

HERE = Path(__file__).resolve().parent
CROP_DIR = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
FULL_PPS = 16.0  # px per staff space of image 1
PATCH_PPS = 40.0  # px per staff space of the patches
MAX_PATCHES = 12
MAX_WIDTH = 1400  # px, a patch as written (scaled, with its white side padding)
SIDE_PAD = 40  # white px left and right of a patch: room for the labels
LABEL_H = 18
GAP = 1  # px between a label and its box
MARGIN_SP = 3.0  # staff spaces above and below the staff lines
RED = (0, 0, 255)
LABEL_COLOR = (0, 0, 130)  # dark red text on a white rectangle
FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_SCALE = 0.5
PAD = 200  # white padding around the crop, so that a box or a label beyond the crop edge can be drawn


def _words_key(key: str) -> str:
    if key in ("0", "", None):
        return "none"
    n, kind = key[:-1], key[-1]
    word = {"b": "flat", "#": "sharp"}.get(kind, kind)
    return f"{n} {word}{'s' if n != '1' else ''}"


def ctx_sentence(ann) -> str:
    clefs = ", ".join(f"{s.name} {s.clef}" for s in ann.staves)
    return f"Clefs at the left edge: {clefs}. Key signature: {_words_key(ann.key)}."


# ---------------------------------------------------------------------------------------------------------------- the listing


def heads_in_order(ann) -> list:
    """The printed heads (no `=` ones) in listing order: columns left to right; in a column the pentagramas in ctx order, the units as
    written, the heads as written (lowest first)."""
    order = {n: i for i, n in enumerate(ann.staff_names)}
    ph = [p for p in placed_heads(ann) if not p.head.again]
    return sorted(ph, key=lambda p: (p.column, order.get(p.staff, 99)))  # stable: units and heads keep their written order


def _unit_text(p) -> str:
    u = p.unit
    s = f"figure: {u.figure}"
    if u.grupo is not None:
        s += f", in beam group {u.grupo}"
    if u.size in ("gr", "gr/"):
        s += ", grace note"
    elif u.size == "sm":
        s += ", small note"
    return s


def _mark_text(m) -> str | None:
    if m.kind == "bar":
        return "-- bar line"
    if m.kind == "clef":
        return f"-- clef {m.staff} {m.value}"
    if m.kind == "key":
        return f"-- key {m.value}"
    if m.kind in ("8va", "8vb", "15ma", "15mb"):
        return f"-- {m.kind} {m.staff} {m.value}"
    return None  # rest and zzend: not notes, not listed


def listing(ann, patch_of: dict | None = None) -> tuple[list[str], dict]:
    """(lines of the listing, ids). `patch_of`: id of a head ("h7") -> number of its image (2..n); default image 1."""
    patch_of = patch_of or {}
    heads = heads_in_order(ann)
    by_col: dict[int, list] = {}
    for p in heads:
        by_col.setdefault(p.column, []).append(p)
    lines: list[str] = []
    ids: dict[str, dict] = {}
    n = 0
    bar = 1
    ci = -1
    for ln in ann.lines:
        if not isinstance(ln, Column):
            t = _mark_text(ln)
            if t:
                lines.append(t)
            if ln.kind == "bar":
                bar += 1
            continue
        ci += 1
        for p in by_col.get(ci, []):
            n += 1
            hid = f"h{n}"
            ids[hid] = {
                "column": p.column,
                "pentagrama": p.staff,
                "unit": p.unit_index,
                "head": p.unit.heads.index(p.head),
                "line": (p.line - 1) if p.line is not None else None,
            }
            lines.append(
                f"{hid}  bar {bar}  {p.staff}  {p.head.name}  sign: {p.head.sign or 'none'}  {_unit_text(p)}  "
                f"dots: {p.unit.dots}  [image {patch_of.get(hid, 1)}]"
            )
    return lines, ids


def doubts_block(doubts: list[dict] | None, ids: dict) -> str:
    if not doubts:
        return ""
    out = ["", "Doubts of a rule checker (they may be false alarms):"]
    for d in doubts:
        if d.get("column") is None:  # a doubt about a whole compás (compas is 0-based)
            where = f"bar {d['compas'] + 1}" if d.get("compas") is not None else "the whole crop"
            out.append(f"- {where}: {d['why']}")
            continue
        names = [h for h, v in ids.items() if v["column"] == d["column"] and v["pentagrama"] == d["pentagrama"]]
        out.append(f"- {', '.join(names) if names else '(no head)'} ({d['pentagrama']}): {d['why']}")
    return "\n".join(out)


def fill_template(template: str, ctx: str, listing_text: str) -> str:
    """The template has JSON braces: only `{ctx}` and `{listing}` are replaced (str.replace, not format)."""
    return template.replace("{ctx}", ctx).replace("{listing}", listing_text)


# ---------------------------------------------------------------------------------------------------------------- the patches


def _line_y(line, x):
    x0, y0, x1, y1 = line
    return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def _compases(bar_xs: list[float], W: float, heads_x: list[float]) -> list[tuple[float, float]]:
    """Compás x ranges cut at the OCR bar xs and the crop edges; ranges that hold no head are dropped."""
    cuts = [0.0] + [b for b in sorted(bar_xs) if 0 < b < W] + [W]
    rng = [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1)]
    return [r for r in rng if any(r[0] <= x < r[1] or (r[1] == W and x == W) for x in heads_x)]


def _split_group(g: tuple[float, float], boxes: list[list[float]], cap: float) -> list[tuple[float, float]]:
    """Split a compás wider than `cap` (crop px) at the widest x gap between head columns near its middle; repeat until the pieces fit."""
    if g[1] - g[0] <= cap:
        return [g]
    inside = sorted((b[0], b[2]) for b in boxes if g[0] <= (b[0] + b[2]) / 2 < g[1])
    merged: list[list[float]] = []
    for a, b in inside:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    gaps = [(merged[k + 1][0] - merged[k][1], (merged[k + 1][0] + merged[k][1]) / 2) for k in range(len(merged) - 1)]
    w = g[1] - g[0]
    near = [t for t in gaps if g[0] + 0.25 * w <= t[1] <= g[0] + 0.75 * w]
    cut = max(near or gaps, key=lambda t: t[0])[1] if gaps else (g[0] + g[1]) / 2
    return _split_group((g[0], cut), boxes, cap) + _split_group((cut, g[1]), boxes, cap)


def _merge_groups(groups: list[tuple[float, float]], staffs_with_heads, max_patches: int, cap: float) -> list[tuple[float, float]]:
    """Merge neighbour pieces (the narrowest pair first, never beyond the width cap) until the patch count fits."""
    groups = list(groups)

    def count(gs):
        return sum(1 for g in gs for s in staffs_with_heads(g))

    while len(groups) > 1 and count(groups) > max_patches:
        ks = [i for i in range(len(groups) - 1) if groups[i + 1][1] - groups[i][0] <= cap]
        if not ks:
            break
        k = min(ks, key=lambda i: groups[i + 1][1] - groups[i][0])
        groups[k : k + 2] = [(groups[k][0], groups[k + 1][1])]
    return groups


def plan_patches(boxes_by_head: list[dict], ocr: dict, max_patches: int = MAX_PATCHES) -> list[dict]:
    """The patches: [{"staff", "x": (x0, x1), "y": (y0, y1), "heads": [indices into boxes_by_head], "sp"}] in image order (compás, then
    staff top to bottom). Pixels of the crop (24 px per staff space). A patch is at most MAX_WIDTH px wide once scaled and padded."""
    W, H = float(ocr["W"]), float(ocr["H"])
    staffs = {s["name"]: s for s in ocr["staffs"]}
    order = [s["name"] for s in ocr["staffs"]]
    items = [(i, b) for i, b in enumerate(boxes_by_head) if b["box"] is not None and b["part"] in staffs]
    cx = {i: (b["box"][0] + b["box"][2]) / 2 for i, b in items}
    bars = [b["x"] for b in ocr.get("bars", [])]
    groups = _compases(bars, W, list(cx.values()))
    sp_ref = min((_line_y(s["lines"][-1], 0.0) - _line_y(s["lines"][0], 0.0)) / 4.0 for s in staffs.values()) if staffs else 24.0
    cap = (MAX_WIDTH - 2 * SIDE_PAD) * sp_ref / PATCH_PPS - 40.0  # crop px of a group: room for the 4 px margins and the widening
    all_boxes = [b["box"] for _, b in items]
    groups = [piece for g in groups for piece in _split_group(g, all_boxes, cap)]

    def staffs_with_heads(g):
        return [s for s in order if any(b["part"] == s and g[0] <= cx[i] < g[1] for i, b in items)]

    groups = _merge_groups(groups, staffs_with_heads, max_patches, cap)
    out = []
    for gi, g in enumerate(groups):
        last = gi == len(groups) - 1
        for s in staffs_with_heads(g):
            idx = [i for i, b in items if b["part"] == s and g[0] <= cx[i] < g[1] + (1 if last else 0)]
            st = staffs[s]
            sp = (_line_y(st["lines"][-1], g[0]) - _line_y(st["lines"][0], g[0])) / 4.0
            ys_top = min(_line_y(st["lines"][0], x) for x in (g[0], g[1]))
            ys_bot = max(_line_y(st["lines"][-1], x) for x in (g[0], g[1]))
            y0, y1 = ys_top - MARGIN_SP * sp, ys_bot + MARGIN_SP * sp
            x0, x1 = g[0] - 4.0, g[1] + 4.0
            for i in idx:
                b = boxes_by_head[i]["box"]
                x0, x1 = min(x0, b[0] - 6), max(x1, b[2] + 6)
                y0, y1 = min(y0, b[1] - 6), max(y1, b[3] + 6)
            out.append({"staff": s, "x": (max(x0, -PAD / 2), min(x1, W + PAD / 2)), "y": (max(y0, -PAD / 2), min(y1, H + PAD / 2)),
                        "heads": idx, "sp": sp})
    return out


def _inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _dist(a, b) -> float:
    """Distance between two rectangles (0 when they touch or overlap)."""
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return float((dx * dx + dy * dy) ** 0.5)


def label_dims(texts: list[str]) -> list[tuple[int, int]]:
    out = []
    for t in texts:
        (tw, _), _ = cv2.getTextSize(t, FONT, FONT_SCALE, 1)
        out.append((tw + 6, LABEL_H))
    return out


def place_labels(rects: list, texts: list[str], gray: np.ndarray, size: tuple[int, int]) -> list[tuple[float, float, int, int, bool]]:
    """The label of each head box (patch pixels). Rule: vertically centred on the box, touching it (gap 1 px) on its right side; when that
    overlaps another box or label (or leaves the image), on its left side at the same y; only when both are blocked, the nearest free
    place, with a leader line (the last field is True). Returns (x, y, w, h, leader)."""
    W, H = size
    dims = label_dims(texts)
    placed: list[tuple[float, float, float, float]] = []
    out = []

    def free(r, k):
        if r[0] < 0 or r[1] < 0 or r[2] > W or r[3] > H:
            return False
        if any(_inter(r, (b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1)) > 0 for j, b in enumerate(rects) if j != k):
            return False
        return not any(_inter(r, p) > 0 for p in placed)

    for k, box in enumerate(rects):
        lw, lh = dims[k]
        cy = (box[1] + box[3]) / 2
        ly = cy - lh / 2
        got = None
        for lx in (box[2] + GAP, box[0] - GAP - lw):  # right, then left
            r = (lx, ly, lx + lw, ly + lh)
            if free(r, k):
                got = (r, False)
                break
        if got is None:  # the nearest free place, with a leader line
            bx, by = (box[0] + box[2]) / 2, cy
            cands = []
            for step in range(1, 9):
                e = step * 8
                for lx, y in (
                    (box[2] + GAP + e, ly), (box[0] - GAP - lw - e, ly), (bx - lw / 2, box[1] - lh - GAP - e), (bx - lw / 2, box[3] + GAP + e),
                    (box[2] + GAP + e, box[1] - lh - e), (box[0] - GAP - lw - e, box[1] - lh - e),
                    (box[2] + GAP + e, box[3] + e), (box[0] - GAP - lw - e, box[3] + e),
                ):
                    r = (lx, y, lx + lw, y + lh)
                    if free(r, k):
                        reg = gray[int(r[1]) : int(r[3]), int(r[0]) : int(r[2])]
                        ink = float((reg < 110).mean()) if reg.size else 0.0
                        cands.append((_dist(r, box) + 30 * ink, r))
            if cands:
                got = (min(cands, key=lambda c: c[0])[1], True)
            else:  # nothing free: the right side, overlapping
                got = ((box[2] + GAP, ly, box[2] + GAP + lw, ly + lh), True)
        r, lead = got
        placed.append(r)
        out.append((r[0], r[1], lw, lh, lead))
    return out


def label_failures(rects: list, labs: list) -> list[int]:
    """Indices of the labels whose nearest box is not their own (the nearest by the distance from the label to the box, ties broken by the
    distance of the centres). Leader-line labels are not counted."""
    bad = []
    for k, (lx, ly, lw, lh, lead) in enumerate(labs):
        if lead:
            continue
        r = (lx, ly, lx + lw, ly + lh)
        c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)

        def key(j):
            b = rects[j]
            return (round(_dist(r, b), 1), abs(c[0] - (b[0] + b[2]) / 2) + abs(c[1] - (b[1] + b[3]) / 2))

        if min(range(len(rects)), key=key) != k:
            bad.append(k)
    return bad


def render_patch(img_pad: np.ndarray, patch: dict, boxes: list[list[float]], texts: list[str]) -> tuple[np.ndarray, list, list]:
    """Cut the patch from the padded crop, scale it to PATCH_PPS, pad SIDE_PAD white px left and right, draw the boxes (2 px, red) and the
    labels. Returns (image, rects, labels) in the pixels of the image."""
    f = PATCH_PPS / patch["sp"]
    x0, x1 = patch["x"]
    y0, y1 = patch["y"]
    cut = img_pad[int(round(y0 + PAD)) : int(round(y1 + PAD)), int(round(x0 + PAD)) : int(round(x1 + PAD))]
    w, h = max(1, int(round(cut.shape[1] * f))), max(1, int(round(cut.shape[0] * f)))
    im = cv2.resize(cut, (w, h), interpolation=cv2.INTER_CUBIC)
    im = cv2.copyMakeBorder(im, 0, 0, SIDE_PAD, SIDE_PAD, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    rects = [[(b[0] - x0) * f + SIDE_PAD, (b[1] - y0) * f, (b[2] - x0) * f + SIDE_PAD, (b[3] - y0) * f] for b in boxes]
    labs = place_labels(rects, texts, gray, (im.shape[1], im.shape[0]))
    for r in rects:
        cv2.rectangle(im, (int(round(r[0])), int(round(r[1]))), (int(round(r[2])), int(round(r[3]))), RED, 2)
    for r, (lx, ly, lw, lh, lead) in zip(rects, labs):
        if lead:  # 1 px leader line from the label to its box
            lc = (lx + lw / 2, ly + lh / 2)
            px = min(max(lc[0], r[0]), r[2])
            py = min(max(lc[1], r[1]), r[3])
            qx = min(max(px, lx), lx + lw)
            qy = min(max(py, ly), ly + lh)
            cv2.line(im, (int(round(qx)), int(round(qy))), (int(round(px)), int(round(py))), RED, 1, cv2.LINE_AA)
    for (lx, ly, lw, lh, lead), t in zip(labs, texts):
        p0, p1 = (int(lx), int(ly)), (int(lx + lw), int(ly + lh))
        cv2.rectangle(im, p0, p1, (255, 255, 255), -1)
        cv2.putText(im, t, (p0[0] + 3, p1[1] - 5), FONT, FONT_SCALE, LABEL_COLOR, 1, cv2.LINE_AA)
    return im, rects, labs


# ---------------------------------------------------------------------------------------------------------------- build


def build(crop: str, ann_text: str, boxes, out_dir, variant: str = "v1", doubts: list[dict] | None = None, ocr: dict | None = None) -> dict:
    """Write prompt.txt, the images, ids.json and images.json into `out_dir`; return {"prompt", "images", "ids"}."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if isinstance(boxes, (str, Path)):
        boxes = json.load(open(boxes))
    ocr = ocr or load_ocr(crop)
    ann = parse(ann_text)
    img = cv2.imread(str(CROP_DIR / f"{crop}.png"), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(CROP_DIR / f"{crop}.png")
    ocr = dict(ocr)
    ocr.setdefault("W", img.shape[1])
    ocr.setdefault("H", img.shape[0])

    # the ids, then the box of each id
    _, ids = listing(ann)
    box_of = {(h["line"], h["part"], h["unit"], h["head"]): h["box"] for h in boxes["heads"]}
    head_rows = []  # parallel to ids
    for hid, v in ids.items():
        head_rows.append({"id": hid, "part": v["pentagrama"], "box": box_of.get((v["line"], v["pentagrama"], v["unit"], v["head"]))})
    patches = plan_patches(head_rows, ocr)

    images: list[str] = []
    full = cv2.resize(img, (int(round(img.shape[1] * FULL_PPS / 24.0)), int(round(img.shape[0] * FULL_PPS / 24.0))), interpolation=cv2.INTER_AREA)
    p = out_dir / "img1.png"
    cv2.imwrite(str(p), full)
    images.append(str(p.resolve()))
    img_pad = cv2.copyMakeBorder(img, PAD, PAD, PAD, PAD, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    patch_of: dict[str, int] = {}
    fails = leaders = 0
    sizes = [full.shape[:2]]
    for k, pt in enumerate(patches):
        rows = [head_rows[i] for i in pt["heads"]]
        im, rects, labs = render_patch(img_pad, pt, [r["box"] for r in rows], [r["id"] for r in rows])
        p = out_dir / f"img{k + 2}.png"
        cv2.imwrite(str(p), im)
        images.append(str(p.resolve()))
        sizes.append(im.shape[:2])
        fails += len(label_failures(rects, labs))
        leaders += sum(1 for lab in labs if lab[4])
        for r in rows:
            patch_of[r["id"]] = k + 2

    lines, ids = listing(ann, patch_of)
    listing_text = "\n".join(lines) + doubts_block(doubts, ids)
    template = (HERE / f"prompt_{variant}.md").read_text()
    prompt = fill_template(template, ctx_sentence(ann), listing_text)
    (out_dir / "prompt.txt").write_text(prompt)
    (out_dir / "ids.json").write_text(json.dumps(ids))
    (out_dir / "images.json").write_text(json.dumps(images))
    return {"prompt": prompt, "images": images, "ids": ids, "sizes": sizes, "label_failures": fails, "leaders": leaders}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--crops", required=True, help="a file with one crop id per line")
    ap.add_argument("--out", required=True)
    ap.add_argument("--variant", default="v1")
    ap.add_argument("--boxes", default=str(BOX_DIR), help="the folder of the <crop>.boxes.json files (made from the truth when missing)")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    crops = [c.strip() for c in open(a.crops) if c.strip()]
    if a.limit:
        crops = crops[: a.limit]
    tot_pix = 0
    for c in crops:
        ann_text = load_ann(c)
        bp = Path(a.boxes) / f"{c}.boxes.json"
        boxes = json.load(open(bp)) if bp.is_file() else boxmap_of(c, ann_text)
        r = build(c, ann_text, boxes, Path(a.out) / c, a.variant)
        pix = sum(h * w for h, w in r["sizes"])
        tot_pix += pix
        print(f"{c}: {len(r['images']) - 1} patches, label failures {r['label_failures']}, leaders {r['leaders']}, sizes {[f'{w}x{h}' for h, w in r['sizes']]}, prompt {len(r['prompt'])} chars, ~{pix / 780:.0f} image tokens")
    print(f"{len(crops)} crops, ~{tot_pix / 780 / max(1, len(crops)):.0f} image tokens per crop")
    return 0


if __name__ == "__main__":
    sys.exit(main())
