"""Every real head of the crop scenes of a set, matched to the perfect scene (``reader.causes.scene_diff``): one row a head with its facts, to choose a rule for extra / missing heads (3B.4.14).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.frame.heads_table --set gval [--scenes ROOT] [--out FILE.jsonl]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...base4 import SCENE_SPLIT, crops_of
from ...reader import measure as RM
from ...reader.causes import _Info, scene_diff
from .causes import S7, _perfect

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/frame/heads")


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def rows_of(set_name: str, scenes: Path) -> list[dict]:
    split = SCENE_SPLIT[set_name]
    out = []
    for crop in crops_of(set_name):
        try:
            ri = RM.real_inputs(crop, split, scenes)
        except RM.MissingScene:
            continue
        real, perfect = ri["crop_scene"], _perfect(crop)
        d = scene_diff(real, perfect)
        inv = {r: p for p, r in d["hmatch"].items()} if "hmatch" in d else {}
        R = _Info(real)
        P = {h["id"]: h for h in perfect["heads"]}
        heads = real["heads"]
        for h in heads:
            others = [o for o in heads if o["id"] != h["id"] and o["pentagrama"] == h["pentagrama"]]
            ov = max(((_iou(h["box"], o["box"]), o) for o in others), key=lambda t: t[0], default=(0.0, None))
            pid = inv.get(h["id"])
            out.append({"crop": crop, "id": h["id"], "pent": h["pentagrama"], "place": h["place"], "box": h["box"], "score": h.get("score"), "small": h.get("small"), "hollow": h.get("hollow"),
                        "owner": h.get("owner"), "why": h.get("why"), "n_owners": len(R.owners.get(h["id"], [])), "max_iou": round(ov[0], 3), "iou_with": ov[1]["id"] if ov[1] else None,
                        "iou_score": ov[1].get("score") if ov[1] else None, "iou_place": ov[1]["place"] if ov[1] else None,
                        "matched": pid is not None, "tplace": P[pid]["place"] if pid else None, "test": bool(P[pid].get("est")) if pid else None})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    rows = rows_of(a.set_name, Path(a.scenes or S7 / a.set_name / "scenes"))
    out = Path(a.out or OUT / f"{a.set_name}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(len(rows), "heads ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
