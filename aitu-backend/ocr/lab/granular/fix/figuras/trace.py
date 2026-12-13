"""The critical ``head:figure`` rows of a folder of readings, each traced to its cause (3B.4.12).

For every crop of a set (the bad crops left out): the truth against the reading (``aitu_ocr.metrics.compare``), the critical rows of kind ``head:figure``, and for each row
``reader.causes.Causes`` (the real crop scene of the scene root against the perfect scene of the crop: detector / reader / perfect-est) plus a sub-cause named here from the two
units (truth and read) and the owners of the real head in the scene.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.figuras.trace --set gval [--readings DIR --scenes ROOT] [--out FILE.jsonl]

Default: the scene-7 readings and scenes. Output: one JSON a row (``--out``), and a table of the sub-causes on stdout.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

from aitu_ocr.metrics import compare
from aitu_ocr.metrics.compare import CRITICAL

from ... import base4 as B
from ...fix.crops.filter import bad_crops
from ...reader import measure as RM
from ...reader import perfect as P
from ...reader.causes import Causes

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
PERFECT = Path("/mnt/ssd2/aimpromptu/ocr/granular/reader/perfect")
ANN = B.sets.ANN if hasattr(B, "sets") else Path(__file__).resolve().parents[4] / "dataset" / "samples" / "ann"


def _perfect(crop: str) -> dict:
    p = PERFECT / f"{crop}.scene.json"
    return json.loads(p.read_text()) if p.is_file() else P.perfect_scene(crop)


def _unit_desc(u) -> dict:
    return {"fig": u.figure, "dots": u.dots, "grupo": u.grupo is not None, "counts": list(u.counts) if u.counts else None, "size": u.size, "n": len(u.heads), "stem": u.stem}


def _c(b):
    return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0


def _owners(scene: dict, hid: str) -> list[tuple]:
    out = []
    for g in scene["grupos"]:
        for m in g["members"]:
            if hid in m["heads"]:
                out.append(("grupo", m.get("figure"), m.get("left"), m.get("right"), bool(m.get("inferred")), len(m["heads"])))
    for f in scene["figuras"]:
        if hid in f["heads"]:
            out.append(("figura", f.get("figure"), f.get("ganchos"), bool(f.get("palo")), bool(f.get("palo_broken")), len(f["heads"])))
    for a in scene["adornos"]:
        for m in a["members"]:
            if hid in m["heads"]:
                out.append(("adorno", m.get("figure"), a.get("kind"), None, None, len(m["heads"])))
    if not out:
        out.append(("orphan", None, None, None, None, 1))
    return out


def _real_head(scene: dict, boxes: dict, read_line: int, staff: str, unit_i: int, head_i: int, name: str):
    """the scene head id of the read head (line, part, unit, head) from boxes.json (crop pixels)"""
    cands = [e for e in boxes.get("heads", []) if e.get("line") == read_line - 1 and e.get("part") == staff]
    e = next((e for e in cands if e.get("name", "").lstrip("#bnx") == name.lstrip("#bnx") and e.get("unit") == unit_i), None) or next(
        (e for e in cands if e.get("name", "").lstrip("#bnx") == name.lstrip("#bnx")), None)
    if e is None:
        return None, None
    if e.get("id"):
        return e["id"], e.get("box")
    c = _c(e["box"])
    best, bd = None, 8.0
    for h in scene["heads"]:
        d = math.hypot(c[0] - _c(h["box"])[0], c[1] - _c(h["box"])[1])
        if d < bd:
            best, bd = h["id"], d
    return best, e.get("box")


def subcause(t: dict, r: dict, owners: list, cause: str) -> str:
    """a name for the kind of figure difference (truth unit t, read unit r, owners of the real head)"""
    kinds = {o[0] for o in owners}
    tf, rf = t["fig"], r["fig"]
    if t["size"] in ("gr", "gr/") or r["size"] in ("gr", "gr/") or "adorno" in kinds:
        return "adorno"
    if t["grupo"] and r["grupo"]:
        return "grupo:count" + (" (more)" if rf > tf else " (fewer)")
    if t["grupo"] and not r["grupo"]:
        if "orphan" in kinds:
            return "grupo:lost-orphan"
        return "grupo:lost-figura"
    if r["grupo"] and not t["grupo"]:
        return "grupo:extra"
    # neither in a grupo
    if "orphan" in kinds:
        return "suelta:orphan"
    if {tf, rf} <= {1, 2, 4} and (tf in (1, 2)) != (rf in (1, 2)):
        return "suelta:hollow"
    if {tf, rf} == {1, 2}:
        return "suelta:redonda-blanca"
    if tf >= 4 and rf >= 4:
        return "suelta:ganchos" + (" (more)" if rf > tf else " (fewer)")
    return f"suelta:other {tf}->{rf}"


def trace_set(set_name: str, readings: Path | None = None, scenes: Path | None = None) -> list[dict]:
    readings = Path(readings or S7 / set_name / "reader")
    scenes = Path(scenes or S7 / set_name / "scenes")
    split = B.SCENE_SPLIT[set_name]
    bad = bad_crops()
    rows = []
    for crop in B.crops_of(set_name):
        if crop in bad:
            continue
        rp = readings / f"{crop}.ann"
        text = rp.read_text() if rp.is_file() else ""
        c = compare((ANN / f"{crop}.ann").read_text(), text)
        drows = [r for r in RM.diff_rows(c, crop, None) if r["severity"] == CRITICAL and r["kind"] == "head:figure"]
        if not drows:
            continue
        bp = readings / f"{crop}.boxes.json"
        boxes = json.loads(bp.read_text()) if bp.is_file() else {}
        ri = RM.real_inputs(crop, split, scenes)
        cs = ri["crop_scene"]
        dx, dy = ri["shift"]
        lbars = ri["linea"]["bars"]
        perfect = _perfect(crop)
        cz = Causes(cs, perfect, boxes, lambda i: (lbars[i]["x"] - dx) if i is not None and 0 <= i < len(lbars) else None)
        hres = [h for h in c.heads if "figure" in h.critical]
        for dr, h in zip(drows, hres):
            t, rr = h.truth, (h.read or h.shift)
            tu = c.truth.columns[t.column].parts[t.staff][t.unit]
            ru = c.read.columns[rr.column].parts[rr.staff][rr.unit]
            cause, why = cz.of(dr)
            rid, rbox = _real_head(cs, boxes, rr.line or 0, rr.staff, rr.unit, rr.head, rr.text)
            own = _owners(cs, rid) if rid else [("none", None, None, None, None, 0)]
            pid = cz._perfect_head(dr["truth_line"], dr.get("_t_staff"), dr.get("_t_place"))
            pown = _owners(perfect, pid) if pid else []
            row = {"set": set_name, "crop": crop, "linea": ri["linea"]["image"]["id"] if "image" in ri["linea"] else None, "truth_line": t.line, "read_line": rr.line, "staff": t.staff,
                   "head": t.text, "truth": _unit_desc(tu), "read": _unit_desc(ru), "cause": cause, "why": why, "real_head": rid, "real_box": rbox, "shift": [dx, dy],
                   "owners": own, "perfect_owners": pown, "perfect_head": pid}
            row["sub"] = subcause(row["truth"], row["read"], own, cause)
            rows.append(row)
    return rows


def table(rows: list[dict]) -> str:
    cnt = Counter((r["sub"], r["cause"]) for r in rows)
    crops = {}
    for r in rows:
        crops.setdefault((r["sub"], r["cause"]), set()).add(r["crop"])
    out = [f"{len(rows)} rows, {len({r['crop'] for r in rows})} crops"]
    for (s, c), n in cnt.most_common():
        out.append(f"  {s:28s} {c:12s} {n:4d} rows {len(crops[(s, c)]):3d} crops")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--readings", default=None)
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    rows = trace_set(a.set_name, a.readings, a.scenes)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text("".join(json.dumps(r, default=str) + "\n" for r in rows))
    print(table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
