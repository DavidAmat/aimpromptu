"""The rule checks of the grupos fix (3B.4.4): the user's hard rules on grupos (beamed groups) as code, for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

``check(scene, reading, boxes)``: ``scene`` = the crop scene with the whole línea scene under ``scene["_linea"]`` (línea pixels), ``scene["_box"]`` (the crop's box in línea pixels), ``scene["_shift"]``
(crop pixel + shift = línea pixel). The rules run on the línea scene and keep what lies in the crop's box (a grupo cut by the crop's border is not in the crop scene, but is in the línea). A violation's ``box`` is
in the crop's pixels. Nothing of ``scene`` is changed. The truth is never used.

- ``grupo-faint-palo`` (rule 5): a head (or chord) that is in no grupo and that ``geom.join_target`` would put into one: it stands between two members of a grupo, alone in its pentagrama at that x.
- ``grupo-chord-split`` (rule 6): an orphan head that ``geom.chord_target`` gives to a member of a grupo (stacked on its chord, in the column of its stem).
- ``grupo-shared-palo-no-head`` (rule 6): a member with no heads whose palo serves the heads of a member of the other direction (``geom.share_targets``: what the ``share`` step fixes).
- ``grupo-chord-second-palo`` (rule 6): a chord with a second palo and a beam to the palo of another grupo member that no member holds (``geom.bridge_targets``, needs the ink: what the ``bridge`` step finds).
- the older rules of ``det/check_grupos.check_grupo`` on every grupo of the línea whose box centre lies in the crop's box: ``grupo-poly-no-palo`` (a), ``grupo-white-gap`` (b), ``grupo-palo-no-poly`` (c),
  ``grupo-other-pentagrama`` (d), ``grupo-too-tall`` (e).

The ink is the línea's grey PNG, found by the línea's name under ``/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/`` (the same image in any root); without it the rules that need it run on the boxes
only and the first violation of the call says so.
Members with ``"inferred": "join"`` (palos made by the post hoc step, faint in the ink on purpose) are tested against the polys with their box only: the ink of the band of their palo is drawn in a copy of the
ink (the original is not changed), so ``check_grupo`` sees their palo as it sees an inked one in every code (a, c, d-shared).
"""

from __future__ import annotations

import functools
from pathlib import Path

import cv2
import numpy as np

from ...det import check_grupos as CG
from ...det.grupos.staffs import Staffs
from . import geom as G

BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
GREY_CACHE = 4  # líneas kept: the runner calls once per crop and the crops of a línea come together

RULES = {
    "grupo-faint-palo": "a head that is in no grupo but stands between two members of a grupo, alone in its pentagrama at that x (rule 5: the palo is faint)",
    "grupo-chord-split": "an orphan head stacked on the chord of a grupo member, in the column of its stem (rule 6: one member of the grupo)",
    "grupo-shared-palo-no-head": "a grupo member with a palo but no heads, whose palo serves the heads that a member of the other direction holds (rule 6: the chord is in both grupos, the reader writes it with =)",
    "grupo-chord-second-palo": "a chord of a grupo member that has a second palo (the other edge, the other direction) ending in a beam that runs to a member of another grupo, and no member holds it (rule 6: joined by the grupo)",
    "grupo-poly-no-palo": "a beam (linea gruesa) of a grupo that no palo of the grupo touches",
    "grupo-white-gap": "more than 14 px of white between two beams of a grupo, or beams that are not one pack",
    "grupo-palo-no-poly": "a palo of a grupo that touches no beam of it",
    "grupo-other-pentagrama": "a beam inside the five lines of a pentagrama where the grupo has no head, or the palos of two pentagramas of a grupo reach no common beam",
    "grupo-too-tall": "the beams of a grupo are much taller than their pack (the red box takes a beam of another grupo)",
}
OLD = {"a": "grupo-poly-no-palo", "b": "grupo-white-gap", "c": "grupo-palo-no-poly", "d": "grupo-other-pentagrama", "e": "grupo-too-tall"}


# ------------------------------------------------------------------------------------------------------------------------------ the ink


@functools.lru_cache(maxsize=GREY_CACHE)
def _grey(name: str):
    """the grey image of the línea ``name`` (read-only) or None"""
    for p in sorted(BASE.glob(f"*/scenes/lineas-*/{name}.png")):
        img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        if img is not None:
            img.flags.writeable = False
            return img
    return None


def _ink_of(grey):
    if grey is None:
        return None
    ink = (grey < CG.INK).astype(np.uint8)
    ink.flags.writeable = False
    return ink


# ------------------------------------------------------------------------------------------------------------------------------ the pentagramas


class SampledStaffs(Staffs):
    """``Staffs`` whose line y at x follows the samples of the scene (linear between them), not one segment from the first sample to the last: ``lines`` still holds that segment (length, ``x_range``)"""

    def __init__(self, staffs: list):
        rows = [np.asarray(s["lines"], float) for s in staffs if len(s.get("lines") or []) >= 2]
        super().__init__([[(r[0][0], r[0][1 + k], r[-1][0], r[-1][1 + k]) for k in range(5)] for r in rows])
        self._rows = rows

    def ys(self, x: float) -> np.ndarray:
        return np.array([[np.interp(x, r[:, 0], r[:, 1 + k]) for k in range(5)] for r in self._rows]).reshape(-1, 5)


# ------------------------------------------------------------------------------------------------------------------------------ helpers


def _inside(c, box) -> bool:
    return box[0] <= c[0] <= box[2] and box[1] <= c[1] <= box[3]


def _to_crop(b, shift) -> list:
    return [round(float(b[0]) - shift[0], 1), round(float(b[1]) - shift[1], 1), round(float(b[2]) - shift[0], 1), round(float(b[3]) - shift[1], 1)]


def _union(boxes) -> list:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _prediction(g: dict, hbi: dict) -> dict:
    """the grupo of the scene in the format of ``check_grupos`` (heads as boxes); the scene's dicts are not shared"""
    members = []
    for m in g["members"]:
        members.append({"palo": list(m["palo"]), "up": bool(m.get("up")), "heads": [list(hbi[i]["box"]) for i in m["heads"] if i in hbi], "inferred": m.get("inferred")})
    return {"members": members, "polys": [{"level": p.get("level"), "stub": p.get("stub"), "points": p["points"]} for p in g.get("polys", [])]}


def _paint_inferred(ink, pred: dict):
    """a copy of ``ink`` with the band of every inferred palo drawn (the box test of those members); ink None stays None, nothing inferred: ``ink`` itself"""
    inf = [m["palo"] for m in pred["members"] if m.get("inferred")]
    if ink is None or not inf:
        return ink
    out = np.array(ink)
    for p in inf:
        x0, y0, x1, y1 = CG.palo_band(p, out.shape)
        out[y0:y1, x0:x1] = 1
    return out


def _grupo_failures(g: dict, hbi: dict, ink, staffs) -> list:
    """[(code, what)] of the older rules on one grupo of the línea scene"""
    pred = _prediction(g, hbi)
    return [(c, w) for c, w in CG.check_grupo(pred, _paint_inferred(ink, pred), staffs) if c in OLD]


# ------------------------------------------------------------------------------------------------------------------------------ the check


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene["_linea"]
    box, shift = scene["_box"], scene["_shift"]
    name = lin["image"]["id"]
    grey = _grey(name)
    ink = _ink_of(grey)
    noimg = grey is None
    hbi = G.heads_by_id(lin)
    out: list[dict] = []

    def add(rule, detail, b, **kw):
        out.append({"rule": rule, "detail": detail, "box": _to_crop(b, shift), **kw})

    # rule 5: a unit between two members of a grupo
    for u in G.candidate_units(lin):
        if not all(_inside(G.ctr(hbi[i]["box"]), box) for i in u["heads"]):
            continue
        t = G.join_target(lin, u, hbi)
        if t is None:
            continue
        g, idx, n, up = t
        add("grupo-faint-palo", f"head(s) {','.join(u['heads'])} ({'figura ' + u['figura'] if u['figura'] else 'orphan'}) stand between the members of grupo {g['id']} (would be member {idx}, {n} beam(s), palos {'up' if up else 'down'})",
            _union([hbi[i]["box"] for i in u["heads"]]), heads=list(u["heads"]), grupo=g["id"])

    # rule 6: an orphan head on a member's chord
    for h in sorted((h for h in lin["heads"] if h["owner"] == "orphan"), key=lambda h: G.ctr(h["box"])[0]):
        if not _inside(G.ctr(h["box"]), box):
            continue
        t = G.chord_target(lin, h, grey, hbi)
        if t is None:
            continue
        g, k, why = t
        add("grupo-chord-split", f"orphan head {h['id']} belongs to member {k} of grupo {g['id']} ({why})", h["box"], heads=[h["id"]], grupo=g["id"], member=k, by=why)

    # rule 6: a member with no heads whose palo serves the heads of another member
    for g, k, ids, src in G.share_targets(lin, hbi):
        if not all(_inside(G.ctr(hbi[i]["box"]), box) for i in ids):
            continue
        add("grupo-shared-palo-no-head", f"member {k} of grupo {g['id']} has no heads but its palo serves {','.join(ids)} (held by member {src[1]} of grupo {src[0]})", _union([hbi[i]["box"] for i in ids]), heads=list(ids), grupo=g["id"], member=k)

    # rule 6: the second palo of a chord and its beam to another grupo
    for t in G.bridge_targets(lin, grey, hbi):
        if not all(_inside(G.ctr(hbi[i]["box"]), box) for i in t["heads"]):
            continue
        add("grupo-chord-second-palo", f"chord {','.join(t['heads'])} of grupo {t['M_g']['id']} has a second palo (x {t['x']:.0f}, {'up' if t['up'] else 'down'}) and a beam to member of grupo {t['g']['id']}: no member holds it",
            _union([hbi[i]["box"] for i in t["heads"]]), heads=list(t["heads"]), grupo=t["g"]["id"])

    # the older rules on every grupo whose box centre is in the crop
    st = SampledStaffs(lin.get("staffs") or [])
    for g in lin["grupos"]:
        if not _inside(G.ctr(g["box"]), box):
            continue
        for code, what in _grupo_failures(g, hbi, ink, st if len(st) else None):
            add(OLD[code], f"grupo {g['id']}: {what}", g["box"], grupo=g["id"], code=code)

    if noimg and out:
        out[0]["detail"] += f" [no image of the línea {name}: the ink was not tested, boxes only]"
    return out
