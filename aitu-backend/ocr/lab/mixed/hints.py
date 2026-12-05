"""Hints of the mixed reader: the findings of e00b (``baseline07_segcut``) drawn on a crop, and the same findings as text.

``hint(row, ann_dir)`` -> (PIL image 2x with the drawing, hint text). The findings are those of the 07 page record
(``baseline07_page``): heads (x, y), their unit (stem side, figure, dots, beam id, líneas gruesas measured at the stem tip, tuplet number, grace/small
size, trill), the sign the reader attached to each head, bar lines, clefs, key, octavas. The record has NO box for stems, beams or signs and no
pixel of a sign: a stem is drawn as a short tick on its side of the head, a beam as a dashed line joining the heads of its units, a sign as a
small box left of its head (all approximate, said so in the prompt).

Run by hand: ``PYTHONPATH=ocr python -m lab.mixed.hints <crop id> <out folder>``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont

from aitu_ocr.annotation import parse
from lab.ocrs import baseline07, baseline07_ann, baseline07_segcut

ROOT = Path(__file__).resolve().parents[2]
CROPS = ROOT / "dataset" / "samples" / "crops.jsonl"
IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
SCALE = 2
SIGN_NAME = {1: "sharp", -1: "flat", 0: "natural", 2: "double-sharp", -2: "double-flat"}
COLORS = {  # (size, hollow) -> color
    ("normal", False): (0, 90, 255), ("normal", True): (0, 150, 60),
    ("small", False): (220, 0, 200), ("small", True): (240, 130, 0),
}
BEAM_COLOR = (200, 0, 0)
BAR_COLOR = (120, 120, 120)
NOTE_NAMES = "CDEFGAB"


def crop_row(crop_id: str) -> dict:
    for line in CROPS.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            if r["id"] == crop_id:
                return r
    raise KeyError(crop_id)


def _font(size: int):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def findings(row: dict, cache: Path = baseline07.CACHE):
    """(record, region, units of the crop in order of x) for a crop row."""
    crop = SimpleNamespace(**{k: row[k] for k in ("id", "pdf", "page", "dpi", "box", "linea", "compases", "ctx")})
    crop.pdf_id = row.get("pdf_id", row["pdf"])
    record = json.loads((baseline07.cache_folder(cache, crop.pdf) / f"p{crop.page}.json").read_text())
    given = parse(f"ann 1\n{crop.ctx.strip()}\n")
    region = baseline07_segcut._region_fn(crop)(record, crop.box, crop.dpi, [(s.name, s.small) for s in given.staves])
    if region is None:
        return record, None, []
    lo, hi, staff_of = region["lo"], region["hi"], region["staff_of"]
    units = [u for u in record["units"] if u["system"] == region["system"] and u["pentagrama"] in staff_of
             and lo < baseline07_ann.unit_x(u) < hi]
    units.sort(key=baseline07_ann.unit_x)
    return record, region, units


def hint(row: dict, ann_text: str, scale: int = SCALE):
    record, region, units = findings(row)
    img = Image.open(IMAGES / row["image"]).convert("RGB")
    W, H = img.size
    big = img.resize((W * scale, H * scale), Image.LANCZOS)
    dr = ImageDraw.Draw(big, "RGBA")
    font, fsmall = _font(13 * scale // 2 + 1), _font(10 * scale // 2 + 1)
    lines: list[str] = []
    if region is None:
        return big, "No finding of the OCR: it found no pentagrama in this crop.\n\nOCR annotation (e00c):\n" + ann_text
    f = region["f"]
    bx, by = row["box"][0], row["box"][1]
    cx = lambda x: (x / f - bx) * scale  # noqa: E731  record px -> hint image px
    cy = lambda y: (y / f - by) * scale  # noqa: E731
    sp = record["space"] / f * scale  # one staff space in hint pixels
    staff_of = region["staff_of"]

    # number the heads left to right (a head of a chord: bottom to top)
    n = 0
    hid: dict[int, int] = {}
    placed: list[tuple[dict, dict, int]] = []
    for u in units:
        for h in u["heads"]:
            n += 1
            hid[id(h)] = n
            placed.append((u, h, n))
    # beams: ids on the page -> b1.. in the crop
    beam_names: dict[int, str] = {}
    for u in units:
        if u.get("beam") is not None and u["beam"] not in beam_names:
            beam_names[u["beam"]] = f"b{len(beam_names) + 1}"

    # bar lines and staves
    sys_ = record["systems"][region["system"]]
    pents = record["pentagramas"]
    ys = [pents[i] for i in sys_["staffs"] if i in staff_of]
    top = min((p["top"] for p in ys), default=0) - 1.5 * record["space"]
    bot = max((p["bottom"] for p in ys), default=0) + 1.5 * record["space"]
    kinds = region.get("bar_kinds") or []
    for k, b in enumerate(region["bars"], 1):
        kind = kinds[k - 1] if k - 1 < len(kinds) else None
        x = cx(b)
        dr.line([(x, cy(top)), (x, cy(bot))], fill=BAR_COLOR + (150,), width=1)
        dr.text((x + 2, cy(top)), f"B{k}" + (f" {kind}" if kind and kind != "normal" else ""), fill=BAR_COLOR + (255,), font=fsmall)
        lines.append(f"B{k} bar line, kind from the segmenter: {kind or 'unknown'}, at x={x / scale:.0f} of the crop")
    for i in sys_["staffs"]:
        if i in staff_of:
            p = pents[i]
            dr.text((2, cy((p["top"] + p["bottom"]) / 2) - 8), staff_of[i], fill=(0, 0, 0, 255), font=font)
    for pent, x, clef in sys_["clefs"]:
        if pent in staff_of and region["lo"] < x < region["hi"]:
            lines.append(f"clef {staff_of[pent]} {clef} read at x={cx(x) / scale:.0f}")
    if sys_["key"] and sys_["key_x"] is not None and region["lo"] < sys_["key_x"] < region["hi"]:
        lines.append(f"key signature read: {baseline07_ann.key_text(sys_['key'])} at x={cx(sys_['key_x']) / scale:.0f}")

    # beams
    by_beam: dict[int, list[dict]] = {}
    for u in units:
        if u.get("beam") is not None:
            by_beam.setdefault(u["beam"], []).append(u)
    for bid, us in by_beam.items():
        stems = {}
        for u in us:
            stems.setdefault(u["stem"] if u["stem"] is not None else id(u), u)
        us = sorted(stems.values(), key=baseline07_ann.unit_x)
        pts = []
        for u in us:
            hs = sorted(u["heads"], key=lambda h: h["y"])
            h = hs[0] if u["up"] else hs[-1]  # the head at the stem's free end
            dy = -1.2 * sp if u["up"] else 1.2 * sp
            pts.append((cx(h["x"]) + (0.55 * sp if u["up"] else -0.55 * sp), cy(h["y"]) + dy))
        if len(pts) > 1:
            dr.line(pts, fill=BEAM_COLOR + (170,), width=2)
        for p in pts:
            dr.ellipse([p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3], outline=BEAM_COLOR + (200,))
        nm = beam_names[bid]
        dr.text((pts[0][0] - 4, pts[0][1] - 14 if us[0]["up"] else pts[0][1] + 2), nm, fill=BEAM_COLOR + (255,), font=font)
        ids = [hid[id(h)] for u in us for h in u["heads"][:1]]
        lv = []
        for u in us:
            l = u.get("levels")
            lv.append(f"{l[0]}/{l[1]}" if l else "?")
        lines.append(
            f"{nm} beam group (grupo) of {len(us)} stems ({' '.join('h%d' % i for i in ids)}), beams left/right measured per stem: {' '.join(lv)}"
        )

    # heads, signs, stems
    sidx = 0
    for u, h, k in placed:
        small = bool(u["small"] or u["grace"])
        hollow = (u["figure"] or 4) <= 2
        col = COLORS[("small" if small else "normal", hollow)]
        hw, hh = 0.65 * sp, 0.5 * sp
        x, y = cx(h["x"]), cy(h["y"])
        dr.rectangle([x - hw, y - hh, x + hw, y + hh], outline=col + (230,), width=1)
        dr.text((x - hw - 1, y - hh - 12 * scale // 2 - 2 * (k % 2) * scale), str(k), fill=col + (255,), font=fsmall)
        if u["stem"] is not None and u["up"] is not None:
            sx = x + hw if u["up"] else x - hw
            dr.line([(sx, y), (sx, y + (-1.8 if u["up"] else 1.8) * sp)], fill=col + (160,), width=1)
        letter, octave = baseline07_ann.head_name(h["place"], "treble")  # only the place is certain: the pitch is read with the clef below
        staff = staff_of[u["pentagrama"]]
        what = f"h{k} head {staff} place {h['place']} (0 = bottom line, +1 per line or space)"
        what += f", figure {baseline07_ann.figure_of(u['figure'])}{'.' * int(u['dots'] or 0)}"
        what += ", " + ("hollow" if hollow else "filled") + ", " + ("GRACE" if u["grace"] else "SMALL" if small else "normal size")
        what += f", stem {'up' if u['up'] else 'dn'}" if u["stem"] is not None and u["up"] is not None else ", no stem"
        if u.get("beam") is not None:
            what += f", in {beam_names[u['beam']]}"
        if u["number"]:
            what += f", tuplet number {u['number']} (group of {u['number']})"
        if u["trill"]:
            what += f", trill {u['trill'][0]}"
        lines.append(what)
        if h.get("sign") is not None:
            sidx += 1
            sx0 = x - hw - 1.3 * sp
            dr.rectangle([sx0 - 0.4 * sp, y - 0.9 * sp, sx0 + 0.4 * sp, y + 0.9 * sp], outline=(240, 160, 0, 200), width=1)
            dr.text((sx0 - 0.4 * sp, y + 0.9 * sp), f"s{sidx}", fill=(200, 120, 0, 255), font=fsmall)
            lines.append(f"s{sidx} sign {SIGN_NAME.get(h['sign'], h['sign'])} before h{k} (box is approximate)")
    for o in record["octavas"]:
        if o["pentagrama"] in staff_of and region["lo"] - 50 < o["x1"] and o["x0"] < region["hi"]:
            lines.append(f"octava line {'8' if o['octaves'] == 1 else '15'} {'above' if o['above'] else 'below'} on {staff_of[o['pentagrama']]}")
    for t in record["trills"]:
        if region["lo"] < t["x0"] < region["hi"]:
            lines.append(f"trill sign {t['kind']} near x={cx(t['x0']) / scale:.0f}")

    text = (
        "OCR HINTS (from the reader e00c; it can be wrong). Numbers are written on the hint image; x of the crop is in pixels of the clean crop.\n"
        "Colors: head boxes blue = normal filled, green = normal hollow, magenta = small filled, orange = small hollow; "
        "red dashed line and b-names = beam group (tips approximate); gray lines B = bar lines; "
        "orange box s = sign (approximate place); a short tick at a head = stem side (length not real).\n\n"
        + "\n".join(lines)
        + "\n\nOCR annotation (e00c):\n"
        + ann_text
    )
    return big, text


if __name__ == "__main__":
    cid, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    ann_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4/mixed/try1/runs/e00b/val/ann")  # (try 1)
    p = ann_dir / f"{cid}.ann"
    im, tx = hint(crop_row(cid), p.read_text() if p.is_file() else "(no reading)")
    im.save(out / f"{cid}.hint.png")
    (out / f"{cid}.hint.txt").write_text(tx)
    print(tx)
