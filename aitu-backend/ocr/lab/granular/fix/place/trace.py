"""Trace every wrong-place row of a set of readings to its step (3B.4.5, family E: a head at a wrong place).

A *place pair*: a truth head with no partner and a critical extra read head in the aligned read column, the same pentagrama
(paired one to one, nearest place first). A *pentagrama pair*: the same, but the extra head stands in another pentagrama.
For each pair: the scene head behind the read head (the reading's ``boxes.json``), its scene place, the clef in force on both
sides, the place measured on the staff lines alone (``geo``: the head's centre against the five lines, extrapolated with the
spacing outside them) and the cause:

- ``checker``: the reading's place is not the scene's (the LLM checker changed it: final readings);
- ``clave``: the scene's place is the truth's place, the clef in force differs;
- ``scene-staff``: the scene's place is wrong for a head on or inside the five lines (``geo`` within -1..9);
- ``scene-ledger``: the scene's place is wrong for a head beyond the lines (ledger lines);
- ``pentagrama``: the head went to another pentagrama;
- ``no-box``: the read head has no scene head (a checker add, an estimated box).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 26-27 .venv/bin/python -m lab.granular.fix.place.trace \\
        --readings <dir of .ann [+ .boxes.json]> [--boxes <dir>] --split val --scene-root <root> --name <name>

Out: ``/mnt/ssd2/aimpromptu/ocr/granular/fix/place/trace/<name>/rows.csv`` and ``summary.json``.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from aitu_ocr.annotation import parse
from aitu_ocr.annotation.places import BOTTOM_LINE, placed_heads
from aitu_ocr.annotation.model import LETTERS
from aitu_ocr.metrics import compare

ANN = Path(__file__).resolve().parents[4] / "dataset" / "samples" / "ann"
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/place/trace")
NAME_RE = re.compile(r"([A-G])(-?\d+)")


def _step(text: str) -> int | None:
    m = NAME_RE.search(text)
    return None if m is None else int(m.group(2)) * 7 + LETTERS.index(m.group(1))


def _clef_at(ann, col: int, staff: str) -> str | None:
    for p in placed_heads(ann):
        if p.column == col and p.staff == staff:
            return p.clef
    clefs = {s.name: s.clef for s in ann.staves}
    return clefs.get(staff)


def _clefs_by_col(ann) -> dict:
    """(column, staff) -> clef in force, for every column and every pentagrama of the context."""
    from aitu_ocr.annotation.model import Column

    clefs = {s.name: s.clef for s in ann.staves}
    out, ci = {}, -1
    for line in ann.lines:
        if not isinstance(line, Column):
            if line.kind == "clef" and line.staff is not None and line.value is not None:
                clefs[line.staff] = line.value
            continue
        ci += 1
        for s, c in clefs.items():
            out[(ci, s)] = c
    return out


def _bottom(clef: str) -> int:
    letter, octave = BOTTOM_LINE[clef]
    return octave * 7 + LETTERS.index(letter)


def geo_place(staff: dict, cx: float, cy: float) -> float:
    """The place of a point measured on the staff lines alone (linear between the five lines, the spacing outside them)."""
    rows = staff["lines"]
    xs = [r[0] for r in rows]
    k = min(range(len(xs)), key=lambda i: abs(xs[i] - cx))
    # linear between the two samples around cx
    if cx <= xs[0] or len(xs) == 1:
        ln = rows[0][1:]
    elif cx >= xs[-1]:
        ln = rows[-1][1:]
    else:
        j = max(i for i in range(len(xs)) if xs[i] <= cx)
        a, b = rows[j], rows[min(j + 1, len(rows) - 1)]
        t = 0.0 if b[0] == a[0] else (cx - a[0]) / (b[0] - a[0])
        ln = [a[i] + t * (b[i] - a[i]) for i in range(1, 6)]
    sp = (ln[4] - ln[0]) / 4.0
    if cy < ln[0]:
        return 8 + 2 * (ln[0] - cy) / sp
    if cy > ln[4]:
        return -2 * (cy - ln[4]) / sp
    for i in range(4):
        if ln[i] <= cy <= ln[i + 1]:
            f = (cy - ln[i]) / max(ln[i + 1] - ln[i], 1e-6)
            return 8 - 2 * (i + f)
    return float("nan")


class Scenes:
    def __init__(self, root: Path, split: str):
        self.root, self.split = Path(root), split
        self.index = json.loads((self.root / f"index-{split}.json").read_text())["crops"]
        self._cache: dict = {}

    def linea(self, crop: str):
        e = self.index.get(crop)
        if e is None:
            return None, None
        name = e["linea"]
        if name not in self._cache:
            p = self.root / f"lineas-{self.split}" / f"{name}.json"
            self._cache[name] = json.loads(p.read_text()) if p.exists() else None
        return self._cache[name], e


def _box_heads(boxes: dict) -> dict:
    out = defaultdict(list)
    for h in boxes.get("heads", []):
        out[(h["line"], h["part"])].append(h)
    return out


def _find_box(bh: dict, ref) -> dict | None:
    """The boxes.json head of a read HeadRef (source line 1-based -> boxes line 0-based; then by name, then by unit/head)."""
    name = NAME_RE.search(ref.text)
    nm = name.group(0) if name else None
    for dl in (1, 0, 2):
        cands = bh.get(((ref.line or 0) - dl, ref.staff), [])
        same = [h for h in cands if h.get("name") == nm]
        if len(same) == 1:
            return same[0]
        if len(same) > 1:
            byu = [h for h in same if h.get("unit") == ref.unit]
            return (byu or same)[0]
    return None


def trace_crop(crop: str, reading: str, boxes: dict | None, scenes: Scenes | None, truth_dir: Path = ANN) -> list[dict]:
    truth = parse((truth_dir / f"{crop}.ann").read_text())
    read = parse(reading)
    c = compare(truth, read)
    pairs = dict(c.pairs)
    tclef, rclef = _clefs_by_col(c.truth), _clefs_by_col(c.read)
    missing = [h.truth for h in c.heads if h.partner is None and h.shift is None]
    extra = list(c.extra_heads_critical)
    used = set()
    rows = []
    linea, entry = (scenes.linea(crop) if scenes else (None, None))
    shead = {h["id"]: h for h in linea["heads"]} if linea else {}
    staffs = {s["index"]: s for s in linea["staffs"]} if linea else {}
    bh = _box_heads(boxes) if boxes else {}
    moved = {m["head"]: m for m in (linea or {}).get("params", {}).get("ledger", []) or []}
    # one to one: same staff first, nearest step
    cand = []
    for i, m in enumerate(missing):
        rc = pairs.get(m.column)
        if rc is None:
            continue
        ms = _step(m.text)
        for j, e in enumerate(extra):
            if e.column != rc:
                continue
            es = _step(e.text)
            d = abs(ms - es) if ms is not None and es is not None else 99
            cand.append((0 if e.staff == m.staff else 1, d, i, j))
    cand.sort()
    done_m = set()
    for same, d, i, j in cand:
        if i in done_m or j in used:
            continue
        done_m.add(i)
        used.add(j)
        m, e = missing[i], extra[j]
        tu = c.truth.columns[m.column].parts[m.staff][m.unit]
        ru = c.read.columns[e.column].parts[e.staff][e.unit]
        row = {"crop": crop, "kind": "place" if same == 0 else "pentagrama", "staff": m.staff, "read_staff": e.staff, "truth": m.text, "read": e.text,
               "dstep": (_step(e.text) - _step(m.text)) if same == 0 else "", "fig_same": int(tu.figure == ru.figure), "small": int(bool(tu.size)),
               "t_clef": tclef.get((m.column, m.staff)), "r_clef": rclef.get((e.column, e.staff)), "truth_line": m.line, "read_line": e.line}
        b = _find_box(bh, e) if bh else None
        sh = shead.get(b["id"]) if b else None
        row.update({"head": b["id"] if b else "", "est": int(bool(b and b.get("est")))})
        if sh is not None:
            cx, cy = (sh["box"][0] + sh["box"][2]) / 2, (sh["box"][1] + sh["box"][3]) / 2
            st = staffs.get(sh["pentagrama"])
            gp = geo_place(st, cx, cy) if st else float("nan")
            row.update({"pent": sh["pentagrama"], "s_place": sh["place"], "geo": round(gp, 2), "h_small": int(sh["small"]), "owner": sh["owner"],
                        "ledger_moved": int(b["id"] in moved), "box": [round(v) for v in sh["box"]], "linea": entry["linea"]})
            rc = row["r_clef"]
            r_place = _step(e.text) - _bottom(rc) if rc in BOTTOM_LINE else None
            t_place_rclef = _step(m.text) - _bottom(rc) if rc in BOTTOM_LINE else None
            row.update({"r_place": r_place, "t_place": t_place_rclef})
        row["cause"] = cause(row)
        rows.append(row)
    return rows


def cause(r: dict) -> str:
    if r["kind"] == "pentagrama":
        return "pentagrama"
    if r.get("s_place") is None:
        return "no-box"
    if r.get("r_place") is not None and r["r_place"] != r["s_place"]:
        return "checker"
    if r["t_clef"] != r["r_clef"]:
        return "clave"
    g = r.get("geo")
    return "scene-staff" if g is not None and -1.0 <= g <= 9.0 else "scene-ledger"


def run(readings: Path, boxes_dir: Path | None, split: str, scene_root: Path, name: str, crops=None) -> dict:
    scenes = Scenes(scene_root, split)
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    files = sorted(readings.glob("*.ann"))
    for f in files:
        crop = f.stem
        if crops and crop not in crops:
            continue
        if not (ANN / f"{crop}.ann").exists():
            continue
        bp = (boxes_dir or readings) / f"{crop}.boxes.json"
        boxes = json.loads(bp.read_text()) if bp.exists() else None
        rows += trace_crop(crop, f.read_text(), boxes, scenes)
    keys = ["crop", "kind", "cause", "staff", "read_staff", "truth", "read", "dstep", "fig_same", "small", "t_clef", "r_clef", "head", "est", "pent", "s_place",
            "t_place", "r_place", "geo", "h_small", "owner", "ledger_moved", "box", "linea", "truth_line", "read_line"]
    with open(out / "rows.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    summ = {"readings": str(readings), "split": split, "scene_root": str(scene_root), "crops": len(files), "pairs": len(rows),
            "by_cause": dict(Counter(r["cause"] for r in rows)), "crops_by_cause": {k: len({r["crop"] for r in rows if r["cause"] == k}) for k in {r["cause"] for r in rows}},
            "fig_same": sum(r["fig_same"] for r in rows)}
    (out / "summary.json").write_text(json.dumps(summ, indent=1))
    return summ


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--readings", required=True)
    ap.add_argument("--boxes")
    ap.add_argument("--split", required=True)
    ap.add_argument("--scene-root", required=True)
    ap.add_argument("--name", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(run(Path(a.readings), Path(a.boxes) if a.boxes else None, a.split, Path(a.scene_root), a.name), indent=1))


if __name__ == "__main__":
    main()
