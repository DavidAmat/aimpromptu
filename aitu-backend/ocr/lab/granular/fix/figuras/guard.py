"""A guard on the LLM checker's ``figure`` corrections: one palo, one figure (3B.4.12, the user's hard rule of round 3).

The heads of one chord on one palo have one figure. The checker sometimes corrects the figure of one head of a chord and leaves the other heads of the same palo (pasajes val, rachmaninoff preludes p0114 l3 c1: ``h47 -> 8.``
on one head of a chord that shares a dotted eighth's palo; the drawing then splits the chord). A ``figure`` correction of a head that one unit of the scene holds (a grupo member, a figura, an adorno member) with two
heads or more is **refused** unless the same batch gives every other head of that unit that the reading writes the same figure. A head held by two units (two palos: ``=``) is left to ``fix.subgrupos.guard``.
Every correction of another op is kept. Pure post hoc: the checker's answers in, the kept and the refused corrections out; no LLM call.

    from lab.granular.fix.figuras.guard import guard
    kept, refused = guard(corrections, ids, boxes, linea_scene)

``ids`` maps a checker label (``h6``) to ``{"line", "pentagrama", "unit", "head"}`` of the reading; ``boxes`` is the reader's ``boxes.json`` of the same reading (the scene head ``id`` of each written head).
CLI: ``python -m lab.granular.fix.figuras.guard`` counts, on the stored answers of ``final4`` (gval, pdev), the figure corrections it refuses by their effect alone (fix / break / none); nothing is written but ``--out``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from ..place.guard import head_of


def units_of(scene: dict) -> dict:
    """scene head id -> [the head lists of the units that hold it]"""
    out = defaultdict(list)
    for g in scene.get("grupos", []):
        for m in g["members"]:
            for h in m["heads"]:
                out[h].append(list(m["heads"]))
    for f in scene.get("figuras", []):
        for h in f["heads"]:
            out[h].append(list(f["heads"]))
    for a in scene.get("adornos", []):
        for m in a["members"]:
            for h in m["heads"]:
                out[h].append(list(m["heads"]))
    return out


def _to(c: dict):
    return str(c.get("to") or "").strip()


def guard(corrections: list[dict], ids: dict, boxes: dict, scene: dict, img=None, text: str | None = None) -> tuple[list[dict], list[dict]]:
    """(kept, refused); a refused correction carries ``why_refused``"""
    uo = units_of(scene)
    written = {h.get("id") for h in boxes.get("heads", []) if h.get("id") and not h.get("again")}
    sid = {}
    for c in corrections:
        if isinstance(c, dict) and c.get("op") == "figure":
            bh = head_of(c.get("head"), ids, boxes)
            if bh and bh.get("id"):
                sid[id(c)] = bh["id"]
    to_of = defaultdict(set)  # scene head id -> figures the batch gives it
    for c in corrections:
        if id(c) in sid:
            to_of[sid[id(c)]].add(_to(c))
    kept, refused = [], []
    for c in corrections:
        h = sid.get(id(c))
        units = uo.get(h, []) if h else []
        if h is None or len(units) != 1 or len(units[0]) < 2:
            kept.append(c)
            continue
        others = [o for o in units[0] if o != h and o in written and len(uo.get(o, [])) == 1]
        miss = [o for o in others if to_of.get(o) != {_to(c)}]
        if others and miss:
            refused.append({**c, "why_refused": f"one palo, one figure: {h} shares its palo with {others}; the batch does not give {miss} the figure {_to(c)}", "scene_head": h})
        else:
            kept.append(c)
    return kept, refused


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    from ...checker.sets import ROOT as CHECKER
    from ...final4 import INPUTS_NAME, SETS, SPLIT, scenes_dir
    from ...final4 import policy as P
    from ...final4.stages import SceneCache

    res = {}
    for s in SETS:
        data = P.load(s)
        scenes = SceneCache(scenes_dir(s), SPLIT[s])
        cnt = defaultdict(int)
        rows = []
        for crop, r in data.items():
            d = CHECKER / "inputs" / INPUTS_NAME[s] / "v2" / crop
            boxes = json.loads((d / "boxes.json").read_text())
            scene, img = scenes.get(crop)
            cs = [c for c in r["cs"] if isinstance(c, dict)]
            _, ref = guard(cs, r["ids"], boxes, scene)
            refd = {(x.get("head"), _to(x)) for x in ref}
            for c, e in zip(r["cs"], r["effect"]):
                if isinstance(c, dict) and c.get("op") == "figure":
                    k = "refused" if (c.get("head"), _to(c)) in refd else "kept"
                    cnt[f"{k}:{e}"] += 1
                    if k == "refused":
                        rows.append({"crop": crop, "head": c.get("head"), "to": c.get("to"), "effect": e})
        res[s] = {"counts": dict(cnt), "refused": rows}
        print(s, dict(cnt))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
