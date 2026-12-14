# Copied from aitu-backend/ocr/lab/granular/fix/zoom/density.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The dense parts of a línea: x ranges where the notes of grupos, adornos or orphans are small (in absolute size) and crowded, and the zoom of each.

All lengths are línea pixels at 24 px per staff space (the scene's own scale). ``Cfg`` holds every constant; the module constants are its defaults.
"""

from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass

SPACE = 24.0  # px per staff space of a línea scene

# --- the constants, each with its reason --------------------------------------------------------------------------------------------------------------
H_NORM = 27.0  # median head height (px) of a normal head: the median of the non-small heads of the gval scenes is 27.6; the Grupos net was trained on heads this size
SMALL_RATIO = 0.8  # a head is small in absolute size when its height <= SMALL_RATIO * H_NORM (cadenzas, adornos: 0.6-0.7 of normal; the scene's own ``small`` flag is relative to the línea)
N_MIN = 3  # fewer small heads than this is no passage (one or two grace notes are read well at 1x)
GAP_SP = 6.0  # staff spaces: two small heads farther apart than this are in two parts
PAD_SP = 3.0  # staff spaces added on both sides of a part (the palos of its heads and their beams lie beside the heads)
Z_MAX = 1.75  # normal grupos degrade past ~1.65 (8 -> 16 at 1.8) and small ones again at 2.0: never enlarge more
Z_MIN = 1.2  # a part that would be enlarged less than this is read well enough at 1x: not zoomed
TILE_W_SP = 32.0  # tile width in staff spaces of the original (1.75 x 768 px = 1344 px: a comfortable input for the net)
OVERLAP_SP = 8.0  # must exceed the widest gap between two neighbouring palos of a grupo, so that each palo is in the core of one tile
MATCH_DX = 6.0  # px: palo centres of a zoom member and a base member within this match
MATCH_OV = 0.6  # their vertical overlap must be at least this share of the shorter palo
NORMAL_Z = 1.25  # the extra trial: normal-size dense grupos
NORMAL_LEVELS = 3  # ... with 3 or more beam levels
NORMAL_GAP_SP = 1.5  # ... and members closer than this (staff spaces)
NORMAL_RUN = 3  # ... in a run of at least this many members


@dataclass
class Cfg:
    h_norm: float = H_NORM
    small_ratio: float = SMALL_RATIO
    n_min: int = N_MIN
    gap_sp: float = GAP_SP
    pad_sp: float = PAD_SP
    z_max: float = Z_MAX
    z_min: float = Z_MIN
    tile_w_sp: float = TILE_W_SP
    overlap_sp: float = OVERLAP_SP
    match_dx: float = MATCH_DX
    match_ov: float = MATCH_OV
    scales: tuple = (1.0,)  # multi-scale vote: each part is read at z * f for every f (clipped to [z_min, z_max]; a scale that clips to a z already read is read once); (1.0,) = off
    reconcile: bool = True  # right_i == left_{i+1} in an item that the zoom changed (reconcile.py)
    normal_dense: bool = False  # off by default: report only
    normal_z: float = NORMAL_Z
    normal_levels: int = NORMAL_LEVELS
    normal_gap_sp: float = NORMAL_GAP_SP
    normal_run: int = NORMAL_RUN

    def dict(self) -> dict:
        return asdict(self)

    @property
    def small_h(self) -> float:
        return self.small_ratio * self.h_norm


def _hh(b) -> float:
    return b[3] - b[1]


def _cx(b) -> float:
    return 0.5 * (b[0] + b[2])


def zoom_for(median_h: float, cfg: Cfg) -> float:
    """z = clip(H_NORM / median head height, 1, Z_MAX)"""
    return round(min(max(cfg.h_norm / max(median_h, 1.0), 1.0), cfg.z_max), 3)


def members_of(scene: dict) -> list[dict]:
    """every grupo member and every member of an adorno of kind grupo: {"item": "g3", "member": i, "m": the member dict, "palo", "heads": [head boxes]}"""
    hb = {h["id"]: h["box"] for h in scene["heads"]}
    out = []
    for g in scene.get("grupos", []):
        for i, m in enumerate(g["members"]):
            out.append({"item": g["id"], "member": i, "m": m, "palo": m["palo"], "heads": [hb[x] for x in m["heads"] if x in hb], "n": len(g["members"])})
    for a in scene.get("adornos", []):
        if a.get("kind") != "grupo":
            continue
        for i, m in enumerate(a["members"]):
            out.append({"item": a["id"], "member": i, "m": m, "palo": m.get("palo"), "heads": [hb[x] for x in m["heads"] if x in hb], "n": len(a["members"])})
    return [o for o in out if o["palo"] is not None]


def member_small(mem: dict, cfg: Cfg) -> bool:
    """the member's own heads are small in absolute size (median height)"""
    return bool(mem["heads"]) and statistics.median(_hh(b) for b in mem["heads"]) <= cfg.small_h


def eligible(mem: dict, part: dict, cfg: Cfg) -> bool:
    """a member is re-read when its palo lies in the part's x range and (a small part) its own heads are small, (a normal-dense part) its heads are not small"""
    if not (part["x0"] <= _cx(mem["palo"]) <= part["x1"]):
        return False
    return member_small(mem, cfg) if part["kind"] == "small" else not member_small(mem, cfg)


def _level(m: dict) -> int:
    return max(m.get("left") or 0, m.get("right") or 0)


def _clusters(xs: list[tuple[float, object]], gap: float) -> list[list]:
    xs = sorted(xs, key=lambda t: t[0])
    out: list[list] = []
    for x, o in xs:
        if out and x - out[-1][-1][0] <= gap:
            out[-1].append((x, o))
        else:
            out.append([(x, o)])
    return out


def _stats(part: dict, mems: list[dict], n_heads: int, cfg: Cfg) -> dict:
    sp = max((part["x1"] - part["x0"]) / SPACE, 1e-6)
    inn = [o for o in mems if eligible(o, part, cfg)]
    lv = [_level(o["m"]) for o in inn]
    return {"heads": n_heads, "members": len(inn), "heads_per_space": round(n_heads / sp, 2), "members_per_space": round(len(inn) / sp, 2), "levels_per_member": round(sum(lv) / len(lv), 2) if lv else 0.0}


def parts(scene: dict, cfg: Cfg | None = None) -> list[dict]:
    """The dense parts of the línea scene, left to right within each kind (small first): [{"kind": "small"|"normal", "x0", "x1", "z", "median_h", "density": {...}}].

    small: heads of owner grupo / adorno / orphan, small in absolute size, >= N_MIN of them with gaps <= GAP_SP, padded by PAD_SP, with at least one grupo member in them.
    normal (only with ``cfg.normal_dense``): runs of >= NORMAL_RUN members of one grupo, normal-size heads, >= NORMAL_LEVELS beams, palos closer than NORMAL_GAP_SP.
    """
    cfg = cfg or Cfg()
    W = scene["image"]["size"][0]
    pad = cfg.pad_sp * SPACE
    mems = members_of(scene)
    out: list[dict] = []
    small = [h for h in scene["heads"] if h.get("owner") in ("grupo", "adorno", "orphan") and _hh(h["box"]) <= cfg.small_h]
    for cl in _clusters([(_cx(h["box"]), h) for h in small], cfg.gap_sp * SPACE):
        if len(cl) < cfg.n_min:
            continue
        hs = [o for _, o in cl]
        med = statistics.median(_hh(h["box"]) for h in hs)
        z = zoom_for(med, cfg)
        if z < cfg.z_min:
            continue
        p = {"kind": "small", "x0": round(max(0.0, min(h["box"][0] for h in hs) - pad), 1), "x1": round(min(float(W), max(h["box"][2] for h in hs) + pad), 1), "z": z,
             "median_h": round(med, 1)}
        if not any(eligible(o, p, cfg) for o in mems):  # no grupo member to fix: no reason to read it
            continue
        p["density"] = _stats(p, mems, len(hs), cfg)
        out.append(p)
    if cfg.normal_dense:
        gap = cfg.normal_gap_sp * SPACE
        runs = []
        for it in sorted({o["item"] for o in mems}):
            ms = sorted((o for o in mems if o["item"] == it and not member_small(o, cfg) and _level(o["m"]) >= cfg.normal_levels), key=lambda o: _cx(o["palo"]))
            run: list[dict] = []
            for o in ms:
                if run and o["member"] == run[-1]["member"] + 1 and _cx(o["palo"]) - _cx(run[-1]["palo"]) < gap:
                    run.append(o)
                else:
                    if len(run) >= cfg.normal_run:
                        runs.append(run)
                    run = [o]
            if len(run) >= cfg.normal_run:
                runs.append(run)
        for cl in _clusters([(_cx(r[0]["palo"]), r) for r in runs], cfg.gap_sp * SPACE):
            ros = [o for _, r in cl for o in r]
            xs = [b for o in ros for b in (o["palo"][0], o["palo"][2])]
            p = {"kind": "normal", "x0": round(max(0.0, min(xs) - pad), 1), "x1": round(min(float(W), max(xs) + pad), 1), "z": cfg.normal_z,
                 "median_h": round(statistics.median(_hh(b) for o in ros for b in o["heads"]), 1) if any(o["heads"] for o in ros) else 0.0}
            p["density"] = _stats(p, mems, sum(len(o["heads"]) for o in ros), cfg)
            out.append(p)
    for i, p in enumerate(out):
        p["index"] = i
    return out
