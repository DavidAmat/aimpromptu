"""The critical rows of the family "heads and the frame" (3B.4.14) of a reading folder, each with its cause (``reader/causes.py``) and facts for a sub-cause.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.frame.causes --set gval [--readings DIR] [--scenes ROOT] [--out FILE.jsonl]

Defaults: scene-7's readings and scenes. Output: one JSON a row (``crop``, ``kind``, ``cause``, ``why``, ``detail``, the truth line, the read line, and for heads: pentagrama, place, small, the
unit size of the truth, the real head near it).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from aitu_ocr.annotation import parse
from aitu_ocr.metrics import compare
from aitu_ocr.metrics.compare import CRITICAL

from ...base4 import SCENE_SPLIT, crops_of
from ...reader import measure as RM
from ...reader import perfect as P
from ...reader.causes import Causes

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/frame/causes")
FAMILY = ("head:missing", "head:extra", "octava:", "bar:", "clef:", "key:", "ctx:clef", "ctx:key")


def in_family(kind: str) -> bool:
    return any(kind == f or (f.endswith(":") and kind.startswith(f)) for f in FAMILY)


def _perfect(crop: str) -> dict:
    p = P.OUT / f"{crop}.scene.json" if hasattr(P, "OUT") else None
    if p is not None and p.exists():
        return json.loads(p.read_text())
    return P.perfect_scene(crop)  # in memory, never written


def _near(box, heads, r=1.0 * 24):
    """heads of any pentagrama whose centre is within ``r`` px of ``box``'s centre: [(id, pentagrama, place, distance)]"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    out = []
    for h in heads:
        hx, hy = (h["box"][0] + h["box"][2]) / 2, (h["box"][1] + h["box"][3]) / 2
        d = ((hx - cx) ** 2 + (hy - cy) ** 2) ** 0.5
        if d <= r:
            out.append((h["id"], h["pentagrama"], h["place"], round(d, 1)))
    return sorted(out, key=lambda t: t[3])


def rows_of(set_name: str, readings: Path, scenes: Path, all_kinds: bool = False) -> list[dict]:
    split = SCENE_SPLIT[set_name]
    out = []
    for crop in crops_of(set_name):
        ann_p = readings / f"{crop}.ann"
        truth_text = (P.ANN / f"{crop}.ann").read_text()
        reading = ann_p.read_text() if ann_p.exists() else ""
        c = compare(truth_text, reading)
        rows = [r for r in RM.diff_rows(c, crop, None) if r["severity"] == CRITICAL and (all_kinds or in_family(r["kind"]))]
        if not rows:
            continue
        bp = readings / f"{crop}.boxes.json"
        boxes = json.loads(bp.read_text()) if bp.exists() else None
        try:
            ri = RM.real_inputs(crop, split, scenes)
        except RM.MissingScene as e:
            for r in rows:
                out.append({**{k: v for k, v in r.items() if not k.startswith("_")}, "cause": "unknown", "why": f"no scene: {e}"})
            continue
        dx, dy = ri["shift"]
        lbars = ri["linea"]["bars"]
        bar_x = lambda i: (lbars[i]["x"] - dx) if i is not None and 0 <= i < len(lbars) else None  # noqa: E731
        perfect = _perfect(crop)
        cz = Causes(ri["crop_scene"], perfect, boxes, bar_x)
        tl = truth_text.splitlines()
        rl = reading.splitlines()
        for r in rows:
            cause, why = cz.of(r)
            o = {k: v for k, v in r.items() if not k.startswith("_")}
            o.update(cause=cause, why=why, linea=ri["linea"]["image"].get("id"), shift=[dx, dy])
            if r["truth_line"] != "":
                o["truth_text"] = tl[r["truth_line"] - 1]
            if r["read_line"] != "":
                o["read_text"] = rl[r["read_line"] - 1] if r["read_line"] - 1 < len(rl) else ""
            if r["kind"] == "head:missing":
                o["staff"], o["place"] = r.get("_t_staff"), r.get("_t_place")
                pid = cz._perfect_head(r["truth_line"], r.get("_t_staff"), r.get("_t_place"))
                if pid is not None:
                    ph = cz.P.heads[pid]
                    o["pbox"] = ph["box"]
                    o["psmall"] = ph.get("small")
                    o["pest"] = bool(ph.get("est"))
                    o["powner"] = [k for k, *_ in cz.P.owners.get(pid, [])]
                    info = cz.d["heads"][pid]
                    o["real"] = info["real"]
                    o["real_fields"] = sorted(info["fields"]) if info["fields"] else []
                    o["ppent"] = ph["pentagrama"]
                    if info["real"] is not None:
                        rh = cz.R.heads[info["real"]]
                        o["rplace"], o["rpent"] = rh["place"], rh["pentagrama"]
                    o["near_real"] = _near(ph["box"], ri["crop_scene"]["heads"])
            if r["kind"] == "head:extra":
                o["staff"], o["name"] = r.get("_r_staff"), r.get("_r_name")
                rid = cz._read_head(r)
                o["real"] = rid
                if rid is not None:
                    rh = cz.R.heads[rid]
                    o["rbox"], o["rsmall"], o["rscore"], o["rowner"] = rh["box"], rh.get("small"), rh.get("score"), rh.get("owner")
                    o["rplace"], o["rpent"] = rh["place"], rh["pentagrama"]
                    o["near_perfect"] = _near(rh["box"], perfect["heads"])
            out.append(o)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--readings", default=None)
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--all-kinds", action="store_true")
    a = ap.parse_args(argv)
    readings = Path(a.readings or S7 / a.set_name / "reader")
    scenes = Path(a.scenes or S7 / a.set_name / "scenes")
    rows = rows_of(a.set_name, readings, scenes, a.all_kinds)
    out = Path(a.out or OUT / f"{a.set_name}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, default=str) + "\n" for r in rows))
    cnt = Counter((r["kind"], r["cause"], r["why"]) for r in rows)
    for (k, c, w), n in sorted(cnt.items()):
        print(f"{n:4d}  {k:16s} {c:12s} {w}")
    print(f"{len(rows)} rows -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
