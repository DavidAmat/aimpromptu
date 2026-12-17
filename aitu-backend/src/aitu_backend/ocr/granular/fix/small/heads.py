# Copied from aitu-backend/ocr/lab/granular/fix/small/heads.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.16 a missing stacked head of a chord of small notes: a post hoc scene step ``scene JSON in -> scene JSON out``.

In a worn print of small, dense chords (liszt rhapsodies p0114 l1: 32nd chords, heads 20-22 px wide, 16-19 px high at 24 px a space) a head stacked on the chord of a grupo member is in no
detector's output: it sits on a ledger line, a third to a sixth from the head beside it, the print has smeared it into the line, and a plain head detector wants more white round it.
The head exists, though, and looks like the chord's own heads. This step looks for it there and adds it to the scene and to its unit. Nothing is added when no candidate looks like the unit's heads.

Units (``Cfg.figuras`` includes the figuras): the grupo members (and the figuras with a palo) with a direction whose heads are all small (``size.measure`` small and not skip, or the head's own ``small``).
The head end of the palo is the side of the heads: stem down, the top head (the stem hangs from the head); stem up, the bottom head. The missing head lies beyond the head end, in the unit's column.
``far`` (on) also looks beyond the head at the OTHER end, the stem's: liszt p0114 l1 g6 has a lone G5 on a stem up and its B5 lies above it, on the stem under the beam (the palo covers it), and no beam polygon or
other item is there. Both ends are searched together; the best peak wins.

Search window. The unit's column is the mean centre x of its heads; a candidate's centre x is within ``dx`` (0.3) head widths of it (a stacked head is over the same x; a second beside the stem is
not a stack and is left to the detectors). Its centre y goes outward from the end head's centre from ``gap`` (0.75 space: less overlaps the head, a head 17 px high stacks at one space or more) to ``reach``
(4 spaces from the head's outer edge, the task's limit: a sixth to a seventh stays inside it).

Candidates. The window of the grey image (ink = ``(255 - grey) / 255``, the staff and ledger lines left IN: a smeared head merges with its line, and cutting the line also cuts the head's bottom row; the
three right heads of liszt p0114 l1 are domes with a flat bottom on the line) is matched against the template (``cv2.matchTemplate`` ``TM_CCOEFF_NORMED``, the normalised cross-correlation, NCC). The template is
the mean of the patches (box of the head, resized to the median size) of the staff's small heads that are not notas de adorno (``pool_min`` 6 of them; else of the unit's own heads). A template of the unit's own
single head carries that head's accident (liszt g7's E5 touches a staff line: the dome scored 0.57 against it, 0.78 against the staff's template). Positions where a blank patch matches by rounding (a box with
mean ink < ``ink_min`` 0.3) or where the box covers more than ``overlap_max`` (0.1) of a scene item (a head, alteración, puntillo, número, silencio, clave, armadura, octava, or a beam polygon of a grupo or an
adorno) are not peaks. Peaks are taken best first, one a head-sized neighbourhood, and each is tested:
  - NCC >= ``ncc_min`` (0.65; see "Measured");
  - the central half of the matched box is solid: dark share >= ``dark_min`` (0.85, grey < 128; the test ``chords._filled`` uses; a ring, a digit, a slur arc, a dot are not);
  - the size: the ink extent of the box (the span of columns / rows whose dark share over the box's rows / columns is at least 0.5; a ledger line sticking out is 3 px of 17 and does not count) is within
    ``size_lo``..``size_hi`` (0.75..1.35) of the template's width and height (a digit is narrower, a note joined to a beam or a sign is bigger);
  - the place: ``geo_place`` of the box centre is within ``place_tol`` (0.4 half spaces) of a whole place ``r`` and, off the staff, ``ledger_seen`` agrees (the deepest ledger line the place needs sticks out of
    the head in the ink). 0.4 and not place.py's 0.2: that one CHANGES a place; here the place is new and a worn print's ledger geometry is 0.4 off for 10 % of the off-staff small heads (measured on the 3 sets:
    |geo - place| 50/90/95 % = 0.15 / 0.4 / 0.43) and the two right heads of liszt p0114 l1 are at 0.37 and 0.2. ``r`` is not the place of a head of the unit and is not between its heads.
A refused peak with NCC >= ``log_ncc`` (0.45) is written to the log with the reason. At most ``per_unit`` (1) head is added per unit.

Accepted: a head ``{"id": new, "box", "pentagrama", "place", "hollow": false, "small": true, "score": the NCC, "owner": "grupo" | "figura", "of": the unit's grupo / figura id, "why": None, "added": "small-heads"}``
goes to ``scene["heads"]``, into the member's ``heads`` (sorted by y, top first, as the scene does), ``inferred_heads``, and the palo and the grupo's (figura's) box grow to reach it. Every decision is in
``scene["params"]["small_heads"]``. ``ON = False`` (or ``on=False``) returns a deep copy, byte for byte; the input is never changed.

Measured (scene-8 -> step, critical; 3 heads added, all on liszt rhapsodies p0114 l1, in pdev and gtrain, none in gval): pdev 43 -> 40, gtrain 170 -> 167, gval 21 -> 21. Real small heads of the 3 sets against the
staff's template: NCC min 0.20 (a misboxed head), p5 0.66-0.70, median 0.88-0.91; accepted peaks 0.766 / 0.777 / 0.804; about 350 peaks of the 3 sets were refused for an NCC under 0.65 (none between 0.60 and 0.65 except
one refused by size at 0.63). The threshold 0.65 sits in the empty gap between the two.

    step(scene, img) -> (scene, info)      # the defaults, the form ``base4.posthoc`` / ``scene8.run8`` call
    step_off(scene, img)                   # the switch off: byte-identical
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

import cv2
import numpy as np

from . import size as SZ
from .chords import dark_share
from .place import geo_place, ledger_seen
from .place import Cfg as PlaceCfg

ON = True
VERSION = "small-heads-1"


@dataclass(frozen=True)
class Cfg:
    figuras: bool = True  # figuras with a palo are units too
    far: bool = True  # also beyond the head at the stem's end (liszt p0114 l1: the B5 of a stem-up chord lies above its G5, on the stem, under the beam)
    dx: float = 0.3  # head widths: candidate centre x from the column's
    gap: float = 0.75  # spaces: candidate centre at least this far beyond the end head's centre
    reach: float = 4.0  # spaces beyond the end head's edge
    ncc_min: float = 0.65
    log_ncc: float = 0.45
    dark: int = 128
    dark_min: float = 0.85
    size_lo: float = 0.75
    size_hi: float = 1.35
    ext_min: float = 0.5  # a column / row is part of the ink extent when this share of the box is dark
    overlap_max: float = 0.1
    place_tol: float = 0.4  # half spaces; place.py takes 0.2 to CHANGE a place, but here the place is new: off the staff the geometry of a worn print is 0.4 off for 10 % of the heads (0.37 and 0.20 for the 2 right heads of liszt p0114 l1)
    per_unit: int = 1
    peaks: int = 6  # peaks tested per unit
    pool_min: int = 6  # the template is made of the staff's small heads when there are this many, else of the unit's own heads
    ink_min: float = 0.3  # a box with less mean ink than this is not a peak (the NCC of a blank patch is noise)
    nominal: float = 24.0


CFG = Cfg()


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _gray(img):
    a = np.asarray(img)
    if a.ndim == 3:
        a = a[..., 0] if a.shape[2] == 1 else a.mean(axis=2)
    return a


def _small_ids(scene: dict) -> set:
    m = SZ.measure(scene)
    ids = {h for h, v in m.items() if v.get("small") and not v.get("skip")}
    ids |= {h["id"] for h in scene["heads"] if h.get("small") and not (m.get(h["id"]) or {}).get("skip")}
    return ids


def _units(scene: dict, cfg: Cfg):
    """[(kind, owner id, member index, unit dict)] of the grupo members (and figuras) with a palo and a direction"""
    out = []
    for g in scene.get("grupos", []):
        for k, m in enumerate(g.get("members", [])):
            if m.get("palo") and m.get("up") is not None:
                out.append(("grupo", g["id"], k, m))
    if cfg.figuras:
        for f in scene.get("figuras", []):
            if f.get("palo") and f.get("up") is not None:
                out.append(("figura", f["id"], 0, f))
    return out


def _patch(ink: np.ndarray, box, tw: int, th: int) -> np.ndarray:
    x0, y0 = int(round(box[0])), int(round(box[1]))
    x1, y1 = max(int(round(box[2])), x0 + 1), max(int(round(box[3])), y0 + 1)
    H, W = ink.shape
    p = np.zeros((y1 - y0, x1 - x0), np.float32)
    cx0, cy0, cx1, cy1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if cx1 > cx0 and cy1 > cy0:
        p[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0] = ink[cy0:cy1, cx0:cx1]
    return cv2.resize(p, (tw, th), interpolation=cv2.INTER_AREA)


def _template(ink: np.ndarray, heads: list):
    """the mean of the head patches at the median size of the heads -> (template, tw, th)"""
    tw = max(5, int(round(np.median([h["box"][2] - h["box"][0] for h in heads]))))
    th = max(5, int(round(np.median([h["box"][3] - h["box"][1] for h in heads]))))
    return np.mean([_patch(ink, h["box"], tw, th) for h in heads], axis=0).astype(np.float32), tw, th


def ncc_at(ink: np.ndarray, tpl: np.ndarray, box) -> float | None:
    """the NCC of ``tpl`` with the patch of ``ink`` at ``box`` (the box is resized to the template's size); None if a side has no variance"""
    th, tw = tpl.shape
    p = _patch(ink, box, tw, th)
    a, b = p - p.mean(), tpl - tpl.mean()
    d = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return None if d < 1e-6 else float((a * b).sum() / d)


def _obstacles(scene: dict):
    """boxes of the scene's items that a new head must not cover (heads, signs, dots, numbers, rests, claves, armaduras, octavas) and the beam polygons"""
    boxes = [h["box"] for h in scene.get("heads", [])]
    for k in ("alteraciones", "puntillos", "numeros", "silencios", "claves"):
        boxes += [o["box"] for o in scene.get(k, []) if o.get("box")]
    for a in scene.get("armaduras", []):
        if a.get("box"):
            boxes.append(a["box"])
        boxes += [s["box"] for s in a.get("signs", []) if s.get("box")]
    boxes += [o["box"] for o in scene.get("octavas", []) if o.get("box")]
    polys = [p["points"] for g in scene.get("grupos", []) for p in g.get("polys", [])]
    polys += [p["points"] for a in scene.get("adornos", []) for p in a.get("polys", [])]
    return boxes, polys


def _extent(dark: np.ndarray, box, cfg: Cfg):
    """the ink extent (w, h) of ``box``: the columns / rows whose dark share over the box's rows / columns is at least ``ext_min``"""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    H, W = dark.shape
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x1 <= x0 or y1 <= y0:
        return 0, 0
    sub = dark[y0:y1, x0:x1]
    return int((sub.mean(axis=0) >= cfg.ext_min).sum()), int((sub.mean(axis=1) >= cfg.ext_min).sum())


def _new_id(scene: dict) -> str:
    n = [int(h["id"][1:]) for h in scene["heads"] if h["id"][:1] == "h" and h["id"][1:].isdigit()]
    return f"h{(max(n) + 1) if n else 0}"


def _mask(shape, boxes, polys) -> np.ndarray:
    """1 where a scene item (box or beam polygon) is, 0 elsewhere"""
    m = np.zeros(shape, np.uint8)
    H, W = shape
    for b in boxes:
        x0, y0, x1, y1 = int(np.floor(b[0])), int(np.floor(b[1])), int(np.ceil(b[2])), int(np.ceil(b[3]))
        m[max(y0, 0):max(min(y1, H), 0), max(x0, 0):max(min(x1, W), 0)] = 1
    for p in polys:
        cv2.fillPoly(m, [np.round(np.array(p, np.float32)).astype(np.int32)], 1)
    return m


def candidates(unit: dict, hbi: dict, staff: dict, tpl: np.ndarray, ink: np.ndarray, mask: np.ndarray, cfg: Cfg):
    """the peaks of one unit, best first: [{"box", "ncc"}] with ncc >= ``log_ncc``. A box that covers more than ``overlap_max`` of the scene's items (``mask``), or has little ink, is not a peak."""
    heads = [hbi[i] for i in unit.get("heads", []) if i in hbi]
    th, tw = tpl.shape
    sp = SZ.staff_space(staff)
    up = bool(unit["up"])
    top = min(heads, key=lambda h: _c(h["box"])[1])
    bot = max(heads, key=lambda h: _c(h["box"])[1])
    colx = float(np.mean([_c(h["box"])[0] for h in heads]))
    dx = cfg.dx * tw
    # centre y ranges of a candidate (outward from the head-end head; with ``far`` also beyond the head at the stem's end)
    above = (top["box"][1] - cfg.reach * sp, _c(top["box"])[1] - cfg.gap * sp)
    below = (_c(bot["box"])[1] + cfg.gap * sp, bot["box"][3] + cfg.reach * sp)
    ranges = [below if up else above] + ([above if up else below] if cfg.far else [])
    ylo, yhi = min(r[0] for r in ranges), max(r[1] for r in ranges)
    # the matching window: boxes whose centre is within the range, top left corner = centre - (tw, th) / 2
    wx0, wx1 = int(np.floor(colx - dx - tw / 2.0)), int(np.ceil(colx + dx + tw / 2.0))
    wy0, wy1 = int(np.floor(ylo - th / 2.0)), int(np.ceil(yhi + th / 2.0))
    H, W = ink.shape
    px0, py0, px1, py1 = max(wx0, 0), max(wy0, 0), min(wx1, W), min(wy1, H)
    if px1 - px0 < tw or py1 - py0 < th:
        return []
    win = ink[py0:py1, px0:px1]
    resp = np.nan_to_num(cv2.matchTemplate(win, tpl, cv2.TM_CCOEFF_NORMED), nan=-1.0, posinf=-1.0, neginf=-1.0)
    k = (tw, th)
    mean_ink = cv2.boxFilter(win, -1, k, anchor=(0, 0), normalize=True, borderType=cv2.BORDER_CONSTANT)[:resp.shape[0], :resp.shape[1]]
    mean_obs = cv2.boxFilter(mask[py0:py1, px0:px1].astype(np.float32), -1, k, anchor=(0, 0), normalize=True, borderType=cv2.BORDER_CONSTANT)[:resp.shape[0], :resp.shape[1]]
    ys, xs = np.mgrid[0:resp.shape[0], 0:resp.shape[1]]
    ccx, ccy = px0 + xs + tw / 2.0, py0 + ys + th / 2.0
    inr = np.zeros(ccy.shape, bool)
    for lo, hi in ranges:
        inr |= (ccy >= lo) & (ccy <= hi)
    ok = (np.abs(ccx - colx) <= dx) & inr & (mean_ink >= cfg.ink_min) & (mean_obs <= cfg.overlap_max)
    taken = np.where(ok, resp, -1.0)
    out = []
    for _ in range(cfg.peaks):
        j = int(np.argmax(taken))
        yy, xx = divmod(j, taken.shape[1])
        v = float(taken[yy, xx])
        if v < cfg.log_ncc:
            break
        bx0, by0 = px0 + xx, py0 + yy
        out.append({"box": [float(bx0), float(by0), float(bx0 + tw), float(by0 + th)], "ncc": round(v, 3)})
        taken[max(yy - th // 2, 0):yy + th // 2 + 1, max(xx - tw // 2, 0):xx + tw // 2 + 1] = -1.0  # one peak per head-sized neighbourhood
    return out


def _judge(c: dict, gray: np.ndarray, unit: dict, hbi: dict, staff: dict, tw: int, th: int, cfg: Cfg):
    """None when the peak is accepted (``c`` gets its ``place``), else the reason it is refused"""
    b = c["box"]
    if c["ncc"] < cfg.ncc_min:
        return "ncc"
    s = dark_share(gray, b, cfg.dark)
    c["dark"] = None if s is None else round(s, 3)
    if s is None or s < cfg.dark_min:
        return "not-solid"
    dark = gray < cfg.dark
    ew, eh = _extent(dark, b, cfg)
    c["ext"] = [ew, eh]
    if not (cfg.size_lo * tw <= ew <= cfg.size_hi * tw and cfg.size_lo * th <= eh <= cfg.size_hi * th):
        return "size"
    x, y = _c(b)
    g = geo_place(staff, x, y)
    r = int(round(g))
    c["geo"] = round(g, 2)
    if abs(g - r) > cfg.place_tol:
        return "place-not-whole"
    if (r < 0 or r > 8) and not ledger_seen(gray, staff, b, r, PlaceCfg()):
        return "no-ledger-ink"
    mine = [int(hbi[i]["place"]) for i in unit["heads"] if i in hbi and hbi[i].get("place") is not None]
    if r in mine:
        return "duplicate-place"
    if mine and min(mine) < r < max(mine):
        return "inside-the-chord"
    c["place"] = r
    return None


def _staff_templates(ink: np.ndarray, scene: dict, small: set, cfg: Cfg) -> dict:
    """pentagrama index -> (template, tw, th) from the staff's small heads that are not notas de adorno (None when fewer than ``pool_min``)"""
    out = {}
    for st in scene["staffs"]:
        pool = [h for h in scene["heads"] if h["id"] in small and h.get("owner") != "adorno" and h.get("pentagrama") == st["index"]]
        out[st["index"]] = _template(ink, pool) if len(pool) >= cfg.pool_min else None
    return out


def apply(scene: dict, img=None, on: bool | None = None, cfg: Cfg | None = None) -> tuple[dict, dict]:
    cfg = cfg or CFG
    s = copy.deepcopy(scene)
    if not (ON if on is None else on) or img is None:
        return s, {}
    gray = _gray(img)
    ink = ((255.0 - gray) / 255.0).astype(np.float32)
    small = _small_ids(s)
    staffs = {st["index"]: st for st in s["staffs"]}
    tpls = _staff_templates(ink, s, small, cfg)
    boxes, polys = _obstacles(s)
    mask = _mask(gray.shape, boxes, polys)
    added, refused = [], []
    for kind, oid, k, u in _units(s, cfg):
        hbi = {h["id"]: h for h in s["heads"]}
        ids = [i for i in u.get("heads", []) if i in hbi]
        if not ids or any(i not in small for i in ids):
            continue
        pg = hbi[ids[0]]["pentagrama"]
        st = staffs.get(pg)
        if st is None or st.get("small") or any(hbi[i].get("pentagrama") != pg for i in ids):
            continue
        tpl, tw, th = tpls.get(pg) or _template(ink, [hbi[i] for i in ids])
        n = 0
        for c in candidates(u, hbi, st, tpl, ink, mask, cfg):
            if n >= cfg.per_unit:
                break
            why = _judge(c, gray, u, hbi, st, tw, th, cfg)
            row = {"unit": oid, "member": k, "kind": kind, "box": [round(v, 1) for v in c["box"]], "ncc": c["ncc"], **{a: c[a] for a in ("dark", "ext", "geo") if a in c}}
            if why is not None:
                refused.append(dict(row, why=why))
                continue
            hid = _new_id(s)
            h = {"id": hid, "box": [round(v, 1) for v in c["box"]], "pentagrama": pg, "place": c["place"], "hollow": False, "small": True,
                 "score": c["ncc"], "owner": kind, "of": oid, "why": None, "added": "small-heads"}
            s["heads"].append(h)
            hbi[hid] = h
            u["heads"] = sorted(list(u["heads"]) + [hid], key=lambda i: _c(hbi[i]["box"])[1])
            u["inferred_heads"] = list(u.get("inferred_heads", [])) + [hid]
            p = u["palo"]
            cy = _c(h["box"])[1]
            u["palo"] = [p[0], round(min(p[1], cy), 1), p[2], round(max(p[3], cy), 1)]
            tgt = u if kind == "figura" else next(g for g in s["grupos"] if g["id"] == oid)
            if tgt.get("box"):
                bb = tgt["box"]
                tgt["box"] = [round(min(bb[0], h["box"][0]), 1), round(min(bb[1], h["box"][1]), 1), round(max(bb[2], h["box"][2]), 1), round(max(bb[3], h["box"][3]), 1)]
            mask[max(int(h["box"][1]), 0):int(np.ceil(h["box"][3])), max(int(h["box"][0]), 0):int(np.ceil(h["box"][2]))] = 1
            added.append(dict(row, head=hid, place=c["place"]))
            n += 1
    if added or refused:
        s.setdefault("params", {})["small_heads"] = {"version": VERSION, "added": added, "refused": refused, "cfg": cfg.__dict__.copy()}
    return s, {"added": len(added)} if added else {}


def step(scene: dict, img=None):
    return apply(scene, img)


def step_off(scene: dict, img=None):
    return apply(scene, img, on=False)
