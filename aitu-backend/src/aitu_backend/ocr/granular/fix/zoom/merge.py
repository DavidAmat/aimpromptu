# Copied from aitu-backend/ocr/lab/granular/fix/zoom/merge.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""SAHI-style merge of the members read on overlapping tiles into one flat list of zoom members (palo box, left, right, figure, score, z, tile)."""

from __future__ import annotations

from .density import Cfg, _cx


def palo_match(a, b, cfg: Cfg) -> bool:
    """two palo boxes are the same palo: x centres within MATCH_DX px and the vertical overlap >= MATCH_OV of the shorter palo"""
    if abs(_cx(a) - _cx(b)) > cfg.match_dx:
        return False
    ov = min(a[3], b[3]) - max(a[1], b[1])
    short = min(a[3] - a[1], b[3] - b[1])
    return short > 0 and ov >= cfg.match_ov * short


def merge(tiles: list[dict], cfg: Cfg | None = None) -> list[dict]:
    """``tiles``: the results of ``tiles.read_part`` (all parts). 1) a member whose palo centre is within OVERLAP/2 of an inner cut edge of its tile is dropped (its palo is in the core of the
    neighbour tile); 2) the duplicates left (same palo in two tiles) are resolved by the larger distance to the tile's edge, then the higher score. Returns the members left to right with
    ``z``, ``tile`` (index in the part), ``part`` and ``edge`` (distance to the nearest edge of its tile)."""
    cfg = cfg or Cfg()
    half = 0.5 * cfg.overlap_sp * 24.0
    cand = []
    for t in tiles:
        for m in t["members"]:
            c = _cx(m["palo"])
            dl, dr = c - t["x0"], t["x1"] - c
            if (t["inner_left"] and dl < half) or (t["inner_right"] and dr < half):
                continue
            cand.append({**m, "z": t["z"], "tile": t["tile"], "part": t["part"], "edge": round(min(dl, dr), 1)})
    cand.sort(key=lambda m: (-m["edge"], -m["score"]))
    kept: list[dict] = []
    for m in cand:
        if not any(m["part"] == k["part"] and k["tile"] != m["tile"] and palo_match(m["palo"], k["palo"], cfg) for k in kept):
            kept.append(m)
    kept.sort(key=lambda m: _cx(m["palo"]))
    return kept
