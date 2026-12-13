"""The small-note and dense-run family of 3B.4.16: which crops hold it, their critical and size rows, each with its cause.

A crop is in the family when its truth has a unit ``sm``, ``gr`` or ``gr/`` (small) or of figure 32 / 64 (dense). For each such crop of a set (the 3 bad crops left
out): the truth against a folder of readings (``aitu_ocr.metrics.compare``), every critical row and every size row (``head:size``, ``head:adorno``), and for each
``reader.causes.Causes`` (real crop scene against the perfect scene: detector / reader / perfect-est) plus the owners of the real head and a sub-cause.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.small.trace --set gval [--readings DIR --scenes ROOT] [--out FILE.jsonl]

Default: the scene-8 readings and scenes. Prints the table of sub-causes and the size counts.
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

from ... import base4 as B
from ...fix.crops.filter import bad_crops
from ...fix.figuras.trace import ANN, _owners, _perfect, _real_head, _unit_desc
from ...reader import measure as RM
from ...reader.causes import Causes

S8 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene8")
SIZE_KINDS = ("head:size", "head:adorno")


def family_of(text: str) -> dict:
    """counts of the truth's small and dense units"""
    a = parse(text)
    n = Counter()
    for col in a.columns:
        for units in col.parts.values():
            for u in units:
                if u.size:
                    n[u.size] += 1
                if u.figure in (32, 64):
                    n[f"f{u.figure}"] += 1
                n["units"] += 1
    return dict(n)


def in_family(fam: dict) -> bool:
    return any(fam.get(k) for k in ("sm", "gr", "gr/", "f32", "f64"))


def subcause(row: dict) -> str:
    k = row["kind"]
    t, r = row.get("truth") or {}, row.get("read") or {}
    small = (t.get("size") or "") + ">" + (r.get("size") or "")
    own = {o[0] for o in row.get("owners") or []}
    if k in SIZE_KINDS:
        return f"size {small} own={'/'.join(sorted(own))}"
    if k == "head:figure":
        if "orphan" in own:
            return "figure:orphan"
        if t.get("grupo") and r.get("grupo"):
            return "figure:count"
        if t.get("grupo") and not r.get("grupo"):
            return "figure:lost-grupo"
        return "figure:other"
    return k


def trace_set(set_name: str, readings: Path | None = None, scenes: Path | None = None) -> tuple[list[dict], dict]:
    readings = Path(readings or S8 / set_name / "final" / "reader")
    scenes = Path(scenes or S8 / set_name / "final" / "scenes")
    split = B.SCENE_SPLIT[set_name]
    bad = bad_crops()
    rows, fams = [], {}
    for crop in B.crops_of(set_name):
        if crop in bad:
            continue
        ttext = (ANN / f"{crop}.ann").read_text()
        fam = family_of(ttext)
        if not in_family(fam):
            continue
        fams[crop] = fam
        rp = readings / f"{crop}.ann"
        text = rp.read_text() if rp.is_file() else ""
        c = compare(ttext, text)
        drows = [r for r in RM.diff_rows(c, crop, None) if r["severity"] == CRITICAL or r["kind"] in SIZE_KINDS]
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
        # head rows in the order diff_rows wrote them: per truth head, critical fields then minor fields
        hrow = []
        for h in c.heads:
            if h.partner is None:
                hrow.append((h, "missing"))
                continue
            for f in h.critical:
                hrow.append((h, f))
            for f in h.minor:
                hrow.append((h, f))
        hi = 0
        for dr in RM.diff_rows(c, crop, None):
            is_head = dr["kind"].startswith("head:") and dr["kind"] not in ("head:grupo", "head:extra")
            hr = None
            if is_head:
                hr = hrow[hi][0]
                hi += 1
            if not (dr["severity"] == CRITICAL or dr["kind"] in SIZE_KINDS):
                continue
            cause, why = cz.of(dr)
            row = {"set": set_name, "crop": crop, "kind": dr["kind"], "sev": dr["severity"], "detail": dr["detail"], "truth_line": dr["truth_line"], "read_line": dr["read_line"],
                   "cause": cause, "why": why, "shift": [dx, dy]}
            if hr is not None:
                t = hr.truth
                tu = c.truth.columns[t.column].parts[t.staff][t.unit]
                row.update({"staff": t.staff, "head": t.text, "truth": _unit_desc(tu)})
                rr = hr.partner
                if rr is not None:
                    ru = c.read.columns[rr.column].parts[rr.staff][rr.unit]
                    row["read"] = _unit_desc(ru)
                    rid, rbox = _real_head(cs, boxes, rr.line or 0, rr.staff, rr.unit, rr.head, rr.text)
                    row.update({"real_head": rid, "real_box": rbox, "owners": _owners(cs, rid) if rid else []})
            row["sub"] = subcause(row)
            rows.append(row)
    return rows, fams


def table(rows: list[dict], fams: dict) -> str:
    crit = [r for r in rows if r["sev"] == CRITICAL]
    size = [r for r in rows if r["kind"] in SIZE_KINDS]
    nsm = sum(f.get("sm", 0) + f.get("gr", 0) + f.get("gr/", 0) for f in fams.values())
    out = [f"family crops {len(fams)} (small units {nsm}); critical rows {len(crit)} on {len({r['crop'] for r in crit})} crops; size rows {len(size)} on {len({r['crop'] for r in size})} crops"]
    for title, rs in (("critical", crit), ("size", size)):
        out.append(f"-- {title}")
        cnt = Counter((r["sub"], r["cause"]) for r in rs)
        cr = {}
        for r in rs:
            cr.setdefault((r["sub"], r["cause"]), set()).add(r["crop"])
        for (s, c), n in cnt.most_common():
            out.append(f"  {s:40s} {c:12s} {n:4d} rows {len(cr[(s, c)]):3d} crops")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--readings", default=None)
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    rows, fams = trace_set(a.set_name, a.readings, a.scenes)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text("".join(json.dumps(r, default=str) + "\n" for r in rows))
        Path(a.out).with_suffix(".family.json").write_text(json.dumps(fams, indent=0))
    print(table(rows, fams))
    return 0


if __name__ == "__main__":
    sys.exit(main())
