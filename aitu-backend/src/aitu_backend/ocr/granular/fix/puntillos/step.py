# Copied from aitu-backend/ocr/lab/granular/fix/puntillos/step.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.13 puntillos that the format does not write: a post hoc step ``scene JSON in -> scene JSON out``.

The reader gives every puntillo of the scene to the unit of its head (``reader/read.py dots()``). Two families of dots are not written by the format (``08-annotation-format.md`` section 4.1) or are no
puntillos at all; this step takes them out of ``puntillos`` into ``dropped`` (``{"detector": "scene", "item": "puntillo", "why": ..., "box", "score"}``). SP = 24 px a staff space.

- (P1) ``ignored-stem``: the head belongs to a member of a grupo and has a SECOND plain stem in the other direction (the negra / blanca of another voice on the same head: a palo of ``dropped`` with
  ``item: "palo"``, or the palo of a ``figuras`` item; the member's own palo is not it) and a puntillo at its right. When a head takes the figure of its grupo and its other stem is ignored, a puntillo that belongs to
  the ignored stem is not written; a puntillo of the grupo itself is, and the next note of the grupo then has a short línea gruesa: so the dot stays when a neighbour member (left or right in x order) has more
  líneas gruesas than the member (``Cfg.p1_beams``). The second stem: a palo whose x centre is within the head's box +- ``p1_dx`` px, whose x0 differs from the member palo's by ``p1_own`` px or more, that runs away from
  the head opposite to the member's palo: a member palo up -> the other stem goes down: bottom > head centre y + ``p1_far`` spaces and top < centre y + ``p1_near`` spaces (mirrored for a palo down).
  Options (off): ``p1_hollow`` (a hollow head of a grupo member has a second stem even with no palo found), ``p1_ink`` (a continuous dark run of ``p1_run`` spaces along the other side of the head).
- (P3) ``repeat-dots``: the two dots of a repeat sign (a bar's two dots in the two middle spaces of a pentagrama, just left or right of a bar line of ``scene["bars"]``, any kind): a ``nota`` puntillo whose centre is
  within ``p3_bar`` spaces of a bar line, in a middle space of its pentagrama (within ``p3_dy`` spaces of the centre of the space between lines 2-3 or 3-4), with a twin dot (another puntillo of the scene, or a dot
  of ink) at the same x (+- ``p3_dx`` spaces) in the other middle space.

Every drop goes to ``dropped`` and to ``scene["params"]["puntillos_fix"]``, and is returned in ``info["dropped"]``. ``ON = False`` (or ``on=False``) returns the scene unchanged; the input is never changed.

    from aitu_backend.ocr.granular.fix.puntillos import step
    new, info = step.apply(scene, img)       # ``scene7.run7 --step aitu_backend.ocr.granular.fix.puntillos.step:apply``
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

import cv2
import numpy as np

ON = True
SP = 24.0


@dataclass(frozen=True)
class Cfg:
    p1: bool = True  # (P1) dot of an ignored stem
    p3: bool = True  # (P3) dots of a repeat bar
    # (P1)
    p1_dx: float = 6.0  # the other stem's x centre within the head's box grown by this (px)
    p1_own: float = 3.0  # and its x0 differs from the member palo's by at least this (px)
    p1_far: float = 2.0  # the other stem reaches at least this far (spaces) past the head's centre ...
    p1_near: float = 0.8  # ... and starts at most this far (spaces) on the other side of the centre (it touches the head)
    p1_beams: bool = True  # keep the dot when a neighbour member has more líneas gruesas
    p1_hollow: bool = False  # a hollow head of a grupo member has a second stem even when no palo item says so
    p1_ink: bool = False  # a second stem that no palo item covers: a dark run in the ink
    p1_run: float = 2.0  # (ink) the run is at least this long (spaces)
    # (P3)
    p3_bar: float = 1.3  # the dot's centre is within this (spaces) of a bar line
    p3_dy: float = 0.5  # and within this (spaces) of the centre of a middle space
    p3_dx: float = 0.3  # the twin dot's x within this (spaces) of its own
    p3_ink: bool = True  # the twin may be a dot of ink (no puntillo of the scene)
    p3_wh: tuple = (0.25, 0.65)  # (ink) the twin is a blob of ink at the centre of the space of this width and height (spaces), not touching a window of ``p3_box`` spaces around it ...
    p3_box: float = 1.2
    p3_fill: float = 0.5  # ... and filling at least this part of its box
    p3_head: float = 1.6  # a head whose right edge is up to this (spaces) left of a dot, at its height, may own it


CFG = Cfg()


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _beams(m: dict) -> int:
    f = int(m.get("figure") or 8)
    n = max(1, int(round(math.log2(max(f, 4) / 4.0))))
    return max(n, int(m.get("left") or 0), int(m.get("right") or 0))


# ------------------------------------------------------------------------------------------------------------------------------ the ink


class Dark:
    """the línea's dark pixels (Otsu clipped as the other steps' ``Ink``), staff lines kept: dots are looked for in the spaces"""

    def __init__(self, img):
        self.img = img
        self.thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)) if img is not None else 0
        self.m = (img < self.thr) if img is not None else None

    def frac(self, x0, y0, x1, y1) -> float:
        if self.m is None:
            return 0.0
        h, w = self.m.shape
        x0, x1, y0, y1 = max(0, int(round(x0))), min(w, int(round(x1))), max(0, int(round(y0))), min(h, int(round(y1)))
        if x1 <= x0 or y1 <= y0:
            return 0.0
        return float(self.m[y0:y1, x0:x1].mean())

    def blob(self, cx: float, cy: float, box: float, search: float = 3.0):
        """the connected dark blob at (cx, cy) in a window of ``box`` px a side (the nearest dark pixel within ``search`` px) -> (w, h, fill, touches the window's border) or None"""
        if self.m is None:
            return None
        H, W = self.m.shape
        r = int(box / 2)
        x0, y0 = int(round(cx)) - r, int(round(cy)) - r
        if x0 < 0 or y0 < 0 or x0 + 2 * r > W or y0 + 2 * r > H:
            return None
        win = self.m[y0 : y0 + 2 * r, x0 : x0 + 2 * r].astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(win, connectivity=8)
        best = None
        for yy in range(-int(search), int(search) + 1):
            for xx in range(-int(search), int(search) + 1):
                py, px = r + yy, r + xx
                if win[py, px] and (best is None or abs(yy) + abs(xx) < best[0]):
                    best = (abs(yy) + abs(xx), int(lab[py, px]))
        if best is None:
            return None
        x, y, w, h, area = st[best[1]]
        return float(w), float(h), float(area) / max(1.0, float(w * h)), bool(x <= 0 or y <= 0 or x + w >= 2 * r or y + h >= 2 * r)

    def run(self, x: int, ya: float, yb: float) -> float:
        """longest continuous dark run (px) of column ``x`` between rows ya and yb"""
        if self.m is None:
            return 0.0
        h, w = self.m.shape
        x = min(max(int(x), 0), w - 1)
        y0, y1 = max(0, int(min(ya, yb))), min(h, int(max(ya, yb)))
        col = self.m[y0:y1, x]
        best = cur = 0
        for v in col:
            cur = cur + 1 if v else 0
            best = max(best, cur)
        return float(best)


# ------------------------------------------------------------------------------------------------------------------------------ (P1) the ignored stem


def _stems(scene: dict) -> list:
    """every plain stem (palo box) that the scene knows besides the members' own: ``dropped`` palos and the ``figuras``' palos"""
    out = []
    for d in scene.get("dropped", []):
        if d.get("item") == "palo" and d.get("box"):
            out.append(("dropped", d["box"]))
    for f in scene.get("figuras", []):
        if f.get("palo"):
            out.append(("figura", f["palo"]))
    return out


def second_stem(head: dict, member: dict, stems: list, cfg: Cfg = CFG):
    """-> (kind, box) of a palo that is the head's second stem (opposite to the member's palo), else None"""
    hb = head["box"]
    cy = _c(hb)[1]
    mp = member["palo"]
    for kind, p in stems:
        if abs(p[0] - mp[0]) < cfg.p1_own:
            continue
        pcx = 0.5 * (p[0] + p[2])
        if not (hb[0] - cfg.p1_dx <= pcx <= hb[2] + cfg.p1_dx):
            continue
        if member.get("up"):
            ok = p[3] > cy + cfg.p1_far * SP and p[1] < cy + cfg.p1_near * SP
        else:
            ok = p[1] < cy - cfg.p1_far * SP and p[3] > cy - cfg.p1_near * SP
        if ok:
            return kind, p
    return None


def ink_stem(head: dict, member: dict, dark: Dark, cfg: Cfg = CFG):
    """a dark run at the head's side opposite to its member's palo (up palo at the right edge: the other, down, at the left edge and vice versa), running away from the head"""
    hb = head["box"]
    cy = _c(hb)[1]
    up = bool(member.get("up"))
    for x in ((hb[0] + 2, hb[0] + 3, hb[0] + 4) if up else (hb[2] - 2, hb[2] - 3, hb[2] - 4)):
        r = dark.run(x, cy + 0.3 * SP, cy + 4.5 * SP) if up else dark.run(x, cy - 4.5 * SP, cy - 0.3 * SP)
        if r >= cfg.p1_run * SP:
            return float(r)
    return None


def _dot_head(scene: dict, p: dict, heads: dict, owner_of: dict):
    """the head a puntillo is given to: its ``head``, else the reader's geometry (DOT_DX_SS -0.3..3 spaces right of the head's edge, dy 0.75)"""
    hid = p.get("head")
    if hid is not None:
        return hid if hid in heads else None
    b = p["box"]
    cx, cy = _c(b)
    best = None
    for h in heads.values():
        if h.get("pentagrama") != p.get("pentagrama"):
            continue
        dx = cx - h["box"][2]
        if -0.3 * SP <= dx <= 3.0 * SP and abs(cy - _c(h["box"])[1]) <= 0.75 * SP and (best is None or dx < best[0]):
            best = (dx, h["id"])
    return best[1] if best else None


def _members_of(scene: dict) -> dict:
    """head id -> (grupo, index of the member, member) for the heads of a grupo's members"""
    out = {}
    for g in scene.get("grupos", []):
        for k, m in enumerate(g.get("members", [])):
            for hid in m.get("heads", []):
                out.setdefault(hid, (g, k, m))
    return out


def ignored_stem(scene: dict, cfg: Cfg = CFG, dark: Dark | None = None) -> list:
    """-> [{"i": index in puntillos, "head", "grupo", "member", "stem": kind, "stem_box", ...}] the dots of a grupo member's head that the format does not write"""
    heads = {h["id"]: h for h in scene.get("heads", [])}
    mem = _members_of(scene)
    stems = _stems(scene)
    out = []
    for i, p in enumerate(scene.get("puntillos", [])):
        if p.get("of") == "silencio" or p.get("silencio") is not None or not p.get("box"):
            continue
        hid = _dot_head(scene, p, heads, mem)
        if hid is None or hid not in mem:
            continue
        g, k, m = mem[hid]
        h = heads[hid]
        why = second_stem(h, m, stems, cfg)
        how = "palo"
        if why is None and cfg.p1_hollow and h.get("hollow") is True:
            why, how = ("hollow", None), "hollow"
        if why is None and cfg.p1_ink and dark is not None:
            r = ink_stem(h, m, dark, cfg)
            if r is not None:
                why, how = ("ink", None), "ink"
        if why is None:
            continue
        ms = g["members"]
        mb = _beams(m)
        if cfg.p1_beams and any(_beams(ms[j]) > mb for j in (k - 1, k + 1) if 0 <= j < len(ms)):
            continue  # the dot is the grupo's own: the next note has a short línea gruesa
        out.append({"i": i, "why": "ignored-stem", "head": hid, "grupo": g.get("id"), "member": k, "how": how, "stem": why[1], "box": list(p["box"])})
    return out


# ------------------------------------------------------------------------------------------------------------------------------ (P3) the dots of a repeat bar


def _lines_at(staff: dict, x: float):
    """the five staff lines' y at x (linear between the samples)"""
    ls = staff["lines"]
    if x <= ls[0][0]:
        return ls[0][1:]
    if x >= ls[-1][0]:
        return ls[-1][1:]
    for a, b in zip(ls, ls[1:]):
        if a[0] <= x <= b[0]:
            t = (x - a[0]) / max(1e-9, b[0] - a[0])
            return [a[j] + t * (b[j] - a[j]) for j in range(1, 6)]
    return ls[-1][1:]


def _ink_dot(dark: Dark | None, cx: float, cy: float, cfg: Cfg) -> bool:
    """a blob of ink the size of a dot at (cx, cy), alone in a window of ``p3_box`` spaces"""
    if dark is None or dark.m is None:
        return False
    bl = dark.blob(cx, cy, cfg.p3_box * SP)
    return bool(bl is not None and not bl[3] and cfg.p3_wh[0] * SP <= bl[0] <= cfg.p3_wh[1] * SP and cfg.p3_wh[0] * SP <= bl[1] <= cfg.p3_wh[1] * SP and bl[2] >= cfg.p3_fill)


def _head_before(scene: dict, pent, cx: float, cy: float, cfg: Cfg) -> bool:
    """a head of the pentagrama whose right edge is up to ``p3_head`` spaces left of x and whose centre is at y (a head in a space) or half a space under it (a head on a line: its dot stands in the space above): the dot may be its own"""
    for h in scene.get("heads", []):
        if h.get("pentagrama") == pent and -0.3 * SP <= cx - h["box"][2] <= cfg.p3_head * SP and min(abs(_c(h["box"])[1] - cy), abs(_c(h["box"])[1] - 0.5 * SP - cy)) <= 0.25 * SP:
            return True
    return False


def repeat_dots(scene: dict, cfg: Cfg = CFG, dark: Dark | None = None) -> list:
    """-> [{"i", "why": "repeat-dots", "bar", ...}] the nota puntillos that are one of the two dots of a repeat sign. Not a repeat sign: a third dot in the column (a dotted chord of three, a dot of a
    note in the space above / below the pair), or both dots with a head of their own just before them (a dotted second, a chord)"""
    staffs = {s["index"]: s for s in scene.get("staffs", [])}
    bars = scene.get("bars", [])
    pts = scene.get("puntillos", [])
    out = []
    for i, p in enumerate(pts):
        if p.get("of") == "silencio" or p.get("silencio") is not None or not p.get("box"):
            continue
        st = staffs.get(p.get("pentagrama"))
        if st is None or not st.get("lines"):
            continue
        cx, cy = _c(p["box"])
        near = [b for b in bars if abs(b["x"] - cx) <= cfg.p3_bar * SP]
        if not near:
            continue
        ys = _lines_at(st, cx)
        mid = [0.5 * (ys[1] + ys[2]), 0.5 * (ys[2] + ys[3])]  # places 5 and 3 (the two middle spaces)
        k = min(range(2), key=lambda j: abs(cy - mid[j]))
        if abs(cy - mid[k]) > cfg.p3_dy * SP:
            continue
        other = mid[1 - k]
        twin, tj = None, None
        for j, q in enumerate(pts):
            if j == i or q.get("of") == "silencio" or not q.get("box"):
                continue
            qx, qy = _c(q["box"])
            if abs(qx - cx) <= cfg.p3_dx * SP and abs(qy - other) <= cfg.p3_dy * SP and q.get("pentagrama") == p.get("pentagrama"):
                twin, tj = ("puntillo", q["box"]), j
                break
        if twin is None and cfg.p3_ink and _ink_dot(dark, cx, other, cfg):
            twin = ("ink", [round(cx - 0.2 * SP, 1), round(other - 0.2 * SP, 1), round(cx + 0.2 * SP, 1), round(other + 0.2 * SP, 1)])
        if twin is None:
            continue
        # a third dot in the column: a chord's
        third = any(j not in (i, tj) and q.get("of") != "silencio" and q.get("box") and q.get("pentagrama") == p.get("pentagrama") and abs(_c(q["box"])[0] - cx) <= cfg.p3_dx * SP
                    and abs(_c(q["box"])[1] - cy) <= 3.5 * SP for j, q in enumerate(pts))
        if not third and cfg.p3_ink:
            third = _ink_dot(dark, cx, 0.5 * (ys[0] + ys[1]), cfg) or _ink_dot(dark, cx, 0.5 * (ys[3] + ys[4]), cfg)
        if third:
            continue
        if _head_before(scene, p.get("pentagrama"), cx, cy, cfg) and _head_before(scene, p.get("pentagrama"), cx, other, cfg):
            continue  # both dots have a head of their own: a dotted second
        b = min(near, key=lambda b: abs(b["x"] - cx))
        out.append({"i": i, "why": "repeat-dots", "bar": round(b["x"], 1), "bar_kind": b.get("kind"), "gap": round((cx - b["x"]) / SP, 2), "twin": twin[0], "twin_box": twin[1], "box": list(p["box"])})
    return out


# ------------------------------------------------------------------------------------------------------------------------------ the step


def classify(scene: dict, img, cfg: Cfg = CFG) -> list:
    """every dot to drop, in the scene's order (a dot found by both parts is listed once, P1 first)"""
    need_dark = (cfg.p1 and cfg.p1_ink) or (cfg.p3 and cfg.p3_ink)
    dark = Dark(img) if need_dark and img is not None else None
    found = {}
    if cfg.p1:
        for m in ignored_stem(scene, cfg, dark):
            found.setdefault(m["i"], m)
    if cfg.p3:
        for m in repeat_dots(scene, cfg, dark):
            found.setdefault(m["i"], m)
    return [found[i] for i in sorted(found)]


def apply(scene: dict, img, on: bool | None = None, cfg: Cfg = CFG) -> tuple[dict, dict]:
    """-> (new scene, info). The input is never changed."""
    if not (ON if on is None else on):
        return scene, {}
    moves = classify(scene, img, cfg)
    if not moves:
        return scene, {}
    new = copy.deepcopy(scene)
    gone = {m["i"] for m in moves}
    new["puntillos"] = [p for i, p in enumerate(new["puntillos"]) if i not in gone]
    log = []
    for m in moves:
        p = scene["puntillos"][m["i"]]
        new.setdefault("dropped", []).append({"detector": "scene", "item": "puntillo", "why": m["why"], "box": list(p["box"]), "score": p.get("score")})
        e = dict(m)
        e["head_of_dot"] = p.get("head")
        log.append(e)
    new.setdefault("params", {})["puntillos_fix"] = log
    return new, {"dropped": log}


# the variants of the measure (``--step aitu_backend.ocr.granular.fix.puntillos.step:apply_p1`` ...): one switch each, to know what each part and option gives
def apply_p1(scene: dict, img):
    return apply(scene, img, cfg=Cfg(p3=False))


def apply_p3(scene: dict, img):
    return apply(scene, img, cfg=Cfg(p1=False))


def apply_hollow(scene: dict, img):
    return apply(scene, img, cfg=Cfg(p3=False, p1_hollow=True))


def apply_ink(scene: dict, img):
    return apply(scene, img, cfg=Cfg(p3=False, p1_ink=True))
