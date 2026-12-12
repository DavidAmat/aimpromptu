"""Harvests rests of the synthetic set ``set-e01-damaged`` as extra glyphs for the KINDS the real data has too few of (fusa-o-mas-corta: 10 real glyphs).

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.silencios.synth [--max 400]

The set marks ``rest`` objects with a box and no kind. Kind by height (staff spaces; measured on the set: block 0.5-0.6, corchea 1.7-1.8, negra 2.7-2.9,
semicorchea 3.0, fusa and shorter 3.5 to 4.5): only the tall ones (>= 3.5) are taken, as ``fusa-o-mas-corta``. The staff lines that cross the box are taken out
(a row of the box that is ink over 80 % of its width is a line; it is filled from the rows above and below). Output: ``cache/synth-glyphs.pkl``."""
import argparse, glob, json, pickle, random
from pathlib import Path
import cv2, numpy as np

S = Path("/mnt/ssd2/aimpromptu/ocr/synth/set-e01-damaged")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/silencios/cache/synth-glyphs.pkl")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--max", type=int, default=400); a = ap.parse_args()
    R = random.Random(0); files = sorted(glob.glob(str(S / "labels" / "*.json"))); R.shuffle(files)
    out = []
    for f in files:
        if len(out) >= a.max:
            break
        d = json.load(open(f)); sp = d["px_per_space"]
        for o in d["objects"]:
            if o["cls"] != "rest" or o.get("clipped") or o.get("small"):
                continue
            b = o["box"]; h = (b[3] - b[1]) / sp
            if not (3.5 <= h <= 4.5):
                continue
            im = cv2.imread(str(S / "images" / (Path(f).stem + ".png")), 0)
            x0, y0, x1, y1 = int(b[0]) - 1, int(b[1]) - 1, int(b[2]) + 2, int(b[3]) + 2
            if x0 < 0 or y0 < 0 or x1 > im.shape[1] or y1 > im.shape[0]:
                continue
            sub = im[y0:y1, x0:x1]; ink = sub < 140
            cov = ink.mean(1); line = cov > 0.8
            # a thick glyph row (a head) could also be > 0.8: lines are the runs of <= 8 rows
            i = 0; clean = ink.copy()
            while i < len(line):
                if line[i]:
                    j = i
                    while j < len(line) and line[j]: j += 1
                    if j - i <= 9 and i > 0 and j < len(line):
                        clean[i:j] = (ink[i - 1] & ink[j])[None, :]
                    i = j
                else:
                    i += 1
            k, lb, st, _ = cv2.connectedComponentsWithStats(clean.astype(np.uint8), connectivity=8)
            keep = [q for q in range(1, k) if st[q][4] >= 12]
            if not keep:
                continue
            m = np.isin(lb, keep); ys, xs = np.nonzero(m)
            if (xs.max() + 1 - xs.min()) < 0.5 * sub.shape[1] or (ys.max() + 1 - ys.min()) < 0.8 * sub.shape[0]:
                continue
            ys0, ys1, xs0, xs1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            fill = m[ys0:ys1, xs0:xs1].mean(); ratio = (xs1 - xs0) / (ys1 - ys0)
            if fill > 0.4 or ratio > 0.5:  # the tall negra of some fonts is thicker and wider than a fusa
                continue
            # thin stubs of the lines (rows with ink only at the left or the right edge) are cut: columns that hold ink in less than 3 rows go
            # place on its staff
            best = None
            for st_ in d["staves"]:
                t, bt = st_["lines"][0], st_["lines"][4]
                dd = abs((b[1] + b[3]) / 2 - (t + bt) / 2)
                if best is None or dd < best[0]: best = (dd, t, bt)
            _, t, bt = best; spx = (bt - t) / 4.0
            mm = cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
            out.append({"kind": 4, "img": sub[ys0:ys1, xs0:xs1].copy(), "mask": mm[ys0:ys1, xs0:xs1], "ink": m[ys0:ys1, xs0:xs1], "y_top": (y0 + ys0 - t) / spx, "y_bot": (y0 + ys1 - t) / spx,
                        "h_staff": 4.0, "cid": "synth:" + Path(f).stem, "box": [x0 + xs0, y0 + ys0, x0 + xs1, y0 + ys1], "bg": 255})
    pickle.dump(out, open(OUT, "wb"), protocol=4)
    print(len(out), "synthetic glyphs")
    cells = []
    for g in out[:40:1]:
        c = np.full((110, 60), 255, np.uint8); im = g["img"].copy(); im[~g["mask"]] = 255; h, w = im.shape; c[:min(110, h), :min(60, w)] = im[:110, :60]; cells.append(cv2.copyMakeBorder(c, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=150))
    cv2.imwrite("/tmp/claude-1000/s/796294181824/scratchpad/synth.png", np.vstack([np.hstack(cells[i:i + 20]) for i in range(0, len(cells) - 19, 20)]))


if __name__ == "__main__":
    main()
