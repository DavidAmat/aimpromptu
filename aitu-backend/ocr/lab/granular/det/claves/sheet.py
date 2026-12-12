"""The contact sheet of the val results: the errors first (tiles and whole crops, cut around the error), then 16 random right tiles; boxes drawn (red = clave, green = armadura and its signs,
blue = what the rules took out, yellow thin = the truth, light blue thin = alteraciones of notes). About 1600 px wide.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.claves.sheet --run r1 [--thr 0.4] [--out /mnt/ssd2/aimpromptu/ocr/granular/det/claves/sheet-val.png]"""
from __future__ import annotations
import argparse, json, random
from pathlib import Path
import cv2, numpy as np
from . import known as K, view as V
from ... import tiles as T

OUT = K.G / "det" / "claves"


def cell(img, title, h=250, wmax=300):
    f = min(h / img.shape[0], wmax / img.shape[1], 2.0); c = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    pad = np.full((h + 18, wmax + 4, 3), 255, np.uint8); pad[18:18 + c.shape[0], 2:2 + c.shape[1]] = c
    cv2.putText(pad, title[:46], (2, 12), 0, 0.38, (0, 0, 0), 1); cv2.rectangle(pad, (0, 0), (wmax + 3, h + 17), (160, 160, 160), 1)
    return pad


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--run", required=True); ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--out", default=str(OUT / "sheet-val.png"))
    ap.add_argument("--n-right", type=int, default=16); ap.add_argument("--max-errors", type=int, default=60); ap.add_argument("--split", default="val"); a = ap.parse_args(argv)
    base = OUT / a.run.replace(",", "+"); rows = []; cells = []
    rd = lambda p: json.load(open(p)) if p.is_file() else None
    samples = {s["id"]: s for lst in K.samples_by_crop().values() for s in lst if s["split"] == a.split}
    seen = set()
    for name in ("tiles", "crops"):
        ep = base / f"measure-{a.split}" / f"errors-{name}.jsonl"
        if not ep.is_file(): continue
        for l in open(ep):
            e = json.loads(l)
            if e["kind"].startswith("rule:") or (e["id"], e["kind"].split(":")[0], name) in seen: continue
            seen.add((e["id"], e["kind"].split(":")[0], name)); rows.append((name, e))
    for name, e in rows[:a.max_errors]:
        uid = e["id"]; pred = rd(base / f"{name}-{a.split}" / f"{uid}.json")
        if name == "tiles":
            s = samples[uid]; tb = s["tile_box"]; img = cv2.imread(str(T.TILES / s["tile"]), 0); kn = K.known(s["crop"])
            sh = lambda b: [b[0] - tb[0], b[1] - tb[1], b[2] - tb[0], b[3] - tb[1]]
            truth = {"clefs": [{**c, "box": sh(c["box"])} for c in kn["clefs"]], "keys": [{**k, "box": sh(k["box"]), "signs": [{**q, "box": sh(q["box"])} for q in k["signs"]]} for k in kn["keys"]], "neutral": [], "alt": [{"box": sh(q["box"])} for q in kn["alt"]]}
            c = V.draw(img, pred, truth, a.thr, False)
        else:
            img = cv2.imread(str(T.CROPS / T._crop_rows()[uid]["image"]), 0); kn = K.known(uid); c = V.draw(img, pred, kn, a.thr, False)
            b = e.get("pred") or e.get("truth") or e.get("box")
            if b:
                cx, cy = int((b[0] + b[2]) / 2), int((b[1] + b[3]) / 2); x0, y0 = max(0, cx - 200), max(0, cy - 150); c = c[y0:cy + 150, x0:cx + 200]
        cells.append(cell(c, f"ERR {name[:-1]} {e['kind'][:22]} {uid.split('__p0')[0][:14]}"))
    err_cells = len(cells)
    R_ = random.Random(1); good = [i for i in sorted(samples) if (base / f"tiles-{a.split}" / f"{i}.json").is_file()]
    bad_ids = {e["id"] for n, e in rows if n == "tiles"}; good = [i for i in good if i not in bad_ids]; R_.shuffle(good)
    for uid in good[:a.n_right]:
        s = samples[uid]; tb = s["tile_box"]; img = cv2.imread(str(T.TILES / s["tile"]), 0); pred = rd(base / f"tiles-{a.split}" / f"{uid}.json")
        cells.append(cell(V.draw(img, pred, None, a.thr, False), f"ok {s['categoria']} {s['subgrupo'][:16]} {uid.split('__p0')[0][:12]}"))
    per = max(1, 1600 // 304); H = cells[0].shape[0] if cells else 268
    rows_img = []
    for i in range(0, len(cells), per):
        r = cells[i:i + per]; r += [np.full_like(cells[0], 255)] * (per - len(r)); rows_img.append(np.hstack(r))
    sheet = np.vstack(rows_img); Path(a.out).parent.mkdir(parents=True, exist_ok=True); cv2.imwrite(a.out, sheet)
    print(a.out, sheet.shape, "error cells", err_cells, "right cells", len(cells) - err_cells)


if __name__ == "__main__":
    main()
