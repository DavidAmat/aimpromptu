"""The user's hard rules 3 and 4 of Phase 3B.4 (plan 7.1) as code checks, for ``lab/granular/rules/run.py`` (contract: ``lab/granular/rules/README.md``).

Rule 3: no nota de adorno without a small head clearly printed; no adorno box on a silencio.
Rule 4: a puntillo belongs to a head of its own pentagrama and of its own size (small with small); a puntillo is never over another head.

``check(scene, reading, boxes)``: ``scene`` = the crop scene (crop pixels) with the línea scene under ``_linea``. Only what lies in the crop is reported."""
from __future__ import annotations
import copy
import statistics

from aitu_ocr.annotation import parse

SP = 24.0
SMALL_MAX = 0.85      # an adorno head wider than this part of the línea's normal heads is no small head (det/README section 11: 0.85 or more is normal)
DOT_DY_SP = 0.6       # the head of a dot: at the dot's height +- this
DOT_GAP_SP = 2.0      # ... and at most this far to the dot's left

RULES = {
    "adorno-small-head": "an adorno head is small (narrower than 0.85 of the línea's normal heads)",
    "adorno-on-palo": "an adorno's palo is not the palo of a normal note (fix/adornos/step.py R1 would drop it or give it back)",
    "adorno-on-silencio": "no adorno head on a silencio's box",
    "puntillo-pentagrama": "a puntillo's head is in the puntillo's own pentagrama",
    "puntillo-size": "a puntillo's head has the size of the nearest head at the dot's left (small with small)",
    "puntillo-over-head": "a puntillo's box does not lie on a head",
    "puntillo-split-unit": "in the reading, a small chord is not cut in two units of one column, one with the dot and one without",
    "adorno-gancho": "an adorno figura (gr, gr/) with a palo and no grupo is a corchea or shorter (hard rule 9: a visible gancho makes it a corchea)",
}


def _c(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _inter(a, b): return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _area(b): return max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))


def _in_crop(b, sc):
    x, y = _c(b); w, h = sc["image"]["size"]
    return 0 <= x <= w and 0 <= y <= h


def _normal_width(lin: dict) -> float:
    ws = [h["box"][2] - h["box"][0] for h in lin["heads"] if not h["small"] and (h.get("score") or 0) >= 0.5]
    return statistics.median(ws) if len(ws) >= 5 else 28.5


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    out = []
    lin = scene.get("_linea") or scene; dx, dy = scene.get("_shift") or (scene.get("image", {}).get("shift") or [0, 0])
    H = {h["id"]: h for h in scene["heads"]}
    # --- rule 3
    wn = _normal_width(lin)
    for a in scene.get("adornos", []):
        for m in a["members"]:
            for hid in m["heads"]:
                if hid not in H: continue
                hb = H[hid]["box"]; r = (hb[2] - hb[0]) / wn
                if r > SMALL_MAX: out.append({"rule": "adorno-small-head", "detail": f"{hid} of {a['id']} width {r:.2f} of the normal heads", "box": hb})
                for s in scene.get("silencios", []):
                    if _inter(hb, s["box"]) > 0.3 * _area(hb): out.append({"rule": "adorno-on-silencio", "detail": f"{hid} of {a['id']} on {s['id']} {s['kind']}", "box": hb}); break
    try:
        from . import step as ST
        lc = copy.deepcopy(lin); info = {}
        ST._rule_palo(lc, info)
        for e in info.get("palo", []):   # only what this call would change (the scene may already carry the step's own log)
            for hid in e.get("heads", []):
                hb = next((h["box"] for h in lin["heads"] if h["id"] == hid), None)
                if hb is None: continue
                cb = [hb[0] - dx, hb[1] - dy, hb[2] - dx, hb[3] - dy]
                if _in_crop(cb, scene): out.append({"rule": "adorno-on-palo", "detail": f"{hid} ({e.get('what')})", "box": cb})
    except ImportError:
        pass
    # --- rule 4
    for p in scene.get("puntillos", []):
        if p.get("of") != "nota" or p.get("head") not in H: continue
        h = H[p["head"]]; pb = p["box"]; px, py = _c(pb)
        if h.get("pentagrama") is not None and p.get("pentagrama") is not None and h["pentagrama"] != p["pentagrama"]:
            out.append({"rule": "puntillo-pentagrama", "detail": f"dot of pentagrama {p['pentagrama']} on {h['id']} of pentagrama {h['pentagrama']}", "box": pb})
        left = [g for g in scene["heads"] if g["box"][2] <= px + 3 and px - g["box"][2] <= DOT_GAP_SP * SP and abs(_c(g["box"])[1] - py) <= DOT_DY_SP * SP]
        if left:
            n = min(left, key=lambda g: px - g["box"][2])
            if n["id"] != h["id"] and bool(n["small"]) != bool(h["small"]):
                out.append({"rule": "puntillo-size", "detail": f"dot on {h['id']} (small {h['small']}), nearest head at its left {n['id']} (small {n['small']})", "box": pb})
        for g in scene["heads"]:
            if _inter(pb, g["box"]) > 0.3 * _area(pb):
                out.append({"rule": "puntillo-over-head", "detail": f"dot on the box of {g['id']}", "box": pb}); break
    # --- rule 4 in the reading: a small chord cut in two units of one column, one with the dot
    if boxes and reading:
        try: ann = parse(reading)
        except Exception: ann = None
        if ann is not None:
            by = {}
            for b in boxes.get("heads", []): by.setdefault((b["line"], b["part"], b["unit"]), []).append(b)
            for col in ann.columns:
                if col.line is None: continue
                for part, us in col.parts.items():
                    if len(us) < 2: continue
                    info = []
                    for k, u in enumerate(us):
                        hs = by.get((col.line - 1, part, k), [])
                        if not hs or not all(H.get(b.get("id"), {}).get("small") for b in hs): continue
                        info.append((u.dots, hs))
                    for i in range(len(info)):
                        for j in range(i + 1, len(info)):
                            (da, ha), (db, hb_) = info[i], info[j]
                            if (da > 0) == (db > 0): continue
                            if any(abs(_c(a["box"])[0] - _c(b["box"])[0]) <= 0.6 * max(a["box"][2] - a["box"][0], b["box"][2] - b["box"][0]) and abs(_c(a["box"])[1] - _c(b["box"])[1]) <= 1.3 * SP for a in ha for b in hb_):
                                out.append({"rule": "puntillo-split-unit", "detail": f"line {col.line} {part}: two small units stacked, dots {da} / {db}", "line": col.line})
    # --- rule 9 in the reading: an adorno figura (not in a grupo) with a palo is a corchea or shorter (of 527 truth adorno units only 1 is a negra)
    if reading:
        try: ann = parse(reading)
        except Exception: ann = None
        if ann is not None:
            for col in ann.columns:
                for part, us in col.parts.items():
                    for u in us:
                        if u.size in ("gr", "gr/") and u.grupo is None and u.stem is not None and u.figure <= 4:
                            txt = ",".join(h.name for h in u.heads) + f":{u.figure}"
                            out.append({"rule": "adorno-gancho", "detail": f"{txt} {u.stem} {u.size} of line {col.line}: an adorno figura with a palo and no gancho", "line": col.line})
    return out
