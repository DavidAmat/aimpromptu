"""The rule checks of family E (3B.4.5: a head at a wrong place on a clean print), for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

The user's words (G4, chopin ballades p0021): the heads and the staff lines are detected right, so the place of a head must follow them. As code, on the línea scene, kept to the heads whose centre lies in the crop's box:

- ``place-phantom-ledger``: a head on an even place beyond the staff (on a ledger line) through whose middle no ledger line runs in the ink and whose ink place stands at least ``parity.D_MIN`` off: the
  heads ``parity.apply_to_scene`` would move (needs the línea's PNG, found by name under ``/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/`` or ``fix/place/*/scenes/lineas-*/``).
- ``place-text-vs-scene``: the reading names a head (by its box: line, part, unit, head of ``boxes.json``) otherwise than its scene place and the clef in force of the reading give: a place changed
  after the scene (the LLM checker, or a fault of the reader).
- ``place-staff-cut-short``: a head more than 2 spaces beyond its pentagrama whose nearest staff (the five lines extended flat beyond their end) is another one that ends left of the head: the segmenter's
  staff stops short and the head went to the wrong pentagrama (beethoven sonatas_32 p0406 l7: 37 heads; family 3B.4.1 owns the staffs).

Nothing of ``scene`` is changed. The truth is never used.
"""

from __future__ import annotations

import functools
import glob
from pathlib import Path

import cv2

from aitu_ocr.annotation import parse
from aitu_ocr.annotation.places import BOTTOM_LINE, placed_heads
from aitu_ocr.annotation.model import LETTERS

from . import parity as PA

ROOTS = ("/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/fix/place/*/scenes/lineas-*/")
CUT_SHORT_SS = 2.0  # spaces beyond its pentagrama from which a head is tested against the other staffs

RULES = {
    "place-phantom-ledger": "a head on a ledger-line place with no ledger line through it in the ink (it hangs in the space next to the last real line)",
    "place-text-vs-scene": "the reading names a head otherwise than its scene place and the clef in force",
    "place-staff-cut-short": "a head far beyond its pentagrama, nearer to another staff that ends left of it (the segmenter's staff stops short)",
}


@functools.lru_cache(maxsize=4)
def _grey(name: str):
    for r in ROOTS:
        for p in glob.glob(r + f"{name}.png"):
            img = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                return img
    return None


def _in_box(b, box) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def _crop_box(b, shift):
    return [round(b[0] - shift[0], 1), round(b[1] - shift[1], 1), round(b[2] - shift[0], 1), round(b[3] - shift[1], 1)]


def _lines_at(st: dict, x: float):
    rows = st["lines"]
    if x <= rows[0][0]:
        return rows[0][1:]
    if x >= rows[-1][0]:
        return rows[-1][1:]
    j = max(i for i in range(len(rows)) if rows[i][0] <= x)
    a, b = rows[j], rows[min(j + 1, len(rows) - 1)]
    t = 0.0 if b[0] == a[0] else (x - a[0]) / (b[0] - a[0])
    return [a[i] + t * (b[i] - a[i]) for i in range(1, 6)]


def _out_of(st: dict, x: float, y: float) -> float:
    ln = _lines_at(st, x)
    sp = (ln[4] - ln[0]) / 4.0
    return max(ln[0] - y, y - ln[4], 0.0) / max(sp, 1e-6)


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene.get("_linea") or scene
    box = scene.get("_box") or [0, 0, 1e9, 1e9]
    shift = scene.get("_shift") or [0, 0]
    out = []
    heads = [h for h in lin.get("heads", []) if _in_box(h["box"], box)]
    staffs = {s["index"]: s for s in lin.get("staffs", [])}

    # place-phantom-ledger
    name = (lin.get("image") or {}).get("id")
    img = _grey(name) if name else None
    if img is not None:
        _, moves = PA.apply_to_scene({**lin, "heads": heads, "alteraciones": []}, img)
        by = {h["id"]: h for h in heads}
        for m in moves:
            out.append({"rule": "place-phantom-ledger", "detail": f"{m['head']} place {m['old_place']} -> {m['place']} (ink {m['p0']})", "box": _crop_box(by[m["head"]]["box"], shift)})
    elif heads:
        out.append({"rule": "place-phantom-ledger", "detail": f"no image for {name}: not checked", "unchecked": True})

    # place-staff-cut-short
    for h in heads:
        st = staffs.get(h.get("pentagrama"))
        if st is None:
            continue
        b = h["box"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        d = _out_of(st, cx, cy)
        if d <= CUT_SHORT_SS:
            continue
        for q in staffs.values():
            if q is st or q["x1"] >= cx:
                continue
            if _out_of(q, cx, cy) < d:
                out.append({"rule": "place-staff-cut-short", "detail": f"{h['id']} in pentagrama {st['index']} ({d:.1f} spaces out); staff {q['index']} ends at x {q['x1']:.0f} < {cx:.0f}",
                            "box": _crop_box(b, shift)})
                break

    # place-text-vs-scene
    if boxes:
        try:
            ann = parse(reading)
        except Exception:  # noqa: BLE001 - an unreadable reading is measured elsewhere
            ann = None
        if ann is not None:
            ph = {}
            for p in placed_heads(ann):
                if p.line is None or p.head.again:
                    continue
                ph.setdefault((p.line - 1, p.staff, p.unit_index), []).append(p)
            sh = {h["id"]: h for h in lin.get("heads", [])}
            for bh in boxes.get("heads", []):
                if bh.get("again") or bh.get("est"):
                    continue
                s = sh.get(bh.get("id"))
                ps = ph.get((bh["line"], bh["part"], bh["unit"]))
                if s is None or s.get("place") is None or not ps or bh["head"] >= len(ps):
                    continue
                hs = sorted(ps, key=lambda p: p.head.step)
                p = hs[bh["head"]]
                if p.clef not in BOTTOM_LINE or p.head.name == bh.get("name"):  # as the reader wrote it from the scene: no change after the reader
                    continue
                letter, octave = BOTTOM_LINE[p.clef]
                want = octave * 7 + LETTERS.index(letter) + int(s["place"])
                if p.head.step != want:
                    nm = f"{LETTERS[want % 7]}{want // 7}"
                    out.append({"rule": "place-text-vs-scene", "detail": f"{bh['id']}: read {p.head.name}, scene place {s['place']} with {p.clef} gives {nm}", "box": bh.get("box"), "line": bh["line"] + 1})
    return out
