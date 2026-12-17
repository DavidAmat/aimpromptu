# Copied from aitu-backend/ocr/lab/granular/fix/subgrupos/step.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.8 the own beams of a grupo member: a post hoc step ``scene JSON in -> scene JSON out`` (family "grupos and subgrupos").

Hard rule of the user: a member's figure comes from the líneas gruesas its own palo reaches (full beams, partial beams, stubs), never from the rest of its grupo; a staff line is never a línea gruesa.
The Grupos network sometimes takes a staff line next to a short stub for a beam level (16 read 32), gives a stub of one member to its neighbour, or misses a stub. ``ink.side_count`` counts the beams that
touch a member's palo on one side in the ink; this step changes the net's count of a side only where the ink disagrees LOCALLY:

- the side has a neighbour (an inner side; the left of the first member and the right of the last are never changed);
- the ink count n is defined (the three columns agree), n >= 1, and |n - net| == 1;
- the beam thickness of the grupo was measurable and plausible (``Cfg.t_min`` .. ``Cfg.t_max`` staff spaces);
- the other inner sides of the same grupo whose ink count is defined agree with the net: at least ``Cfg.min_others`` of them and a share of ``Cfg.share`` (a grupo where the ink disagrees almost everywhere has
  a measure that is off, not a net that is wrong).

A changed side rewrites ``left`` / ``right`` and ``figure`` and makes the polys agree (``update_polys``: the polys of that side that the ink does not show go to ``scene["dropped"]`` with
``{"detector": "subgrupos", "why": "staff-line" | "no-ink", "item": poly}``, a stub poly is added for every ink beam that has no poly) (= FIG[max(left, right)]) of the member; every change goes to ``scene["params"]["subgrupos"]``. ``ON = False`` (or ``on=False``) returns the scene unchanged.

    from aitu_backend.ocr.granular.fix.subgrupos import step
    new, info = step.apply(scene, img)          # the form for ``base4.posthoc --step aitu_backend.ocr.granular.fix.subgrupos.step:step``
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass

import numpy as np

from ..grupos import geom as G
from . import ink

ON = True
FIG = {1: 8, 2: 16, 3: 32, 4: 64}
SP = 24.0


@dataclass(frozen=True)
class Cfg:
    min_others: int = 1  # the grupo's other inner sides with a defined ink count that must exist
    share: float = 1.0  # the part of them that must agree with the net
    t_min: float = 0.2  # SP: the beam thickness measured in the grupo must lie in [t_min, t_max]
    t_max: float = 0.9
    thin: float = ink.THIN
    gapf: float = ink.GAPF
    smargin: float | None = None  # (ink.SMARGIN)  a run on a staff line no thicker than the line + this part of a beam is the staff line; None: no staff test
    stol: float = ink.STOL
    protect: bool = False  # a run inside a full beam of the net is never taken for a staff line
    clip: float | None = ink.CLIP  # None: no clip at the inner edge of the polys
    pair_excl: bool = False  # the other side of the same space between two members (a stub that the net gave to the neighbour is wrong on both) is not among the sides that must agree
    min_cols: int = 2  # the ink count must come from at least this many columns (members one space apart only leave room for one)
    min_samples: int = 1  # the grupo's beam thickness must be measured on at least this many columns (0 samples = the defaults, a guess)
    ds: tuple = ink.DS
    skip_small: bool = False  # members whose heads are mostly small (grace-like) stay
    skip_zoomed: bool = False  # members the zoom step changed stay
    up: bool = True  # allow net + 1 -> ink (a stub that was missed)
    down: bool = True  # allow net - 1 -> ink (a staff line or a neighbour's stub taken)
    max_figure: int = 4
    polys: bool = True  # make the polys agree with a changed side (drop what the ink does not show, add a stub for a beam it shows)
    match: float = 0.5  # a poly and an ink beam match when they overlap by this part of the smaller one at the column looked at
    confirm: float = 0.6  # a full beam poly that spans only one gap stays when at least this part of its area is ink
    stub_len: float = 1.0  # SP: a stub added by the step runs from the palo this far toward the neighbour (at most half the way)


CFG = Cfg()


def _small(scene: dict, m: dict) -> bool:
    by = {h["id"]: h for h in scene.get("heads", [])}
    v = [bool(by[i].get("small")) for i in m.get("heads", []) if i in by]
    return bool(v) and sum(v) * 2 > len(v)


def sides_of(scene: dict, img, g: dict, cfg: Cfg = CFG, staff=None) -> dict:
    """the measure of one grupo: {"t", "gap", "rows": [{"member", "side", "net", "n", "cols"}...]} over the inner sides (the sides that have a neighbour), members in x order"""
    t, gap, ns = ink.beam_metrics_n(img, g)
    ms = sorted(range(len(g["members"])), key=lambda i: G.palo_x(g["members"][i]))
    rows = []
    for k, i in enumerate(ms):
        m = g["members"][i]
        for side in ("left", "right"):
            if (side == "left" and k == 0) or (side == "right" and k == len(ms) - 1):
                continue
            n, cols = ink.side_count(img, g, m, side, t, gap, cfg.ds, cfg.thin, cfg.gapf, cfg.clip, staff if cfg.smargin is not None else None, cfg.stol, cfg.smargin, cfg.protect)
            rows.append({"member": i, "side": side, "net": int(m.get(side) or 0), "n": n, "cols": cols, "pair": (k - 1) if side == "left" else k})
    return {"t": t, "gap": gap, "ns": ns, "rows": rows}


def decide(meas: dict, cfg: Cfg = CFG) -> list:
    """the rows of ``sides_of`` to change (each with ``new`` and the agreement of the others), by the local test"""
    t = meas["t"]
    if not (cfg.t_min * SP <= t <= cfg.t_max * SP) or meas.get("ns", 99) < cfg.min_samples:
        return []
    rows = meas["rows"]
    out = []
    for r in rows:
        n = r["n"]
        if n is None or n < 1 or n > cfg.max_figure or abs(n - r["net"]) != 1 or len(r["cols"]) < cfg.min_cols:
            continue
        if (n > r["net"] and not cfg.up) or (n < r["net"] and not cfg.down):
            continue
        others = [o for o in rows if o is not r and o["n"] is not None and not (cfg.pair_excl and o["pair"] == r["pair"])]
        agree = sum(1 for o in others if o["n"] == o["net"])
        if len(others) < cfg.min_others or agree < cfg.share * len(others) - 1e-9:
            continue
        out.append(dict(r, new=n, others=len(others), agree=agree))
    return out


def _overlap(a: tuple, b: tuple) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0])) / max(1e-6, min(a[1] - a[0], b[1] - b[0]))


def _staff_y(scene: dict, x: float) -> list:
    out = []
    for st in scene.get("staffs", []):
        r = np.asarray(st.get("lines") or [], float)
        if len(r) >= 2 and r[0, 0] - SP <= x <= r[-1, 0] + SP:
            out += [float(np.interp(x, r[:, 0], r[:, 1 + k])) for k in range(r.shape[1] - 1)]
    return out


def _fill(img, p: dict, x0: float | None = None, x1: float | None = None) -> float:
    """the part of the polygon between x0 and x1 (default: its middle 60 %) that is ink"""
    pts = p["points"]
    xs = [q[0] for q in pts]
    lo, hi = min(xs), max(xs)
    if x0 is None:
        x0, x1 = lo + 0.2 * (hi - lo), lo + 0.8 * (hi - lo)
    dark = tot = 0
    for x in np.arange(max(lo, x0), min(hi, x1) + 1e-6, 3.0):
        r = G._y_at(pts, float(x))
        if r is None:
            continue
        col = img[max(0, int(r[0])) : max(0, int(np.ceil(r[1]))), int(round(x)) : int(round(x)) + 1] < ink.INK
        dark += int(col.sum())
        tot += col.size
    return dark / tot if tot else 0.0


def _slope(g: dict, x: float) -> float:
    """dy/dx of the top edge of the lowest-level full beam that holds x (0 without one)"""
    best = None
    for p in g.get("polys", []):
        if p.get("stub"):
            continue
        xs = [q[0] for q in p["points"]]
        if min(xs) + 6 <= x <= max(xs) - 6:
            a, b = G._y_at(p["points"], x - 6.0), G._y_at(p["points"], x + 6.0)
            if a and b and (best is None or p.get("level", 9) < best[0]):
                best = (p.get("level", 9), (b[0] - a[0]) / 12.0)
    return best[1] if best else 0.0


def _clip(p: dict, x0: float, x1: float) -> dict | None:
    """the polygon ``p`` cut to the x range [x0, x1] (its top and bottom edges at the two ends), or None"""
    xs = [q[0] for q in p["points"]]
    x0, x1 = max(x0, min(xs)), min(x1, max(xs))
    a, b = G._y_at(p["points"], x0), G._y_at(p["points"], x1)
    if x1 - x0 < 2 or not a or not b:
        return None
    return dict(p, points=[[round(x0, 1), round(a[0], 1)], [round(x1, 1), round(b[0], 1)], [round(x1, 1), round(b[1], 1)], [round(x0, 1), round(a[1], 1)]])


def update_polys(scene: dict, img, g: dict, r: dict, meas: dict, cfg: Cfg, staff=None) -> tuple[list, list]:
    """make the polys of ``g`` agree with the changed side ``r`` (a row of ``sides_of``) of its member: the polys that hold the column beside the palo and match no beam of the ink are removed (a stub, or a full
    beam that spans only this gap and is not ink: the staff line or the empty level the net drew), and a stub is added for every ink beam there that has no poly. -> (added, removed [{"why", "poly"}]);
    removed polys go to ``scene["dropped"]`` (a full beam cut at the palos, or shortened to the stub of the neighbour, is recorded in ``removed`` only, with ``why`` "trimmed" / "shortened")"""
    ms = sorted(g["members"], key=G.palo_x)
    m = g["members"][r["member"]]
    k = next(i for i, q in enumerate(ms) if q is m)
    side = r["side"]
    sign = -1.0 if side == "left" else 1.0
    nb = ms[k - 1] if side == "left" else ms[k + 1]
    px, pn = G.palo_x(m), G.palo_x(nb)
    room = abs(pn - px) / SP
    ds = [d for d in cfg.ds if d <= ink.NEAR * room] or [cfg.ds[0]]
    xc = px + sign * float(np.median(ds)) * SP
    iv = ink.beam_intervals(img, g, m, xc, meas["t"], meas["gap"], cfg.thin, cfg.gapf, cfg.clip, staff, cfg.stol, cfg.smargin)
    polys = g.setdefault("polys", [])
    here = []  # (index, y range at xc) of the polys that hold the column
    for j, p in enumerate(polys):
        xs = [q[0] for q in p["points"]]
        if min(xs) - 3 <= xc <= max(xs) + 3:
            yr = G._y_at(p["points"], min(max(xc, min(xs)), max(xs)))
            if yr is not None:
                here.append((j, yr))
    matched_iv = {i for i, b in enumerate(iv) for _j, yr in here if _overlap(b, yr) >= cfg.match}
    drop, trim = [], []
    lo_g, hi_g = min(px, pn), max(px, pn)
    for j, yr in here:
        if any(_overlap(b, yr) >= cfg.match for b in iv):
            continue
        p = polys[j]
        xs = [q[0] for q in p["points"]]
        c = 0.5 * (yr[0] + yr[1])
        why = "staff-line" if any(abs(c - y) <= 0.25 * SP for y in _staff_y(scene, xc)) else "no-ink"
        if p.get("stub"):
            drop.append((j, why, None))
            continue
        # a full beam the ink does not show beside this palo: cut the gap out of it (the parts beyond the two palos stay); what is left of one that lay only in this gap is a stub of the neighbour when
        # the ink shows it there, else nothing
        keep = [q for q in (_clip(p, min(xs), lo_g) if min(xs) < lo_g - 6 else None, _clip(p, hi_g, max(xs)) if max(xs) > hi_g + 6 else None) if q]
        if not keep:
            if _fill(img, p) >= cfg.confirm:
                continue  # the ink backs it: not ours to remove
            near = (pn, pn - sign * cfg.stub_len * SP)
            if _fill(img, p, min(near), max(near)) >= cfg.confirm:
                keep = [dict(_clip(p, min(near), max(near)) or p, stub=True)]
                why = "shortened"
        trim.append((j, why, keep))
    removed = []
    for j, why, keep in sorted(drop + trim, key=lambda t: t[0], reverse=True):
        p = polys.pop(j)
        xs, ys = [q[0] for q in p["points"]], [q[1] for q in p["points"]]
        if why != "shortened" and not keep:
            scene.setdefault("dropped", []).append({"detector": "subgrupos", "why": why, "item": p, "grupo": g["id"], "box": [min(xs), min(ys), max(xs), max(ys)]})
        removed.append({"why": why if not keep or why == "shortened" else "trimmed", "poly": p})
        polys.extend(keep or [])
    added = []
    sl = _slope(g, xc)

    def stub_for(mem, x, ivs, i, sgn):
        px_ = G.palo_x(mem)
        xa, xb = sorted((px_, px_ + sgn * min(cfg.stub_len * SP, 0.5 * abs(pn - px))))
        top, bot = ivs[i]
        pts = [[round(xa, 1), round(top + sl * (xa - x), 1)], [round(xb, 1), round(top + sl * (xb - x), 1)], [round(xb, 1), round(bot + sl * (xb - x), 1)], [round(xa, 1), round(bot + sl * (xa - x), 1)]]
        p = {"level": i + 1, "stub": True, "points": pts}
        polys.append(p)
        added.append(p)

    def has_stub(x, iv_):
        for q in polys:
            xs = [v[0] for v in q["points"]]
            if q.get("stub") and min(xs) - 3 <= x <= max(xs) + 3:
                yr = G._y_at(q["points"], min(max(x, min(xs)), max(xs)))
                if yr is not None and _overlap(iv_, yr) >= cfg.match:
                    return True
        return False

    # (1) an ink beam beside this palo that no poly holds
    for i, b in enumerate(iv):
        if i not in matched_iv:
            stub_for(m, xc, iv, i, sign)
    # (2) the neighbour's facing side counts differently: the beams beyond the smaller count are stubs of the member that has more; they must be there as stub polys (the two counts of one gap
    # differ only by a stub: ``zoom-beam-pair``)
    nb_count = int(nb.get("right" if side == "left" else "left") or 0)
    n = int(r["new"])
    if n != nb_count:
        hi_m, hi_x, hi_s, base = (m, xc, sign, nb_count) if n > nb_count else (nb, pn - sign * float(np.median(ds)) * SP, -sign, n)
        ivs = iv if hi_m is m else ink.beam_intervals(img, g, hi_m, hi_x, meas["t"], meas["gap"], cfg.thin, cfg.gapf, cfg.clip, staff, cfg.stol, cfg.smargin)
        for i in range(base, len(ivs)):
            if not has_stub(hi_x, ivs[i]):
                stub_for(hi_m, hi_x, ivs, i, hi_s)
    return added, removed


def apply(scene: dict, img, on: bool | None = None, cfg: Cfg | None = None) -> tuple[dict, dict]:
    """-> (new scene, info); the input is never changed (deep copy), with the switch off the copy is equal to it"""
    out = copy.deepcopy(scene)
    cfg = cfg or CFG
    if not (ON if on is None else on):
        return out, {"changes": 0, "on": False}
    zoomed = {(c["item"], c["member"]) for c in ((out.get("params") or {}).get("zoom") or {}).get("changes", [])}
    log = []
    staff = ink.Staff(out, img) if cfg.smargin is not None else None
    for g in out.get("grupos", []):
        if len(g.get("members", [])) < 2:
            continue
        meas = sides_of(out, img, g, cfg, staff)
        for r in decide(meas, cfg):
            m = g["members"][r["member"]]
            if (cfg.skip_small and _small(out, m)) or (cfg.skip_zoomed and (g["id"], r["member"]) in zoomed):
                continue
            old = [m.get("left"), m.get("right"), m.get("figure")]
            m[r["side"]] = int(r["new"])
            mx = max(int(m.get("left") or 0), int(m.get("right") or 0))
            if mx in FIG:
                m["figure"] = FIG[mx]
            added, removed = update_polys(out, img, g, r, meas, cfg, staff) if cfg.polys else ([], [])
            log.append({"grupo": g["id"], "member": r["member"], "side": r["side"], "old": r["net"], "new": r["new"], "cols": r["cols"], "t": round(meas["t"], 1), "gap": round(meas["gap"], 1),
                        "others": r["others"], "agree": r["agree"], "figure": [old[2], m.get("figure")], "polys_added": added, "polys_removed": removed})
    if log:
        out["params"] = dict(out.get("params") or {}, subgrupos={"changes": log, "cfg": asdict(cfg)})
    return out, {"changes": len(log)}


def step(scene: dict, img):
    """``base4.posthoc --step aitu_backend.ocr.granular.fix.subgrupos.step:step``"""
    return apply(scene, img)
