# Copied from aitu-backend/ocr/lab/granular/fix/small/chords.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The chord step of 3B.4.16 (small notes, dense passages): a post hoc scene step ``scene JSON in -> scene JSON out`` that gives a chord its heads back and stops a solid head being read as hollow.

In a worn print of small, dense notes the detectors cut a stacked head from its stem (the head ends an orphan, or a figura with no palo) and call a solid head ``hollow`` (so the reader writes a whole note and
the chord loses a note). Three switches, run in this order (``ON``):

1. ``fill``: a head with ``hollow: true`` whose central half (the box shrunk to 50 % in x and y around its centre) is solid ink (dark share >= ``fill_min``, dark = grey < ``dark``) gets ``hollow: false``. A printed
   hollow head (blanca, redonda) has white in that centre; one on a ledger line has a line through it, well under the share. The figura that owns it follows: ``figure`` 1 (no palo) or 2 (a palo) with no
   gancho and no hollow head left becomes figure 4 (the reader's own default for a filled figura; the scene's figure 1 / 2 came from the hollow flag). ``subgrupo`` redonda / blanca becomes negra.
2. ``join``: a candidate = a head that is an orphan or a head of a figura with no palo, and filled (``hollow`` not true, or solid by the dark share). It becomes a head of the member M of a grupo of the same
   pentagrama when it stands on M's palo line at the head end of the palo: its centre x within ``dx_max`` head widths of the centre x of M's nearest head; its edge on M's palo side (M down: the left edge, M up:
   the right edge) within ``edge_tol`` px of the palo's centre x; vertically at the head end of the palo (M down: centre y above the palo's bottom end by ``end_gap`` px and at most ``reach`` px above its top; M
   up: the mirror); no other head of the scene between it and M's nearest head on that line; not a head of a grupo already; its box does not cover a head of M by more than ``overlap_max`` (the same head twice).
   The head goes into M's ``heads`` (sorted by y, as the others are), M's palo and the grupo's box grow to hold it, the head leaves its figura (a figura left with no head is removed) or ``orphans``,
   ``owner: "grupo"``, ``of`` the grupo id. ``to_figuras`` (off) lets a candidate join a figura that has a palo by the same geometry (``up`` of the figura, the palo of the figura).
3. ``palos``: ``fix.figuras.palos.apply`` on the scene, only when ``fill`` changed a head of the línea: the figuras that were figure 2 are figure 4 now, and the step traces their palos to the beams.

Every change goes to ``scene["params"]["small_chords"]``. All switches off: a deep copy, the same JSON. The geometry (``candidates``, ``target``) is the one the rule ``chord-head-cut`` of ``rules.py`` uses.

    step(scene, img) -> (scene, info)        # the defaults, the form ``base4.posthoc`` / ``scene8.run8`` call
    step_off(scene, img)                     # every switch off: byte-identical
    step_fill / step_join / step_palos / step_to_figuras   # variants for the measure
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, replace

import numpy as np

ON = {"fill": False, "join": True, "palos": False}  # 3B.4.16: join alone is the best measure (pdev 43 -> 34); fill alone makes liszt p0114 worse (G5,B5:2 -> :4 against :32 b2), palos finds no palo there
VERSION = "small-chords-1"


@dataclass
class Cfg:
    fill_min: float = 0.9
    dark: int = 128
    dx_max: float = 0.5  # of the head width
    edge_tol: float = 8.4  # px (0.35 space)
    end_gap: float = 24.0  # px (1 space): the head end of the palo is this far from the other end at least
    reach: float = 96.0  # px (4 spaces)
    overlap_max: float = 0.3
    to_figuras: bool = False


CFG = Cfg()


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _gray(img):
    if img is None:
        return None
    a = np.asarray(img)
    if a.ndim == 3:
        a = a[..., 0] if a.shape[2] == 1 else a.mean(axis=2)
    return a


def dark_share(img, box, dark: int = 128):
    """the share of dark pixels in the central half of ``box`` (None when there is no pixel there)"""
    a = _gray(img)
    if a is None:
        return None
    cx, cy = _c(box)
    w, h = box[2] - box[0], box[3] - box[1]
    x0, x1 = int(round(cx - w / 4)), int(round(cx + w / 4))
    y0, y1 = int(round(cy - h / 4)), int(round(cy + h / 4))
    x1, y1 = max(x1, x0 + 1), max(y1, y0 + 1)
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, a.shape[1]), min(y1, a.shape[0])
    if x1 <= x0 or y1 <= y0:
        return None
    return float((a[y0:y1, x0:x1] < dark).mean())


def is_filled(h: dict, img, cfg: Cfg) -> bool:
    """a head that the print draws filled: not flagged hollow, or flagged but solid in the ink"""
    if h.get("hollow") is not True:
        return True
    s = dark_share(img, h["box"], cfg.dark)
    return s is not None and s >= cfg.fill_min


def _overlap(a, b) -> float:
    """the part of the smaller box that the other covers"""
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    return ix * iy / max(min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])), 1e-9)


def candidates(scene: dict, img, cfg: Cfg) -> list[dict]:
    """the filled heads of the scene that no palo serves: orphans and heads of a figura with no palo"""
    nopalo = {f["id"] for f in scene.get("figuras", []) if not f.get("palo")}
    out = []
    for h in scene.get("heads", []):
        own = h.get("owner")
        if own == "orphan" or (own == "figura" and h.get("of") in nopalo):
            if h.get("pentagrama") is not None and is_filled(h, img, cfg):
                out.append(h)
    return out


def targets(scene: dict, cfg: Cfg):
    """[(kind, owner id, member index, unit dict)]: the grupo members (and with ``to_figuras`` the figuras) that have a palo and a direction"""
    out = []
    for g in scene.get("grupos", []):
        for k, m in enumerate(g.get("members", [])):
            if m.get("palo") and m.get("up") is not None:
                out.append(("grupo", g["id"], k, m))
    if cfg.to_figuras:
        for f in scene.get("figuras", []):
            if f.get("palo") and f.get("up") is not None:
                out.append(("figura", f["id"], 0, f))
    return out


def fit(c: dict, unit: dict, hbi: dict, heads: list, cfg: Cfg):
    """the candidate head ``c`` against one unit (a grupo member or a figura with a palo): -> a cost (smaller is better) or None when it does not stand on the unit's palo line"""
    ids = [i for i in unit.get("heads", []) if i in hbi]
    if not ids or c["id"] in ids:
        return None
    mh = [hbi[i] for i in ids]
    if any(h.get("pentagrama") != c.get("pentagrama") for h in mh):
        return None
    cx, cy = _c(c["box"])
    w = c["box"][2] - c["box"][0]
    near = min(mh, key=lambda h: (abs(_c(h["box"])[0] - cx), abs(_c(h["box"])[1] - cy)))
    nx, ny = _c(near["box"])
    dx = abs(cx - nx)
    if dx > cfg.dx_max * max(w, near["box"][2] - near["box"][0]):
        return None
    p = unit["palo"]
    pc = 0.5 * (p[0] + p[2])
    up = bool(unit["up"])
    edge = abs(c["box"][2] - pc) if up else abs(c["box"][0] - pc)
    if edge > cfg.edge_tol:
        return None
    if up:
        if not (cy > p[1] + cfg.end_gap and cy <= p[3] + cfg.reach):
            return None
    elif not (cy < p[3] - cfg.end_gap and cy >= p[1] - cfg.reach):
        return None
    if any(_overlap(c["box"], h["box"]) > cfg.overlap_max for h in mh):
        return None
    # the nearest head of the unit in y, then no other head between the two on that line
    ref = min(mh, key=lambda h: abs(_c(h["box"])[1] - cy))
    ry = _c(ref["box"])[1]
    lo, hi = min(cy, ry), max(cy, ry)
    mine = set(ids) | {c["id"]}
    for o in heads:
        if o["id"] in mine:
            continue
        ox, oy = _c(o["box"])
        if lo < oy < hi and abs(ox - cx) <= cfg.dx_max * w:
            return None
    return dx + edge + abs(cy - ry) / 24.0


def target(scene: dict, c: dict, img, cfg: Cfg | None = None, hbi: dict | None = None):
    """the best unit of ``scene`` that the candidate ``c`` joins: (kind, owner id, member index, unit) or None"""
    cfg = cfg or CFG
    hbi = hbi or {h["id"]: h for h in scene.get("heads", [])}
    best = None
    for kind, oid, k, u in targets(scene, cfg):
        cost = fit(c, u, hbi, scene.get("heads", []), cfg)
        if cost is not None and (best is None or cost < best[0]):
            best = (cost, kind, oid, k, u)
    return None if best is None else best[1:]


def _fill(s: dict, img, cfg: Cfg, log: list) -> int:
    changed = []
    for h in s.get("heads", []):
        if h.get("hollow") is True:
            sh = dark_share(img, h["box"], cfg.dark)
            if sh is not None and sh >= cfg.fill_min:
                h["hollow"] = False
                changed.append(h["id"])
    if not changed:
        return 0
    ch = set(changed)
    figs = []
    for f in s.get("figuras", []):
        if not (set(f.get("heads", [])) & ch):
            continue
        hb = {h["id"]: h for h in s["heads"]}
        if any(hb[i].get("hollow") is True for i in f["heads"] if i in hb) or int(f.get("ganchos") or 0) > 0:
            continue
        if f.get("figure") in (1, 2):
            figs.append({"figura": f["id"], "figure": [f["figure"], 4]})
            f["figure"] = 4
            if f.get("subgrupo") in ("redonda", "blanca"):
                f["subgrupo"] = "negra"
    log.append({"rule": "fill", "heads": changed, "figuras": figs})
    return len(changed)


def _join(s: dict, img, cfg: Cfg, log: list) -> int:
    n = 0
    hbi = {h["id"]: h for h in s.get("heads", [])}
    done: set = set()
    for _ in range(4):  # a chord of three stacked heads: the second sees the first as a head of the member
        moved = False
        for c in candidates(s, img, cfg):
            if c["id"] in done:
                continue
            t = target(s, c, img, cfg, hbi)
            if t is None:
                continue
            kind, oid, k, u = t
            _move(s, hbi, c, kind, oid, u)
            done.add(c["id"])
            log.append({"rule": "join", "head": c["id"], "to": kind, "of": oid, "member": k})
            n += 1
            moved = True
        if not moved:
            break
    return n


def _move(s: dict, hbi: dict, c: dict, kind: str, oid: str, u: dict) -> None:
    cid = c["id"]
    old = c.get("of")
    if c.get("owner") == "figura":
        for f in s["figuras"]:
            if f["id"] == old:
                f["heads"] = [i for i in f["heads"] if i != cid]
        s["figuras"] = [f for f in s["figuras"] if f["heads"]]  # a figura left with no head is removed (no other part of the scene refers to a figura id)
    s["orphans"] = [i for i in s.get("orphans", []) if i != cid]
    u["heads"] = sorted(list(u["heads"]) + [cid], key=lambda i: _c(hbi[i]["box"])[1])
    u["inferred_heads"] = list(u.get("inferred_heads", [])) + [cid]
    cy = _c(c["box"])[1]
    p = u["palo"]
    u["palo"] = [p[0], round(min(p[1], cy), 1), p[2], round(max(p[3], cy), 1)]
    box = u.get("box") if kind == "figura" else next(g for g in s["grupos"] if g["id"] == oid).get("box")
    if box:
        nb = [round(min(box[0], c["box"][0]), 1), round(min(box[1], c["box"][1]), 1), round(max(box[2], c["box"][2]), 1), round(max(box[3], c["box"][3]), 1)]
        if kind == "figura":
            u["box"] = nb
        else:
            next(g for g in s["grupos"] if g["id"] == oid)["box"] = nb
    c["owner"], c["of"], c["why"] = ("grupo" if kind == "grupo" else "figura"), oid, None
    if c.get("hollow") is True:  # a candidate is solid in the ink (``_filled``): on a palo with a beam it is drawn filled (rule figura-hollow-in-beamed)
        c["hollow"] = False


def apply(scene: dict, img=None, on: dict | None = None, cfg: Cfg | None = None):
    """-> (a copy of ``scene`` with the chord step applied, info {"fill", "join", "palos"}); the input is never changed; every switch off: the same JSON"""
    cfg = cfg or CFG
    sw = dict(ON, **(on or {}))
    s = copy.deepcopy(scene)
    if not any(sw.values()) or img is None:
        return s, {}
    log: list = []
    info = {"fill": 0, "join": 0, "palos": 0}
    if sw["fill"]:
        info["fill"] = _fill(s, img, cfg, log)
    if sw["join"]:
        info["join"] = _join(s, img, cfg, log)
    if sw["palos"] and info["fill"]:
        from ..figuras import palos as PA

        s, pi = PA.apply(s, img, on=True)
        info["palos"] = sum((pi.get("changes") or {}).values())
        if pi.get("changes"):
            log.append({"rule": "palos", "changes": pi["changes"]})
    s["params"] = dict(s.get("params") or {}, small_chords={"version": VERSION, "on": sw, "cfg": cfg.__dict__.copy(), "changes": log})
    return s, info


def step(scene: dict, img=None):
    return apply(scene, img)


def step_off(scene: dict, img=None):
    return apply(scene, img, on={k: False for k in ON})


def step_fill(scene: dict, img=None):
    return apply(scene, img, on={"fill": True, "join": False, "palos": False})


def step_fill_palos(scene: dict, img=None):
    return apply(scene, img, on={"fill": True, "join": False, "palos": True})


def step_join(scene: dict, img=None):
    return apply(scene, img, on={"fill": False, "join": True, "palos": False})


def step_no_palos(scene: dict, img=None):
    return apply(scene, img, on={"fill": True, "join": True, "palos": False})


def step_to_figuras(scene: dict, img=None):
    return apply(scene, img, cfg=replace(CFG, to_figuras=True))
