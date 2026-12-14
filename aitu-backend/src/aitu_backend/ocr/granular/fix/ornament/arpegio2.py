# Copied from aitu-backend/ocr/lab/granular/fix/ornament/arpegio2.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.13 a post hoc step on scene-7's scenes: part (C) of ``step`` alone with the C2 setting (``Cfg.c_tall``): pieces of a printed arpegio that part (C)'s thin-fragment test misses (a solid wavy
line, or curls a little wider than a sign) go to ``dropped`` (``why: "arpegio"``). ``--step aitu_backend.ocr.granular.fix.ornament.arpegio2:apply`` of ``scene7.run7``; ``scene7``'s chain already ran (A), (B), (C) default.
"""

from __future__ import annotations

import copy
from dataclasses import replace

from . import step as ST

CFG = replace(ST.Cfg(), a=False, b=False, c=True, c_tall=True)


def apply(scene: dict, img, cfg: ST.Cfg = CFG) -> tuple[dict, dict]:
    moves = [m for m in ST.classify(scene, img, cfg) if m["why"] == "arpegio"]
    if not moves:
        return scene, {}
    new = copy.deepcopy(scene)
    gone = {m["id"] for m in moves}
    new["alteraciones"] = [a for a in new["alteraciones"] if a.get("id") not in gone]
    for m in moves:
        a = next(x for x in scene["alteraciones"] if x.get("id") == m["id"])
        new["dropped"].append({"detector": "scene", "item": "alteracion", "why": "arpegio", "box": list(a["box"]), "score": a.get("score")})
    new.setdefault("params", {}).setdefault("ornament", []).extend(moves)
    return new, {"moved": moves}
