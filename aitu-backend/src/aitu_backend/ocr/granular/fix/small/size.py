# Copied from aitu-backend/ocr/lab/granular/fix/small/size.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The size step of 3B.4.16: a post hoc scene step that measures every note head against the staff space and the normal heads of its línea and marks the small ones ``small: true`` (the reader writes ``sm``).

The scene's own ``small`` flag (``det/adornos/sizes.py``) takes the p75 of all the línea's head widths as the normal size, so a línea where most heads are small (a run of small notes, a left-hand figure) is missed.
Here a head's width in staff-space units (``w24 = w * 24 / sp``, 24 px the nominal space) is compared with ``ref``, the median ``w24`` of the línea's normal heads (those at least ``ref_min`` wide; ``ref_default``
when fewer than ``ref_n``): small when ``w24 / ref <= ratio`` and ``w24 <= abs_max``. Heads of small staffs (ossia) are left out. With ``vote`` the heads of one unit (a grupo, a figura) take the majority flag of
the unit (a grupo: of the whole grupo, a run is one size). Adorno heads are never changed. ``unset`` (off) clears the flag of a head the scene calls small whose ratio is at least ``unset_ratio``.

    step(scene, img) -> (scene, info)        # module defaults, the form base4.posthoc / scene8.run8 call
    step_off(scene, img)                     # the switch off: a deep copy, byte-identical JSON
    step_unset(scene, img)                   # the variant unset=True
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, replace

import numpy as np

NOMINAL = 24.0


@dataclass
class Cfg:
    ratio: float = 0.78
    abs_max: float = 24.0
    ref_min: float = 24.5
    ref_n: int = 3
    ref_default: float = 29.0
    small_staff: float = 0.85
    vote: bool = True
    unset: bool = False
    unset_ratio: float = 0.88


ON = True
CFG = Cfg()


def staff_space(staff: dict) -> float:
    """the staff space (px) of a staff: the median distance of its neighbour lines over the samples ``[x, y0..y4]``"""
    d = [np.diff(r[1:]) for r in staff["lines"] if len(r) > 2]
    if not d:
        return NOMINAL
    return float(np.median(np.concatenate(d)))


def _adorno_ids(scene: dict) -> set:
    return {hid for a in scene.get("adornos", []) for m in a.get("members", []) for hid in m.get("heads", [])}


def measure(scene: dict, cfg: Cfg | None = None) -> dict:
    """head id -> {"w24", "h24", "ratio", "small", "skip", "ref"}; ``ref`` is the línea's (the same for every head). ``skip``: the head stands on a small staff (its flag is not measured)."""
    cfg = cfg or CFG
    staffs = {int(s["index"]): s for s in scene.get("staffs", [])}
    sp = {i: staff_space(s) for i, s in staffs.items()}
    top = max(sp.values()) if sp else NOMINAL
    small_st = {i for i, s in staffs.items() if s.get("small") or sp[i] < cfg.small_staff * top}
    rows = {}
    for h in scene.get("heads", []):
        if h.get("pentagrama") is None:  # no staff to measure it by
            continue
        b = h["box"]
        s = sp.get(int(h["pentagrama"]), NOMINAL)
        rows[h["id"]] = {"w24": (b[2] - b[0]) * NOMINAL / s, "h24": (b[3] - b[1]) * NOMINAL / s, "skip": int(h["pentagrama"]) in small_st}
    big = [r["w24"] for r in rows.values() if not r["skip"] and r["w24"] >= cfg.ref_min]
    ref = float(np.median(big)) if len(big) >= cfg.ref_n else cfg.ref_default
    for r in rows.values():
        r["ref"] = ref
        r["ratio"] = r["w24"] / ref
        r["small"] = (not r["skip"]) and r["ratio"] <= cfg.ratio and r["w24"] <= cfg.abs_max
    return rows


def _units(scene: dict) -> list[list[str]]:
    """the groups of heads that vote together: a grupo (all its members), a figura; adornos are not units (never changed)"""
    out = [[hid for m in g.get("members", []) for hid in m.get("heads", [])] for g in scene.get("grupos", [])]
    out += [list(f.get("heads", [])) for f in scene.get("figuras", [])]
    return out


def apply(scene: dict, img=None, cfg: Cfg | None = None, on: bool | None = None) -> tuple[dict, dict]:
    """a deep copy of ``scene`` with the heads' ``small`` set by the size; ``on=False`` (or ``ON`` False): the copy unchanged"""
    cfg = cfg or CFG
    out = copy.deepcopy(scene)
    if not (ON if on is None else on):
        return out, {}
    # an orphan on no staff is a mark beside the system (the brace) taken for a small head: the reader cannot place it
    out["heads"] = [h for h in out.get("heads", []) if h.get("pentagrama") is not None or h.get("owner") != "orphan"]
    m = measure(out, cfg)
    flag = {hid: r["small"] for hid, r in m.items() if not r["skip"]}  # the measured flag of every head of a normal staff
    adorno = _adorno_ids(out)
    if cfg.vote:
        for unit in _units(out):
            ids = [i for i in unit if i in flag and i not in adorno]
            if ids:
                v = 2 * sum(m[i]["small"] for i in ids) > len(ids)
                for i in ids:
                    flag[i] = v
    changed = []
    for h in out.get("heads", []):
        hid = h["id"]
        if hid not in flag or hid in adorno or h.get("owner") == "adorno":
            continue
        new = bool(h.get("small")) or flag[hid]
        if cfg.unset and h.get("small") and not flag[hid] and m[hid]["ratio"] >= cfg.unset_ratio:
            new = False
        if new != bool(h.get("small")):
            h["small"] = new
            changed.append({"id": hid, "w24": round(m[hid]["w24"], 1), "ratio": round(m[hid]["ratio"], 3), "small": new})
    ref = next((r["ref"] for r in m.values()), cfg.ref_default)
    out.setdefault("params", {})["small_size"] = {"ref": round(ref, 2), "changed": changed, "cfg": cfg.__dict__.copy()}
    return out, {"ref": round(ref, 2), "changed": len(changed), "set": sum(c["small"] for c in changed), "cleared": sum(not c["small"] for c in changed)}


def step(scene: dict, img=None):
    return apply(scene, img)


def step_off(scene: dict, img=None):
    return apply(scene, img, on=False)


def step_unset(scene: dict, img=None):
    return apply(scene, img, cfg=replace(CFG, unset=True))
