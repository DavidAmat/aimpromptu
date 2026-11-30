"""The scan damage of a synthetic crop and the look of the print it imitates (08, Phase 4, task 4.4).

A clean drawing of music does not look like a crop of an old scan. `apply(image, labels, params, rng)` gives the clean grey
image (uint8, white 255, at `labels["px_per_space"]`, 24 by default) the look of a scan and moves the labels with every
geometric change; `sample_params(looks, rng, print_id)` draws the damage of one image from the ranges measured on the real
crops of one print (`lab/synth/looks.json`, made by `lab/synth/measure_looks.py`); `sample_look(looks, rng, print_id)`
draws the thicknesses and spacing the renderer draws with (the keyword arguments of `aitu_ocr.synth.render.Look`).

The chain (each step has a section in `params` with `"on"`; a section that is off does nothing; all off: the image comes
back equal). Steps 2 to 7 work at the resolution of the scan (`scan_ps` px per staff space, the native resolution of the
print: a Google Books page is 1-bit at 17 to 100 px per space), where a real scan gets its pixels:

0. `ink`: not damage but the look: staff lines thicker than Verovio can draw (`staff_extra`, about the lines of the
   labels' staves) and the spread of heavy ink (`spread`: every stroke and head grown). Nothing moves.
1. `geom`: scale jitter, small rotation and a bend of the lines (a page that is not flat), about the centre of the image.
   The only step that moves the labels. Done while resampling to the scan resolution (one interpolation).
2. `scan`: blur (ink spread of the print and the optics) at the scan resolution.
3. `rough`: grey noise before the threshold, only in the ramp of the edges: a fine field (ragged edges, pixel scale) and a
   coarse one (the wavy, blotted outline of the dirtiest prints: ink spread in some places, eaten in others). It never
   makes a fragment on the paper or a hole in the ink.
4. `breaks`: a smooth random field that lowers the darkness of the ink in patches: thin strokes (staff lines, stems, ledger
   lines) break there, the core of thick ones (heads, beams) keeps above the threshold. Only for prints whose real lines
   break (measured `gap_rate`).
5. `specks`: dirt: tiny irregular clusters of a few scan pixels (never a round dot: at most 0.016 ps2, a staccato dot is
   0.07), grouped in loose clusters, and `dust`, single scan pixels (faint grey dots once resampled down);
   `holes`: pinholes of one to a few scan pixels in the inside of the ink.
6. threshold at `threshold` (kind `bit1`: a 1-bit scan) or a soft contrast (kind `grey`, quantised to `levels`).
7. `paper`: ink and paper grey levels, grain (per scan pixel), uneven paper, bleed-through (the other side of the page).
8. resampling to the crop's resolution (area average down, linear up: as the PDF renderer does) and `soften`.
9. `patch`: real blank pieces of the scan of that print (harvested by `lab/synth/paper_patches.py`), a different one
   per tile, blended by keeping the darker pixel: the real grain and the real specks of that print.

Each image copies one real crop of the print (`sample_ref`: its measures, added to `looks.json` by
`lab/synth/gallery.py calibrate`), so that its numbers go together; `params["look_crop"]` names it.

`params` is a plain dict (JSON): it is written into the labels as `noise`. It carries a `seed`: the same params give the
same image, whatever `rng` is. The thickness of staff lines, stems and beams is the renderer's (`sample_look`); the
damage keeps the area of the ink (blur, then a threshold near the middle), so the measured thickness of the damaged image
is about the drawn one (calibrated, `_CAL`).
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import cv2
import numpy as np

__all__ = ["apply", "sample_params", "sample_look", "sample_ref", "ink_params", "spread_of", "off_params", "clean_params", "move_points", "load_looks", "MAXIMUM",
           "kind_of"]

LOOKS_PATH = Path(__file__).resolve().parents[2] / "lab" / "synth" / "looks.json"
OUT_PS = 24.0

#: The strongest value of each strength, the ceiling of `sample_params` (the tests run the damage at these).
MAXIMUM = {
    "rotate": 0.7, "bend": 0.15, "scale": 0.04, "blur": 1.3, "soften": 1.1, "rough": 0.2, "coarse": 0.3, "breaks": 0.4,
    "specks": 40.0, "holes": 3.0, "paper_noise": 6.0, "paper_blot": 5.0, "bleed": 0.12,
}
SPECK_MAX_AREA = 0.016  # ps2: the largest speck (sqrt 0.126 ps = 3 px at 24); a staccato dot is about 0.07 ps2
HOLE_MAX_AREA = 0.012  # ps2


def load_looks(path: str | Path | None = None) -> dict:
    return json.loads(Path(path or LOOKS_PATH).read_text())


def off_params() -> dict:
    """Every damage switched off (the image comes back unchanged)."""
    return {
        "version": 2, "kind": "off", "print_id": None, "seed": 0,
        "ink": {"on": False, "staff_extra": 0.0, "spread": 0.0},
        "geom": {"on": False, "rotate": 0.0, "bend": 0.0, "bend_waves": 0.5, "bend_phase": 0.0, "scale": 1.0,
                 "shift": [0.0, 0.0]},
        "scan": {"on": False, "binarize": True, "scan_ps": 24.0, "blur": 0.0, "threshold": 0.5, "contrast": 10.0,
                 "soften": 0.0, "levels": 0, "upscale": "linear"},
        "breaks": {"on": False, "strength": 0.0, "size": 1.5},
        "rough": {"on": False, "strength": 0.0, "size": 1.0, "coarse": 0.0, "coarse_size": 3.0},
        "specks": {"on": False, "density": 0.0, "size": 0.09, "cluster": 0.5, "dust": 0.0},
        "holes": {"on": False, "density": 0.0, "size": 0.05},
        "paper": {"on": False, "ink_level": 0.0, "paper_level": 255.0, "noise": 0.0, "blot": 0.0, "blot_size": 40.0,
                  "bleed": 0.0, "bleed_blur": 1.5},
        "patch": {"on": False, "file": None, "files": [], "strength": 1.0, "dx": 0, "dy": 0, "flip": 0},
    }


def clean_params() -> dict:
    """The mode for a vector PDF: the image is left as it is (the renderer's antialiasing is the PDF renderer's)."""
    p = off_params()
    p["kind"] = "vector"
    p["geom"].update(on=True, rotate=0.0)
    return p


# ------------------------------------------------------------------ geometry

class _Geom:
    """Forward map of a point of the clean image to the damaged image, and the backward one (scale, rotation, bend)."""

    def __init__(self, g: dict, w: int, h: int, ps: float):
        self.th = math.radians(g["rotate"])
        self.c = (w / 2.0, h / 2.0)
        self.w = w
        self.s = float(g["scale"])
        self.sh = (float(g["shift"][0]), float(g["shift"][1]))
        self.amp = g["bend"] * ps
        self.waves, self.phase = g["bend_waves"], g["bend_phase"]

    def bend(self, x):
        return self.amp * np.sin(2 * math.pi * self.waves * np.asarray(x, dtype=np.float64) / max(self.w, 1) + self.phase)

    def forward(self, x, y):
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        cx, cy = self.c
        x1, y1 = cx + self.s * (x - cx) + self.sh[0], cy + self.s * (y - cy) + self.sh[1]
        c, s = math.cos(self.th), math.sin(self.th)
        xr = cx + (x1 - cx) * c - (y1 - cy) * s
        yr = cy + (x1 - cx) * s + (y1 - cy) * c
        return xr, yr + self.bend(xr)

    def backward(self, x, y):
        cx, cy = self.c
        yb = y - self.bend(x)
        c, s = math.cos(-self.th), math.sin(-self.th)
        xs = cx + (x - cx) * c - (yb - cy) * s
        ys = cy + (x - cx) * s + (yb - cy) * c
        return (xs - self.sh[0] - cx) / self.s + cx, (ys - self.sh[1] - cy) / self.s + cy


def _geom_active(g: dict) -> bool:
    return bool(g["on"]) and (abs(g["rotate"]) > 1e-9 or abs(g["bend"]) > 1e-9 or abs(g["scale"] - 1) > 1e-9
                              or any(abs(v) > 1e-9 for v in g["shift"]))


def move_points(params: dict, size: tuple[int, int], ps: float, xs, ys):
    """Where points of the clean image (w, h = `size`) land in the damaged image."""
    g = params["geom"]
    if not _geom_active(g):
        return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)
    return _Geom(g, size[0], size[1], ps).forward(xs, ys)


def _move_labels(labels: dict, params: dict, w: int, h: int, ps: float) -> dict:
    """The labels after the geometry: boxes (bounding box of 9 moved points), `c`, `poly`, `tip`, staff line `y` (at the
    middle of the staff, `x_ref`; the lines are tilted after a rotation) and `x0`, `x1`; `px_per_space` times the scale."""
    out = copy.deepcopy(labels)
    g = params["geom"]
    if not _geom_active(g):
        return out
    G = _Geom(g, w, h, ps)

    def pt(p):
        x, y = G.forward(p[0], p[1])
        return [round(float(x), 2), round(float(y), 2)]

    for o in out.get("objects", []):
        if "box" in o:
            x0, y0, x1, y1 = o["box"]
            pts = [G.forward(x, y) for x in (x0, (x0 + x1) / 2, x1) for y in (y0, (y0 + y1) / 2, y1)]
            bx, by = [float(p[0]) for p in pts], [float(p[1]) for p in pts]
            o["box"] = [round(min(bx), 2), round(min(by), 2), round(max(bx), 2), round(max(by), 2)]
        if "c" in o:
            o["c"] = pt(o["c"])
        if "tip" in o and o["tip"] is not None:
            o["tip"] = pt(o["tip"])
        if "poly" in o and o["poly"] is not None:
            o["poly"] = [pt(p) for p in o["poly"]]
    for st in out.get("staves", []):
        x0, x1 = st.get("x0", 0), st.get("x1", w)
        xm = (x0 + x1) / 2.0
        xs = np.linspace(x0, x1, 64)
        mx = float(G.forward(xm, st["lines"][len(st["lines"]) // 2])[0])
        ys = []
        for y in st["lines"]:
            nx, ny = G.forward(xs, np.full_like(xs, y))
            ys.append(round(float(np.interp(mx, nx, ny)), 2))
        nx0 = float(G.forward(x0, st["lines"][len(st["lines"]) // 2])[0])
        nx1 = float(G.forward(x1, st["lines"][len(st["lines"]) // 2])[0])
        st["lines"] = ys
        st["x_ref"] = round(float(mx), 2)
        st["x0"], st["x1"] = round(float(nx0), 2), round(float(nx1), 2)
    if "px_per_space" in out:
        out["px_per_space"] = round(float(out["px_per_space"]) * G.s, 4)
    return out


# ------------------------------------------------------------------ fields and small shapes

def _field(rng: np.random.Generator, shape, sigma: float) -> np.ndarray:
    """Smooth random field, unit std. A large sigma is drawn on a coarser grid (same statistics, much faster)."""
    h, w = shape
    f = 1
    while sigma / f > 6 and min(h, w) // (f * 2) >= 8:
        f *= 2
    hs, ws = max(1, -(-h // f)), max(1, -(-w // f))
    n = rng.standard_normal((hs, ws)).astype(np.float32)
    if sigma > 0:
        n = cv2.GaussianBlur(n, (0, 0), sigma / f)
    if f > 1:
        n = cv2.resize(n, (ws * f, hs * f), interpolation=cv2.INTER_LINEAR)[:h, :w]
    return n / max(float(n.std()), 1e-9)


_STEPS = np.array([(0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)])


def _walk(rng: np.random.Generator, n: int) -> np.ndarray:
    """The offsets (dy, dx) of an irregular cluster of `n` pixels grown from the origin by random steps (4- and
    8-neighbours): a speck of dirt or a pinhole, never a round dot."""
    pts = {(0, 0)}
    cur = np.array([0, 0])
    tries = 0
    while len(pts) < n and tries < 20 * n:
        tries += 1
        if rng.random() < 0.35:  # jump back to a pixel of the cluster: grows a blob, not a line
            cur = np.array(list(pts)[int(rng.integers(len(pts)))])
        cur = cur + _STEPS[int(rng.integers(8 if rng.random() < 0.3 else 4))]
        pts.add((int(cur[0]), int(cur[1])))
    return np.array(sorted(pts))


def _stamp(arr: np.ndarray, y: int, x: int, offs: np.ndarray, val: float) -> None:
    ys, xs = offs[:, 0] + y, offs[:, 1] + x
    ok = (ys >= 0) & (ys < arr.shape[0]) & (xs >= 0) & (xs < arr.shape[1])
    arr[ys[ok], xs[ok]] = val


def _ink(dark: np.ndarray, labels: dict, ink: dict, ps: float) -> np.ndarray:
    """The clean drawing with more ink, not moved: `staff_extra` (ps) thickens every staff line of the labels (Verovio
    draws at most 0.15 ps) about its centre, only in the columns where the line is drawn; `spread` (ps per side) grows
    every stroke and head (the heavy ink of some prints)."""
    out = dark.copy()
    h, w = dark.shape
    extra = float(ink.get("staff_extra") or 0.0) * ps
    if extra > 0.05:
        for st in labels.get("staves", []):
            x0, x1 = max(0, int(math.floor(st.get("x0", 0)))), min(w, int(math.ceil(st.get("x1", w))))
            if x1 - x0 < 2:
                continue
            for y in st["lines"]:
                a, z = max(0, int(y) - 4), min(h, int(y) + 5)
                if z - a < 3:
                    continue
                prof = np.median(dark[a:z, x0:x1], axis=1)
                if prof.sum() < 0.3:
                    continue
                thick = float(prof.sum())
                yc = a + float((prof * (np.arange(a, z) - a + 0.5)).sum() / prof.sum())  # centre, continuous rows
                T = thick + extra
                rows = np.arange(max(0, int(yc - T / 2) - 1), min(h, int(yc + T / 2) + 2))
                cov = np.clip(np.minimum(rows + 1, yc + T / 2) - np.maximum(rows, yc - T / 2), 0, 1).astype(np.float32)
                present = dark[min(h - 1, int(yc)), x0:x1] > 0.3
                present = cv2.dilate(present.astype(np.uint8)[None, :], np.ones((1, 3), np.uint8))[0].astype(bool)
                band = cov[:, None] * present[None, :]
                out[rows[0]:rows[-1] + 1, x0:x1] = np.maximum(out[rows[0]:rows[-1] + 1, x0:x1], band)
    r = float(ink.get("spread") or 0.0) * ps
    if r > 0.05:
        dist = cv2.distanceTransform((out < 0.5).astype(np.uint8), cv2.DIST_L2, 5)
        out = np.maximum(out, np.clip(r + 1.0 - dist, 0.0, 1.0) * (dist > 0))
    return out


# ------------------------------------------------------------------ real paper

PAPER_DIR = Path("/mnt/ssd2/aimpromptu/ocr/synth/paper")
_patch_cache: dict = {}
_index_cache: dict = {}


def _patch_img(name: str, flip: int) -> np.ndarray:
    f = Path(name)
    f = f if f.is_absolute() else PAPER_DIR / f
    if str(f) not in _patch_cache:
        a = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE).astype(np.float32)
        # only what differs from the paper of the patch: its level and unevenness are the `paper` step's (tiles of
        # different paper levels would show their seams)
        a = np.minimum(a + (255.0 - float(np.median(a))), 255.0)
        _patch_cache[str(f)] = a
    a = _patch_cache[str(f)]
    if flip & 1:
        a = a[:, ::-1]
    if flip & 2:
        a = a[::-1]
    return a


def _tiled_patch(pt: dict, h: int, w: int, rng: np.random.Generator | None = None) -> np.ndarray:
    """Paper from real blank pieces of scan (`lab/synth/paper_patches.py`). With `files` (several patches of the print):
    a grid of tiles, each a patch drawn from `files` with its own flip, from the seed (no repeated pattern); with `file`
    only (the old form): that patch tiled with mirrors from the offset and flip of the params."""
    files = pt.get("files") or []
    if files and rng is not None:
        a0 = _patch_img(files[0], 0)
        ph, pw = a0.shape
        oy, ox = int(pt["dy"]) % ph, int(pt["dx"]) % pw
        out = np.empty((h + ph, w + pw), np.float32)
        for ty in range(0, h + ph, ph):
            for tx in range(0, w + pw, pw):
                a = _patch_img(files[int(rng.integers(len(files)))], int(rng.integers(4)))
                hh, ww = min(ph, a.shape[0], out.shape[0] - ty), min(pw, a.shape[1], out.shape[1] - tx)
                out[ty:ty + hh, tx:tx + ww] = a[:hh, :ww]
        return out[oy:oy + h, ox:ox + w]
    a = _patch_img(pt["file"], int(pt["flip"]))
    block = np.block([[a, a[:, ::-1]], [a[::-1], a[::-1, ::-1]]])
    ph, pw = block.shape
    reps = (math.ceil((h + ph) / ph), math.ceil((w + pw) / pw))
    big = np.tile(block, reps)
    dy, dx = int(pt["dy"]) % ph, int(pt["dx"]) % pw
    return big[dy:dy + h, dx:dx + w]


def paper_index(path: str | Path | None = None) -> list[dict]:
    """The rows of `index.jsonl` of the harvested patches ([] when there is none), each with `specks`: its isolated ink
    dots per 100 000 px (measured once per process, as `measure_looks` counts them)."""
    f = Path(path) if path else PAPER_DIR / "index.jsonl"
    if str(f) not in _index_cache:
        rows = [json.loads(line) for line in f.read_text().splitlines() if line.strip()] if f.exists() else []
        for r in rows:
            if "specks" not in r:
                img = cv2.imread(str(f.parent / r["file"]), cv2.IMREAD_GRAYSCALE)
                r["specks"] = _speck_density(img) if img is not None else 0.0
        _index_cache[str(f)] = rows
    return _index_cache[str(f)]


def _speck_density(gray: np.ndarray, ps: float = OUT_PS) -> float:
    b = (gray < 128).astype(np.uint8)
    _n, _, st, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    a = st[1:, cv2.CC_STAT_AREA]
    ok = (a <= 0.04 * ps * ps) & (st[1:, cv2.CC_STAT_WIDTH] <= 0.35 * ps) & (st[1:, cv2.CC_STAT_HEIGHT] <= 0.35 * ps)
    return float(ok.sum()) / gray.size * 1e5


# ------------------------------------------------------------------ apply

def apply(image: np.ndarray, labels: dict, params: dict, rng: np.random.Generator | None = None):
    """The damaged image and the moved labels. `image`: uint8 grey, white 255. `labels`: the dict of spec section 4 (may be
    empty). The result's labels carry `noise` (the params with the seed) and `size`. Never changes its arguments."""
    p = copy.deepcopy(params)
    for k, v in off_params().items():  # params of an older version: the missing keys are off
        if isinstance(v, dict):
            p.setdefault(k, {})
            for kk, vv in v.items():
                p[k].setdefault(kk, vv)
        else:
            p.setdefault(k, v)
    if p.get("seed") is None:
        p["seed"] = int((rng or np.random.default_rng()).integers(2 ** 31))
    g = np.random.default_rng(int(p["seed"]))
    img = np.asarray(image)
    if img.ndim == 3:
        img = cv2.cvtColor(img[..., :3], cv2.COLOR_RGB2GRAY)
    img = img.astype(np.uint8)
    h, w = img.shape
    ps = float(labels.get("px_per_space", OUT_PS)) if labels else OUT_PS
    steps = [p[k]["on"] for k in ("ink", "geom", "scan", "breaks", "rough", "specks", "holes", "paper", "patch")]
    steps.append(p["scan"]["soften"] > 0)
    out_labels = _move_labels(labels or {}, p, w, h, ps)
    out_labels["noise"] = p
    out_labels["size"] = [w, h]
    if not any(steps):
        return img.copy(), out_labels

    sc, bk, ro, sp, ho, pa = p["scan"], p["breaks"], p["rough"], p["specks"], p["holes"], p["paper"]
    scan_on = sc["on"]
    s = (sc["scan_ps"] / ps) if scan_on else 1.0
    dark = 1.0 - img.astype(np.float32) / 255.0  # darkness 0..1
    if p["ink"]["on"]:
        dark = _ink(dark, labels or {}, p["ink"], ps)
    sw, sh_ = max(8, int(round(w * s))), max(8, int(round(h * s)))
    sy, sx = sh_ / h, sw / w
    if _geom_active(p["geom"]):
        # one interpolation: the scan grid's pixel centres mapped back into the clean image
        G = _Geom(p["geom"], w, h, ps)
        yy, xx = np.mgrid[0:sh_, 0:sw].astype(np.float64)
        bx, by = G.backward((xx + 0.5) / sx - 0.5, (yy + 0.5) / sy - 0.5)
        if sx < 1:  # going down: smooth first, or thin lines alias
            dark = cv2.GaussianBlur(dark, (0, 0), 0.35 / sx)
        dark = cv2.remap(dark, bx.astype(np.float32), by.astype(np.float32), cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REPLICATE)
    elif (sw, sh_) != (w, h):
        dark = cv2.resize(dark, (sw, sh_), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
        dark = np.clip(dark, 0, 1)
    if scan_on and sc["blur"] > 0:
        dark = cv2.GaussianBlur(dark, (0, 0), sc["blur"])
    if ro["on"] and (ro["strength"] > 0 or ro["coarse"] > 0):
        # only in the ramp of the edges (0 on paper and in the core of the ink): the outline gets ragged and wavy, the
        # paper gets no fragments and the ink no holes from it
        edge = np.sqrt(np.clip(4.0 * dark * (1.0 - dark), 0.0, 1.0))
        # the spine of every stroke (a local maximum of the darkness) keeps its ink: a thin line gets ragged, never cut
        spine = (dark > 0.5) & (dark >= cv2.dilate(dark, np.ones((3, 3), np.uint8)) - 1e-3)
        spine = cv2.dilate(spine.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))).astype(bool) & (dark > 0.4)
        n = np.zeros(dark.shape, np.float32)
        if ro["strength"] > 0:
            n += ro["strength"] * _field(g, dark.shape, ro["size"] * sx)
        if ro["coarse"] > 0:
            n += ro["coarse"] * _field(g, dark.shape, ro["coarse_size"] * sx)
        dark = dark + n * edge
        dark[spine] = np.maximum(dark[spine], 0.62)
    if bk["on"] and bk["strength"] > 0:
        f = _field(g, dark.shape, bk["size"] * sx)
        n = np.clip(f - 1.0, 0.0, 1.0)  # sparse patches
        # thin strokes only: the darkness averaged over 0.1 ps is near 1 on a head or a beam, about half on a line
        wide = cv2.GaussianBlur(dark, (0, 0), 0.1 * ps * sx)
        thin = np.clip(1.6 * (1.0 - wide), 0.0, 1.0)
        amount = min(2.0 * min(bk["strength"], MAXIMUM["breaks"]), 1.0) * np.clip(2.5 * n, 0, 1) * thin
        dark = dark * (1.0 - amount)
    if sp["on"] and sp["density"] > 0:
        n = int(g.poisson(sp["density"] * h * w / 1e5))
        amax = SPECK_MAX_AREA * ps * ps
        cen = None
        for _ in range(n):
            if cen is not None and g.random() < sp["cluster"]:  # near the one before: dirt comes in groups
                cy, cx = cen[0] + g.normal(0, 0.8 * ps * sy), cen[1] + g.normal(0, 0.8 * ps * sx)
            else:
                cy, cx = g.uniform(0, sh_), g.uniform(0, sw)
            cen = (cy, cx)
            a24 = float(np.clip(g.lognormal(math.log(max(sp["size"], 0.02) * ps) * 2, 0.6), 1.0, amax))
            npx = max(1, int(round(a24 * sx * sy)))
            _stamp(dark, int(cy), int(cx), _walk(g, npx), float(g.uniform(0.75, 1.0)))
    if sp["on"] and sp.get("dust", 0) > 0:  # single pixels of the scan: faint grey dots once resampled down
        n = int(g.poisson(sp["dust"] * h * w / 1e5))
        dark[g.integers(0, sh_, n), g.integers(0, sw, n)] = 1.0
    if ho["on"] and ho["density"] > 0:
        core = cv2.erode((dark > 0.75).astype(np.uint8), np.ones((3, 3), np.uint8))
        ys_i, xs_i = np.nonzero(core)
        n = int(g.poisson(ho["density"] * len(ys_i) / (sx * sy) / 1e3))
        if n and len(ys_i):
            amax = HOLE_MAX_AREA * ps * ps
            for j in g.integers(0, len(ys_i), n):
                a24 = float(np.clip(g.lognormal(math.log(max(ho["size"], 0.02) * ps) * 2, 0.5), 0.6, amax))
                _stamp(dark, int(ys_i[j]), int(xs_i[j]), _walk(g, max(1, int(round(a24 * sx * sy)))), 0.0)
    if scan_on:
        if sc["binarize"]:
            dark = (dark > 1.0 - sc["threshold"]).astype(np.float32)
        else:
            c, t = sc["contrast"], 1.0 - sc["threshold"]
            lo, hi = 1.0 / (1.0 + math.exp(c * t)), 1.0 / (1.0 + math.exp(-c * (1.0 - t)))
            dark = ((1.0 / (1.0 + np.exp(-c * (dark - t))) - lo) / max(hi - lo, 1e-6)).astype(np.float32)
    dark = np.clip(dark, 0.0, 1.0)
    if pa["on"]:
        if pa["bleed"] > 0:
            back = cv2.GaussianBlur(dark[:, ::-1], (0, 0), pa["bleed_blur"] * sx)
            dark = np.clip(dark + pa["bleed"] * back * (1.0 - dark), 0, 1)
        paper = np.full(dark.shape, pa["paper_level"], np.float32)
        if pa["blot"] > 0:
            paper += pa["blot"] * _field(g, dark.shape, pa["blot_size"] * sx)
        if pa["noise"] > 0:  # grain per pixel of the scan
            paper += pa["noise"] * g.standard_normal(dark.shape).astype(np.float32)
        grey = paper - (paper - pa["ink_level"]) * dark
    else:
        grey = 255.0 * (1.0 - dark)
    if scan_on and sc.get("levels"):
        q = 255.0 / (int(sc["levels"]) - 1)
        grey = np.round(np.clip(grey, 0, 255) / q) * q
    if (sw, sh_) != (w, h):
        up = cv2.INTER_NEAREST if scan_on and sc.get("upscale") == "nearest" else cv2.INTER_LINEAR
        grey = cv2.resize(grey, (w, h), interpolation=cv2.INTER_AREA if sw > w else up)
    if sc["soften"] > 0:
        grey = cv2.GaussianBlur(grey, (0, 0), sc["soften"])
    out = np.minimum(grey, 255.0)
    pt = p["patch"]
    if pt["on"] and (pt.get("files") or pt.get("file")):
        out = np.minimum(out, 255.0 - pt["strength"] * (255.0 - _tiled_patch(pt, h, w, g)))
    return np.clip(np.round(out), 0, 255).astype(np.uint8), out_labels


# ------------------------------------------------------------------ sampling

def _q(st: dict | None, pooled: dict | None, key: str) -> dict | None:
    return (st or {}).get(key) or (pooled or {}).get(key)


def _draw(rng: np.random.Generator, st: dict | None, pooled: dict | None, key: str, default: float = 0.0) -> float:
    """One value inside the measured p10..p90 of this print (else the pooled range of the key, else `default`)."""
    q = _q(st, pooled, key)
    if not q:
        return default
    return float(rng.uniform(q["p10"], q["p90"]))


def _ok(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _val(looks: dict, print_id: str, ref: dict | None, key: str, default: float = 0.0) -> float:
    """The value of a measure for one image: the reference crop's, else the print's median, else the pooled median."""
    if ref is not None and _ok(ref.get(key)):
        return float(ref[key])
    q = _q(looks["prints"][print_id]["stats"], looks["pooled"], key)
    return float(q["median"]) if q else default


def sample_ref(looks: dict, rng: np.random.Generator, print_id: str) -> dict | None:
    """A real crop of the print (its measures, `looks.json` `prints.<id>.crops`, added by `lab/synth/gallery.py
    calibrate`): the look of one synthetic image copies one real crop, so that its numbers go together (a soft grey page
    of a print has soft edges and grey ink; another page of the same print may be crisp and black). None without crops."""
    crops = looks["prints"][print_id].get("crops") or []
    return dict(crops[int(rng.integers(len(crops)))]) if crops else None


def kind_of(looks: dict, print_id: str, ref: dict | None = None) -> str:
    """`bit1`, `grey` or `vector`: from the bits per pixel of the reference crop's PDF (1: a 1-bit scan; 4 or 8: grey; 0:
    vector), else from the print. A print in a vector PDF whose lines jitter is a raster inside the PDF: `grey`."""
    bpc = str((ref or {}).get("bpc") or looks["prints"][print_id].get("bpc") or "")
    if bpc == "1":
        return "bit1"
    if bpc in ("2", "4", "8", "16"):
        return "grey"
    pr = looks["prints"][print_id]
    kind = pr["kind"]
    if kind == "vector":
        lj = (pr["stats"].get("line_jitter") or {}).get("median") or 0.0
        if lj > 0.002:
            return "grey"
    return kind


def spread_of(looks: dict, print_id: str, ref: dict | None = None) -> float:
    """The ink spread (ps per side) of an image with heavy ink: half of what its staff lines and stems (their mean) have
    over 0.17 ps, at most 0.04 ps. The renderer draws that much thinner and the damage (`ink.spread`) grows every stroke
    and head back, so heads and the gaps between strokes look as heavy as in the print."""
    line = _val(looks, print_id, ref, "line", 0.15)
    stem = _val(looks, print_id, ref, "stem", 0.15)
    return float(np.clip(0.5 * ((line + stem) / 2 - 0.17), 0.0, 0.04))


def ink_params(looks: dict, print_id: str, look: dict | None, ref: dict | None = None) -> dict:
    """The `ink` section for an image drawn with `look` (a `sample_look`): the staff line thickness over Verovio's limit
    (0.3 MEI units) and the ink spread. Off without a look. Not damage: a clean set keeps it too."""
    ink = {"on": False, "staff_extra": 0.0, "spread": 0.0}
    if look is not None:
        ink["staff_extra"] = round(max(float(look["staff_line"]) - 0.3, 0.0) / 2.0, 4)
        ink["spread"] = round(spread_of(looks, print_id, ref), 4)
        ink["on"] = ink["staff_extra"] > 0 or ink["spread"] > 0
    return ink


BEAM_MAX = 0.62  # ps: Verovio puts beams 0.75 ps apart; a thicker beam would close the white between two beams


def sample_look(looks: dict, rng: np.random.Generator, print_id: str | None = None, ref: dict | None = None) -> dict:
    """The keyword arguments of `render.Look` for one image of the print `print_id` (or of a random print).

    Thicknesses: those of the reference crop `ref` (`sample_ref`; else the print's medians), within +-4 %, less the ink
    spread (`spread_of`, given back by the damage), corrected by the calibration `_CAL["look"]` (a damaged image measures
    a little thicker than drawn: thin strokes gain at the threshold). Beams: `beam2` (measured without the staff lines),
    at most `BEAM_MAX`. Units as `Look`: `staff_line`, `stem`, `ledger`, `bar` and `thick_bar` in Verovio's MEI units
    (half a staff space: 0.3 draws a 0.15 ps line); `beam` in staff spaces. `staff_line` may be over Verovio's limit of
    0.3: the renderer draws 0.3 and `sample_params(..., look=)` thickens the lines in the image (`ink.staff_extra`).
    Ledger and bar lines (not measured) from the stems. Spacing: about the print's `width_ratio` (real crop width over
    the drawing's at Verovio's default spacing). Grace notes 0.6 to 0.8 of a head."""
    prints = looks["prints"]
    if print_id is None:
        print_id = str(rng.choice(sorted(prints)))
    pr = prints[print_id]
    kind = kind_of(looks, print_id, ref)
    cal = _CAL["look"][kind]
    sp = spread_of(looks, print_id, ref)
    j = lambda: float(np.clip(rng.normal(1.0, 0.03), 0.92, 1.08))
    line = _val(looks, print_id, ref, "line", 0.15) * j()
    stem = _val(looks, print_id, ref, "stem", 0.15) * j()
    beam = (ref or {}).get("beam2")
    if not _ok(beam):
        beam = (pr.get("beam_render") or _q(pr["stats"], looks["pooled"], "beam") or {"median": 0.5})["median"]
    beam = min(float(beam) * j(), BEAM_MAX)
    line_r = max(line - cal["line_add"] - 2 * sp, 0.05)
    stem_r = max(stem - cal["stem_add"] - 2 * sp, 0.05)
    look = {
        "staff_line": round(float(np.clip(2 * line_r, 0.1, 0.8)), 4),
        "stem": round(float(np.clip(2 * stem_r, 0.1, 0.5)), 4),
        "beam": round(float(np.clip(beam - 2 * sp - cal["beam_add"], 0.25, 0.9)), 4),
    }
    look["ledger"] = round(float(np.clip(max(min(look["staff_line"], 0.3), look["stem"]) * rng.uniform(1.05, 1.35), 0.1, 0.5)), 4)
    look["bar"] = round(float(np.clip(look["stem"] * rng.uniform(1.1, 1.5), 0.1, 0.8)), 4)
    look["thick_bar"] = round(float(rng.uniform(0.9, 1.4)), 4)
    look["beam_max_slope"] = int(rng.integers(6, 15))
    m = float((looks.get("width_ratio") or {}).get(print_id, 1.0))
    look["spacing_linear"] = round(float(np.clip(0.25 + math.log(max(m, 0.3)) / 2.1 + rng.normal(0, 0.04), 0.05, 0.6)), 3)
    look["spacing_non_linear"] = round(float(rng.uniform(0.55, 0.65)), 3)
    look["grace_factor"] = round(float(rng.uniform(0.6, 0.8)), 3)
    look["ledger_extension"] = round(float(rng.uniform(0.4, 0.65)), 3)
    return look


def sample_params(looks: dict, rng: np.random.Generator, print_id: str | None = None, *, kind: str | None = None,
                  look: dict | None = None, ref: dict | None = None) -> dict:
    """The damage of one image, drawn for one print (`print_id`, else a random one): the numbers of one real crop of it
    (`ref`, else one drawn with `sample_ref`), mapped to the damage by the calibration `_CAL`. `kind` forces `bit1`,
    `grey` or `vector`. `look`: the `sample_look` of the image (its staff lines over Verovio's limit and the ink spread
    go into the `ink` step; give the same `ref` to both)."""
    prints = looks["prints"]
    if print_id is None:
        print_id = str(rng.choice(sorted(prints)))
    if ref is None:
        ref = sample_ref(looks, rng, print_id)
    pr = prints[print_id]
    _st, _pooled = pr["stats"], looks["pooled"]
    kind = kind or kind_of(looks, print_id, ref)
    v = lambda k, d=0.0: _val(looks, print_id, ref, k, d)
    p = off_params()
    p["print_id"], p["kind"], p["seed"] = print_id, kind, int(rng.integers(2 ** 31))
    p["look_crop"] = (ref or {}).get("id")
    ink = ink_params(looks, print_id, look, ref)
    if kind == "vector":
        q = clean_params()
        q.update(print_id=print_id, seed=p["seed"], look_crop=p["look_crop"], ink=ink)
        q["scan"].update(soften=_CAL["vector_soften"])  # the scan stays off: only the antialiasing of the PDF renderer
        return q
    p["ink"] = ink
    cal = _CAL
    # the skew and the bend of the reference crop (measured on its staff lines), a little varied
    sk = v("skew_deg", 0.0)
    rot = float(np.clip(sk + rng.normal(0, 0.04) * cal["rotate_k"], -MAXIMUM["rotate"], MAXIMUM["rotate"]))
    bend = float(np.clip(v("curve", 0.01) * cal["bend_k"] * rng.uniform(0.6, 1.3), 0, MAXIMUM["bend"]))
    p["geom"].update(on=True, rotate=rot, bend=bend, bend_waves=float(rng.uniform(0.3, 1.2)),
                     bend_phase=float(rng.uniform(0, 2 * math.pi)), scale=float(1 + rng.uniform(-1, 1) * MAXIMUM["scale"] * 0.5),
                     shift=[float(rng.uniform(-0.5, 0.5)), float(rng.uniform(-0.5, 0.5))])
    native = float((ref or {}).get("native") or pr.get("staff_space_px_native") or OUT_PS)
    scan_ps = float(np.clip(native * rng.uniform(0.97, 1.03), 7.0, 60.0))
    # blur (at the scan resolution) and softening (at the crop's) from the edge ramp: resampling a 1-bit scan to 24 px
    # gives about `ramp_base`; more is a soft print or a soft scan
    ramp = v("ramp", 0.04)
    up_nearest = kind == "grey" and scan_ps < OUT_PS
    base = cal["ramp_base"] + cal["ramp_hi"] * max(scan_ps - 40.0, 0.0) / 20.0  # a fine scan resampled down is softer
    base = max(base, 0.8 / scan_ps) if up_nearest else base  # a native pixel is a ramp already
    extra = math.sqrt(max(ramp ** 2 - base ** 2, 0.0)) * OUT_PS
    soft = float(np.clip(cal["soften_k"] * extra, 0.0, MAXIMUM["soften"]))
    blur = float(np.clip(cal["blur"] * rng.uniform(0.8, 1.2), 0.2, MAXIMUM["blur"]) * scan_ps / OUT_PS)
    levels = 16 if str((ref or {}).get("bpc") or pr.get("bpc")) == "4" else 0
    p["scan"].update(on=True, binarize=(kind == "bit1"), scan_ps=scan_ps, blur=blur,
                     threshold=float(rng.uniform(0.46, 0.56)), soften=soft, contrast=float(rng.uniform(*(cal["contrast"] if v("grey_per_ink", 0.3) < 0.6 else cal["contrast_soft"]))),
                     levels=levels, upscale="nearest" if up_nearest else "linear")
    # ragged edges from the jitter of the line thickness and of its centre (calibrated on damaged renders)
    lj, ej = v("line_jitter", 0.008), v("edge_jitter", 0.004)
    fine = cal["rough_k"] * max(lj - cal["jitter_base"], 0.0) * rng.uniform(0.8, 1.2)
    coarse = cal["coarse_k"] * max(ej - cal["edge_base"], 0.0) * rng.uniform(0.7, 1.3)
    p["rough"].update(on=fine > 0 or coarse > 0, strength=float(np.clip(fine, 0, MAXIMUM["rough"])),
                      size=float(rng.uniform(0.5, 0.9)), coarse=float(np.clip(coarse, 0, MAXIMUM["coarse"])),
                      coarse_size=float(rng.uniform(2.0, 3.5)))
    # breaks where the lines of the reference crop break (gaps per 10 ps of line; a hollow head on a line counts a
    # little in that measure, hence the floor)
    gr = v("gap_rate")
    if gr > cal["gap_min"] and kind == "bit1" and v("ink_level") < 10:  # on grey ink a faint line counts as a gap
        p["breaks"].update(on=True, strength=float(np.clip(cal["breaks_k"] * gr * rng.uniform(0.7, 1.3), 0, MAXIMUM["breaks"])),
                           size=float(rng.uniform(1.0, 2.0)))
    ss = v("speck_size", 0.09)
    hd = v("hole_density")
    p["holes"].update(on=hd > 0.02, density=float(np.clip(hd * cal["hole_k"], 0, MAXIMUM["holes"])),
                      size=float(np.clip(ss * 0.8, 0.04, 0.1)))
    ink_level, pn, pb = v("ink_level"), v("paper_noise"), v("paper_blot")
    if kind == "grey" or ink_level > 3:
        p["paper"].update(on=True, ink_level=float(np.clip(ink_level + rng.uniform(-3, 3), 0, 90)),
                          paper_level=float(np.clip(v("paper_level", 255.0), 235, 255)),
                          noise=float(np.clip(pn * cal["grain_k"], 0, MAXIMUM["paper_noise"])),
                          blot=float(np.clip(pb * cal["blot_k"], 0, MAXIMUM["paper_blot"])),
                          bleed=float(rng.uniform(0.02, 0.06)) if kind == "grey" and rng.random() < 0.15 else 0.0)
    idx = paper_index()
    patch_specks = 0.0
    want = v("speck_density")
    if idx:
        same = [r for r in idx if r["pdf_id"] == (ref or {}).get("pdf_id")] or [r for r in idx if r["print_id"] == print_id]
        if same:
            # real paper of the print whose own specks are not more than the reference crop has (a page of a print can
            # be much dirtier than another): the patches bring their specks, the synthetic ones add the rest
            clean_enough = [r for r in same if r["specks"] <= 1.3 * want + 0.3] or sorted(same, key=lambda r: r["specks"])[:3]
            k = min(len(clean_enough), 8)
            pick = [clean_enough[int(i)] for i in rng.permutation(len(clean_enough))[:k]]
            strength = float(rng.uniform(0.85, 1.0))
            p["patch"].update(on=True, file=pick[0]["file"], files=[r["file"] for r in pick], strength=strength,
                              dx=int(rng.integers(0, 10 ** 4)), dy=int(rng.integers(0, 10 ** 4)), flip=int(rng.integers(4)))
            patch_specks = float(np.mean([r["specks"] for r in pick]))
    dens = max(want * cal["speck_k"] - patch_specks, 0.0)
    # bit1: the faint grain of the paper of a real crop is single scan pixels (resampled down: faint grey dots)
    dust = cal["dust_k"] * pn ** 2 if kind == "bit1" and scan_ps > OUT_PS * 1.2 else 0.0
    p["specks"].update(on=dens > 0.05 or dust > 0.05, density=float(np.clip(dens, 0, MAXIMUM["specks"])),
                       dust=float(np.clip(dust, 0, 200.0)),
                       size=float(np.clip(ss * cal["speck_size_k"], 0.04, 0.126)),
                       cluster=float(rng.uniform(0.3, 0.7)))
    return p


#: Calibration of the look and the damage against the measured numbers (`lab/synth/gallery.py realism`: damaged
#: renders of the snapshot's annotations measured with `measure_looks` against the real crops of the same print). The
#: values are set by hand after that check.
_CAL = {
    "look": {k: {"line_add": 0.0, "stem_add": 0.0, "beam_add": 0.0} for k in ("bit1", "grey", "vector")},
    "rotate_k": 1.0, "bend_k": 1.0, "blur": 0.7, "ramp_base": 0.03, "ramp_hi": 0.006, "soften_k": 0.55, "contrast": (14.0, 22.0), "contrast_soft": (6.0, 10.0), "vector_soften": 0.45,
    "rough_k": 10.0, "jitter_base": 0.003, "coarse_k": 40.0, "edge_base": 0.002,
    "gap_min": 0.1, "breaks_k": 0.4,
    "speck_k": 1.0, "speck_size_k": 1.2, "dust_k": 60.0, "hole_k": 0.7, "grain_k": 1.6, "blot_k": 1.6,
}
