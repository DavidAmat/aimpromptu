"""Draw the cases of the family (``family.py``) zoomed on the línea: one PNG per case, the head(s) of the reading outlined in red.

    PYTHONPATH=. ../.venv/bin/python -m lab.granular.fix.adornos.cases --readings <dir with .ann + .boxes.json> --scene-root <root> --split val --kind _extra --out <dir>"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import cv2
from . import family as FA, view as V


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--readings", required=True); ap.add_argument("--scene-root", required=True); ap.add_argument("--split", required=True)
    ap.add_argument("--kind", default="_extra"); ap.add_argument("--out", required=True); ap.add_argument("--pad", type=float, default=110); ap.add_argument("--zoom", type=float, default=2.5)
    a = ap.parse_args(argv); rd = Path(a.readings); root = Path(a.scene_root); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    idx = json.loads((root / f"index-{a.split}.json").read_text())["crops"]; r = FA.run(rd)
    for crop, cnt in r["per_crop"].items():
        for k, case in enumerate(cnt.get(a.kind, [])):
            line, staff = case[0], case[1]
            if line is None: continue
            bx = json.loads((rd / f"{crop}.boxes.json").read_text()); e = idx[crop]; dx, dy = e["shift"]
            hs = [h for h in bx["heads"] if h["line"] == line - 1 and h["part"] == staff] or [h for h in bx["heads"] if h["line"] == line - 1]
            if not hs: print("no box", crop, case); continue
            bs = [[h["box"][0] + dx, h["box"][1] + dy, h["box"][2] + dx, h["box"][3] + dy] for h in hs]
            box = [min(b[0] for b in bs) - a.pad, min(b[1] for b in bs) - a.pad, max(b[2] for b in bs) + a.pad, max(b[3] for b in bs) + a.pad]
            lp = root / f"lineas-{a.split}" / f"{e['linea']}.json"; sc = json.loads(lp.read_text()); img = cv2.imread(str(lp.with_suffix(".png")), 0)
            pic = V.draw(sc, img, box, a.zoom, extra=[(b, (0, 0, 255), "READ") for b in bs])
            f = out / f"{crop}__{a.kind.strip('_')}{k}.png"; cv2.imwrite(str(f), pic); print(f, case)


if __name__ == "__main__":
    main()
