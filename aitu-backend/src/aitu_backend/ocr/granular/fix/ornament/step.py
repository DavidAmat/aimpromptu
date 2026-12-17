# Copied from aitu-backend/ocr/lab/granular/fix/ornament/step.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.10 an alteración under or over an ornament sign belongs to the ornament: a post hoc step ``scene JSON in -> scene JSON out``.

Hard rule 11 of round 2 (the user): "an alteración under or over an ornament sign (trino, turn / grupeto, arpegio) belongs to that ornament, not to the next note." A sign printed directly above or
below a turn acts like the accidental of a trill: it says how the ornament's own notes sound; it never changes the next note, which is far from it. The reader gives every alteración to a head of
its pentagrama to its right (gap -0.3..4 spaces) and has no ornament test. This step decides, for each alteración of the línea scene (SP = 24 px a staff space), whether it belongs to an ornament:

- (A) ``trino``: a trino of the scene in its pentagrama whose box (or wave) contains the alteración's centre or overlaps its box (``inside`` / ``touch``: the trino's box is wider than its letters, ``Cfg.a_wide`` spaces, and the sign's ink is its own: always the trino's), or lies directly above /
  below it (horizontal overlap of half its width, vertical gap under ``Cfg.a_gap`` spaces) while the nearest head at its right at its height is farther than ``Cfg.a_far`` spaces (or there is none). The
  alteración leaves ``alteraciones`` and becomes the trino's ``alteracion`` {box, kind} when the trino has none (the reader then writes ``tr#``, ``trb``, ``trn``); a sign that only stands over / under
  the trino is given only when its score is at least ``Cfg.a_give`` (a stray detection goes to ``dropped``, ``why: "ornament-sign"``, not into the tag). When the trino has its ``alteracion`` already
  (the detector's own: the same ink) the alteración is the duplicate and goes to ``dropped``.
- (B) ``ink``: an ornament sign with no detector (a turn, a mordent) in the ink: a blob (staff lines out) directly above or below the alteración (horizontal overlap, vertical gap under ``Cfg.b_gap``
  spaces) of the size of such a sign (``Cfg.b_w`` x ``Cfg.b_h`` spaces), that is no head, palo, beam, other sign, digit nor trino, AND no head of the pentagrama at the right of the alteración within
  ``Cfg.b_far`` spaces at its height (the alteración is far from the note that follows) AND no other alteración of the pentagrama between it and that head (a chord's staggered signs are real).
  The alteración goes to ``dropped`` (``"detector": "scene", "why": "ornament-sign"``).
- (C) ``arpegio``: the alteración is one piece of a vertical dashed or wavy run (the print of an arpegio breaks into thin fragments in one column): see ``arpegio``. It goes to ``dropped`` (``why: "arpegio"``).

An alteración in the usual place before its own head (small gap) is never taken by (B); (C) needs a thin wavy run (a printed sign is wider); (A) needs the far test unless the trino's box holds it. Every move is
written to ``scene["params"]["ornament"]`` and returned in ``info``. ``ON = False`` (or ``on=False``) returns the scene unchanged; the input is never changed.

    from aitu_backend.ocr.granular.fix.ornament import step
    new, info = step.apply(scene, img)       # ``base4.posthoc --step aitu_backend.ocr.granular.fix.ornament.step:apply``
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

import cv2
import numpy as np

ON = True
SP = 24.0


@dataclass(frozen=True)
class Cfg:
    a: bool = True  # (A) trino
    b: bool = True  # (B) undetected sign in the ink
    c: bool = True  # (C) arpegio piece
    # (A)
    a_gap: float = 1.0  # vertical gap (spaces) of "directly above / below" a trino
    a_give: float = 0.6  # a sign that only stands above / below a trino becomes its ``alteracion`` when its score is at least this (a stray detection is dropped, not given)
    a_wide: float = 2.8  # a trino's box (the letters, 1.4 to 2.7 spaces wide: 95% of the scenes' ones) that holds a sign is wider than the letters: at least this (spaces); a narrower one is the letters alone and a sign in it is a piece of them
    a_iso: float = 0.35  # an alteración inside / touching a trino's box is the sign's only if its ink is its own: the ink component under it reaches at most this far (spaces) past its box (a piece of the letters "tr" is no sign)
    a_far: float = 1.5  # an alteración that only stands above / below a trino (not inside it) must be this far (spaces) from its head
    # (B)
    b_gap: float = 0.8  # vertical gap between the blob and the alteración's box (spaces)
    b_w: tuple = (0.9, 2.6)  # the blob's width (spaces)
    b_h: tuple = (0.3, 1.6)  # the blob's height (spaces)
    b_fill: float = 0.2  # the blob's ink fills at least this part of its box
    b_over: float = 0.5  # horizontal overlap with the alteración, as a part of the alteración's width
    b_far: float = 1.5  # no head at the right of the alteración nearer than this (spaces) at its height
    b_dy: float = 1.6  # a head is "at its height" when its centre is within this (spaces)
    b_stag: float = 4.0  # another alteración of the pentagrama between it and its head, within this vertical distance (spaces) of it: a chord's stagger
    # (C)
    c_w: float = 0.65  # the alteración's own ink: at most this wide (spaces); a printed sign is wider (0.7 and up)
    c_fw: float = 0.7  # each fragment of the run: at most this wide
    c_own_ext: float = 1.0  # the alteración's own ink is at most this taller (spaces) than its box
    c_dx: float = 0.5  # fragments whose centre is within this (spaces) of the alteración's ink centre
    c_frag_h: float = 4.0  # a fragment is at most this tall (spaces)
    c_gap: float = 1.0  # vertical gap (spaces) between two fragments of the run
    c_span: float = 5.0  # the run is at least this tall (spaces)
    c_ext: float = 2.0  # and reaches at least this far (spaces) beyond the alteración's box
    c_pieces: int = 2  # and has at least this many fragments outside the alteración's box
    # (C2) 3B.4.13 (off): an arpegio whose print is a solid wavy line (one tall thin ink component through the sign's box) or whose curls are a little wider than a sign's limit
    c_tall: bool = False
    c_tall_w: float = 0.8  # (C2) the alteración's box and its own ink are at most this wide (spaces) (the arpegio's curls are 0.6-0.75 wide; 0.65 is the limit of the thin fragments)
    c_tall_span: float = 4.0  # (C2) the solid wavy column is at least this tall (spaces) ...
    c_tall_ext: float = 2.0  # ... reaches at least this far (spaces) beyond the alteración's box ...
    c_tall_row: float = 0.26  # ... and its rows outside the box are at least this wide on average (spaces): a stem is 0.2 here (the ink is a little dilated), the curls 0.3-0.5
    c_tall_score: float = 0.65  # (C2) only a sign the detector was not sure of (score at most this): the arpegio's pieces score 0.41-0.53, a printed sign 0.75 and more
    c_tall_run: float = 9.0  # (C2) a run of pieces (not the solid line) is at least this tall (spaces): a chord's stacked naturals and sharps with pieces of stems around them make 6-7, an arpegio's wave over a chord 9 and more
    c_tall_frag_h: float = 8.0  # (C2) a piece of the run is at most this tall (spaces) (a long continuous stretch of the wave) ...
    c_sign_h: tuple = (1.9, 3.2)  # (C2) ... and one piece outside the box has a height no printed sign has (spaces): a run of stacked signs (a chord's naturals) is not an arpegio


CFG = Cfg()


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _area(b) -> float:
    return max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))


class Ink:
    """The línea's ink (staff lines out, as ``det/otros/alt.blobs``) in connected components: ``stats`` = [x, y, w, h, area] per component, ``lab`` the labels."""

    def __init__(self, img):
        thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))
        m = (img < thr + 20).astype(np.uint8)
        lines = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((1, 15), np.uint8))
        m = m & ~cv2.dilate(lines, np.ones((3, 1), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 1), np.uint8)) & cv2.dilate(m, np.ones((7, 1), np.uint8))
        n, self.lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
        self.stats = st
        self.n = n

    def near(self, box, pad) -> list:
        """the components (index >= 1, area >= 12) whose bbox meets ``box`` grown by ``pad`` px"""
        st = self.stats
        x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
        ok = (st[:, 0] < x1) & (st[:, 0] + st[:, 2] > x0) & (st[:, 1] < y1) & (st[:, 1] + st[:, 3] > y0) & (st[:, 4] >= 12)
        ok[0] = False
        return [int(i) for i in np.nonzero(ok)[0]]

    def box(self, i):
        x, y, w, h, _ = self.stats[i]
        return [float(x), float(y), float(x + w), float(y + h)]

    def mask(self, i):
        x, y, w, h, _ = self.stats[i]
        return self.lab[y : y + h, x : x + w] == i


# ------------------------------------------------------------------------------------------------------------------------------ the scene's own items


def _others(scene: dict, skip_alt: str) -> list:
    """boxes of the things that are no ornament sign: heads, other alteraciones, puntillos, numeros, silencios, claves, armaduras, trinos, palos"""
    out = []
    for h in scene.get("heads", []):
        out.append(("head", h["box"]))
    for a in scene.get("alteraciones", []):
        if a.get("id") != skip_alt:
            out.append(("alteracion", a["box"]))
    for key in ("puntillos", "numeros", "silencios", "claves"):
        for x in scene.get(key, []):
            if x.get("box"):
                out.append((key, x["box"]))
            if key == "numeros" and x.get("bracket"):
                out.append((key, x["bracket"]))
    for x in scene.get("armaduras", []):
        out.append(("armadura", x["box"]))
        for s in x.get("signs", []):
            out.append(("armadura", s["box"]))
    for t in scene.get("trinos", []):
        out.append(("trino", t["box"]))
        if t.get("wave"):
            out.append(("trino", t["wave"]))
    for g in scene.get("grupos", []):
        for m in g.get("members", []):
            out.append(("palo", m["palo"]))
        for p in g.get("polys", []):
            xs = [q[0] for q in p["points"]]
            ys = [q[1] for q in p["points"]]
            out.append(("beam", [min(xs), min(ys), max(xs), max(ys)]))
    for f in scene.get("figuras", []):
        if f.get("palo"):
            out.append(("palo", f["palo"]))
        if f.get("gancho"):
            out.append(("gancho", f["gancho"]))
    for ad in scene.get("adornos", []):
        for m in ad.get("members", []):
            if m.get("palo"):
                out.append(("palo", m["palo"]))
    return out


def head_gap(scene: dict, a: dict, dy_max: float) -> tuple[float, str | None]:
    """the gap (spaces) from the alteración's right edge to the nearest head of its pentagrama at its right whose centre is within ``dy_max`` spaces of the sign's centre (a flat's box stands higher than its
    head: its centre is also tried half a space lower); (inf, None) when there is none"""
    b = a["box"]
    cx, cy = _c(b)
    best = (float("inf"), None)
    for h in scene.get("heads", []):
        if h.get("pentagrama") != a.get("pentagrama"):
            continue
        gap = (h["box"][0] - b[2]) / SP
        if gap < -0.3:
            continue
        hy = _c(h["box"])[1]
        dy = min(abs(hy - cy), abs(hy - cy - 0.5 * SP) if a.get("kind") in ("bemol", "doble-bemol") else 1e9) / SP
        if dy <= dy_max and gap < best[0]:
            best = (gap, h["id"])
    return best


# ------------------------------------------------------------------------------------------------------------------------------ (A) a trino of the scene


def isolated(ink: Ink | None, b, pad: float) -> bool:
    """the ink component that holds most of box ``b`` lies within ``b`` grown by ``pad`` spaces (True when there is no ink to look at)"""
    if ink is None:
        return True
    best, bi = 0.0, None
    for i in ink.near(b, 0):
        v = _inter(ink.box(i), b)
        if v > best:
            best, bi = v, i
    if bi is None:
        return True
    cb = ink.box(bi)
    return cb[0] >= b[0] - pad * SP and cb[1] >= b[1] - pad * SP and cb[2] <= b[2] + pad * SP and cb[3] <= b[3] + pad * SP


def trino_of(scene: dict, a: dict, cfg: Cfg = CFG, ink: Ink | None = None) -> dict | None:
    """-> {"trino": index, "how": "inside" | "touch" | "above" | "below", "gap": the head's gap} or None. ``inside`` / ``touch``: the trino's box (or wave) holds or meets the alteración's box (always the
    trino's); ``above`` / ``below``: directly over / under it (horizontal overlap of at least half the alteración's width, vertical gap under ``a_gap``) and the head's gap is at least ``a_far``"""
    b = a["box"]
    w = max(1.0, b[2] - b[0])
    gap, hid = head_gap(scene, a, cfg.b_dy)
    best = None
    for i, t in enumerate(scene.get("trinos", [])):
        if t.get("pentagrama") != a.get("pentagrama"):
            continue
        for k, tb in enumerate([t["box"]] + ([t["wave"]] if t.get("wave") else [])):
            cx, cy = _c(b)
            how = None
            if k == 0 and (tb[2] - tb[0]) >= cfg.a_wide * SP and ((tb[0] <= cx <= tb[2] and tb[1] <= cy <= tb[3]) or _inter(b, tb) > 0.15 * _area(b)):
                how = "inside" if tb[0] <= cx <= tb[2] and tb[1] <= cy <= tb[3] else "touch"
                if not isolated(ink, b, cfg.a_iso):
                    how = None  # a piece of the trino's own letters (or of something bigger): no sign of an ornament
            else:
                ov = min(b[2], tb[2]) - max(b[0], tb[0])
                if ov >= 0.5 * w and gap >= cfg.a_far:
                    if 0 <= b[1] - tb[3] <= cfg.a_gap * SP:
                        how = "below"  # the trino is above the sign: the sign is below it
                    elif 0 <= tb[1] - b[3] <= cfg.a_gap * SP:
                        how = "above"
            if how and (best is None or ("inside", "touch", "below", "above").index(how) < ("inside", "touch", "below", "above").index(best["how"])):
                best = {"trino": i, "how": how, "gap": round(gap, 2) if gap != float("inf") else None, "head": hid}
    return best


# ------------------------------------------------------------------------------------------------------------------------------ (B) a sign in the ink


def ink_sign(scene: dict, ink: Ink, a: dict, cfg: Cfg = CFG, others=None) -> dict | None:
    """-> {"sign": the blob's box, "side", "w", "h", "fill", "vgap", "gap": the head's gap, "head"} for the blob that makes the alteración an ornament's, else None"""
    b = a["box"]
    w = b[2] - b[0]
    gap, hid = head_gap(scene, a, cfg.b_dy)
    if gap < cfg.b_far:
        return None
    # another alteración between it and its head (or beside it, level, at the right): a chord's staggered sign, not an ornament's
    for o in scene.get("alteraciones", []):
        if o is a or o.get("pentagrama") != a.get("pentagrama"):
            continue
        if o["box"][0] >= b[0] and abs(_c(o["box"])[1] - _c(b)[1]) <= cfg.b_stag * SP and (gap == float("inf") or o["box"][0] <= b[2] + (gap + 0.3) * SP):
            return None
    others = others if others is not None else _others(scene, a.get("id"))
    best = None
    for i in ink.near([b[0] - SP, b[1] - cfg.b_gap * SP - 2 * SP, b[2] + SP, b[3] + cfg.b_gap * SP + 2 * SP], 0):
        cb = ink.box(i)
        cw, ch = (cb[2] - cb[0]) / SP, (cb[3] - cb[1]) / SP
        if not (cfg.b_w[0] <= cw <= cfg.b_w[1] and cfg.b_h[0] <= ch <= cfg.b_h[1]):
            continue
        fill = float(ink.stats[i][4]) / max(1.0, (cb[2] - cb[0]) * (cb[3] - cb[1]))
        if fill < cfg.b_fill:
            continue
        ov = min(b[2], cb[2]) - max(b[0], cb[0])
        if ov < cfg.b_over * w:
            continue
        if cb[3] <= b[1] + 0.2 * SP:
            side, vgap = "above", (b[1] - cb[3]) / SP
        elif cb[1] >= b[3] - 0.2 * SP:
            side, vgap = "below", (cb[1] - b[3]) / SP
        else:
            continue
        if vgap > cfg.b_gap:
            continue
        if any(_inter(cb, o) > 0.3 * _area(cb) for _, o in others):
            continue
        if best is None or vgap < best["vgap"]:
            best = {"sign": [round(v, 1) for v in cb], "side": side, "w": round(cw, 2), "h": round(ch, 2), "fill": round(fill, 2), "vgap": round(vgap, 2), "gap": round(gap, 2) if gap != float("inf") else None, "head": hid}
    return best


# ------------------------------------------------------------------------------------------------------------------------------ (C) an arpegio piece


def _arpegio(scene: dict, ink: Ink, a: dict, cfg: Cfg, others, tall: bool) -> dict | None:
    """(``tall``: the C2 setting, see ``Cfg.c_tall``) -> {"run": the box of the run, "pieces", "above", "below", "span"} when the alteración is one piece of a long vertical wavy / dashed run (an arpegio sign), else None.

    The print of an arpegio breaks into thin fragments stacked in one column. The alteración's own ink is a fragment no taller than its box plus ``c_own_ext`` spaces and no wider than ``c_w`` spaces;
    fragments of the same column (centre within ``c_dx`` spaces of its own, at most ``c_w`` wide, each at most ``c_frag_h`` tall) chained to it with vertical gaps under ``c_gap`` spaces must make a run
    of at least ``c_span`` spaces with at least ``c_pieces`` fragments outside its box, none of them on a head, palo, beam, another sign or a staff-line-only piece."""
    b = a["box"]
    w = (b[2] - b[0]) / SP
    cw = cfg.c_tall_w if tall else cfg.c_w
    if w > cw or (tall and float(a.get("score") or 0.0) > cfg.c_tall_score):
        return None
    best, bi = 0.0, None
    for i in ink.near(b, 0):
        s = _inter(ink.box(i), b)
        if s > best:
            best, bi = s, i
    if bi is None:
        return None
    ob = ink.box(bi)
    others = others if others is not None else _others(scene, a.get("id"))
    if tall and (ob[2] - ob[0]) / SP <= cw and (ob[3] - ob[1]) / SP > (b[3] - b[1]) / SP + cfg.c_own_ext:
        return _solid_column(ink, bi, b, ob, others, cfg)
    if (ob[3] - ob[1]) / SP > (b[3] - b[1]) / SP + cfg.c_own_ext or (ob[2] - ob[0]) / SP > cw:
        return None
    acx = 0.5 * (ob[0] + ob[2])
    pool = []
    for i in ink.near([acx - cfg.c_dx * SP, b[1] - 8 * SP, acx + cfg.c_dx * SP, b[3] + 8 * SP], 0):
        cb = ink.box(i)
        if i == bi or abs(0.5 * (cb[0] + cb[2]) - acx) > cfg.c_dx * SP or (cb[2] - cb[0]) / SP > (cfg.c_tall_w if tall else cfg.c_fw) or (cb[3] - cb[1]) / SP > (cfg.c_tall_frag_h if tall else cfg.c_frag_h):
            continue
        if any(_inter(cb, o) > 0.05 * _area(cb) for _, o in others):
            continue
        pool.append((i, cb))
    lo, hi = ob[1], ob[3]
    chain = []
    grew = True
    while grew:
        grew = False
        for i, cb in pool:
            if i in [c[0] for c in chain]:
                continue
            if cb[3] >= lo - cfg.c_gap * SP and cb[1] <= hi + cfg.c_gap * SP:
                chain.append((i, cb))
                lo, hi = min(lo, cb[1]), max(hi, cb[3])
                grew = True
    outside = [c for c in chain if c[1][3] <= b[1] + 0.3 * SP or c[1][1] >= b[3] - 0.3 * SP]
    span = (hi - lo) / SP
    above, below = max(0.0, (b[1] - lo) / SP), max(0.0, (hi - b[3]) / SP)
    if len(outside) < cfg.c_pieces or span < (cfg.c_tall_run if tall else cfg.c_span) or above + below < cfg.c_ext:
        return None
    if tall and not any(not (cfg.c_sign_h[0] <= (c[1][3] - c[1][1]) / SP <= cfg.c_sign_h[1]) for c in outside):
        return None
    return {"run": [round(v, 1) for v in (min(ob[0], *[c[1][0] for c in chain]), lo, max(ob[2], *[c[1][2] for c in chain]), hi)], "pieces": len(chain), "above": round(max(0.0, (b[1] - lo) / SP), 2),
            "below": round(max(0.0, (hi - b[3]) / SP), 2), "span": round(span, 2)}


def arpegio(scene: dict, ink: Ink, a: dict, cfg: Cfg = CFG, others=None) -> dict | None:
    """-> the dict of ``_arpegio`` when the alteración is a piece of an arpegio by the thin-fragment test, or, with ``cfg.c_tall`` (C2, off by default), by the C2 test (a solid wavy line, or a longer run of
    slightly wider pieces of a sign the detector was unsure of); else None. C2 only adds to the default test: with it off nothing changes."""
    others = others if others is not None else _others(scene, a.get("id"))
    r = _arpegio(scene, ink, a, cfg, others, False)
    if r is None and cfg.c_tall:
        r = _arpegio(scene, ink, a, cfg, others, True)
    return r


def _solid_column(ink: Ink, bi: int, b, ob, others, cfg: Cfg) -> dict | None:
    """(C2) the alteración's ink is one tall thin component (a solid wavy arpegio line): at least ``c_tall_span`` tall, reaching ``c_tall_ext`` beyond the box, rows outside the box on average at least
    ``c_tall_row`` wide (a stem is thinner), and on no head, palo, beam, other sign or the like (the component's box is checked as the fragments' are)."""
    span = (ob[3] - ob[1]) / SP
    above, below = max(0.0, (b[1] - ob[1]) / SP), max(0.0, (ob[3] - b[3]) / SP)
    if span < cfg.c_tall_span or above + below < cfg.c_tall_ext:
        return None
    if any(_inter(ob, o) > 0.05 * _area(ob) for _, o in others):
        return None
    m = ink.mask(bi)
    y0 = int(round(ob[1]))
    rows = [m[r].sum() for r in range(m.shape[0]) if not (b[1] <= y0 + r <= b[3]) and m[r].any()]
    if not rows or float(np.mean(rows)) / SP < cfg.c_tall_row:
        return None
    return {"run": [round(v, 1) for v in ob], "pieces": 1, "above": round(above, 2), "below": round(below, 2), "span": round(span, 2), "solid": True, "row": round(float(np.mean(rows)) / SP, 2)}


# ------------------------------------------------------------------------------------------------------------------------------ the step


def classify(scene: dict, img, cfg: Cfg = CFG, ink: Ink | None = None) -> list:
    """one dict a moved alteración: {"id", "kind", "box", "why": "trino" | "ornament-sign" | "arpegio", ...the test's numbers}, in the scene's order"""
    out = []
    ink = ink if ink is not None else Ink(img)
    for a in scene.get("alteraciones", []):
        if not a.get("box"):
            continue
        r = trino_of(scene, a, cfg, ink) if cfg.a else None
        if r:
            out.append({"id": a.get("id"), "kind": a.get("kind"), "box": a["box"], "why": "trino", **r})
            continue
        r = ink_sign(scene, ink, a, cfg) if cfg.b else None
        if r:
            out.append({"id": a.get("id"), "kind": a.get("kind"), "box": a["box"], "why": "ornament-sign", **r})
            continue
        r = arpegio(scene, ink, a, cfg) if cfg.c else None
        if r:
            out.append({"id": a.get("id"), "kind": a.get("kind"), "box": a["box"], "why": "arpegio", **r})
    return out


def apply(scene: dict, img, on: bool | None = None, cfg: Cfg = CFG) -> tuple[dict, dict]:
    """-> (new scene, info). The input is never changed."""
    if not (ON if on is None else on):
        return scene, {}
    moves = classify(scene, img, cfg)
    if not moves:
        return scene, {}
    new = copy.deepcopy(scene)
    gone = {m["id"] for m in moves}
    new["alteraciones"] = [a for a in new["alteraciones"] if a.get("id") not in gone]
    log = []
    for m in moves:
        a = next(x for x in scene["alteraciones"] if x.get("id") == m["id"])
        entry = dict(m)
        if m["why"] == "trino":
            t = new["trinos"][m["trino"]]
            sure = m["how"] in ("inside", "touch") or float(a.get("score") or 0.0) >= cfg.a_give
            entry["gave"] = bool(t.get("alteracion") is None and sure)
            if entry["gave"]:
                t["alteracion"] = {"box": list(a["box"]), "kind": a["kind"]}
            elif t.get("alteracion") is not None:
                entry["dup"] = True  # the trino has its sign already (the detector's own): the alteración is the same ink
        if m["why"] != "trino" or not entry.get("gave"):
            new["dropped"].append({"detector": "scene", "item": "alteracion", "why": m["why"] if m["why"] != "trino" else "ornament-sign", "box": list(a["box"]), "score": a.get("score")})
        log.append(entry)
    new.setdefault("params", {})["ornament"] = log
    return new, {"moved": log}
