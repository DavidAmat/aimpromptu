"""Trace every critical sign and puntillo row of a set of readings to its cause (Phase 3B.4.13).

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 22-25 .venv/bin/python -m lab.granular.fix.signs.trace --set gval [--readings DIR --scenes ROOT] [--out FILE]

For each critical ``head:sign`` / ``head:puntillos`` row of ``reader.measure.diff_rows`` (truth against the reading):
- ``cause`` / ``why`` of ``reader.causes.Causes`` against the perfect scene (gval / gtrain crops with a match record; pdev has none: ``-``);
- ``sub``: a sub-cause from the línea scene around the read head (the items of the scene, never the truth's boxes):
  signs: ``missed:none-near`` (no alteración of the scene at the head's left and height), ``missed:dropped`` (one in ``dropped``), ``missed:to-other`` (one is near but the reader
  gave it to another head or left it alone), ``extra:<why>`` (the alteración that gave it: ``other-head-in-truth`` when the truth has that sign on another head of the column,
  ``ornament`` when a trino is near, else ``not-in-truth``), ``kind`` (both have a sign, kinds differ);
  puntillos: ``missed:none-near``, ``missed:dropped``, ``missed:to-other``, ``extra:<why>`` (``other-unit-in-truth``: the truth has the dot on another unit of the column;
  ``not-in-truth``), ``order`` (1 against 2).
Writes a JSON list (one dict a row) and prints the counts. The truth is read only to compare (as every measure); nothing is written beside the shared data.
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
from ...full import sets as full_sets
from ...reader import measure as RM
from ...reader import perfect as P
from ...reader.causes import Causes

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/signs/trace")
SP = 24.0
KINDS = ("head:sign", "head:puntillos")
SIGN_WIN = (-0.6, 5.0)  # gap from a sign's right edge to the head's left edge, spaces (wider than the reader's window: we look for what is near)
SIGN_DY = 1.5
DOT_WIN = (-0.5, 3.5)  # dot centre right of the head's right edge
DOT_DY = 1.0
SIGN_OF = {"sostenido": "#", "bemol": "b", "becuadro": "n", "doble-sostenido": "x", "doble-bemol": "bb"}


def _c(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _sign(text: str) -> str:
    t = text.lstrip("~=")
    for s in ("bb", "#", "b", "n", "x"):
        if t.startswith(s) and len(t) > len(s) and t[len(s)].isalpha() and t[len(s)].upper() in "ABCDEFG":
            return s
    return ""


def _unit_of(ann, ref):
    return ann.columns[ref.column].parts[ref.staff][ref.unit]


def _box_of(boxes, line0, part, unit, head):
    for e in boxes.get("heads", []):
        if e["line"] == line0 and e["part"] == part and e["unit"] == unit and e["head"] == head:
            return e
    return None


def _near_signs(lin, hbox_l, pent, wide=1.0):
    out = []
    hcx, hcy = _c(hbox_l)
    for a in lin.get("alteraciones") or []:
        b = a["box"]
        if a.get("pentagrama") != pent:
            continue
        gap = hbox_l[0] - b[2]
        cy = _c(b)[1] + (0.55 * SP if a.get("kind") in ("bemol", "doble-bemol") else 0)
        if SIGN_WIN[0] * SP <= gap <= SIGN_WIN[1] * SP * wide and abs(cy - hcy) <= SIGN_DY * SP:
            out.append({"id": a.get("id"), "kind": a.get("kind"), "head": a.get("head"), "gap": round(gap / SP, 2), "dy": round((cy - hcy) / SP, 2), "score": a.get("score"),
                        "small": a.get("small"), "parens": a.get("parens"), "box": b})
    return out


def _near_dots(lin, hbox_l, pent):
    out = []
    hcy = _c(hbox_l)[1]
    for p in lin.get("puntillos") or []:
        b = p["box"]
        cx, cy = _c(b)
        dx = cx - hbox_l[2]
        if DOT_WIN[0] * SP <= dx <= DOT_WIN[1] * SP and abs(cy - hcy) <= DOT_DY * SP:
            out.append({"head": p.get("head"), "of": p.get("of"), "order": p.get("order"), "pent": p.get("pentagrama"), "dx": round(dx / SP, 2), "dy": round((cy - hcy) / SP, 2),
                        "score": p.get("score"), "box": b})
    return out


def _near_dropped(lin, hbox_l, what):
    out = []
    hcx, hcy = _c(hbox_l)
    for d in lin.get("dropped") or []:
        det = str(d.get("detector", "")) + " " + str(d.get("item", ""))[:40]
        b = d.get("box")
        if not b or what not in det.lower():
            continue
        cx, cy = _c(b)
        if what == "alter":
            ok = -1.0 * SP <= hbox_l[0] - b[2] <= 5 * SP and abs(cy - hcy) <= 1.5 * SP
        else:
            ok = -0.5 * SP <= cx - hbox_l[2] <= 3.5 * SP and abs(cy - hcy) <= 1.0 * SP
        if ok:
            out.append({"detector": d.get("detector"), "why": d.get("why"), "box": b})
    return out


def _trino_near(lin, hbox_l):
    hcx, hcy = _c(hbox_l)
    for t in lin.get("trinos") or []:
        b = t.get("box")
        if b and abs(_c(b)[0] - hcx) < 3 * SP:
            return True
    return False


def trace_crop(set_name: str, crop: str, readings: Path, scenes: Path) -> list[dict]:
    split = SCENE_SPLIT[set_name]
    truth_text = (full_sets.ANN / f"{crop}.ann").read_text()
    rp = readings / f"{crop}.ann"
    if not rp.is_file():
        return []
    reading = rp.read_text()
    c = compare(truth_text, reading)
    rows = [r for r in RM.diff_rows(c, crop, None) if r["severity"] == CRITICAL and r["kind"] in KINDS]
    if not rows:
        return []
    boxes = json.loads((readings / f"{crop}.boxes.json").read_text()) if (readings / f"{crop}.boxes.json").is_file() else {}
    ri = RM.real_inputs(crop, split, scenes)
    lin, (dx, dy) = ri["linea"], ri["shift"]
    causes = None
    try:
        P.allowed(crop)
        perf = json.loads((P.OUT / f"{crop}.scene.json").read_text()) if (P.OUT / f"{crop}.scene.json").is_file() else P.perfect_scene(crop)
        lb = lin["bars"]
        causes = Causes(ri["crop_scene"], perf, boxes, lambda i: (lb[i]["x"] - dx) if i is not None and 0 <= i < len(lb) else None)
    except (PermissionError, FileNotFoundError):
        causes = None
    heads_by_line = {}
    for h in c.heads:
        if h.read is not None:
            heads_by_line.setdefault((h.truth.line, h.truth.staff, h.truth.place), h)
    out = []
    used = set()
    for r in rows:
        key = (r["truth_line"], r["_t_staff"], r["_t_place"])
        h = heads_by_line.get(key)
        rec = {"set": set_name, "crop": crop, "kind": r["kind"], "detail": r["detail"], "truth_line": r["truth_line"], "read_line": r["read_line"], "staff": r["_t_staff"]}
        if causes is not None:
            rec["cause"], rec["why"] = causes.of(r)
        else:
            rec["cause"], rec["why"] = "-", "no perfect scene"
        if h is None or h.read is None:
            rec["sub"] = "unknown:no-partner"
            out.append(rec)
            continue
        tu, ru = _unit_of(c.truth, h.truth), _unit_of(c.read, h.read)
        e = _box_of(boxes, h.read.line - 1, h.read.staff, h.read.unit, h.read.head)
        if e is None:
            rec["sub"] = "unknown:no-box"
            out.append(rec)
            continue
        hb = e["box"]
        hbl = [hb[0] + dx, hb[1] + dy, hb[2] + dx, hb[3] + dy]
        sh = next((x for x in lin["heads"] if x["id"] == e.get("id")), None)
        pent = sh["pentagrama"] if sh else None
        rec.update({"head_id": e.get("id"), "box_crop": hb, "box_linea": [round(v, 1) for v in hbl], "pent": pent, "small": sh.get("small") if sh else None,
                    "owner": sh.get("owner") if sh else None, "linea": lin["image"]["id"], "shift": [dx, dy]})
        if r["kind"] == "head:sign":
            ts, rs = _sign(h.truth.text), _sign(h.read.text)
            near = _near_signs(lin, hbl, pent)
            rec["near"] = near
            rec["t_sign"], rec["r_sign"] = ts, rs
            if ts and not rs:
                if not near:
                    drop = _near_dropped(lin, hbl, "alter")
                    wide = _near_signs(lin, hbl, pent, wide=2.0)
                    rec["sub"] = "missed:dropped" if drop else ("missed:far" if wide else "missed:none-near")
                    rec["dropped"] = drop
                    rec["wide"] = wide
                else:
                    rec["sub"] = "missed:to-other" if any(SIGN_OF.get(a["kind"]) == ts for a in near) else "missed:near-other-kind"
            elif rs and not ts:
                # which truth head of the same column carries this sign?
                col = c.truth.columns[h.truth.column]
                other = [hh for u in col.parts.get(h.truth.staff, []) for hh in u.heads if hh.sign == rs]
                if other:
                    rec["sub"] = "extra:other-head-in-truth"
                elif _trino_near(lin, hbl):
                    rec["sub"] = "extra:ornament"
                else:
                    rec["sub"] = "extra:not-in-truth"
            else:
                rec["sub"] = "kind"
        else:
            td, rd = tu.dots, ru.dots
            near = _near_dots(lin, hbl, pent)
            rec["near"] = near
            rec["t_dots"], rec["r_dots"] = td, rd
            if td > rd:
                if rd == 0 and not near:
                    drop = _near_dropped(lin, hbl, "punt")
                    rec["sub"] = "missed:dropped" if drop else "missed:none-near"
                    rec["dropped"] = drop
                elif rd == 0:
                    rec["sub"] = "missed:to-other"
                else:
                    rec["sub"] = "order:fewer"
            else:
                col = c.truth.columns[h.truth.column]
                other = [u for u in col.parts.get(h.truth.staff, []) if u.dots >= rd and u is not tu]
                if td == 0:
                    rec["sub"] = "extra:other-unit-in-truth" if other else "extra:not-in-truth"
                else:
                    rec["sub"] = "order:more"
            rec["t_unit"] = f"{tu.figure}{'.' * tu.dots} n={len(tu.heads)}"
            rec["r_unit"] = f"{ru.figure}{'.' * ru.dots} n={len(ru.heads)}"
        out.append(rec)
    return out


def run(set_name: str, readings: Path | None = None, scenes: Path | None = None, out: Path | None = None) -> list[dict]:
    readings = Path(readings or S7 / set_name / "reader")
    scenes = Path(scenes or S7 / set_name / "scenes")
    rows = []
    for crop in crops_of(set_name):
        rows += trace_crop(set_name, crop, readings, scenes)
    out = Path(out or OUT / f"{set_name}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=1, default=str))
    return rows


def summary(rows: list[dict]) -> str:
    L = []
    for kind in KINDS:
        rk = [r for r in rows if r["kind"] == kind]
        L.append(f"{kind}: {len(rk)} rows, {len({r['crop'] for r in rk})} crops")
        for (sub, cause), n in Counter((r.get("sub"), r.get("cause")) for r in rk).most_common():
            L.append(f"  {sub:32s} {cause:12s} {n}")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--readings", default=None)
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    rows = run(a.set_name, a.readings, a.scenes, a.out)
    print(summary(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
