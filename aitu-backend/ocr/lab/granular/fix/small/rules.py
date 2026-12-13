"""The rule check of the small-note family (3B.4.16): ``small-head-read-normal``, a head that is strongly small in the print (ratio to the línea's normal heads at most 0.75 and at most 23 px of the nominal
24 px space wide, not on a small staff, not in an adorno) which the reading writes in a unit with no ``sm``, ``gr`` or ``gr/``. One violation per unit. The measure is ``size.measure`` on the whole línea scene
(``scene["_linea"]``); the reading's unit is found from ``boxes["heads"]`` (``line``, ``part``, ``unit``, ``id``) in ``aitu_ocr.annotation.parse``. Nothing of ``scene`` is changed; the truth is never used.
"""

from __future__ import annotations

from aitu_ocr.annotation import parse

from . import chords as CH
from . import size as SZ

RATIO = 0.75
W24 = 23.0

RULES = {"chord-head-cut": "a filled head with no palo (an orphan or a loose figura's head) stands on the palo line of a grupo member at its head end: a chord head cut from its stem",
         "filled-read-hollow": "a head read as a redonda or a blanca (figure 1 or 2) whose centre is solid ink (dark share >= 0.9)",
         "small-run-out-of-grupo": "a small head written in no grupo while a línea gruesa of a grupo of its pentagrama spans its x and its own palo reaches that línea gruesa in the ink",
         "small-head-read-normal": f"a head clearly small in the print (ratio <= {RATIO}, width <= {W24} spaces/24) is written in a unit with no sm / gr / gr/"}


def check_small_head(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    if not boxes or not boxes.get("heads"):
        return []
    lin = scene.get("_linea") or scene
    m = SZ.measure(lin)
    adorno = SZ._adorno_ids(lin)
    ann = parse(reading)
    cols = {c.line: c for c in ann.columns if c.line is not None}
    seen, out = set(), []
    for e in boxes["heads"]:
        r = m.get(e.get("id"))
        if r is None or r["skip"] or e["id"] in adorno or not (r["ratio"] <= RATIO and r["w24"] <= W24):
            continue
        col = cols.get((e.get("line") or 0) + 1)
        units = col.parts.get(e.get("part")) if col else None
        k = e.get("unit")
        if not units or k is None or not 0 <= k < len(units):
            continue
        key = (e.get("line"), e.get("part"), k)
        if key in seen or units[k].size in ("sm", "gr", "gr/"):
            continue
        seen.add(key)
        out.append({"rule": "small-head-read-normal", "detail": f"head {e['id']} is small in the print (w {r['w24']:.1f}/24, ratio {r['ratio']:.2f}) and the unit {e.get('part')}[{k}] of line {e.get('line')} has no sm",
                    "box": list(e["box"]) if e.get("box") else None, "heads": [e["id"]], "line": e.get("line")})
    return out


# -------------------------------------------------------------------------------------------- the chord rules (3B.4.16, ``chords.py``)
import functools  # noqa: E402
import glob  # noqa: E402

import cv2  # noqa: E402

ROOTS = ("/mnt/ssd2/aimpromptu/ocr/granular/scene8/*/final/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/fix/small/trials/*/*/scenes/lineas-*/",
         "/mnt/ssd2/aimpromptu/ocr/granular/scene7/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/scene6/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/")
SOLID = 0.9  # the dark share of a head's central half from which the head is solid (the same number as ``chords.Cfg.fill_min``)


@functools.lru_cache(maxsize=4)
def _grey(name: str):
    if not name:
        return None
    for r in ROOTS:
        for p in sorted(glob.glob(r + f"{name}.png")):
            img = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                img.flags.writeable = False
                return img
    return None


def _in_crop(scene: dict, b) -> bool:
    dx, dy = scene.get("_shift") or (0, 0)
    W, H = scene["image"]["size"]
    cx, cy = 0.5 * (b[0] + b[2]) - dx, 0.5 * (b[1] + b[3]) - dy
    return 0 <= cx <= W and 0 <= cy <= H


def _crop_box(b, shift):
    dx, dy = shift
    return [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]


def chord_head_cut(scene: dict) -> list[dict]:
    lin = scene.get("_linea")
    if not lin or "heads" not in lin:
        return []
    img = _grey(((lin.get("image") or {}).get("id")) or "")
    if img is None:
        return []
    cfg = CH.Cfg(fill_min=SOLID)
    hbi = {h["id"]: h for h in lin.get("heads", [])}
    shift = scene.get("_shift") or (0, 0)
    out = []
    for c in CH.candidates(lin, img, cfg):
        if not _in_crop(scene, c["box"]):
            continue
        t = CH.target(lin, c, img, cfg, hbi)
        if t is not None:
            out.append({"rule": "chord-head-cut", "detail": f"head {c['id']} ({c.get('owner')}) stands on the palo of {t[0]} {t[1]} member {t[2]} and is no head of it", "box": _crop_box(c["box"], shift), "heads": [c["id"]]})
    return out


def filled_read_hollow(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene.get("_linea")
    if not lin or "heads" not in lin or not boxes or not boxes.get("heads") or not reading:
        return []
    img = _grey(((lin.get("image") or {}).get("id")) or "")
    if img is None:
        return []
    hbi = {h["id"]: h for h in lin.get("heads", [])}
    ann = parse(reading)
    cols = {c.line: c for c in ann.columns if c.line is not None}
    out = []
    for e in boxes["heads"]:
        h = hbi.get(e.get("id"))
        col = cols.get((e.get("line") or 0) + 1)
        units = col.parts.get(e.get("part")) if col else None
        k = e.get("unit")
        if h is None or not units or k is None or not 0 <= k < len(units) or units[k].figure not in (1, 2):
            continue
        sh = CH.dark_share(img, h["box"])
        if sh is not None and sh >= SOLID:
            out.append({"rule": "filled-read-hollow", "detail": f"head {h['id']} is solid ink (dark share {sh:.2f}) and the unit {e.get('part')}[{k}] of line {e.get('line')} is figure {units[k].figure}",
                        "box": list(e["box"]) if e.get("box") else None, "heads": [h["id"]], "line": e.get("line")})
    return out


RUN_STEM_SHARE = 0.6  # share of the rows between the head and the línea gruesa that the palo's ink covers (best of the columns at the head's edge)
RUN_MAX_SP = 4.5  # a línea gruesa farther than this from the head's centre is not its own


def _poly_y(pts, x):
    """the y range of a beam polygon at x (its edges as straight lines), or None"""
    ys = []
    n = len(pts)
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        if x0 == x1 or not min(x0, x1) <= x <= max(x0, x1):
            continue
        ys.append(y0 + (y1 - y0) * (x - x0) / (x1 - x0))
    return (min(ys), max(ys)) if ys else None


def small_run_out_of_grupo(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    lin = scene.get("_linea")
    if not lin or "heads" not in lin or not boxes or not boxes.get("heads") or not reading:
        return []
    img = _grey(((lin.get("image") or {}).get("id")) or "")
    if img is None:
        return []
    m = SZ.measure(lin)
    adorno = SZ._adorno_ids(lin)
    hbi = {h["id"]: h for h in lin.get("heads", [])}
    ann = parse(reading)
    cols = {c.line: c for c in ann.columns if c.line is not None}
    H, W = img.shape[:2]
    out, seen = [], set()
    for e in boxes["heads"]:
        h = hbi.get(e.get("id"))
        if h is None or h["id"] in adorno:
            continue
        r = m.get(h["id"]) or {}
        if r.get("skip") or not (r.get("small") or h.get("small")):
            continue
        col = cols.get((e.get("line") or 0) + 1)
        units = col.parts.get(e.get("part")) if col else None
        k = e.get("unit")
        if not units or k is None or not 0 <= k < len(units) or units[k].grupo is not None or units[k].size in ("gr", "gr/"):
            continue
        b = h["box"]
        cx, cy = 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])
        hit = None
        for g in lin.get("grupos", []):
            if h["pentagrama"] not in (g.get("pentagramas") or []):
                continue
            for pl in g.get("polys") or []:
                pts = pl.get("points") or []
                if len(pts) < 3:
                    continue
                xs = [p[0] for p in pts]
                if not min(xs) + 0.3 * 24 <= cx <= max(xs) - 0.3 * 24:
                    continue
                for xe in (b[2] - 1, b[0] + 1):  # the stem up stands at the right edge, the stem down at the left
                    yr = _poly_y(pts, xe)
                    if yr is None:
                        continue
                    ya, yb = (yr[1], cy) if yr[1] < cy else (cy, yr[0])
                    if yb - ya < 0.5 * 24 or yb - ya > RUN_MAX_SP * 24:
                        continue
                    y0, y1 = int(max(0, ya)), int(min(H, yb))
                    best = 0.0
                    for xx in range(int(xe) - 2, int(xe) + 3):
                        if 0 <= xx < W and y1 > y0:
                            best = max(best, float((img[y0:y1, xx] < 128).mean()))
                    if best >= RUN_STEM_SHARE:
                        hit = (g["id"], round(best, 2))
                        break
                if hit:
                    break
            if hit:
                break
        key = (e.get("line"), e.get("part"), k)
        if hit and key not in seen:
            seen.add(key)
            out.append({"rule": "small-run-out-of-grupo", "detail": f"small head {h['id']} written in no grupo; its palo ({hit[1]} ink) reaches a línea gruesa of {hit[0]}",
                        "box": list(e["box"]) if e.get("box") else None, "heads": [h["id"]], "line": e.get("line")})
    return out


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    out = check_small_head(scene, reading, boxes)
    for fn in (lambda: chord_head_cut(scene), lambda: filled_read_hollow(scene, reading, boxes), lambda: small_run_out_of_grupo(scene, reading, boxes)):
        out += fn()  # a crash is the runner's error of the family on this crop
    return out
