"""Layer 1 (3.1.4.5): the annotation of a crop from our own dense network and rules, without the old 07 reader.

Per crop: the grey image (24 px per staff space) -> the dense net D2 (fp32, CPU; ``AITU_L1_NET`` a path to D3's weights; ``AITU_L1_MAPS`` a folder of
cached raw maps to skip the net while tuning the rules) -> heads, signs, puntillos (peaks of the maps) -> the place of each head from the ink
(``layer1_staff``) -> stems, líneas gruesas and ganchos from the ink (``layer1_stems``) -> the assembly by rules (``layer1_asm``) -> text.
Marks: bar lines and their kinds come from the segmenter, the clefs and the armadura of the first compás of a línea from the given ctx; nothing
else (no clef or key change inside the crop, no octava line, no trino, no number) is written.

Options (environment): ``AITU_L1_VERSION`` (rule variants, default ``tips,gate,pairs,numbers``; add ``clefs`` for the clef-blob detector of round v4), ``AITU_L1_MAPS``, ``AITU_L1_NET``, ``AITU_L1_THR`` (head score, 0.4).
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import maximum_filter

from aitu_ocr.annotation import parse, validate, write
from aitu_ocr.dataset import Crop
from lab.ocrs import layer1_asm as A
from lab.ocrs import layer1_net as N
from lab.ocrs import layer1_staff as L1
from lab.ocrs import layer1_stems as ST
from lab.ocrs import layer1_marks as MK

OCR = Path(__file__).resolve().parents[2]
SEGS = OCR / "dataset" / "segments"
CROPS = OCR / "dataset" / "samples" / "crops.jsonl"
IMG_DIRS = [Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset"), Path("/mnt/ssd2/aimpromptu/ocr/crops")]
STRIDE = 4
SIGN_TEXT = ("#", "b", "n", "x", "bb")
STAFF_OPTS = dict(refit=True, slope=True, ledger=True, foreign_ink=True, extend=True)
HEAD_THR = float(os.environ.get('AITU_L1_HEAD_THR', 0.4))
SIGN_THR = float(os.environ.get('AITU_L1_SIGN_THR', 0.3))
DOT_THR = float(os.environ.get('AITU_L1_DOT_THR', 0.5))
TIP_THR = float(os.environ.get('AITU_L1_TIP_THR', 0.15))
DIGIT_THR = float(os.environ.get('AITU_L1_DIGIT_THR', 0.5))
VERSION = {k: True for k in os.environ.get('AITU_L1_VERSION', 'tips,gate,pairs,numbers').split(',') if k}
TIMES: dict[str, list[float]] = {"net": [], "geometry": [], "assembly": [], "total": []}

_rows: dict[str, dict] | None = None
_seg: dict[tuple, dict] = {}


def crop_row(cid: str) -> dict:
    global _rows
    if _rows is None:
        _rows = {}
        for line in CROPS.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                _rows[r["id"]] = r
    return _rows[cid]


def seg_info(row: dict, shape) -> dict:
    """bars [(x, kind)] in crop px, the x end of the context zone when the crop starts the línea, ``first``."""
    key = (row["pdf_id"], row["page"])
    if key not in _seg:
        _seg[key] = json.loads((SEGS / row["pdf_id"] / f"p{row['page']:04d}.json").read_text())
    d = _seg[key]
    li = next(l for l in d["lineas"] if l["index"] == row["linea"])
    bx0, by0, bx1, by1 = row["box_pt"]
    H, W = shape
    sx = W / (bx1 - bx0)
    cs = {c["index"]: c for c in li["compases"]}
    mine = [cs[i] for i in row["compases"] if i in cs]
    bars = [((c["right"]["x"] - bx0) * sx, c["right"].get("kind")) for c in mine]
    first = bool(mine) and mine[0]["index"] == li["compases"][0]["index"]
    xctx = (li["context"][2] - bx0) * sx if first and li.get("context") else None
    return {"bars": bars, "first": first, "xctx": xctx}


def peaks(m: np.ndarray, thr: float):
    mx = maximum_filter(m, size=3, mode="constant")
    ys, xs = np.nonzero((m == mx) & (m >= thr))
    return list(zip(ys.tolist(), xs.tolist()))


def detect(maps: dict, thr: float = 0.2):
    """Raw heads at 12 px/space (x, y, score, class), signs and dots in crop px."""
    h, w = (int(v) for v in maps["shape"])
    hm = maps["heads"]
    s, c = hm.max(0), hm.argmax(0)
    heads = []
    for yy, xx in peaks(s, thr):
        px = (xx + maps["hoff"][0, yy, xx]) * STRIDE
        py = (yy + maps["hoff"][1, yy, xx]) * STRIDE
        if px < w + 8 and py < h + 8:
            heads.append((float(px), float(py), float(s[yy, xx]), int(c[yy, xx])))
    sg = maps["sign"]
    ss, sc = sg.max(0), sg.argmax(0)
    signs = []
    for yy, xx in peaks(ss, SIGN_THR):
        px = (xx + maps["obj_off"][0, yy, xx]) * STRIDE * 2
        py = (yy + maps["obj_off"][1, yy, xx]) * STRIDE * 2
        k = int(sc[yy, xx])
        signs.append(A.Sg(float(px), float(py), SIGN_TEXT[k % 5], k >= 5))
    tips = []
    tp = maps["tip"]
    for yy, xx in peaks(tp, TIP_THR):
        tips.append(ST.Tip(float((xx + maps["tip_off"][0, yy, xx]) * STRIDE * 2), float((yy + maps["tip_off"][1, yy, xx]) * STRIDE * 2),
                           int(maps["left"][:, yy, xx].argmax()), int(maps["right"][:, yy, xx].argmax()), int(maps["flag"][:, yy, xx].argmax()), float(tp[yy, xx])))
    digits = []
    for yy, xx in peaks(maps["tuplet"], DIGIT_THR):
        digits.append(A.D(float((xx + maps["obj_off"][0, yy, xx]) * STRIDE * 2), float((yy + maps["obj_off"][1, yy, xx]) * STRIDE * 2)))
    dots = []
    for yy, xx in peaks(maps["dot"], DOT_THR):
        dots.append(A.D(float((xx + maps["obj_off"][0, yy, xx]) * STRIDE * 2), float((yy + maps["obj_off"][1, yy, xx]) * STRIDE * 2)))
    return heads, signs, dots, tips, digits


def gate_of(maps: dict, shape) -> np.ndarray:
    """The net's beam mask as a boolean image at crop resolution, dilated by one cell."""
    b = maximum_filter(maps["beam"] >= 0.4, size=3)
    g = np.repeat(np.repeat(b, STRIDE * 2, 0), STRIDE * 2, 1)
    H, W = shape
    out = np.zeros((H, W), bool)
    h, w = min(H, g.shape[0]), min(W, g.shape[1])
    out[:h, :w] = g[:h, :w]
    return out


def find_image(c: Crop, images_root: Path) -> Path:
    for d in [images_root, images_root / "dataset", *IMG_DIRS]:
        p = d / c.image
        if p.is_file():
            return p
    raise FileNotFoundError(c.image)


def build_det(img: np.ndarray, row: dict, maps: dict, ctx: str, log=None) -> A.Det | None:
    given = parse(f"ann 1\n{ctx.strip()}\n")
    n = len(given.staves)
    own, foreign, xr = _layout(row, img.shape, n)
    if len(own) != n:
        if log:
            log(f"layer1: {row['id']}: the segmenter has {len(own)} pentagramas, the ctx {n}")
        return None
    t0 = time.perf_counter()
    geo = L1.build(img, own, foreign, xr, **STAFF_OPTS)
    raw, signs, dots, tips, digits = detect(maps)
    nh = L1.net_heads(raw, geo)
    seg = seg_info(row, img.shape)
    TIMES["geometry"].append(time.perf_counter() - t0)
    heads = [A.H(x, y, si, pl, bool(sm), int(k), sc) for si, pl, sm, k, sc, x, y in nh if sc >= HEAD_THR]
    if seg["first"] and seg["xctx"] is not None:  # the clef, the armadura and the metre are not notes
        heads = [h for h in heads if h.x > seg["xctx"]]
        signs = [s for s in signs if s.x > seg["xctx"]]
        dots = [d for d in dots if d.x > seg["xctx"]]
    ink = (255 - img.astype(np.int16)) > 110
    bars_x = [b for b, _ in seg["bars"]] + [xr[0], xr[1]]
    stems, joins = ST.find_stems(ink, heads, bars_x, tips if VERSION.get('tips') else None, gate_of(maps, ink.shape) if VERSION.get('gate') else None, bool(VERSION.get('pairs')))
    det_extra = {}
    if VERSION.get('conf'):  # calibrated confidence of each head (layer1_conf) and the weak peaks, for the hybrid
        from lab.ocrs import layer1_conf as CF

        feats = CF.head_features(maps, geo)
        sure = CF.head_sure(CF.head_conf(feats), strict=True) if feats else []
        for h in heads:
            best = min(range(len(feats)), key=lambda k: abs(feats[k]['x'] - h.x) + abs(feats[k]['y'] - h.y), default=None)
            h.sure = bool(best is not None and abs(feats[best]['x'] - h.x) + abs(feats[best]['y'] - h.y) < 3 and sure[best])
        det_extra['weak'] = [(p['x12'] / 0.5, p['y12'] / 0.5, p['score']) for p in CF.head_peaks(maps, 0.05)]
    clefs = []
    if VERSION.get('clefs'):
        xf = seg['xctx'] if seg['first'] else None
        clefs = [(si, 0.5 * (a + b), c) for si, a, b, c in MK.clef_blobs(ink, geo.own, heads, stems, bars_x, xr, xf)]
    d = A.Det(heads=heads, stems=stems, joins=joins, clefs=clefs, signs=signs, dots=dots, digits=digits if VERSION.get('numbers') else [], bars=seg["bars"], xr=xr, first=seg["first"])
    d.geo, d.extra = geo, det_extra
    return d


def _layout(row, shape, n):
    from lab.train.heads.eval import layout

    return layout(row, shape, n)


def annotate(img: np.ndarray, row: dict, maps: dict, ctx: str, log=None):
    det = build_det(img, row, maps, ctx, log)
    if det is None:
        return None
    t0 = time.perf_counter()
    ann = A.assemble(det, ctx)
    TIMES["assembly"].append(time.perf_counter() - t0)
    return ann


def read(crops: list[Crop], images_root: Path, **options) -> dict[str, str]:
    log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    cache = os.environ.get("AITU_L1_MAPS")
    net = None
    out: dict[str, str] = {}
    for c in crops:
        try:
            t_all = time.perf_counter()
            img = cv2.imread(str(find_image(c, images_root)), cv2.IMREAD_GRAYSCALE)
            row = crop_row(c.id)
            f = Path(cache) / f"{c.id}.npz" if cache else None
            if f is not None and f.is_file():
                maps = N.load_maps(f)
            else:
                if net is None:
                    net = N.load_net(os.environ.get("AITU_L1_NET") or N.D3L)
                t0 = time.perf_counter()
                maps = N.run_net(net, img)
                TIMES["net"].append(time.perf_counter() - t0)
            dm = os.environ.get('AITU_L1_DIGIT_MAPS')  # the tuplet digit channel from other maps (D2's: fewer false digits)
            if dm and (Path(dm) / f'{c.id}.npz').is_file():
                maps['tuplet'] = N.load_maps(Path(dm) / f'{c.id}.npz')['tuplet']
            ann = annotate(img, row, maps, c.ctx, log)
            if ann is None:
                continue
            text = write(ann, counts="short")
            bad = [p for p in validate(parse(text)) if p.level == "error"]
            if bad:
                log(f"layer1: {c.id}: {len(bad)} validator errors, e.g. {bad[0]}")
            out[c.id] = text
            TIMES["total"].append(time.perf_counter() - t_all)
        except Exception as exc:  # noqa: BLE001
            log(f"layer1: {c.id} failed: {exc!r}")
    return out
