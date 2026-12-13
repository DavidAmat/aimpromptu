"""The rule checks of the figuras family (3B.4.12) for ``lab/granular/rules/run.py`` (``rules/README.md`` section 1).

``check(scene, reading, boxes)``: ``scene`` = the crop scene with the línea scene under ``scene["_linea"]`` (línea pixels), ``scene["_shift"]`` (crop pixel + shift = línea pixel). A violation's ``box`` is in crop pixels.
Nothing of ``scene`` is changed; the truth is never used. The ink rules read the línea's grey PNG by the línea's name under the scene roots (``ROOTS``); without it they give [].

- ``figura-chord-one-figure`` (the user's hard rule of round 3): the heads of one chord on one palo (a grupo member, a figura, an adorno member of the scene) are written with one figure in the reading. Heads that
  another unit also holds (a head on two palos, the ``=`` of the format) are left out. Reading level: ``boxes.json`` gives the scene id of every written head.
- ``figura-wrong-side-head`` (notation): a head on the wrong side of its unit's palo (left of a palo down, right of a palo up) that is not the other head of a second (a head one step lower on the normal side for a palo
  up, one step higher for a palo down). Scene geometry only.
- ``figura-hollow-in-beamed`` (notation): a hollow head and a filled head on one palo that has a beam or ganchos (one palo, one figure, one head shape).
- ``figura-orphan-palo`` (notation, ink): a head that no unit owns while the ink shows its palo reaching a línea gruesa or ganchos (what ``palos`` would change on the línea).
- ``figura-dotted-pair`` (notation): a grupo of two members, one dotted and the other not, where the dotted one is not the longer by its dots (8. 16, 16. 32, 8.. 32). A fix that trusts either member
  made gval worse (3B.4.12 notes): a check only.
- ``figura-own-voice`` (notation, ink): a head inside a chord that has a palo of its own in the other direction (what ``voices`` would change on the línea).
"""

from __future__ import annotations

import functools
import glob
from collections import defaultdict

import cv2

from aitu_ocr.annotation import parse

ROOTS = ("/mnt/ssd2/aimpromptu/ocr/granular/scene7/*/scenes/lineas-*/", "/mnt/ssd2/aimpromptu/ocr/granular/scene6/*/scenes/lineas-*/",
         "/mnt/ssd2/aimpromptu/ocr/granular/base4/*/scenes/lineas-*/")

RULES = {
    "figura-chord-one-figure": "the heads of one chord on one palo are written with one figure (the user, round 3)",
    "figura-wrong-side-head": "a head on the wrong side of its palo that is not the other head of a second",
    "figura-hollow-in-beamed": "a hollow and a filled head on one palo with a beam or ganchos",
    "figura-orphan-palo": "a head with no unit whose palo in the ink reaches a línea gruesa or carries ganchos",
    "figura-dotted-pair": "a two-member grupo with one dotted member whose counts do not give the dotted one the longer figure by its dots",
    "figura-own-voice": "a head in a chord that has a palo of its own in the other direction (a second voice)",
}


@functools.lru_cache(maxsize=4)
def _grey(name: str):
    for r in ROOTS:
        for p in sorted(glob.glob(r + f"{name}.png")):
            img = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                img.flags.writeable = False
                return img
    return None


def _units(s: dict) -> list:
    """[(kind, item id, member index, member/figura dict)] of every unit with heads"""
    out = []
    for g in s.get("grupos", []):
        for k, m in enumerate(g["members"]):
            out.append(("grupo", g["id"], k, m))
    for f in s.get("figuras", []):
        out.append(("figura", f["id"], 0, f))
    for a in s.get("adornos", []):
        for k, m in enumerate(a["members"]):
            out.append(("adorno", a["id"], k, m))
    return [u for u in out if u[3].get("heads")]


def _crop_box(b, shift):
    dx, dy = shift
    return [round(b[0] - dx, 1), round(b[1] - dy, 1), round(b[2] - dx, 1), round(b[3] - dy, 1)]


def _in_crop(scene: dict, b) -> bool:
    dx, dy = scene.get("_shift") or (0, 0)
    W, H = scene["image"]["size"]
    cx, cy = 0.5 * (b[0] + b[2]) - dx, 0.5 * (b[1] + b[3]) - dy
    return 0 <= cx <= W and 0 <= cy <= H


def chord_one_figure(scene: dict, reading: str, boxes: dict | None) -> list:
    if not boxes or not reading:
        return []
    try:
        ann = parse(reading)
    except Exception:  # noqa: BLE001 - an unreadable reading has no figures to check
        return []
    col_of = {c.line: c for c in ann.columns}
    fig = {}  # scene head id -> set of (figure, dots) written for it
    for e in boxes.get("heads", []):
        if e.get("again") or not e.get("id"):
            continue
        c = col_of.get(e["line"] + 1)
        if c is None or e["part"] not in c.parts or e["unit"] >= len(c.parts[e["part"]]):
            continue
        u = c.parts[e["part"]][e["unit"]]
        fig.setdefault(e["id"], set()).add(u.figure)
    lin = scene.get("_linea") or scene
    units = _units(lin)
    n_units = defaultdict(int)
    for *_, m in units:
        for h in m["heads"]:
            n_units[h] += 1
    out = []
    for kind, iid, k, m in units:
        hs = [h for h in m["heads"] if h in fig and n_units[h] == 1]
        figs = set()
        for h in hs:
            figs |= fig[h]
        if len(hs) >= 2 and len(figs) > 1:
            out.append({"rule": "figura-chord-one-figure", "detail": f"{kind} {iid}.{k} heads {hs} written with figures {sorted(figs)}", "heads": hs})
    return out


def wrong_side(scene: dict) -> list:
    from . import voices as V

    lin = scene.get("_linea") or scene
    hbi = {h["id"]: h for h in lin["heads"]}
    shift = scene.get("_shift") or (0, 0)
    out = []
    for u in V._units(lin, 2):
        sides = V._sides(u, hbi)
        for i, sd in sides.items():
            if sd == "other" and not V._is_second(u, hbi[i], hbi, sides) and _in_crop(scene, hbi[i]["box"]):
                out.append({"rule": "figura-wrong-side-head", "detail": f"{u['kind']} {V._uid(u)} head {i} on the {'right' if u['up'] else 'left'} of a palo {'up' if u['up'] else 'down'}, no second",
                            "box": _crop_box(hbi[i]["box"], shift), "head": i})
    return out


def hollow_in_beamed(scene: dict) -> list:
    lin = scene.get("_linea") or scene
    hbi = {h["id"]: h for h in lin["heads"]}
    shift = scene.get("_shift") or (0, 0)
    out = []
    for kind, iid, k, m in _units(lin):
        if kind == "adorno" or len(m["heads"]) < 2:
            continue
        beamed = kind == "grupo" or int(m.get("ganchos") or 0) > 0 or int(m.get("figure") or 0) >= 8
        hol = [bool(hbi[h].get("hollow")) for h in m["heads"] if h in hbi]
        if beamed and any(hol) and not all(hol):
            hs = [h for h in m["heads"] if h in hbi and hbi[h].get("hollow")]
            if any(_in_crop(scene, hbi[h]["box"]) for h in hs):
                out.append({"rule": "figura-hollow-in-beamed", "detail": f"{kind} {iid}.{k}: hollow heads {hs} among filled ones", "box": _crop_box(hbi[hs[0]]["box"], shift), "heads": hs})
    return out


_STEP_CACHE: dict = {}


def _changed(name: str, lin: dict, img, mod: str) -> list:
    """the changes the step ``mod`` (palos | voices) would make on the línea: [{"heads": [...], "rule": ...}] (kept for the last few líneas)"""
    key = (name, mod)
    if key not in _STEP_CACHE:
        if len(_STEP_CACHE) >= 8:
            _STEP_CACHE.pop(next(iter(_STEP_CACHE)))
        from . import palos, voices

        m = palos if mod == "palos" else voices
        src = dict(lin, params={k: v for k, v in (lin.get("params") or {}).items() if k != f"figuras_{mod}"})  # the log of an earlier run of the step is not a change of this one
        s, _ = m.apply(src, img, on=True)
        _STEP_CACHE[key] = (s.get("params") or {}).get(f"figuras_{mod}", {}).get("changes", [])
    return _STEP_CACHE[key]


def ink_rules(scene: dict) -> list:
    lin = scene.get("_linea")
    if not lin:
        return []
    name = lin["image"]["id"]
    img = _grey(name)
    if img is None:
        return []
    hbi = {h["id"]: h for h in lin["heads"]}
    shift = scene.get("_shift") or (0, 0)
    out = []
    for mod, rule in (("palos", "figura-orphan-palo"), ("voices", "figura-own-voice")):
        for c in _changed(name, lin, img, mod):
            hs = [h for h in c.get("heads", []) if h in hbi and _in_crop(scene, hbi[h]["box"])]
            if hs:
                out.append({"rule": rule, "detail": f"{mod} rule {c.get('rule')} on heads {hs}", "box": _crop_box(hbi[hs[0]]["box"], shift), "heads": hs})
    return out


def dotted_pair(scene: dict) -> list:
    from ..grupos import geom as G

    lin = scene.get("_linea") or scene
    hbi = {h["id"]: h for h in lin["heads"]}
    shift = scene.get("_shift") or (0, 0)
    dots = defaultdict(int)
    for p in lin.get("puntillos", []):
        if p.get("of") == "nota" and p.get("head"):
            dots[p["head"]] = max(dots[p["head"]], int(p.get("order") or 1))
    out = []
    for g in lin.get("grupos", []):
        ms = sorted(g.get("members", []), key=G.palo_x)
        if len(ms) != 2 or not any(h in hbi and _in_crop(scene, hbi[h]["box"]) for m in ms for h in m["heads"]):
            continue
        d = [max([dots[h] for h in m["heads"]] or [0]) for m in ms]
        if (d[0] > 0) == (d[1] > 0):
            continue
        i = 0 if d[0] else 1
        n = [max(int(m.get("left") or 0), int(m.get("right") or 0)) for m in ms]
        if n[1 - i] - n[i] != d[i]:
            out.append({"rule": "figura-dotted-pair", "detail": f"grupo {g['id']}: dotted member {i} ({d[i]} dots) has {n[i]} beams, the other {n[1 - i]}", "box": _crop_box(g["box"], shift)})
    return out


def check(scene: dict, reading: str, boxes: dict | None) -> list:
    return chord_one_figure(scene, reading, boxes) + wrong_side(scene) + hollow_in_beamed(scene) + dotted_pair(scene) + ink_rules(scene)
