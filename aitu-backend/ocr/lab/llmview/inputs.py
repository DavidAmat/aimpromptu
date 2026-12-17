"""The inputs of one crop for the one-image variants of subphase 3.1.3 (B, C, D): one clean crop rescaled to S px per staff space, the OCR's
geometry text with every pixel number scaled the same, the hints as text (no hint image), the given ctx, and the normal head width of the línea.

    B<S>  the `.ann` of v6 (prompt `lab/mixed/prompts/ann_v6_one_image.md`), one image at S px per staff space (B24 = the crop as it is, B16 = two thirds)
    C<S>  the view (the LLM writes no header, no up/dn, counts only where they differ; `view.md`); the e00c reading in the hints is shown as a view
    D<S>  the edit list (`edit.md`): the e00c reading as a numbered view in the prompt, the answer is a list of edits

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llmview.inputs --lists      # writes dev60.txt and val243.txt

`build(cid, variant, inputs_dir, split)` writes `<inputs_dir>/<cid>/clean.png` (RGB: codex refuses some grayscale PNGs) and `prompt.txt` and returns a dict.
No model is called here. The D2 detections are only READ (`<dets_dir>/<cid>.json`; a missing file is an error, the network is never run here).
Geometry numbers: `scale_geo` scales every position by the factor of the image (new width / old width in x, new height / old height in y), the sizes
(staff space, head boxes) by S / 24; the numbers inside the `unsure` texts and the `x=` of the hint text too.
"""

from __future__ import annotations

import csv
import json
import random
import re
import sys
from dataclasses import replace
from pathlib import Path

from PIL import Image

HERE = Path(__file__).parent
ROOT = HERE.parents[1]  # aitu-backend/ocr
PROMPTS = ROOT / "lab" / "mixed" / "prompts"
DATASET = ROOT / "dataset" / "samples"
SPLITS = DATASET / "splits-3.1.csv"
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
LLMVIEW = RUNS / "phase31" / "llmview"
DEV150 = RUNS / "phase31" / "dev150.txt"
DETS_DIR = RUNS / "phase31" / "trials" / "dets-d2"
E00C_ANN = {  # the e00c readings that give the hints, per split
    "dev": RUNS / "phase31-e00c-dev-m31b" / "dev" / "ann",
    "val": RUNS / "e00c-val-w4b-m31" / "val" / "ann",
}
E00C_DEV_SAMPLES = RUNS / "phase31-e00c-dev-m31b" / "dev" / "samples.csv"
SEED = 20261208
CROP_SPACE = 24  # the crops are rendered at 24 px per staff space
VARIANT_RE = re.compile(r"^([BCD])(\d+)$")
PROMPT_FILE = {"B": "ann_v6_one_image.md", "C": "view.md", "D": "edit.md"}
SEP = "=== THIS CROP ===\n"
ANN_MARK = "\n\nOCR annotation (e00c):\n"  # in the hint text of lab.mixed.hints: the reading follows
NO_READING = "(the reader gave no reading)"


class MissingInput(RuntimeError):
    """A file the inputs need is not there (D2 detections of the crop, e00c reading folder)."""


def parse_variant(v: str) -> tuple[str, int]:
    m = VARIANT_RE.match(v)
    if not m or not 4 <= int(m.group(2)) <= 48:
        raise ValueError(f"variant {v!r}: expected B<S>, C<S> or D<S> with S px per staff space (4..48), e.g. B24, B16, C16, D16")
    return m.group(1), int(m.group(2))


# ------------------------------------------------------------------------------------------------ the crop lists


def read_list(path: Path) -> list[str]:
    return [l.strip() for l in Path(path).read_text().splitlines() if l.strip()]


def split_rows() -> dict[str, str]:
    with open(SPLITS, encoding="utf-8", newline="") as f:
        return {r["crop"]: r["split"] for r in csv.DictReader(f)}


_splits: dict[str, str] = {}


def split_of(cid: str) -> str:
    if not _splits:
        _splits.update(split_rows())
    return _splits[cid]


def make_lists(out: Path = LLMVIEW) -> dict:
    """dev60 (40 dev crops where e00c has a critical difference, 20 without; seed 20261208; dev150 only) and val243 (val rows with a truth)."""
    crit: dict[str, int] = {}
    with open(E00C_DEV_SAMPLES, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            crit[r["crop"]] = crit.get(r["crop"], 0) + int(float(r["n_critical"] or 0))
    pool = sorted(read_list(DEV150))
    hard = [c for c in pool if crit.get(c, 0) > 0]
    easy = [c for c in pool if c in crit and crit[c] == 0]
    rng = random.Random(SEED)
    dev60 = rng.sample(hard, 40) + rng.sample(easy, 20)
    val = sorted(c for c, s in split_rows().items() if s == "val" and (DATASET / "ann" / f"{c}.ann").is_file())
    out.mkdir(parents=True, exist_ok=True)
    (out / "dev60.txt").write_text("\n".join(dev60) + "\n")
    (out / "val243.txt").write_text("\n".join(val) + "\n")
    return {"dev150": len(pool), "hard": len(hard), "easy": len(easy), "dev60": len(dev60), "val243": len(val)}


# ------------------------------------------------------------------------------------------------ the scaled geometry


_Y_TEXT = re.compile(r"\by (\d+)\b")


def scale_geo(g, S: float, size: tuple[int, int]):
    """A copy of the `lab.llm.geom.Geo` `g` (1x, crop px) for the image of `size` = (W, H) px at S px per staff space. Positions scale with the image
    (x by W / g.W, y by H / g.H, so they land on the pixels of the resized image), sizes with S / g.sp."""
    from lab.llm import geom

    W, H = size
    fx, fy, f = W / g.W, H / g.H, S / g.sp
    ix = lambda v: v * fx  # noqa: E731
    iy = lambda v: v * fy  # noqa: E731
    pt = lambda p: (p[0] * fx, p[1] * fy)  # noqa: E731
    box = lambda b: (b[0] * fx, b[1] * fy, b[2] * fx, b[3] * fy)  # noqa: E731

    def unsure(rs: list[str]) -> list[str]:  # "y 301 is not on step 9 (y 295)": pixel numbers inside a text
        return [_Y_TEXT.sub(lambda m: f"y {round(int(m.group(1)) * fy)}", r) for r in rs]

    staves = [geom.Staff(s.name, [iy(v) for v in s.yl], [iy(v) for v in s.yr], W) for s in g.staves]
    bars = [{**b, "x": ix(b["x"]), "w": b["w"] * fx, "top": iy(b["top"]), "bot": iy(b["bot"])} for b in g.bars]
    heads = [replace(h, x=ix(h.x), y=iy(h.y), unsure=unsure(h.unsure)) for h in g.heads]
    ledgers = [{**l, "x0": ix(l["x0"]), "x1": ix(l["x1"]), "y0": iy(l["y0"]), "y1": iy(l["y1"])} for l in g.ledgers]
    stems = [{**t, "x": ix(t["x"]), "tx": ix(t["tx"]), "ty": iy(t["ty"]), "base": iy(t["base"]), "unsure": unsure(t["unsure"])} for t in g.stems]
    beams = []
    for b in g.beams:
        if b["x1"] is None:
            beams.append({**b, "unsure": unsure(b["unsure"])})
            continue
        x1, y1, x2, y2 = ix(b["x1"]), iy(b["y1"]), ix(b["x2"]), iy(b["y2"])
        beams.append({**b, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "slope": (y2 - y1) / (x2 - x1) if x2 > x1 else 0.0, "unsure": unsure(b["unsure"]),
                      "poly": None if b.get("poly") is None else b["poly"] * [fx, fy]})
    signs = [{**s, "c": pt(s["c"]), "box": box(s["box"]), "unsure": unsure(s["unsure"])} for s in g.signs]
    dots = [{**d, "c": pt(d["c"])} for d in g.dots]
    digits = [{**d, "c": pt(d["c"]), "box": box(d["box"])} for d in g.digits]
    clutter = [{**c, "box": box(c["box"])} for c in g.clutter]
    return geom.Geo(g.cid, W, H, float(S), staves, bars, heads, ledgers, stems, beams, signs, dots, digits, clutter)


def geometry_text_scaled(g, S: int, size: tuple[int, int]) -> str:
    """The geometry text of `g` for the image of `size`. S = the crop's own scale gives exactly `lab.llm.geom.render(g)` (the text of v6)."""
    from lab.llm import geom

    if S == g.sp and size == (g.W, g.H):
        return geom.render(g)
    txt = geom.render(scale_geo(g, S, size))
    old = f"in pixels of the CLEAN CROP at 1x ({size[0]} wide"
    assert old in txt, "geom.render changed its first line"
    return txt.replace(old, f"in pixels of the image ({size[0]} wide", 1)


def scale_phrase(S: int, sp: float = CROP_SPACE) -> str:
    if S == sp:
        return "the CLEAN CROP (image 1) at 1x scale"
    return f"the image (image 1), in which a staff space is {S} px"


_X_TEXT = re.compile(r"\bx=(\d+)\b")


def scale_hint_x(text: str, fx: float) -> str:
    """`at x=254 of the crop` in the hint text: pixels of the 1x crop -> pixels of the image."""
    return text if fx == 1 else _X_TEXT.sub(lambda m: f"x={round(int(m.group(1)) * fx)}", text)


# ------------------------------------------------------------------------------------------------ the head width of the línea


_nw: dict = {}


def normal_head_width(row: dict) -> float | None:
    """The normal notehead width of the línea of the crop in STAFF SPACES (`lab.ocrs._size`: the median of the larger population of the measured heads
    of the system, on the page drawn again; the same number the size rule of e00c uses), or None when the system has too few measurable heads or the
    crop has no finding. CPU only (draws one PDF page, kept for the next crop of the page)."""
    from lab.mixed import hints as H
    from lab.ocrs import _size

    key = (row["pdf"], row["page"], row["linea"])
    if key not in _nw:
        record, region, _ = H.findings(row)
        if region is None:
            _nw[key] = None
        else:
            _meas, _units, pool, _pool_whole = _size._system_measures(record, row["pdf"], row["page"], region["system"])
            _nw[key] = _size.normal_width(pool)
    return _nw[key]


def width_line(row: dict, S: int) -> str | None:
    nw = normal_head_width(row)
    if nw is None:
        return None
    return (f"normal notehead width on this línea: {round(nw * S)} px at this image's scale "
            f"(small heads {_size_small():g} of it or less)")


def _size_small() -> float:
    from lab.ocrs import _size

    return _size.SMALL_AT


# ------------------------------------------------------------------------------------------------ prompt


def prompt_parts(kind: str) -> tuple[str, str]:
    """(the static text before the crop, the geometry intro after it) of the prompt file of the variant kind."""
    t = (PROMPTS / PROMPT_FILE[kind]).read_text()
    assert SEP in t, f"{PROMPT_FILE[kind]}: no {SEP.strip()} line"
    head, tail = t.split(SEP, 1)
    return head.rstrip("\n") + "\n", tail


def split_hint(hint_text: str) -> tuple[str, str]:
    """(the hint lines, the e00c reading) of the hint text of `lab.mixed.hints.hint`."""
    if ANN_MARK in hint_text:
        a, b = hint_text.split(ANN_MARK, 1)
        return a, b.rstrip("\n") + "\n"
    return hint_text, ""


def hint_lines(hint_text: str, fx: float) -> str:
    """The hint lines without the sentences about the hint image (v7's wording), pixels scaled."""
    from lab.llm import trials as T

    head, _ = split_hint(hint_text)
    if head.startswith("No finding"):
        return head.rstrip("\n") + "\n"
    body = head.split("\n\n", 1)[1] if "\n\n" in head else head
    intro = T.HINT_NO_IMAGE
    if fx != 1:
        assert "in pixels of the clean crop" in intro
        intro = intro.replace("in pixels of the clean crop", "in pixels of the image (the same numbers as in the geometry)")
    return intro + scale_hint_x(body, fx).rstrip("\n") + "\n"


def make_prompt(kind: str, S: int, row: dict, hints: str, reading: str, base: str | None, width: str | None, geo_text: str, errors: str | None = None) -> str:
    """The prompt text. `hints`: hint lines; `reading`: the e00c reading as the variant shows it (the `.ann` for B, the view for C, ignored for D);
    `base`: the numbered base reading (D); `width`: the head width line or None."""
    head, geo_intro = prompt_parts(kind)
    what = "the CLEAN CROP (the print to read)" + ("" if S == CROP_SPACE else f", scaled down so that a staff space is {S} px (the crop as rendered has {CROP_SPACE})")
    ctx = row["ctx"]
    if kind == "B":
        ctx_line = f"Context line (copy it as line 2): {ctx}\n"
    else:
        ctx_line = f"Context line (given: the clef and the key signature in force at the left edge of the crop; code adds it, do not write it): {ctx}\n"
    out = [head, "\n## This crop\n", ctx_line, "Image attached:\n", f"- Image 1: {what}\n"]
    if width:
        out.append(width + "\n")
    out.append("\n### Hints (text)\n" + hints)
    if kind == "B":
        out.append("\nOCR annotation (e00c):\n" + reading)
    elif kind == "C":
        out.append("\nOCR reading (e00c), written in the format of the view (no header):\n" + reading)
    else:
        out.append("\n### BASE READING (numbered; your edits refer to these numbers)\n" + base)
    out.append("\n" + geo_intro.replace("{{scale_phrase}}", scale_phrase(S)).rstrip("\n") + "\n\n" + geo_text)
    if errors:
        out.append("\n## Common errors of the readers (check your answer against them)\n" + errors.strip("\n") + "\n")
    return "".join(out)


# ------------------------------------------------------------------------------------------------ one crop


def read_dets(cid: str, dets_dir: Path = DETS_DIR) -> dict:
    p = Path(dets_dir) / f"{cid}.json"
    if not p.is_file():
        raise MissingInput(f"{cid}: no D2 detections at {p}")
    return json.loads(p.read_text())


def e00c_text(cid: str, split: str, ann_dir: Path | None = None) -> str:
    """The e00c reading of the crop (`.ann` text) or NO_READING when there is none or it does not parse (as `lab.llm.trials.ann_text_of`)."""
    from lab.llm import trials as T

    d = Path(ann_dir) if ann_dir else E00C_ANN[split]
    if not d.is_dir():
        raise MissingInput(f"no e00c reading folder {d}")
    return T.ann_text_of(cid, d)


def clean_image(row: dict, S: int, dst: Path) -> tuple[int, int]:
    """The clean crop rescaled to S px per staff space (Lanczos), saved as RGB PNG; returns its size."""
    from lab.llm import trials as T

    with Image.open(T.IMAGES / row["image"]) as im:
        im = im.convert("RGB")
        f = S / float(row.get("px_per_space") or CROP_SPACE)
        if f != 1:
            im = im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst)
        return im.size


def view_modules(need: bool):
    """(to_view, number) of the view/edits modules written by another agent; None, None when they are missing and `need` is False."""
    try:
        from lab.llmview.edits import number
        from lab.llmview.view import to_view
    except ImportError:
        if need:
            raise
        return None, None
    return to_view, number


def build(cid: str, variant: str, inputs: Path, split: str | None = None, ann_dir: Path | None = None, dets_dir: Path | None = None,
          errors: str | None = None, need_views: bool = True, with_width: bool = True) -> dict:
    """The inputs of crop `cid` for `variant`; writes `<inputs>/<cid>/clean.png` and `prompt.txt`. Returns row, image, size, prompt, geo_text, hint_text,
    width_line (None when not available), e00c (the `.ann` text), base (D: the numbered view), geo (the 1x `Geo`, for `from_view`), bar_kinds."""
    from lab.llm import geom, trials as T

    kind, S = parse_variant(variant)
    split = split or split_of(cid)
    row = T.crop_row(cid)
    d = Path(inputs) / cid
    d.mkdir(parents=True, exist_ok=True)
    ann = e00c_text(cid, split, ann_dir)
    dets = read_dets(cid, dets_dir or DETS_DIR)
    size = clean_image(row, S, d / "clean.png")
    g = geom.build(row, ann, dets)
    geo_text = geometry_text_scaled(g, S, size)
    from lab.mixed import hints as H

    _img, hint_text = H.hint(row, ann)
    fx = size[0] / g.W
    hints = hint_lines(hint_text, fx)
    to_view, number = view_modules(need_views and kind in "CD")
    reading, base = ann, None
    if kind in "CD":
        have = ann != NO_READING
        if to_view is None:  # dry run before view.py exists: the `.ann` stands in, the manifest says so
            reading = ann
            base = "(view.py missing)"
        else:
            reading = to_view(ann) if have else NO_READING
            if kind == "D":
                base = number(reading) if have else NO_READING
    if kind == "D" and base == NO_READING:
        base = "(the reader gave no reading: the base is empty; write `0 + <line>` for every line of your reading)\n"
    width = width_line(row, S) if with_width else None
    prompt = make_prompt(kind, S, row, hints, reading, base, width, geo_text, errors)
    (d / "prompt.txt").write_text(prompt)
    (d / "geometry.txt").write_text(geo_text)
    bar_kinds = [b["kind"] for b in g.bars if b["id"] != "B0"]
    return {"cid": cid, "row": row, "variant": variant, "kind": kind, "S": S, "split": split, "image": d / "clean.png", "size": size, "prompt": prompt,
            "geo_text": geo_text, "hint_text": hint_text, "width_line": width, "e00c": ann, "base": base, "geo": g, "bar_kinds": bar_kinds,
            "views_missing": need_views is False and kind in "CD" and to_view is None}


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lists", action="store_true", help=f"write dev60.txt and val243.txt under {LLMVIEW}")
    a = ap.parse_args(argv)
    if a.lists:
        print(json.dumps(make_lists()))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
