# Copied from aitu-backend/ocr/lab/granular/det/adornos/common.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Shared pieces of the Notas de adorno detector: the enlarged image (a small head gets the size of a normal one), its staffs, the Grupos output moved back to the original pixels, the inputs of a crop."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import copy, json
from pathlib import Path
import cv2, numpy as np
from ..claves import rules as CR

SP = 24.0
SCALE = 1.35
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/adornos")
WEIGHTS = _weights("adornos")


def enlarge(img: np.ndarray, s: float = SCALE) -> np.ndarray:
    return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)


def scale_staffs(staffs, s: float, W: int):
    """the staffs (``claves.rules.Staff``) of an image enlarged by ``s`` (width ``W`` after)"""
    out = []
    xa = np.arange(W, dtype=np.float64) / s
    for st in staffs:
        n = st.cols.shape[1]; ok = np.interp(xa, np.arange(n), (~np.isnan(st.cols[0]) & ~np.isnan(st.cols[4])).astype(float)) > 0.99
        cols = np.stack([np.interp(xa, np.arange(n), np.nan_to_num(st.cols[k], nan=float(np.nanmean(st.cols[k])) if not np.isnan(st.cols[k]).all() else 0.0)) for k in range(5)]) * s
        cols[:, ~ok] = np.nan
        out.append(CR.Staff(cols.astype(np.float32), st.clef, st.name))
    return out


def _mv(b, f):
    return [round(float(v) * f, 2) for v in b] if b is not None else None


def scale_G(G: dict, f: float) -> dict:
    """the output of the Grupos detector with every coordinate multiplied by ``f`` (1 / SCALE: from the enlarged image back to the original)"""
    G = copy.deepcopy(G)
    for c in G.get("cabezas", []) + G.get("palos", []): c["box"] = _mv(c["box"], f)
    for g in G.get("grupos", []):
        g["box"] = _mv(g["box"], f)
        for m in g["members"]:
            m["palo"] = _mv(m["palo"], f); m["tip"] = _mv(m["tip"], f) if m.get("tip") else m.get("tip"); m["heads"] = [_mv(h, f) for h in m["heads"]]
        for pl in g.get("polys", []): pl["points"] = [_mv(q, f) for q in pl["points"]]
    return G


def inputs_of_crop(cid: str):
    """(grey image, staffs of the OCR (``claves.rules.Staff``), the Grupos ``Staffs``) of a pasajes crop"""
    from ... import tiles as T
    from ..grupos import staffs as GS
    o, _ = T.load_ocr(cid); im = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), cv2.IMREAD_GRAYSCALE)
    return im, CR.staffs_from_ocr(o, im.shape[1]), GS.Staffs.of_ocr(o)


def inputs_of_tile(s: dict):
    from ... import tiles as T
    from ..grupos import staffs as GS
    o, _ = T.load_ocr(s["crop"]); tb = s["tile_box"]; im = cv2.imread(str(T.TILES / s["tile"]), cv2.IMREAD_GRAYSCALE)
    return im, CR.staffs_for_tile(s["crop"], tb, tb[2] - tb[0]), GS.Staffs.of_ocr(o, tb[0], tb[1])


GPU_FRACTION = 0.16   # of the 24 GB card: 4 GB at most (the card is shared)


def cap_gpu():
    """at most 4 GB of the GPU for this process; call at the start of every run, and ``torch.cuda.empty_cache()`` between images"""
    import torch
    if torch.cuda.is_available(): torch.cuda.set_per_process_memory_fraction(GPU_FRACTION)
