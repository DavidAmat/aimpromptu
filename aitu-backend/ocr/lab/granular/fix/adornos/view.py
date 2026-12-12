"""Zoomed drawings of a línea scene around a box, for the study of invented notas de adorno (3B.4.2). No effect on any shared code.

    PYTHONPATH=. ../.venv/bin/python -m lab.granular.fix.adornos.view --scene <línea scene json> --box x0,y0,x1,y1 --out a.png [--zoom 3]

Colours: adorno heads magenta (thick), other heads green (grupo) / cyan (figura) / yellow (orphan); silencios blue (kind written); alteraciones orange; puntillos red; dropped grey."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import cv2, numpy as np

COL = {"adorno": (255, 0, 255), "grupo": (0, 160, 0), "figura": (200, 160, 0), "orphan": (0, 200, 255)}


def draw(scene: dict, img: np.ndarray, box, zoom: float = 3.0, extra: list | None = None) -> np.ndarray:
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    h, w = img.shape[:2]; x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(w, x1), min(h, y1)
    crop = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img[y0:y1, x0:x1].copy()
    out = cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    P = lambda b: (int((b[0] - x0) * zoom), int((b[1] - y0) * zoom), int((b[2] - x0) * zoom), int((b[3] - y0) * zoom))
    def rect(b, c, t=2, label=None):
        p = P(b); cv2.rectangle(out, p[:2], p[2:], c, t)
        if label: cv2.putText(out, label, (p[0], max(10, p[1] - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, c, 1, cv2.LINE_AA)
    for d in scene.get("dropped", []):
        if d.get("box"): rect(d["box"], (150, 150, 150), 1)
    for s in scene.get("silencios", []): rect(s["box"], (255, 80, 0), 2, f"{s['id']} {s['kind'][:5]} {s['score']:.2f}")
    for a in scene.get("alteraciones", []): rect(a["box"], (0, 128, 255), 2, a["kind"][:4])
    for p in scene.get("puntillos", []): rect(p["box"], (0, 0, 255), 2)
    for hd in scene.get("heads", []):
        rect(hd["box"], COL.get(hd["owner"], (0, 0, 0)), 3 if hd["owner"] == "adorno" else 1, f"{hd['id']} {hd['place']}" + (" s" if hd.get("small") else ""))
    for a in scene.get("adornos", []):
        rect(a["box"], (255, 0, 255), 1, f"{a['id']} {a['kind'][:3]} {a['score']:.2f}")
    for b, c, lab in extra or []: rect(b, c, 2, lab)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--scene", required=True); ap.add_argument("--png", default=""); ap.add_argument("--box", default="")
    ap.add_argument("--around", default="", help="ids of items: the box is these items' boxes grown by --pad px"); ap.add_argument("--pad", type=float, default=150)
    ap.add_argument("--zoom", type=float, default=3.0); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv); sc = json.loads(Path(a.scene).read_text()); img = cv2.imread(a.png or str(Path(a.scene).with_suffix(".png")), 0)
    if a.box: box = [float(v) for v in a.box.split(",")]
    else:
        ids = set(a.around.split(",")); bs = [it["box"] for k in ("heads", "adornos", "silencios", "grupos", "figuras") for it in sc.get(k, []) if it.get("id") in ids]
        box = [min(b[0] for b in bs) - a.pad, min(b[1] for b in bs) - a.pad, max(b[2] for b in bs) + a.pad, max(b[3] for b in bs) + a.pad]
    cv2.imwrite(a.out, draw(sc, img, box, a.zoom)); print(a.out, [round(v) for v in box])


if __name__ == "__main__":
    main()
