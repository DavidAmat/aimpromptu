"""The rule checks of the puntillos family (3B.4.13), as code for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1). The truth is never used.

``puntillo-ignored-stem``: the format writes no puntillo of an ignored stem (``08-annotation-format.md`` 4.1: when a head takes the figure of its grupo and its other stem is ignored, a puntillo that belongs to the
ignored stem is not written; a puntillo of the grupo itself is, and the next note then has a short línea gruesa). A grupo member's head that has a second plain stem in the other direction and no neighbour member
with more líneas gruesas (``step.ignored_stem``): the reading writes a dot on its unit (``.`` after the figure) and every dotted head of that unit is such a head.

``puntillo-repeat-dots``: a puntillo of the scene that is one of the two dots of a repeat sign next to a bar line (``step.repeat_dots``): the reading writes a dot on the unit of the head the reader gave it to, and no
other puntillo of the scene serves that unit.

Only dots whose head (or, for the repeat rule, whose centre) lies in the crop are checked; the violation's ``box`` is the dot's in the crop's pixels. Without the línea's image (found by its name under the scene
roots) the ink twin of a repeat dot is not tried. Nothing of ``scene`` is changed.
"""

from __future__ import annotations

import functools
import glob

import cv2

from aitu_ocr.annotation import parse

from . import step as ST

ROOTS = ("/mnt/ssd2/aimpromptu/ocr/granular/scene7/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/scene6/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/",
         "/mnt/ssd2/aimpromptu/ocr/granular/fix/signs/trials/*/*/scenes/lineas-*/")

RULES = {
    "puntillo-ignored-stem": "the format writes no puntillo of an ignored stem: a grupo member's head with a second plain stem and no neighbour with more líneas gruesas carries no dot",
    "puntillo-repeat-dots": "the two dots of a repeat sign next to a bar line are no puntillos",
}


@functools.lru_cache(maxsize=4)
def _dark(name: str):
    for r in ROOTS:
        for p in sorted(glob.glob(r + f"{name}.png")):
            img = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                return ST.Dark(img)
    return None


def _inside(b, box) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene.get("_linea")
    if lin is None or not boxes:
        return []
    box, shift = scene["_box"], scene["_shift"]
    try:
        ann = parse(reading)
    except Exception:  # noqa: BLE001 - a reading that does not parse has no dots to check
        return []
    dots = {}
    for col in ann.columns:
        for part, us in col.parts.items():
            for k, u in enumerate(us):
                dots[(col.line - 1, part, k)] = u.dots
    by_head = {}  # head id -> (line, part, unit)
    units = {}  # (line, part, unit) -> [head ids]
    for h in boxes.get("heads") or []:
        key = (h.get("line"), h.get("part"), h.get("unit"))
        by_head[h.get("id")] = key
        units.setdefault(key, []).append(h.get("id"))
    cfg = ST.CFG
    heads = {h["id"]: h for h in lin.get("heads", [])}
    mem = ST._members_of(lin)
    pts = lin.get("puntillos", [])
    owner = {i: ST._dot_head(lin, p, heads, mem) for i, p in enumerate(pts) if p.get("of") != "silencio" and p.get("silencio") is None and p.get("box")}
    out = []

    def crop_box(b):
        return [round(b[0] - shift[0], 1), round(b[1] - shift[1], 1), round(b[2] - shift[0], 1), round(b[3] - shift[1], 1)]

    # (1) the dot of an ignored stem
    bad = {m["i"]: m for m in ST.ignored_stem(lin, cfg, None)}
    done = set()
    for i, m in bad.items():
        hid = owner.get(i)
        if hid is None or hid not in heads or not _inside(heads[hid]["box"], box) or hid not in by_head:
            continue
        key = by_head[hid]
        if key in done or not dots.get(key):
            continue
        dotted = {owner[j] for j in owner if owner[j] in units.get(key, [])}
        if all(any(bad.get(j) and owner.get(j) == d for j in owner) for d in dotted):
            done.add(key)
            out.append({"rule": "puntillo-ignored-stem", "detail": f"{hid} of {m['grupo']} member {m['member']} has a second stem ({m['how']}) and no neighbour with more beams: the reading writes a dot on its unit",
                        "box": crop_box(pts[i]["box"]), "line": key[0], "head": hid})
    # (2) the dots of a repeat sign
    dark = _dark((lin.get("image") or {}).get("id", "")) if cfg.p3_ink else None
    rep = ST.repeat_dots(lin, cfg, dark)
    rep_i = {x["i"] for x in rep}
    done = set()
    for m in rep:
        i = m["i"]
        hid = owner.get(i)
        if hid is None or hid not in by_head or not _inside(pts[i]["box"], box):
            continue
        key = by_head[hid]
        if key in done or not dots.get(key):
            continue
        others = [j for j in owner if owner[j] in units.get(key, []) and j not in rep_i]
        if others:
            continue
        done.add(key)
        out.append({"rule": "puntillo-repeat-dots", "detail": f"{hid}: the dot at {m['gap']} spaces of a {m['bar_kind']} bar is one of a repeat sign's two (twin {m['twin']}); the reading writes it", "box": crop_box(pts[i]["box"]),
                    "line": key[0], "head": hid})
    return out
