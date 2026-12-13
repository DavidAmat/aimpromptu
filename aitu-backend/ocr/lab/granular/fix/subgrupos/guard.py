"""A guard on the LLM checker's ``figure`` corrections of a grupo member (3B.4.8, hard rule 8 of round 2).

The user's rule: a member's figure comes from the líneas gruesas its own palo reaches, never from the rest of its grupo. The checker breaks it with reasons like "h8 starts the same three-beam group as h10-h15, so
it is a 32nd": it reads the figure of the grupo, not of the member. A ``figure`` correction of a head that belongs to a grupo member of the scene is **refused** when

- the head is shared by two members (a head with ``=``, two palos) and the correction gives one stem the figure of the other stem (the checker sees one head, the scene has two palos), or
- the member's own ink supports the scene's figure: the counts of the líneas gruesas touching its palo on each side (``ink.side_count``: the inner side, with a neighbour, and the outer side) give, among the sides
  with a defined count, a maximum equal to the scene's ``max(left, right)`` of the member, and no defined side gives more.

A correction that gives the scene's own figure, a figure of a head in no grupo member, and every correction of another op are kept. Pure post hoc: the checker's answers in, the kept and the refused corrections out.

    from lab.granular.fix.subgrupos.guard import guard
    kept, refused = guard(corrections, ids, boxes, linea_scene, img, text=proposed_ann)

``text`` (the proposed text the ids belong to) tells which stem of a shared head the label is (``up`` / ``dn`` against the member's ``up``); without it a shared head is judged on every member that holds it.

CLI (counts on a set of stored answers; nothing written but ``--out``):

    PYTHONPATH=ocr:src .venv/bin/python -m lab.granular.fix.subgrupos.guard --answers <checker/answers/<set>/<run>> --inputs <checker/inputs/<set>/v2> --boxes <reader dir> --scene-root <root> --split val --out <json>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from ...checker import corrections as corr_mod
from ..place.guard import head_of
from . import ink as INK

BEAMS = {8: 1, 16: 2, 32: 3, 64: 4}


def n_beams(figure: int | None) -> int | None:
    return BEAMS.get(figure) if figure is not None else None


def scene_count(m: dict) -> int:
    """the líneas gruesas of the member in the scene: the larger of its two sides"""
    return max(int(m.get("left") or 0), int(m.get("right") or 0))


def members_of(scene: dict, head_id: str) -> list[tuple[dict, dict]]:
    """[(grupo, member)] of the scene whose member holds the head"""
    return [(g, m) for g in scene.get("grupos", []) for m in g["members"] if head_id in m["heads"]]


def _stem_of(text: str | None, ids: dict, label: str) -> str | None:
    """the stem ("up" | "dn") of the unit of a label in the proposed text, None when unknown"""
    if not text:
        return None
    try:
        ann = corr_mod.parse(text)
        a = ids[label]
        return ann.columns[int(a["column"])].parts[str(a["pentagrama"])][int(a["unit"])].stem
    except Exception:  # unknown id, unparsable text: no stem
        return None


def ink_sides(img, g: dict, m: dict, cache: dict | None = None) -> dict:
    """{"left": n|None, "right": n|None, "inner": [sides with a neighbour], "metrics": (t, gap)} of member ``m`` of grupo ``g`` in the ink"""
    key = g["id"]
    if cache is not None and key in cache:
        t, gap = cache[key]
    else:
        t, gap = INK.beam_metrics(img, g)
        if cache is not None:
            cache[key] = (t, gap)
    ms = sorted(g["members"], key=INK.G.palo_x)
    i = next(k for k, q in enumerate(ms) if q is m)
    out = {"inner": [s for s, ok in (("left", i > 0), ("right", i + 1 < len(ms))) if ok], "metrics": (round(t, 1), round(gap, 1))}
    for side in ("left", "right"):
        out[side] = INK.side_count(img, g, m, side, t, gap)[0]
    return out


def supports(sides: dict, n_scene: int) -> bool:
    """some side with a defined count gives exactly the scene's count and no defined side gives more"""
    d = [sides[s] for s in ("left", "right") if sides[s] is not None]
    return bool(d) and max(d) == n_scene


def judge(c: dict, h: dict, cands: list[tuple[dict, dict]], img, stem: str | None, cache: dict) -> str | None:
    """the reason a figure correction ``c`` of scene head ``h`` is refused, or None"""
    try:
        to, _ = corr_mod._figure(c.get("to"), "'to'")
    except corr_mod.CorrectionError:
        return None
    mine = [(g, m) for g, m in cands if stem is None or (m["up"] == (stem == "up"))] or cands
    rest = [(g, m) for g, m in cands if not any(m is q for _, q in mine)]
    figs = {int(m["figure"]) for _, m in mine}
    # a head with two palos: the correction gives one stem the figure of the other (stem unknown: the figure of either, when the two differ)
    if rest:
        other = {int(m["figure"]) for _, m in rest}
        if to in other and to not in figs:
            return f"shared head: {to} is the figure of the other stem (this stem {sorted(figs)})"
    elif len(cands) > 1 and len(figs) > 1 and to in figs:
        return f"shared head: {to} is the figure of one of the two stems {sorted(figs)}"
    if to in figs:
        return None  # the scene says the same
    reasons = []
    for g, m in mine:
        if img is None:
            return None
        sides = ink_sides(img, g, m, cache)
        n = scene_count(m)
        if not supports(sides, n):
            return None  # the ink does not back the scene on this member: the checker may be right
        reasons.append(f"{g['id']}: ink left {sides['left']} right {sides['right']} (inner {'/'.join(sides['inner']) or '-'}) backs the scene's {n} beams = {m['figure']}")
    return "; ".join(reasons) or None


def guard(corrections: list[dict], ids: dict, boxes: dict, scene: dict, img=None, text: str | None = None) -> tuple[list[dict], list[dict]]:
    """(kept, refused): a ``figure`` correction of a grupo member's head is refused (with ``why_refused``) when the member's own ink backs the scene's figure, or when it gives one stem of a shared head the other's"""
    sh = {h["id"]: h for h in scene.get("heads", [])}
    kept, refused = [], []
    cache: dict = {}
    for c in corrections:
        if c.get("op") != "figure":
            kept.append(c)
            continue
        bh = head_of(c.get("head"), ids, boxes)
        h = sh.get(bh["id"]) if bh else None
        cands = members_of(scene, h["id"]) if h else []
        if not cands:
            kept.append(c)
            continue
        why = judge(c, h, cands, img, _stem_of(text, ids, c.get("head")), cache)
        if why:
            refused.append({**c, "why_refused": why, "scene_head": h["id"], "read": bh.get("name")})
        else:
            kept.append(c)
    return kept, refused


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--answers", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--boxes", required=True)
    ap.add_argument("--scene-root", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    root = Path(a.scene_root)
    idx = json.loads((root / f"index-{a.split}.json").read_text())["crops"]
    rows = []
    for f in sorted(Path(a.answers).glob("*.json")):
        d = json.loads(f.read_text())
        cs = [c for c in (d.get("answer") or {}).get("corrections", []) if c.get("op") == "figure"]
        if not cs:
            continue
        crop = d["crop"]
        ids = json.loads((Path(a.inputs) / crop / "ids.json").read_text())
        boxes = json.loads((Path(a.boxes) / f"{crop}.boxes.json").read_text())
        pt = Path(a.inputs) / crop / "proposed.ann"
        lp = root / f"lineas-{a.split}" / f"{idx[crop]['linea']}.json"
        scene = json.loads(lp.read_text())
        img = cv2.imread(str(lp.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        kept, refused = guard(cs, ids, boxes, scene, img, pt.read_text() if pt.is_file() else None)
        for c in kept:
            rows.append({"crop": crop, "head": c["head"], "to": c.get("to"), "kept": True})
        for c in refused:
            rows.append({"crop": crop, "head": c["head"], "to": c.get("to"), "kept": False, "read": c["read"], "why": c["why_refused"]})
    Path(a.out).write_text(json.dumps(rows, indent=1))
    print(f"{len(rows)} figure corrections, {sum(not r['kept'] for r in rows)} refused")
    for r in rows:
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
