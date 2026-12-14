# Copied from aitu-backend/ocr/lab/granular/fix/zoom/tiles.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Tiles of a dense part: windows of the línea over the part's x range (full height), enlarged by the part's z, read by the Grupos detector, boxes mapped back to línea pixels."""

from __future__ import annotations

import math

import numpy as np

from .density import SPACE, Cfg


def windows(part: dict, W: int, cfg: Cfg) -> list[dict]:
    """The windows [{"x0", "x1", "inner_left", "inner_right"}] (integer línea pixels) that cover ``part``: width TILE_W, step TILE_W - OVERLAP; a part narrower than a tile gives one tile
    of full width centred on it (as much context as the image allows). ``inner_*``: that edge is cut inside the part (a neighbour tile continues past it)."""
    tw = int(round(cfg.tile_w_sp * SPACE))
    ov = int(round(cfg.overlap_sp * SPACE))
    a, b = int(math.floor(part["x0"])), int(math.ceil(part["x1"]))
    b = min(b, W)
    if b - a <= tw:
        c = 0.5 * (a + b)
        x0 = int(round(max(0, min(c - tw / 2, W - tw))))
        return [{"x0": x0, "x1": min(W, x0 + tw), "inner_left": False, "inner_right": False}]
    step = tw - ov
    n = 1 + math.ceil((b - a - tw) / step)
    out = []
    for k in range(n):
        x0 = a + k * step
        x1 = x0 + tw
        if k == n - 1:  # the last tile ends where the part ends (more overlap with its neighbour, never less)
            x1 = b
            x0 = max(a, b - tw)
        out.append({"x0": x0, "x1": x1, "inner_left": k > 0, "inner_right": k < n - 1})
    return out


def cut_staffs(staffs, x0: int, x1: int):
    """the claves ``Staff`` objects cut to the columns x0:x1 (NaN kept); a staff with fewer than 2 valid columns there is left out"""
    from ...det.claves.rules import Staff

    out = []
    for st in staffs:
        c = st.cols[:, x0:x1]
        ok = ~np.isnan(c[0]) & ~np.isnan(c[4])
        if ok.sum() < 2:
            continue
        out.append(Staff(c.copy(), st.clef, st.name))
    return out


def map_back(o, z: float, x0: float):
    """a box [x0, y0, x1, y1] or a point [x, y] of the enlarged tile -> línea pixels"""
    if o is None:
        return None
    if len(o) == 4:
        return [round(o[0] / z + x0, 1), round(o[1] / z, 1), round(o[2] / z + x0, 1), round(o[3] / z, 1)]
    return [round(o[0] / z + x0, 1), round(o[1] / z, 1)]


def tile_members(grupos: list[dict], z: float, x0: float) -> list[dict]:
    """the members of the decoded grupos of one tile (enlarged pixels) as flat dicts in línea pixels; ``first`` / ``last``: the first / last member of its decoded grupo"""
    out = []
    for gi, g in enumerate(grupos):
        ms = sorted(g["members"], key=lambda m: 0.5 * (m["palo"][0] + m["palo"][2]))
        for i, m in enumerate(ms):
            out.append({"palo": map_back(m["palo"], z, x0), "tip": map_back(m.get("tip"), z, x0), "heads": [map_back(h, z, x0) for h in m.get("heads", [])], "left": int(m["left"]), "right": int(m["right"]),
                        "figure": int(m["figure"]), "score": float(m.get("score", 0.0)), "grupo": gi, "first": i == 0, "last": i == len(ms) - 1, "n": len(ms)})
    return out


class TileReader:
    """The Grupos detector, loaded once per process, with a GPU memory cap; ``grupos(E, staffs)`` -> the decoded grupos of an (enlarged) image, in its pixels."""

    def __init__(self, device: str = "cuda", fraction: float = 0.16):
        import torch

        from ...det.grupos import predict as GP
        from ...scene import assemble as A

        self.torch, self.GP, self.device = torch, GP, device
        if device == "cuda":
            torch.cuda.set_per_process_memory_fraction(fraction)  # 0.16 of 24.5 GB = 4 GB
        self.det = GP.Detector(GP.weights_of(A.RUNS["grupos"]), device)

    def grupos(self, E: np.ndarray, staffs) -> list[dict]:
        from ...det.figuras import predict as FP

        G = self.GP.decode(self.det.raw(E), E, find=True, staffs=FP.to_grupos_staffs(staffs) if staffs else None)
        if self.device == "cuda":
            self.torch.cuda.empty_cache()
        return G["grupos"]


def read_part(img: np.ndarray, staffs, part: dict, reader, cfg: Cfg) -> list[dict]:
    """[{"part", "tile", "x0", "x1", "inner_left", "inner_right", "z", "members": [...]}] of the tiles of one part; a tile with no staff is not read"""
    from ...det.adornos import common as AC

    z = part["z"]
    res = []
    for k, w in enumerate(windows(part, img.shape[1], cfg)):
        st = cut_staffs(staffs, w["x0"], w["x1"])
        if not st:
            continue
        tile = np.ascontiguousarray(img[:, w["x0"]:w["x1"]])
        E = AC.enlarge(tile, z)
        stE = AC.scale_staffs(st, z, E.shape[1])
        gr = reader.grupos(E, stE)
        res.append({"part": part.get("index", 0), "tile": k, **w, "z": z, "members": tile_members(gr, z, w["x0"])})
    return res
