"""A guard on the LLM checker's ``place`` corrections (3B.4.5, family E): the checker may move a head only where the ink leaves its place in doubt.

The user's example of family E (pasajes val, chopin ballades p0021 l1 c5) is a head the reader read right (C3, in the middle of the bass staff on a sharp print) that the checker moved to E3. A place is **sure**
when the head's centre stands on the staff lines' lattice without doubt:

- inside the five lines (``geo`` within -0.5 .. 8.5): the place measured on the staff lines (``trace.geo_place``) is within ``SURE_D`` of the scene's place;
- beyond them, an even place (on a ledger line) through whose middle the ink shows a ledger line on both sides (``parity.line_through``) and whose ink place (``Ink.place_in``) is within ``SURE_D``.

A ``place`` correction of a sure head is refused; every other correction passes. Pure post hoc: the checker's answers in, the kept and the refused corrections out (the checker's code is not changed).

    from lab.granular.fix.place.guard import guard
    kept, refused = guard(corrections, ids, boxes, linea_scene, img)

CLI (counts on a set of stored answers; nothing written but ``--out``):

    PYTHONPATH=ocr:src .venv/bin/python -m lab.granular.fix.place.guard --answers <checker/answers/<set>/<run>> --inputs <checker/inputs/<set>/v2> --boxes <reader dir> --scene-root <root> --split val --out <json>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from . import parity as PA
from .trace import geo_place

SURE_D = 0.3  # half spaces: a centre this near its place is no doubt (the parity step's D_MIN: the same measure of "near")


def head_of(label: str, ids: dict, boxes: dict) -> dict | None:
    """the reader's box head of a checker label (``h6`` -> ids.json -> line, pentagrama, unit, head -> boxes.json)"""
    i = ids.get(label)
    if i is None:
        return None
    for h in boxes.get("heads", []):
        if h["line"] == i["line"] and h["part"] == i["pentagrama"] and h["unit"] == i["unit"] and h["head"] == i["head"]:
            return h
    return None


def sureness(head: dict, scene: dict, img) -> dict:
    """{"sure": bool, "where": "inside"|"ledger", "geo", "p0", "line"} of a línea scene head"""
    from ...det.figuras import ink as I
    from ...scene.ledger_posthoc import staffs_of

    st = {s["index"]: s for s in scene["staffs"]}.get(head.get("pentagrama"))
    pl = head.get("place")
    if st is None or pl is None:
        return {"sure": False, "where": None}
    b = head["box"]
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    g = geo_place(st, cx, cy)
    if -0.5 <= g <= 8.5:
        return {"sure": abs(g - pl) <= SURE_D, "where": "inside", "geo": round(g, 2)}
    if pl % 2 != 0 or img is None:
        return {"sure": False, "where": "ledger", "geo": round(g, 2)}
    ic = I.Ink(img, staffs_of(scene, img.shape[1]))
    si = head["pentagrama"]
    ln = ic.lines_at(si, cx)
    sp = (ln[4] - ln[0]) / 4
    on, r, raw = PA.line_through(ic, b, sp, PA.DEFAULTS)
    p0 = float(ic.place_in(si, ic.chain(si, cx, cy, 0.5 * (b[2] - b[0])), cx, cy))
    return {"sure": bool(on and abs(p0 - pl) <= SURE_D), "where": "ledger", "geo": round(g, 2), "p0": round(p0, 2), "line": bool(on)}


def guard(corrections: list[dict], ids: dict, boxes: dict, scene: dict, img=None) -> tuple[list[dict], list[dict]]:
    """(kept, refused): a ``place`` correction of a head whose scene place is sure is refused (with ``why``)"""
    sh = {h["id"]: h for h in scene.get("heads", [])}
    kept, refused = [], []
    for c in corrections:
        if c.get("op") != "place":
            kept.append(c)
            continue
        bh = head_of(c.get("head"), ids, boxes)
        h = sh.get(bh["id"]) if bh else None
        if h is None:
            kept.append(c)
            continue
        s = sureness(h, scene, img)
        if s["sure"]:
            refused.append({**c, "why_refused": f"sure place {h['place']} ({s})", "scene_head": h["id"], "read": bh.get("name")})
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
        cs = [c for c in (d.get("answer") or {}).get("corrections", []) if c.get("op") == "place"]
        if not cs:
            continue
        crop = d["crop"]
        ids = json.loads((Path(a.inputs) / crop / "ids.json").read_text())
        boxes = json.loads((Path(a.boxes) / f"{crop}.boxes.json").read_text())
        e = idx[crop]
        lp = root / f"lineas-{a.split}" / f"{e['linea']}.json"
        scene = json.loads(lp.read_text())
        img = cv2.imread(str(lp.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        kept, refused = guard(cs, ids, boxes, scene, img)
        for c in kept:
            rows.append({"crop": crop, "head": c["head"], "to": c.get("to"), "kept": True})
        for c in refused:
            rows.append({"crop": crop, "head": c["head"], "to": c.get("to"), "kept": False, "read": c["read"], "why": c["why_refused"]})
    Path(a.out).write_text(json.dumps(rows, indent=1))
    print(f"{len(rows)} place corrections, {sum(not r['kept'] for r in rows)} refused")
    for r in rows:
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
