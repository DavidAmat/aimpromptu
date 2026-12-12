"""Draws the predictions of the Trinos detector (red: trino letters / box, blue: its wave, magenta: its note, yellow: dropped by the rules, green: the truth) for the eye.

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.otros.view --pred DIR --crops-of val|train [--only-pdfs a,b] [--out DIR] [--what predicted|dropped|truth|errors]   # a contact sheet per kind of item, from a crops prediction
    ... --lineas DIR [--out DIR] --what predicted|dropped                                                                                                              # the same from a lineas run (``measure_lineas``)

Every item is a patch of the image around the sign (the note's head and the line included), with a caption: the id, kind, score, and for crops the verdict of the measure. Written as ``<out>/<what>-NN.png`` sheets of 3 x 6 patches."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M
from ... import tiles as T

SP = 24.0; TXT = cv2.FONT_HERSHEY_SIMPLEX


def patch(img, items, region, zoom=1.0, cap=""):
    """BGR patch of ``img`` inside ``region`` with ``items`` = [(box, colour, thickness)]"""
    H, W = img.shape; x0, y0, x1, y1 = [int(v) for v in region]; x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0: return np.full((40, 200, 3), 255, np.uint8)
    out = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_GRAY2BGR); out = cv2.resize(out, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    for b, col, th in items:
        if b is None: continue
        cv2.rectangle(out, (int((b[0] - x0) * zoom) - 1, int((b[1] - y0) * zoom) - 1), (int((b[2] - x0) * zoom) + 1, int((b[3] - y0) * zoom) + 1), col, th)
    bar = np.full((16, out.shape[1], 3), 255, np.uint8); cv2.putText(bar, cap, (2, 12), TXT, 0.38, (0, 0, 0), 1, cv2.LINE_AA)
    return np.vstack([bar, out])


def region_of(t, W, H):
    bs = [b for b in (t["box"], t.get("wave"), (t.get("note") or {}).get("box")) if b]
    x0 = min(b[0] for b in bs) - 1.5 * SP; x1 = max(b[2] for b in bs) + 1.5 * SP; y0 = min(b[1] for b in bs) - 2 * SP; y1 = max(b[3] for b in bs) + 2.5 * SP
    if (t.get("note") or {}).get("box"): y1 = max(y1, t["note"]["box"][3] + 1.0 * SP)
    return x0, y0, min(x1, x0 + 22 * SP), min(y1, y0 + 12 * SP)


def sheet(patches, cols=3, w=620, rows=6, out="sheet", n_per=None):
    n_per = n_per or cols * rows; files = []
    for s in range(0, max(1, len(patches)), n_per):
        hs = []
        for p in patches[s:s + n_per]:
            f = min(w / p.shape[1], 1.6); q = cv2.resize(p, (int(p.shape[1] * f), int(p.shape[0] * f))); c = np.full((max(q.shape[0], 40), w, 3), 255, np.uint8); c[:q.shape[0], :q.shape[1]] = q; hs.append(c)
        if not hs: continue
        rws = []
        for i in range(0, len(hs), cols):
            r = hs[i:i + cols]; h = max(x.shape[0] for x in r); r = [np.pad(x, ((0, h - x.shape[0]), (3, 3), (0, 0)), constant_values=200) for x in r]
            while len(r) < cols: r.append(np.full((h, w + 6, 3), 255, np.uint8))
            rws.append(np.hstack(r))
        wd = max(x.shape[1] for x in rws); rws = [np.pad(x, ((0, 4), (0, wd - x.shape[1]), (0, 0)), constant_values=120) for x in rws]
        f = f"{out}-{s // n_per + 1:02d}.png"; cv2.imwrite(f, np.vstack(rws)); files.append(f)
    return files


def load_crops(pred_dir: Path, crops: list, what: str):
    """patches of a crops prediction"""
    res = []; r = M.measure_crops(pred_dir, crops, 0.5); verd = {(p["id"], p["pi"]): p for p in r["pred"]}
    for cid in crops:
        sc = K.scene(cid); f = pred_dir / f"{cid}.json"
        if sc is None or not f.is_file(): continue
        d = json.loads(f.read_text()); im = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), cv2.IMREAD_GRAYSCALE); H, W = im.shape
        preds = [p for p in d["trinos"] if p.get("score", 1) >= 0.5]
        if what == "predicted":
            for i, t in enumerate(preds):
                v = verd.get((cid, i), {}).get("verdict", "?"); items = [(t["box"], (0, 0, 255), 2), (t.get("wave"), (255, 0, 0), 2), ((t.get("note") or {}).get("box"), (200, 0, 200), 1)]
                items += [(tt["box"], (0, 170, 0), 1) for tt in sc["trinos"] if tt["box"]]
                res.append((v, patch(im, items, region_of(t, W, H), 1.0, f"{cid[-34:]} {t['kind']} {t['score']:.2f} {v}")))
        elif what == "dropped":
            for dr in d.get("dropped", []):
                items = [(dr["box"], (0, 220, 255), 2)] + [(tt["box"], (0, 170, 0), 1) for tt in sc["trinos"] if tt["box"]]
                res.append(("dropped", patch(im, items, region_of({"box": dr["box"]}, W, H), 1.0, f"{cid[-34:]} {dr['why']} {dr['kind']} {dr['score']:.2f}")))
        elif what in ("truth", "missed"):
            rr = [x for x in r["truth"] if x["id"] == cid]
            for x, t in zip(rr, sc["trinos"]):
                if what == "missed" and x["kind"] == "right": continue
                nb = next((h["box"] for h in t["heads"] if h["box"]), None); b = t["box"] or ([t["x"] - SP, (nb[1] if nb else 100) - 4 * SP, t["x"] + SP, (nb[1] if nb else 100) - SP])
                items = [(t["box"], (0, 170, 0), 2), (nb, (200, 0, 200), 1)] + [(p["box"], (0, 0, 255), 1) for p in preds] + [(p.get("wave"), (255, 0, 0), 1) for p in preds]
                res.append((x["kind"], patch(im, items, region_of({"box": b, "note": {"box": nb}}, W, H), 1.0, f"{cid[-34:]} truth {t['kind']} {x['kind']}")))
    return res


def load_lineas(d: Path, what: str):
    res = []
    for f in sorted(d.glob("*.json")):
        j = json.loads(f.read_text()); png = f.with_suffix(".png")
        if not png.is_file(): continue
        im = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE); H, W = im.shape
        if what == "predicted":
            for t in j["trinos"]:
                if t["score"] < 0.5: continue
                items = [(t["box"], (0, 0, 255), 2), (t.get("wave"), (255, 0, 0), 2), ((t.get("note") or {}).get("box"), (200, 0, 200), 1)]
                res.append(("p", patch(im, items, region_of(t, W, H), 1.0, f"{f.stem[-34:]} {t['kind']} {t['score']:.2f}")))
        else:
            for dr in j.get("dropped", []):
                res.append(("d", patch(im, [(dr["box"], (0, 220, 255), 2)], region_of({"box": dr["box"]}, W, H), 1.0, f"{f.stem[-34:]} {dr['why']} {dr['kind']} {dr['score']:.2f}")))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", default=""); ap.add_argument("--lineas", default=""); ap.add_argument("--crops-of", default="val"); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--out", default=""); ap.add_argument("--what", default="predicted", choices=("predicted", "dropped", "truth", "missed"))
    ap.add_argument("--read-test-once", action="store_true"); a = ap.parse_args(argv)
    if a.crops_of == "test" and not a.read_test_once: print("refused: granular test is read once, by the orchestrator", file=sys.stderr); return 2
    only = {x for x in a.only_pdfs.split(",") if x}; out = Path(a.out or ((a.lineas or a.pred) + "/sheets")); out.mkdir(parents=True, exist_ok=True)
    if a.lineas: items = load_lineas(Path(a.lineas), a.what)
    else: items = load_crops(Path(a.pred), [c for c in K.crops_of(a.crops_of) if not only or c.split("__p0")[0] in only], a.what)
    files = sheet([p for _, p in items], out=str(out / a.what)); print(len(items), "items,", len(files), "sheets in", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
