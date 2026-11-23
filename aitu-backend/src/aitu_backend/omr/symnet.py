"""The symbol network of plan 02, phase 7: one small convolutional model that looks at a page at 20 px per staff space.

Input: two channels, the page and the page without lines (``omr.staffs``). The page keeps what the removal damages (a
sharp on a ledger line loses strokes in the image without lines), the image without lines shows what the lines hide.

Output, per pixel, two kinds of maps:

* **centres** (:data:`CENTRES`): one map per class of symbol that has a centre. A symbol is a peak of its map, so two heads that
  touch in a second are two peaks, with no shape to split;
* **masks** (:data:`MASKS`): the ink of long shapes (stems, beams, barlines, curves). They are measured by geometry later.

:func:`targets` makes both from the exact boxes of the synthetic samples, for any window of a sample.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

__all__ = ["CENTRES", "FAMILIES", "MASKS", "Maps", "Pair", "SIGMA", "load_pair", "union_signs", "centre_class", "detect", "load", "mask_class", "split_dots", "targets", "build",
           "peaks", "run"]

CENTRES = ("head_black", "head_half", "head_whole", "head_black_small", "head_half_small", "dot", "staccato",
           "acc_sharp", "acc_flat", "acc_natural", "acc_dsharp", "acc_dflat",
           "rest_long", "rest_4", "rest_8", "rest_16", "rest_32",
           "clef_g", "clef_f", "flag_1", "flag_2", "flag_3", "timesig", "ottava_number", "tuplet_number", "finger")
MASKS = ("head", "stem", "beam", "flag", "barline", "curve", "ottava_line", "tuplet_bracket", "arpeggio", "text")
#: Classes that compete for one symbol. A symbol the network is unsure about splits its score over them (a head between big and
#: small: 0.30 + 0.24, under any floor on one map), so peaks are searched on the sum of a family and the strongest map names them.
FAMILIES = (("head_black", "head_half", "head_whole", "head_black_small", "head_half_small"), ("dot", "staccato"),
            ("acc_sharp", "acc_flat", "acc_natural", "acc_dsharp", "acc_dflat"),
            ("rest_long", "rest_4", "rest_8", "rest_16", "rest_32"), ("clef_g", "clef_f"), ("flag_1", "flag_2", "flag_3"),
            ("timesig",), ("ottava_number",), ("tuplet_number", "finger"))
SIGMA = 1.6  # of a peak, px
_REST = {"restWhole": "rest_long", "restHalf": "rest_long", "restDoubleWhole": "rest_long", "restQuarter": "rest_4",
         "rest8th": "rest_8", "rest16th": "rest_16", "rest32nd": "rest_32", "rest64th": "rest_32", "rest128th": "rest_32",
         "E4E2": "rest_long", "E4E3": "rest_long", "E4E4": "rest_long", "E4E5": "rest_4", "E4E6": "rest_8",
         "E4E7": "rest_16", "E4E8": "rest_32", "E4E9": "rest_32", "E4EA": "rest_32"}
_FLAG = {"E240": 1, "E241": 1, "E242": 2, "E243": 2, "E244": 3, "E245": 3, "E246": 3, "E247": 3, "E248": 3, "E249": 3}
_DIRECT = {"notehead_black": "head_black", "notehead_half": "head_half", "notehead_whole": "head_whole",
           "notehead_black_small": "head_black_small", "notehead_half_small": "head_half_small", "dot": "dot",
           "staccato": "staccato", "acc_sharp": "acc_sharp", "acc_flat": "acc_flat", "acc_natural": "acc_natural",
           "acc_dsharp": "acc_dsharp", "acc_dflat": "acc_dflat", "keysig_sharp": "acc_sharp", "keysig_flat": "acc_flat",
           "keysig_natural": "acc_natural", "clef_g": "clef_g", "clef_g_small": "clef_g", "clef_f": "clef_f",
           "clef_f_small": "clef_f", "timesig": "timesig", "ottava_number": "ottava_number",
           "tuplet_number": "tuplet_number", "finger": "finger"}
_MASK = {"stem": "stem", "beam": "beam", "flag": "flag", "barline": "barline", "tie": "curve", "slur": "curve",
         "ottava_line": "ottava_line", "tuplet_bracket": "tuplet_bracket", "arpeggio": "arpeggio", "dynamic": "text",
         "pedal": "text", "ornament": "text", "text": "text", "other": "text", "brace": "text"}
CI = {c: i for i, c in enumerate(CENTRES)}
MI = {c: i for i, c in enumerate(MASKS)}


def centre_class(sym: dict) -> str | None:
    """The map of a symbol, or None when it has no centre map."""
    cls = sym["cls"]
    if cls == "rest":
        g = str(sym.get("glyph", "")).split()
        return _REST.get(g[0]) if g else None
    if cls == "flag":
        g = str(sym.get("glyph", ""))
        if g.startswith("flag"):
            n = {"8th": 1, "16th": 2}.get(g[4:].split("U")[0].split("D")[0], 3)
        else:
            n = _FLAG.get(g.split()[0] if g else "", 0)
        return f"flag_{n}" if n else None
    return _DIRECT.get(cls)


def mask_class(sym: dict) -> str | None:
    if sym["cls"].startswith("notehead"):
        return "head"
    return _MASK.get(sym["cls"])


def _stamp(a: np.ndarray, x: float, y: float, sigma: float) -> None:
    r = int(3 * sigma + 1)
    cx, cy = int(round(x)), int(round(y))
    h, w = a.shape
    x0, x1, y0, y1 = max(0, cx - r), min(w, cx + r + 1), max(0, cy - r), min(h, cy + r + 1)
    if x0 >= x1 or y0 >= y1:
        return
    gx = np.exp(-((np.arange(x0, x1) + 0.5 - x) ** 2) / (2 * sigma * sigma))
    gy = np.exp(-((np.arange(y0, y1) + 0.5 - y) ** 2) / (2 * sigma * sigma))
    np.maximum(a[y0:y1, x0:x1], gy[:, None] * gx[None, :], out=a[y0:y1, x0:x1])


def targets(symbols: list[dict], ink: np.ndarray, x0: float = 0.0, y0: float = 0.0, sx: float = 1.0, sy: float = 1.0
            ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``symbols``: boxes in pixels of a sample; ``ink``: the bool window (after any change of scale ``sx``, ``sy``), whose top
    left corner is ``(x0, y0)`` in those pixels. Returns ``centres`` (C, h, w) float32, ``masks`` (M, h, w) bool and ``ignore``
    (h, w) bool: pixels of symbols with no class here, whose peaks must not be punished (a rest with no glyph name)."""
    h, w = ink.shape
    cen = np.zeros((len(CENTRES), h, w), np.float32)
    msk = np.zeros((len(MASKS), h, w), bool)
    ignore = np.zeros((h, w), bool)
    for s in symbols:
        bx0, by0, bx1, by1 = ((s["box"][0] - x0) * sx, (s["box"][1] - y0) * sy, (s["box"][2] - x0) * sx, (s["box"][3] - y0) * sy)
        if bx1 < 0 or by1 < 0 or bx0 > w or by0 > h:
            continue
        c = centre_class(s)
        if c is not None:
            _stamp(cen[CI[c]], (bx0 + bx1) / 2, (by0 + by1) / 2, SIGMA)
        elif s["cls"] in ("rest", "flag"):
            ignore[max(0, int(by0)):int(by1) + 1, max(0, int(bx0)):int(bx1) + 1] = True
        m = mask_class(s)
        if m is not None:
            pad = 1 if m in ("stem", "barline") else 0
            msk[MI[m], max(0, int(by0) - pad):int(by1) + 1 + pad, max(0, int(bx0) - pad):int(bx1) + 1 + pad] = True
    msk &= ink[None]
    # a pixel of a head is not a stem or a beam: the stem and the beam stop at the head
    msk[MI["beam"]] &= ~msk[MI["stem"]]
    # the box of a curve holds whatever it passes over: only what is left is the curve
    msk[MI["curve"]] &= ~msk[[MI[c] for c in ("head", "stem", "beam", "flag", "barline", "text")]].any(0)
    return cen, msk, ignore


def split_dots(symbols: list[dict], ink: np.ndarray, space: float = 20.0) -> list[dict]:
    """Verovio gives one box to all the dots of a chord: one symbol per dot, from the ink inside that box."""
    from scipy import ndimage

    out = []
    for s in symbols:
        b = s["box"]
        if s["cls"] != "dot" or max(b[2] - b[0], b[3] - b[1]) <= 0.7 * space:
            out.append(s)
            continue
        x0, y0, x1, y1 = max(0, int(b[0]) - 1), max(0, int(b[1]) - 1), int(b[2]) + 2, int(b[3]) + 2
        lab, n = ndimage.label(ink[y0:y1, x0:x1])
        for sl in ndimage.find_objects(lab):
            if sl[0].stop - sl[0].start >= 3 and sl[1].stop - sl[1].start >= 3:
                out.append({**s, "box": [x0 + sl[1].start, y0 + sl[0].start, x0 + sl[1].stop, y0 + sl[0].stop]})
    return out


def build(width: int = 24):
    """The model: a U-Net of five levels (stride 16, so it sees about 12 staff spaces around a pixel)."""
    import torch
    from torch import nn

    class Block(nn.Module):
        def __init__(self, a, b):
            super().__init__()
            self.f = nn.Sequential(nn.Conv2d(a, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.SiLU(inplace=True),
                                   nn.Conv2d(b, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.SiLU(inplace=True))

        def forward(self, x):
            return self.f(x)

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            w = [width, width * 2, width * 4, width * 8, width * 12]
            self.down = nn.ModuleList([Block(2, w[0])] + [Block(w[i], w[i + 1]) for i in range(4)])
            self.up = nn.ModuleList([Block(w[i + 1] + w[i], w[i]) for i in range(3, -1, -1)])
            self.pool = nn.MaxPool2d(2)
            self.head = nn.Conv2d(w[0], len(CENTRES) + len(MASKS), 1)
            nn.init.constant_(self.head.bias, -4.0)

        def forward(self, x):
            skips = []
            for i, d in enumerate(self.down):
                x = d(x if i == 0 else self.pool(x))
                skips.append(x)
            for j, u in enumerate(self.up):
                s = skips[3 - j]
                x = nn.functional.interpolate(x, size=s.shape[-2:], mode="nearest")
                x = u(torch.cat([x, s], 1))
            return self.head(x)

    return Net()


def _one_per_peak(rows: np.ndarray, radius: float) -> np.ndarray:
    """Equal values around a peak (a centre between two pixels, or half precision) give several maxima: keep the best of each."""
    if len(rows) < 2:
        return rows
    rows = rows[np.argsort(-rows[:, 2], kind="stable")]
    keep: list[int] = []
    order = np.argsort(rows[:, 1], kind="stable")
    alive = np.ones(len(rows), bool)
    pos = np.empty(len(rows), int)
    pos[order] = np.arange(len(rows))
    for i in range(len(rows)):
        if not alive[i]:
            continue
        keep.append(i)
        j = pos[i] + 1
        while j < len(rows) and rows[order[j], 1] - rows[i, 1] <= radius:
            k = order[j]
            if k != i and alive[k] and abs(rows[k, 0] - rows[i, 0]) <= radius:
                alive[k] = False
            j += 1
        j = pos[i] - 1
        while j >= 0 and rows[i, 1] - rows[order[j], 1] <= radius:
            k = order[j]
            if k != i and alive[k] and abs(rows[k, 0] - rows[i, 0]) <= radius:
                alive[k] = False
            j -= 1
    return rows[keep]


def peaks(heat: np.ndarray, floor: float = 0.3, radius: int = 2) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The local maxima of a map over ``floor``: (x, y, score), x and y in continuous pixels with a sub-pixel fit."""
    from scipy import ndimage

    top = ndimage.maximum_filter(heat, size=2 * radius + 1)
    ys, xs = np.nonzero((heat == top) & (heat >= floor))
    if not len(ys):
        z = np.zeros(0)
        return z, z, z
    h, w = heat.shape
    y0, y1, x0, x1 = np.maximum(ys - 1, 0), np.minimum(ys + 1, h - 1), np.maximum(xs - 1, 0), np.minimum(xs + 1, w - 1)
    l = np.log(np.clip(heat, 1e-4, 1))

    def fit(a, b, c):
        d = a - 2 * b + c
        return np.where(d < -1e-6, 0.5 * (a - c) / d, 0.0).clip(-0.5, 0.5)

    rows = np.stack([xs + 0.5 + fit(l[ys, x0], l[ys, xs], l[ys, x1]), ys + 0.5 + fit(l[y0, xs], l[ys, xs], l[y1, xs]),
                     heat[ys, xs]], 1)
    rows = _one_per_peak(rows, radius)
    return rows[:, 0], rows[:, 1], rows[:, 2]


def run(model, gray: np.ndarray, no_lines: np.ndarray, *, device: str = "cuda", tile: int = 2048) -> np.ndarray:
    """Probabilities (C + M, h, w) float16 for a page; tiles with an overlap keep the memory low."""
    import torch

    h, w = gray.shape
    x = np.stack([1 - gray / 255.0, 1 - no_lines / 255.0]).astype(np.float32)
    out = np.empty((len(CENTRES) + len(MASKS), h, w), np.float16)
    over = 96
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16, enabled=device == "cuda"):
        for ty in range(0, h, tile):
            for tx in range(0, w, tile):
                ya, yb, xa, xb = max(0, ty - over), min(h, ty + tile + over), max(0, tx - over), min(w, tx + tile + over)
                part = x[:, ya:yb, xa:xb]
                ph, pw = (-part.shape[1]) % 16, (-part.shape[2]) % 16
                t = torch.from_numpy(np.pad(part, ((0, 0), (0, ph), (0, pw)))).to(device)[None]
                p = torch.sigmoid(model(t))[0].float().cpu().numpy()
                ey, ex = min(h, ty + tile), min(w, tx + tile)
                out[:, ty:ey, tx:ex] = p[:, ty - ya:ey - ya, tx - xa:ex - xa]
    return out


@dataclass
class Maps:
    """What the network sees on a page: ``peaks[class]`` = (n, 3) x, y, score in continuous pixels; ``masks`` = (M, h, w) bool."""

    peaks: dict[str, np.ndarray]
    masks: np.ndarray

    def mask(self, name: str) -> np.ndarray:
        return self.masks[MI[name]]


def load(path, device: str = "cuda"):
    """A trained model, ready to run in half precision. Its batch norms stay as trained."""
    import torch

    ck = torch.load(path, map_location=device)
    m = build(ck["width"]).to(device).eval()
    m.load_state_dict(ck["model"])
    return m.to(memory_format=torch.channels_last) if device == "cuda" else m


def detect(model, gray: np.ndarray, no_lines: np.ndarray, *, floor: float = 0.2, device: str = "cuda", tile: int = 1536,
           radius: int = 2) -> Maps:
    """The maps of a page, with the peaks found on the GPU: only peaks and thresholded masks leave it. ``model`` can be a :class:`Pair`: the maps of its first
    network, with the signs of both (:func:`union_signs`)."""
    import torch
    from torch.nn import functional as F

    second = model.signs if isinstance(model, Pair) else None  # only its alteration maps are read: no masks, no other family
    model = model.main if isinstance(model, Pair) else model
    h, w = gray.shape
    nc = len(CENTRES)
    masks = np.zeros((len(MASKS), h, w), bool)
    fam = [torch.tensor([CI[c] for c in f], device=device) for f in FAMILIES]
    acc = next(k for k, f in enumerate(FAMILIES) if f[0].startswith("acc_"))
    if second is not None:
        fam.append(fam[acc])  # the last family: the signs of the second network
    found: list[list[np.ndarray]] = [[] for _ in fam]
    over = 96
    g = torch.from_numpy(np.array(gray)).to(device)
    n = torch.from_numpy(np.array(no_lines)).to(device)
    x = 1 - torch.stack([g, n]).float() / 255.0
    cl = torch.channels_last if device == "cuda" else torch.contiguous_format
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16, enabled=device == "cuda"):
        for ty in range(0, h, tile):
            for tx in range(0, w, tile):
                ya, yb, xa, xb = max(0, ty - over), min(h, ty + tile + over), max(0, tx - over), min(w, tx + tile + over)
                part = x[None, :, ya:yb, xa:xb]
                ph, pw = (-part.shape[2]) % 16, (-part.shape[3]) % 16
                part = F.pad(part, (0, pw, 0, ph)).to(memory_format=cl)
                p = torch.sigmoid(model(part).float())[0, :, :yb - ya, :xb - xa]
                ey, ex = min(h, ty + tile), min(w, tx + tile)
                oy, ox = ty - ya, tx - xa
                masks[:, ty:ey, tx:ex] = (p[nc:, oy:oy + ey - ty, ox:ox + ex - tx] > 0.5).cpu().numpy()
                src = [p] * len(FAMILIES)
                if second is not None:
                    src.append(torch.sigmoid(second(part)[:, :nc].float())[0, :, :yb - ya, :xb - xa])
                c = torch.stack([q[idx].sum(0).clamp(max=1.0) for q, idx in zip(src, fam)])
                top = F.max_pool2d(c[None], 2 * radius + 1, 1, radius)[0]
                hit = ((c == top) & (c >= floor))[:, oy:oy + ey - ty, ox:ox + ex - tx]
                ci, ys, xs = torch.nonzero(hit, as_tuple=True)
                if not len(ci):
                    continue
                ys, xs = ys + oy, xs + ox
                H, W = c.shape[1:]
                l = torch.log(c.clamp(1e-4, 1))

                def fit(a, b, d):
                    q = a - 2 * b + d
                    return torch.where(q < -1e-6, 0.5 * (a - d) / q, torch.zeros_like(q)).clamp(-0.5, 0.5)

                mid = l[ci, ys, xs]
                dx = fit(l[ci, ys, (xs - 1).clamp(min=0)], mid, l[ci, ys, (xs + 1).clamp(max=W - 1)])
                dy = fit(l[ci, (ys - 1).clamp(min=0), xs], mid, l[ci, (ys + 1).clamp(max=H - 1), xs])
                names = torch.full_like(ci, -1)  # the strongest map of the family, at the peak
                for k, idx in enumerate(fam):
                    at = ci == k
                    if at.any():
                        names[at] = idx[src[k][idx][:, ys[at], xs[at]].argmax(0)]
                rows = torch.stack([ci.float(), xs + 0.5 + dx + xa, ys + 0.5 + dy + ya, c[ci, ys, xs], names.float()], 1).cpu().numpy()
                for k in np.unique(rows[:, 0]).astype(int):
                    found[k].append(rows[rows[:, 0] == k, 1:])
    def peaks_of(parts: list[list[np.ndarray]]) -> dict[str, np.ndarray]:
        out: dict[str, list[np.ndarray]] = {c: [] for c in CENTRES}
        for part in parts:
            if part:
                rows = _one_per_peak(np.concatenate(part), radius)
                for k in np.unique(rows[:, 3]).astype(int):
                    out[CENTRES[k]].append(rows[rows[:, 3] == k, :3])
        return {c: np.concatenate(v) if v else np.zeros((0, 3)) for c, v in out.items()}

    peaks = peaks_of(found[:len(FAMILIES)])
    if second is not None:
        peaks = union_signs(peaks, peaks_of(found[len(FAMILIES):]))
    return Maps(peaks, masks)


# ------------------------------------------------------------------ two networks: the signs of a second one (phase 9)

SIGN_UNION_LEAST = 0.4  # the least score of a sign the second network adds: its sure key-change naturals score 0.45 to 0.70, a false double sharp 0.33 (Piano concerto 1 p. 40); 0.35 and 0.5 change no judged bar
SIGN_UNION_SURE = 0.3  # a sign of the first network this sure stays (``symbols.FLOOR``)
SIGN_UNION_NEAR = (0.6, 0.8)  # staff spaces, across and up or down: two peaks this close are one sign


@dataclass
class Pair:
    """Two networks: ``main`` gives every map; ``signs`` adds the alterations (sharps, flats, naturals) that ``main`` does not see. a4 misses most naturals of key
    changes and Verovio's key signatures; a6, fine-tuned for them, reads them all but moves heads, beams and clefs, and loses some signs a4 reads (split double flats).
    Each one alone made judged bars worse; the pair made none worse (plan 02, phase 9, 2026-11-09)."""

    main: object
    signs: object


def load_pair(main_path, signs_path, device: str = "cuda") -> Pair:
    return Pair(load(main_path, device), load(signs_path, device))


def union_signs(main: dict[str, np.ndarray], signs: dict[str, np.ndarray], space: float = 20.0, least: float = SIGN_UNION_LEAST) -> dict[str, np.ndarray]:
    """The alteration peaks of two networks as one: every sign the first network is sure of stays; where it has none, a sign of the second one that scores ``least``
    or more is added, and the first one's unsure peaks at that place give way. The other classes are the first network's."""
    keys = [k for k in CENTRES if k.startswith("acc_")]
    sure = np.concatenate([main[k][main[k][:, 2] >= SIGN_UNION_SURE, :2] for k in keys if len(main.get(k, ()))] or [np.zeros((0, 2))])
    nx, ny = SIGN_UNION_NEAR[0] * space, SIGN_UNION_NEAR[1] * space
    out = {k: [list(r) for r in main.get(k, np.zeros((0, 3)))] for k in keys}
    for k in keys:
        for x, y, s in np.asarray(signs.get(k, np.zeros((0, 3)))).tolist():
            if s < least or (len(sure) and ((np.abs(sure[:, 0] - x) <= nx) & (np.abs(sure[:, 1] - y) <= ny)).any()):
                continue
            for q in keys:
                out[q] = [r for r in out[q] if not (abs(r[0] - x) <= nx and abs(r[1] - y) <= ny)]
            out[k].append([x, y, s])
    return {**main, **{k: np.array(v, dtype=np.float64).reshape(-1, 3) for k, v in out.items()}}
