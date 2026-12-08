"""The five small trials of plan task 3.1.2.3: the mixed reader (a vision LLM that writes the `.ann` of a crop from the crop, a hint image, the línea
image and a hint text) called five ways on the same 20 dev crops.

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.trials --variant v1 --out /mnt/ssd2/aimpromptu/ocr/runs/phase31/trials/v1 --budget 22
    ... --dry-run     builds every prompt and image under <out>/_inputs/ and makes NO call
    ... --pick        writes lab/llm/trials/crops20.txt (the rule is `pick_crops`) and exits

Variants (all `gpt-6.2-sol` effort low except v4):
  v1  today's prompt (try 2 of `lab/mixed/prompt.md`, adapted only where it speaks of tools and files) + the e00c hint image and hint text
  v2  v1 with everything outside the compases of the crop washed out in light grey, in the clean crop and in the hint image
  v3  v1 with the clean crop replaced by one 2x tile per pentagrama (cut halfway between the pentagramas, >= 2 staff spaces of margin)
  v4  v1 with `gpt-6.1-terra`
  v5  v1, four crops in one call (12 images), the answer is four blocks opened by `=== <crop id>`
  v6  v1 + the geometry text (`lab.llm.geom`: staff lines, bar lines, heads, ledger lines, stems, beams, signs, dots, digits as pixel coordinates)
  v7  v6 without the hint image: clean crop + línea image + hint text + geometry text (less visual load)
  v8  v3 + the geometry text (tiles in place of the clean crop; the text says how crop pixels map onto the tiles)

Every answer is checked with the parser + validator (`lab.mixed.run.problems`); a crop whose answer fails gets ONE repair call (the same images, its
answer and the errors; v5: a single-crop call). Answers: `<out>/<crop>.ann`; the first answers: `<out>/_first/`; calls: `<out>/calls.jsonl` (tags
`<variant>:<crop>`, `<variant>:<crop>:repair`, v5 `v5:<id>+<id>+<id>+<id>`).

What the crop image is (measured, see `geometry`): the crop is the compases of `compases` plus one staff space (px_per_space = 24 px) on every side;
`box` is in pixels of the page render at `dpi` and `box_pt` in the PDF points of the segmenter's JSON (`dataset/segments/<pdf>/pNNNN.json`), the
image is `box` cut out (px / pt = dpi / 72 = image width / box_pt width). The segmenter gives per compás the box and the bar line glyph (x0, x1),
per línea the `ink` box and the pentagramas (`y_left` / `y_right`: the five lines at the left and right end of the page, the scan is a little skewed).
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
ROOT = HERE.parents[1]  # aitu-backend/ocr
DATASET = ROOT / "dataset" / "samples"
SPLITS = DATASET / "splits-3.1.csv"
SEGMENTS = ROOT / "dataset" / "segments"
CROPS20 = HERE / "trials" / "crops20.txt"
IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
E00C_DEV = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31-e00c-dev-m31b/dev/ann")  # e00c on dev after the ctx fixes of 3.1.1 (9 dev crops); hints
TRIALS = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials")
PROMPT_MD = ROOT / "lab" / "mixed" / "prompt.md"
SEED = 20261207
N_CROPS = 20
VARIANTS = ("v1", "v2", "v3", "v4", "v5", "v6", "v7", "v8")
SOL, TERRA, EFFORT = "gpt-6.2-sol", "gpt-6.1-terra", "low"
PER_CALL = 4  # v5
SCALE = 2
GREY = (225, 225, 225)  # the wash colour and its weight: white -> 233, black ink -> 162 (still faintly visible)
GREY_ALPHA = 0.72
LIMIT_PERCENT = 80  # stop when the 5-hour or the weekly window of the plan is at this percent
BACKEND = "codex"  # "codex" (lab.llm.codex_vision) or "opencode" (lab.llm.opencode_vision, OpenCode Go); set by --backend
JOBS = 3  # --jobs: calls at once (1 = sequential)
MODEL_OVERRIDE: str | None = None  # --model: the model of every call (needed by the opencode backend when not its default)


# ------------------------------------------------------------------------------------------------ the 20 crops


def dev_crops_with_truth() -> list[str]:
    """Dev crops (splits-3.1.csv) that have a crop row, a truth `.ann` and at least one sample, sorted by id."""
    dev = [r["crop"] for r in csv.DictReader(open(SPLITS, encoding="utf-8")) if r["split"] == "dev"]
    rows = {json.loads(l)["id"] for l in open(DATASET / "crops.jsonl", encoding="utf-8") if l.strip()}
    sampled = {json.loads(l)["crop"] for l in open(DATASET / "samples.jsonl", encoding="utf-8") if l.strip()}
    return sorted(c for c in dev if c in rows and c in sampled and (DATASET / "ann" / f"{c}.ann").is_file())


E00C_DEV_SAMPLES = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31-e00c-dev-m31/dev/samples.csv")
N_HARD = 12  # crops where e00c (the hints) has a critical difference; the other 8 have none


def pick_crops() -> list[str]:
    """THE RULE: the dev crops with a truth and samples, sorted by id, split by whether e00c (run ``phase31-e00c-dev-m31``) has a critical
    difference on the crop; ``random.Random(20261207)`` samples 12 of the hard ones, then 8 of the others; the list keeps that order.
    (A plain random 20 held only 7 hard crops of 20, against 73 of 150 on dev: too few to tell the variants apart.)"""
    import csv

    crit: dict[str, int] = {}
    with open(E00C_DEV_SAMPLES, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            crit[r["crop"]] = crit.get(r["crop"], 0) + int(r["n_critical"] or 0)
    pool = dev_crops_with_truth()
    hard = [c for c in pool if crit.get(c, 0) > 0]
    easy = [c for c in pool if crit.get(c, 0) == 0]
    rng = random.Random(SEED)
    return rng.sample(hard, N_HARD) + rng.sample(easy, N_CROPS - N_HARD)


def read_crops(path: Path = CROPS20) -> list[str]:
    return [l.strip() for l in path.read_text().splitlines() if l.strip()]


_rows: dict[str, dict] = {}


def crop_row(cid: str) -> dict:
    if not _rows:
        for l in open(DATASET / "crops.jsonl", encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                _rows[r["id"]] = r
    return _rows[cid]


# ------------------------------------------------------------------------------------------------ geometry, grey, tiles


class GeometryError(ValueError):
    pass


@dataclass
class Geometry:
    size: tuple[int, int]  # (W, H) of the clean crop
    keep: tuple[float, float, float, float]  # x0, y0, x1, y1 in crop px: the compases of the crop (bar line glyphs included) and the ink of the línea
    staves: list[tuple[float, float]]  # (top line, bottom line) in crop px at the left and right edge of the crop: the extreme values
    space: float  # a staff space in crop px


def geometry(row: dict, size: tuple[int, int] | None = None) -> Geometry:
    """Where the compases and the pentagramas of the crop are, in pixels of the clean crop (see the module doc)."""
    if size is None:
        with Image.open(IMAGES / row["image"]) as im:
            size = im.size
    W, H = size
    seg = json.loads((SEGMENTS / row["pdf_id"] / f"p{row['page']:04d}.json").read_text())
    linea = next((l for l in seg["lineas"] if l["index"] == row["linea"]), None)
    if linea is None:
        raise GeometryError(f"{row['id']}: no línea {row['linea']} in the segments")
    comps = [c for c in linea["compases"] if c["index"] in row["compases"]]
    if len(comps) != len(row["compases"]):
        raise GeometryError(f"{row['id']}: compases {row['compases']} not all in the segments")
    bx0, by0, bx1, by1 = row["box_pt"]
    sx, sy = W / (bx1 - bx0), H / (by1 - by0)
    if abs(sx / sy - 1) > 0.02:
        raise GeometryError(f"{row['id']}: scale x {sx:.3f} != scale y {sy:.3f}")
    space = row["px_per_space"]
    # a bar line the segmenter did not find (kind "none", the end of a línea without bar line) has only `x`
    x0 = (min(c["left"].get("x0", c["left"]["x"]) for c in comps) - bx0) * sx
    x1 = (max(c["right"].get("x1", c["right"]["x"]) for c in comps) - bx0) * sx
    y0, y1 = (linea["ink"][1] - by0) * sy, (linea["ink"][3] - by0) * sy
    # the crop is the compases plus about one staff space: anything else means the segments are of another version than the crop
    if not (0.3 * space < x0 < 1.7 * space and 0.3 * space < W - x1 < 1.7 * space):
        raise GeometryError(f"{row['id']}: compases at x {x0:.0f}..{x1:.0f} of a crop {W} wide do not fit one staff space of margin")
    staves = []
    for p in linea["pentagramas"]:
        xl, xr = p["x"]
        tops, bots = [], []
        for xp in (bx0, bx1):  # the line is slanted: its y at the left and at the right edge of the crop
            t = min(max((xp - xl) / (xr - xl), 0.0), 1.0)
            tops.append(p["y_left"][0] + (p["y_right"][0] - p["y_left"][0]) * t)
            bots.append(p["y_left"][4] + (p["y_right"][4] - p["y_left"][4]) * t)
        staves.append(((min(tops) - by0) * sy, (max(bots) - by0) * sy))
    return Geometry((W, H), (max(x0, 0.0), max(y0, 0.0), min(x1, W), min(y1, H)), staves, space)


def grey_outside(img: Image.Image, keep: tuple[float, float, float, float], scale: float = 1.0) -> Image.Image:
    """The image with everything outside the rectangle `keep` (crop px, times `scale`) blended with light grey; the print stays faintly visible."""
    img = img.convert("RGB")
    x0, y0, x1, y1 = (round(v * scale) for v in keep)
    wash = Image.new("RGB", img.size, GREY)
    washed = Image.blend(img, wash, GREY_ALPHA)
    mask = Image.new("L", img.size, 255)  # 255 = washed
    ImageDraw.Draw(mask).rectangle([x0, y0, x1 - 1, y1 - 1], fill=0)
    return Image.composite(washed, img, mask)


def tile_bounds(geo: Geometry) -> list[tuple[int, int]]:
    """Rows (top, bottom) of one tile per pentagrama: cut halfway between two pentagramas, but never less than 2 staff spaces beyond a staff's lines;
    the first tile starts at the top of the crop and the last ends at its bottom (ledger line notes are inside)."""
    H = geo.size[1]
    st = geo.staves
    out = []
    for i, (top, bot) in enumerate(st):
        lo = 0.0 if i == 0 else min((st[i - 1][1] + top) / 2, top - 2 * geo.space)
        hi = float(H) if i == len(st) - 1 else max((bot + st[i + 1][0]) / 2, bot + 2 * geo.space)
        out.append((max(0, int(lo)), min(H, int(round(hi)))))
    return out


def tiles(img: Image.Image, geo: Geometry, scale: int = SCALE) -> list[Image.Image]:
    img = img.convert("RGB")
    W = img.size[0]
    return [img.crop((0, a, W, b)).resize((W * scale, (b - a) * scale), Image.LANCZOS) for a, b in tile_bounds(geo)]


# ------------------------------------------------------------------------------------------------ prompt


OLD_INTRO = (
    "Do not run shell or Python and do not measure pixels: open the images with your image read tool and read them with your own eyes. Then write the\n"
    "final annotation to the output file named at the end, with your file write tool, and nothing else."
)
NEW_INTRO = (
    "Do not run shell or Python and do not measure pixels: read the attached images with your own eyes. Then answer with the final annotation and\n"
    "nothing else."
)
OLD_OUT = "Write only the annotation text (no explanations, no code fences) to the output file. If you cannot read the crop, write just the first two lines."
NEW_OUT = "Answer with only the annotation text (no explanations, no code fences) as your final message. If you cannot read the crop, answer with just the first two lines."
NO_READING = "(the reader gave no reading)"

GREY_LINE = (
    "In the CLEAN CROP and the HINT IMAGE everything outside the compases of this crop is washed out in light grey (the print is still faintly visible "
    "there). The grey area is outside the crop: it holds no notes to write (it is the neighbour compás, the margin, other systems); write only what is "
    "in the area that is not grey.\n"
)


GEOM_INTRO = (
    "\n### Geometry (text, from the OCR)\n"
    "Below is what the programmatic OCR found in this crop, as numbers: positions in pixels of the CLEAN CROP (image 1) at 1x scale, origin at the top left, "
    "x to the right, y downward, with the staff space given once. It comes from detectors and CAN BE WRONG or incomplete; an object marked `unsure` is one "
    "where two detectors disagree; a head `e<k>` was found by only one of them. Use it to check what you read in the image, not instead of it: the "
    "staff `step` of a head (0 = top line, 1 = the space below it, 2 = second line, ... 8 = bottom line, negative above the staff, 9 and more below) tells which line "
    "or space it sits on; the ledger lines, the stems (x, top and bottom y, side), the beams (end points, slope, number of beams at each stem), the signs "
    "(box and the head they belong to), the puntillos and the staff-line y at both edges let you test your reading against the geometry (a beam that "
    "falls to the right has its right end lower; a head with a ledger line count is outside the staff; a sign belongs to the head just right of it). "
    "The ids (h, b, s, B) are those of the hint text. Write only what is in the print; the listing is no list of notes to copy.\n\n"
)
GEOM_CLEAN = "positions in pixels of the CLEAN CROP (image 1) at 1x scale"
GEOM_TILES = ("positions in pixels of the clean crop at 1x scale (the tiles show it at 2x: a point (x, y) of the crop is at (2x, 2(y - top)) "
              "on the tile whose crop rows hold y, with top = the first of those rows: ")
assert GEOM_CLEAN in GEOM_INTRO
HINT_NO_IMAGE = ("OCR HINTS (from the reader e00c; it can be wrong). There is no hint image for this crop: the ids h<k> (heads), b<k> (beam groups), s<k> (signs), "
                 "B<k> (bar lines) are the same as in the GEOMETRY listing below; x of the crop is in pixels of the clean crop.\n\n")


def geometry_block(row: dict) -> str:
    from lab.llm import geom

    return GEOM_INTRO + geom.geometry_text(row)


def base_prompt() -> str:
    """Try 2's prompt (`lab/mixed/prompt.md`) with only the two places that speak of tools and files changed."""
    t = PROMPT_MD.read_text()
    assert OLD_INTRO in t and OLD_OUT in t, "lab/mixed/prompt.md changed: adapt OLD_INTRO / OLD_OUT"
    return t.replace(OLD_INTRO, NEW_INTRO).replace(OLD_OUT, NEW_OUT)


def ann_text_of(cid: str, ann_dir: Path) -> str:
    p = ann_dir / f"{cid}.ann"
    if not p.is_file():
        return NO_READING
    text = p.read_text()
    try:  # a reading that does not parse (e00c once wrote the octave -1) gives no hints, like a missing one
        from aitu_ocr.annotation import parse

        parse(text)
    except Exception:
        return NO_READING
    return text


def crop_block(row: dict, names: list[str], hint_text: str, variant: str, first_image: int = 1, label: str = "") -> str:
    """The `## This crop` part: the context line, the images in order (numbered from `first_image`), the hint text."""
    n = first_image
    lines = [f"\n## This crop{label}\n", f"Context line (copy it as line 2): {row['ctx']}\n", "Images attached, in this order:\n"]
    for kind in names:
        if kind == "clean":
            what = "the CLEAN CROP (the print to read)"
        elif kind.startswith("tile"):
            k = int(kind[4:])
            what = (f"the CLEAN CROP, tile {k} of {sum(1 for x in names if x.startswith('tile'))}: the {('upper', 'middle', 'lower')[k - 1] if k <= 3 else k}"
                    " pentagrama of the crop with its surroundings, at 2x scale (the whole crop is the tiles in order from top to bottom; "
                    "the hint text gives x in pixels of the crop at 1x, so double it here)")
        elif kind == "hint":
            what = "the HINT IMAGE (the same crop at 2x scale with the reader's findings drawn on it; the drawing is light, the print is under it)"
        elif kind == "linea":
            what = "the LINEA IMAGE (the whole system the crop is cut from, to see the clefs and the key signature at its left end)"
        else:
            raise ValueError(kind)
        lines.append(f"- Image {n}: {what}\n")
        n += 1
    if variant == "v2":
        lines.append("\n" + GREY_LINE)
    lines.append("\n### Hints (text)\n" + hint_text + "\n")
    return "".join(lines)


# ------------------------------------------------------------------------------------------------ the inputs of one crop


def _rgb_copy(src: Path, dst: Path) -> Path:
    """Codex logs 'unable to process image' on grayscale PNGs: every attached image is a PNG in RGB (our crops are mode L)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im.convert("RGB").save(dst)
    return dst


def build_crop(cid: str, variant: str, inputs: Path, ann_dir: Path | None = None) -> dict:
    """The images of crop `cid` for `variant` written under `inputs/<cid>/`; returns {"row", "names", "images", "hint_text"}."""
    ann_dir = ann_dir or E00C_DEV
    if variant in ("v2", "v3", "v8"):  # a crop whose compases do not fit the geometry gets the plain v1 inputs (v8: v6's; 1 of 150 dev crops)
        try:
            geometry(crop_row(cid), Image.open(IMAGES / crop_row(cid)["image"]).size)
        except GeometryError as e:
            alt = "v6" if variant == "v8" else "v1"
            print(f"{variant}: {e}; {alt} inputs for this crop", flush=True)
            return build_crop(cid, alt, inputs, ann_dir)
    from lab.mixed import hints as H

    row = crop_row(cid)
    d = inputs / cid
    d.mkdir(parents=True, exist_ok=True)
    clean_src = IMAGES / row["image"]
    with Image.open(clean_src) as im:
        clean = im.convert("RGB")
    hint_im, hint_text = H.hint(row, ann_text_of(cid, ann_dir))
    hint_im = hint_im.convert("RGB")
    if variant == "v7":  # no hint image: the first paragraph of the hint text (colours, numbers on the image) goes
        hint_text = HINT_NO_IMAGE + hint_text.split("\n\n", 1)[1] if "\n\n" in hint_text else hint_text
    linea = _rgb_copy(IMAGES / row["linea_image"], d / "linea.png")
    paths: dict[str, Path] = {"linea": linea}
    if variant == "v2":
        geo = geometry(row, clean.size)
        clean = grey_outside(clean, geo.keep)
        hint_im = grey_outside(hint_im, geo.keep, SCALE)
    if variant != "v7":
        paths["hint"] = d / "hint.png"
        hint_im.save(paths["hint"])
    tile_rows = None
    if variant in ("v3", "v8"):
        geo = geometry(row, clean.size)
        if variant == "v8":
            tile_rows = tile_bounds(geo)
        names = []
        for k, t in enumerate(tiles(clean, geo), 1):
            paths[f"tile{k}"] = d / f"tile{k}.png"
            t.save(paths[f"tile{k}"])
            names.append(f"tile{k}")
        names += ["hint", "linea"]
    else:
        paths["clean"] = d / "clean.png"
        clean.save(paths["clean"])
        names = ["clean", "linea"] if variant == "v7" else ["clean", "hint", "linea"]
    c = {"row": row, "names": names, "images": [paths[n] for n in names], "hint_text": hint_text}
    if tile_rows is not None:
        c["tile_rows"] = tile_rows
    return c


def single_prompt(c: dict, variant: str) -> str:
    p = base_prompt() + crop_block(c["row"], c["names"], c["hint_text"], variant)
    if variant in ("v6", "v7"):
        p += geometry_block(c["row"])
    if variant == "v8":
        p += geometry_block(c["row"])
        if "tile_rows" in c:  # tiles in place of the clean crop: say how crop pixels map onto them
            p = p.replace(GEOM_CLEAN, GEOM_TILES + "; ".join(f"tile {k}: crop rows {a}-{b}" for k, (a, b) in enumerate(c["tile_rows"], 1)) + ")")
    return p


def repair_prompt(prompt: str, errors: list[str], previous: str) -> str:
    """As `lab/mixed/run.py`: the same prompt, the checker's errors and the previous answer; the answer is the final message."""
    prev = previous if previous.strip() else "(no annotation was returned)"
    return (prompt + "\n## Repair\nYour previous answer (below) is not a valid annotation. Errors found by the checker:\n" + "\n".join(errors[:20])
            + "\n\nYour previous answer:\n" + prev
            + "\n\nLook at the images again and answer with the corrected FULL annotation (same rules, same output: only the annotation text).\n")


def multi_prompt(cs: list[dict]) -> str:
    """v5: four crops in one call: the shared prompt, one block per crop with its images numbered, and the answer format."""
    parts = [base_prompt(), f"\n## This call has {len(cs)} crops\nEach crop below has its own images (attached in the order of the list, 3 per crop) and its own hints. "
             "Read every crop separately: nothing of one crop belongs in the annotation of another.\n"]
    n = 1
    for k, c in enumerate(cs, 1):
        parts.append(crop_block(c["row"], c["names"], c["hint_text"], "v5", first_image=n, label=f" ({k} of {len(cs)}): {c['row']['id']}"))
        n += len(c["names"])
    ids = "\n".join(f"=== {c['row']['id']}" for c in cs)
    parts.append(
        "\n## Output of this call\nAnswer with the annotations of all the crops, in this order, each one opened by a line `=== <crop id>` and then the "
        "annotation text of that crop (it starts with `ann 1`), nothing else (no explanations, no code fences). The opening lines are:\n" + ids + "\n"
    )
    return "".join(parts)


# ------------------------------------------------------------------------------------------------ answers


def clean_answer(text: str) -> str:
    """The annotation text of a final message: code fences and blank edges removed."""
    lines = [l for l in text.strip().splitlines() if not l.strip().startswith("```")]
    return "\n".join(lines).strip() + ("\n" if lines else "")


HEADER = re.compile(r"^\W*={3,}\s*(.*?)\s*=*\W*$")


def split_blocks(text: str, ids: list[str]) -> dict[str, str]:
    """v5: the blocks of an answer, by the opening lines `=== <crop id>`. A crop with no block is left out; extra text before the first header is
    ignored; the header may carry backticks or stars around the id."""
    out: dict[str, list[str]] = {}
    cur = None
    for line in text.splitlines():
        m = HEADER.match(line) if line.lstrip("`* ").startswith("===") else None
        if m:
            name = m.group(1).strip("`* ")
            cur = name if name in ids else next((i for i in ids if i in name or (len(name) > 12 and name in i)), None)
            if cur is not None:
                out[cur] = []
            continue
        if cur is not None:
            out[cur].append(line)
    return {k: clean_answer("\n".join(v)) for k, v in out.items() if "\n".join(v).strip()}


def problems(text: str) -> list[str]:
    from lab.mixed.run import problems as p

    return p(text) if text.strip() else ["error parse: empty"]


# ------------------------------------------------------------------------------------------------ the run


def backend_module():
    """The module that makes the calls: `codex_vision` (default) or `opencode_vision`. Both have call, run_many, usage_meter, image_info."""
    if BACKEND == "opencode":
        from lab.llm import opencode_vision as m
    else:
        from lab.llm import codex_vision as m
    return m


def job_model(variant: str) -> tuple[str, str]:
    """(model, effort) of the calls of a variant. Codex: as the docstring says. OpenCode: one model for every variant (--model or its default), no effort."""
    if BACKEND == "opencode":
        if variant == "v4":
            raise ValueError("v4 compares two Codex models: it has no meaning on the opencode backend (run v1 with another --model)")
        from lab.llm.opencode_vision import EFFORT as OC_EFFORT, MODEL as OC_MODEL

        return MODEL_OVERRIDE or OC_MODEL, OC_EFFORT
    return MODEL_OVERRIDE or (TERRA if variant == "v4" else SOL), EFFORT


def make_jobs(variant: str, cids: list[str], out: Path, inputs: Path) -> tuple[list[dict], list[dict]]:
    """(jobs for run_many, their descriptions: crops, prompt, images). Writes the images and prompts under `inputs`."""
    model, effort = job_model(variant)
    built = {cid: build_crop(cid, variant, inputs) for cid in cids}
    jobs, descs = [], []
    log = out / "calls.jsonl"
    if variant == "v5":
        for g in range(0, len(cids), PER_CALL):
            ids = cids[g:g + PER_CALL]
            cs = [built[i] for i in ids]
            prompt = multi_prompt(cs)
            images = [p for c in cs for p in c["images"]]
            tag = "v5:" + "+".join(ids)
            d = inputs / f"_group{g // PER_CALL + 1:02d}"
            d.mkdir(parents=True, exist_ok=True)
            (d / "prompt.txt").write_text(prompt)
            jobs.append(dict(prompt=prompt, images=images, model=model, effort=effort, log=log, tag=tag))
            descs.append(dict(crops=ids, prompt=prompt, images=images, tag=tag, dir=d))
    else:
        for cid in cids:
            prompt = single_prompt(built[cid], variant)
            (inputs / cid / "prompt.txt").write_text(prompt)
            jobs.append(dict(prompt=prompt, images=built[cid]["images"], model=model, effort=effort, log=log, tag=f"{variant}:{cid}"))
            descs.append(dict(crops=[cid], prompt=prompt, images=built[cid]["images"], tag=f"{variant}:{cid}", dir=inputs / cid))
    return jobs, descs


def describe(descs: list[dict], variant: str) -> list[dict]:
    image_info = backend_module().image_info

    rows = []
    for d in descs:
        ims = [image_info(p) for p in d["images"]]
        px = sum(i["width"] * i["height"] for i in ims)
        rows.append({"tag": d["tag"], "prompt_chars": len(d["prompt"]), "images": [(Path(i["path"]).parent.name + "/" + Path(i["path"]).name, i["width"], i["height"]) for i in ims],
                     "est_image_tokens": round(px / 780)})
    return rows


def meter_stop(limit: float = LIMIT_PERCENT) -> str | None:
    """None when the plan has room; else why not (the meter is not a model call). OpenCode: the cost guard of the model (`go_cost`), and the meter too when a key is set."""
    if BACKEND == "opencode":
        from lab.llm import go_cost
        from lab.llm.opencode_vision import MODEL as OC_MODEL

        why = go_cost.window_stop(MODEL_OVERRIDE or OC_MODEL)
        if why:
            return why
    m = backend_module().usage_meter()
    if not m:
        if BACKEND == "opencode":
            return None  # no key: the cost guard above is the only meter
        return "the usage meter gave no answer"
    if m.get("error"):
        return f"the usage meter failed: {m['error']}"
    for key, name in (("primary", "5-hour"), ("secondary", "weekly")):
        w = m.get(key)
        if w and w.get("used_percent") is not None and w["used_percent"] >= limit:
            return f"{name} window at {w['used_percent']} % (limit {limit})"
    return None


def result_stop(r: dict | None, limit: float = LIMIT_PERCENT) -> bool:
    """For run_many: stop sending calls after a quota error or when a call's own meter reading is at the limit."""
    if not r:
        return False
    if r.get("quota"):
        return True
    if BACKEND == "opencode":
        from lab.llm import go_cost

        if go_cost.error_stop(r) or (r.get("model") and go_cost.window_stop(r["model"])):
            return True
    rl = r.get("rate_limits") or {}
    for key in ("primary", "secondary"):
        w = rl.get(key) if isinstance(rl, dict) else None
        if w and (w.get("used_percent") or 0) >= limit:
            return True
    return False


def run_variant(variant: str, cids: list[str], out: Path, budget: int, limit: float = LIMIT_PERCENT) -> dict:
    run_many = backend_module().run_many
    model, effort = job_model(variant)
    out.mkdir(parents=True, exist_ok=True)
    (out / "_first").mkdir(exist_ok=True)
    todo = [c for c in cids if not (out / f"{c}.ann").is_file()]  # a rerun skips the crops that are done
    jobs, descs = make_jobs(variant, todo, out, out / "_inputs")
    made = 0
    stopped = None
    answers: dict[str, str] = {}
    results = run_many(jobs, max_parallel=JOBS, budget=budget, stop=lambda r: result_stop(r, limit)) if jobs else []
    made += sum(1 for r in results if r is not None)
    if any(result_stop(r, limit) for r in results if r):
        stopped = "a call hit the quota or a meter reading at the limit"
    for d, r in zip(descs, results):
        if r is None:
            continue
        text = r.get("text", "") if r.get("ok") else ""
        if variant == "v5":
            for cid, t in split_blocks(text, d["crops"]).items():
                answers[cid] = t
        else:
            answers[d["crops"][0]] = clean_answer(text) if text.strip() else ""
    for cid, t in answers.items():
        (out / "_first" / f"{cid}.ann").write_text(t)
    # the check, and one repair call per crop that fails it
    errs = {cid: problems(answers.get(cid, "")) for cid in todo if any(cid in d["crops"] and r is not None for d, r in zip(descs, results))}
    bad = [c for c in todo if c in errs and errs[c]]
    repairs = 0
    if bad and not stopped:
        single = {c: build_crop(c, "v1" if variant == "v5" else variant, out / "_inputs") for c in bad} if variant == "v5" else None
        rjobs = []
        for cid in bad:
            if variant == "v5":
                c = single[cid]
                base = single_prompt(c, "v1")
                imgs = c["images"]
            else:
                j = jobs[[d["crops"][0] for d in descs].index(cid)]
                base, imgs = j["prompt"], j["images"]
            rjobs.append(dict(prompt=repair_prompt(base, errs[cid], answers.get(cid, "")), images=imgs, model=model,
                              effort=effort, log=out / "calls.jsonl", tag=f"{variant}:{cid}:repair"))
        rres = run_many(rjobs, max_parallel=JOBS, budget=max(0, budget - made), stop=lambda r: result_stop(r, limit))
        for cid, r in zip(bad, rres):
            if r is None:
                continue
            repairs += 1
            if result_stop(r, limit):
                stopped = "a call hit the quota or a meter reading at the limit"
            t2 = clean_answer(r.get("text", "")) if r.get("ok") and r.get("text", "").strip() else ""
            e2 = problems(t2)
            if len(e2) < len(errs[cid]) or not e2:  # repaired, or at least better (as lab/mixed/run.py)
                answers[cid] = t2
                errs[cid] = e2
        made += repairs
    for cid in todo:
        if cid in errs and (not stopped or not errs[cid]):  # when stopped, an invalid or empty answer is not final: a rerun does the crop again
            (out / f"{cid}.ann").write_text(answers.get(cid, ""))  # empty after two failures, as in run.py
    summary = {"variant": variant, "crops": len(todo), "calls": made, "repair_calls": repairs, "still_invalid": sorted(c for c in todo if c in errs and errs[c]),
               "not_run": sorted(c for c in todo if c not in errs), "stopped": stopped, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (out / "_summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", choices=VARIANTS)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--crops", type=Path, default=CROPS20)
    ap.add_argument("--budget", type=int, default=22, help="most calls (first calls and repairs together) in this variant")
    ap.add_argument("--dry-run", action="store_true", help="build every prompt and image under <out>/_inputs/, make no call")
    ap.add_argument("--pick", action="store_true", help="write the crop list (the rule `pick_crops`) and exit")
    ap.add_argument("--limit-percent", type=float, default=LIMIT_PERCENT)
    ap.add_argument("--backend", choices=("codex", "opencode"), default="codex", help="codex: gpt-6.2-sol through the Codex CLI (default); opencode: OpenCode Go")
    ap.add_argument("--model", help="the model of every call (codex: a slug, default per variant; opencode: opencode-go/<id>, default opencode-go/qwen3.8-flash)")
    ap.add_argument("--jobs", type=int, default=3, help="calls at once (1 = one by one)")
    ap.add_argument("--effort", help="codex reasoning effort of every call (default: low)")
    ap.add_argument("--hints", type=Path, help="folder of the e00c answers used as hints (default: e00c on dev)")
    a = ap.parse_args(argv)
    global BACKEND, MODEL_OVERRIDE, JOBS, EFFORT
    BACKEND, MODEL_OVERRIDE, JOBS = a.backend, a.model, max(1, a.jobs)
    if a.effort:
        EFFORT = a.effort
    if a.hints:
        global E00C_DEV
        from lab.llm import geom as _geom

        E00C_DEV = _geom.E00C_ANN = a.hints
    if a.pick:
        CROPS20.parent.mkdir(parents=True, exist_ok=True)
        CROPS20.write_text("\n".join(pick_crops()) + "\n")
        print(f"wrote {CROPS20}")
        return 0
    if not a.variant or not a.out:
        ap.error("--variant and --out are needed")
    cids = read_crops(a.crops)
    if a.dry_run:
        out = a.out
        jobs, descs = make_jobs(a.variant, cids, out, out / "_inputs")
        rows = describe(descs, a.variant)
        (out / "_inputs" / "manifest.json").write_text(json.dumps(rows, indent=1))
        print(f"{a.variant}: {len(jobs)} calls would be made (plus repairs), model {jobs[0]['model']}, effort {jobs[0]['effort'] or '-'}, backend {BACKEND}; inputs in {out / '_inputs'}")
        for r in rows[:3]:
            print(r["tag"][:80], r["prompt_chars"], "chars", r["images"], "~", r["est_image_tokens"], "image tokens")
        return 0
    why = meter_stop(a.limit_percent)
    if why:
        print(f"STOP before {a.variant}: {why}", file=sys.stderr)
        return 3
    s = run_variant(a.variant, cids, a.out, a.budget, a.limit_percent)
    print(json.dumps(s))
    return 4 if s["stopped"] else 0


if __name__ == "__main__":
    sys.exit(main())
