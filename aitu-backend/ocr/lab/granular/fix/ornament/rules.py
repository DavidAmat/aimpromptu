"""The rule check of the ornament family (3B.4.10): the user's hard rule 11 of round 2, "an alteración under or over an ornament sign (trino, turn / grupeto, arpegio) belongs to that ornament, not to
the next note", as code for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

``alteracion-of-ornament``: an alteración of the línea scene that the step's tests (``fix/ornament/step.classify``: a trino holds it or stands over / under it, an undetected sign of the ink is over / under
it and no head is near at its right, or it is a piece of an arpegio) say belongs to an ornament, whose sign the reading wrote on a head: a head of ``boxes["heads"]`` at its right (gap -0.3 to 4 staff
spaces, centre within a space of its own, a flat's centre half a space lower as the reader does; or the head the scene gave the sign) that carries the sign in the reading's text (``#``, ``b``, ``n``, ``x``, ``bb``; ``boxes`` names the head, the ``.ann`` has its sign). Only alteraciones whose centre lies in the
crop are checked; the violation's ``box`` is in the crop's pixels. The línea's grey image is found by the línea's name under the scene roots (the same image in any root); without it the check returns [].
Nothing of ``scene`` is changed; the truth is never used.
"""

from __future__ import annotations

import functools
import glob

import cv2

from aitu_ocr.annotation import parse

from . import step as ST

ROOTS = ("/mnt/ssd2/aimpromptu/ocr/granular/scene6/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/",
         "/mnt/ssd2/aimpromptu/ocr/granular/fix/small/trials/*/*/scenes/lineas-*/")
SP = 24.0
GAP = (-0.3, 4.0)  # the reader's window for a sign's head (SIGN_GAP_SS)
DY = 1.0  # SIGN_DY_SS
SIGN = {"sostenido": "#", "bemol": "b", "becuadro": "n", "doble-sostenido": "x", "doble-bemol": "bb"}

RULES = {
    "alteracion-of-ornament": "an alteración under or over an ornament sign (trino, turn, arpegio) belongs to it, not to the next note: the reading wrote its sign on a head",
}


@functools.lru_cache(maxsize=4)
def _ink(name: str):
    for r in ROOTS:
        for p in sorted(glob.glob(r + f"{name}.png")):
            img = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                return ST.Ink(img)
    return None


def _inside(b, box) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene.get("_linea")
    if lin is None or not boxes:
        return []
    box, shift = scene["_box"], scene["_shift"]
    ink = _ink(lin["image"]["id"])
    if ink is None:
        return []
    try:
        ann = parse(reading)
    except Exception:  # noqa: BLE001 - a reading that does not parse has no sign to check
        return []
    signs = {}
    for col in ann.columns:
        for part, us in col.parts.items():
            for k, u in enumerate(us):
                for j, h in enumerate(u.heads):
                    signs[(col.line - 1, part, k, j)] = h.sign
    heads = boxes.get("heads") or []
    by_id = {a.get("id"): a for a in lin.get("alteraciones", [])}
    out = []
    for m in ST.classify(lin, None, ST.CFG, ink):
        a = by_id.get(m["id"])
        if a is None or not _inside(a["box"], box):
            continue
        sign = SIGN.get(a.get("kind"))
        cb = [a["box"][0] - shift[0], a["box"][1] - shift[1], a["box"][2] - shift[0], a["box"][3] - shift[1]]
        cy = 0.5 * (cb[1] + cb[3]) + (0.5 * SP if sign in ("b", "bb") else 0.0)
        for h in heads:
            hb = h.get("box")
            if not hb:
                continue
            hs = signs.get((h.get("line"), h.get("part"), h.get("unit"), h.get("head")))
            gap = (hb[0] - cb[2]) / SP
            near = GAP[0] <= gap <= GAP[1] and abs(0.5 * (hb[1] + hb[3]) - cy) <= DY * SP
            if (near or h.get("id") == a.get("head")) and hs == sign:
                out.append({"rule": "alteracion-of-ornament", "detail": f"{a['id']} {a['kind']} ({m['why']}) written on {h.get('id')} {h.get('name')} ({hs})", "box": [round(v, 1) for v in cb], "line": h.get("line"), "head": h.get("id"), "why": m["why"]})
                break
    return out
