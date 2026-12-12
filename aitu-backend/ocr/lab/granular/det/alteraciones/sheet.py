"""The contact sheets of the val results (boxes drawn: red = alteración with kind, place and score, blue = what the rules took out, yellow thin = the truth, orange thin = a truth with no final box, magenta thin =
armaduras of the Claves detector). At most 1500 px wide.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.alteraciones.sheet --run r1 [--thr 0.4] [--out .../sheet-val.png]            # errors first, then random right tiles
    ... --what dropped|unknown [--n 40] --out x.png                                                                                                   # a random 40 of what the rules threw away / what stayed unknown
    --base DIR: the predictions (default OUT/<run>); --measure DIR: where errors-*.jsonl are (default <base>/measure-val)"""
from __future__ import annotations
import argparse, json, random
from pathlib import Path
import cv2, numpy as np
from . import known as K, view as V, measure as M
from ... import tiles as T

OUT = K.G / "det" / "alteraciones"


def cell(img, title, h=250, wmax=360):
    f = min(h / img.shape[0], wmax / img.shape[1], 2.0); c = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    pad = np.full((h + 18, wmax + 4, 3), 255, np.uint8); pad[18:18 + c.shape[0], 2:2 + c.shape[1]] = c
    cv2.putText(pad, title[:54], (2, 12), 0, 0.38, (0, 0, 0), 1); cv2.rectangle(pad, (0, 0), (wmax + 3, h + 17), (160, 160, 160), 1)
    return pad


def crop_cell(cid, uid, pred, box, thr, pad=(190, 130)):
    img = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), 0); kn = K.known(cid); c = V.draw(img, pred, kn, thr, False)
    cx, cy = int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2); x0, y0 = max(0, cx - pad[0]), max(0, cy - pad[1]); return c[y0:cy + pad[1], x0:cx + pad[0]]


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--run", required=True); ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--out", default=""); ap.add_argument("--base", default=""); ap.add_argument("--measure", default="")
    ap.add_argument("--n-right", type=int, default=16); ap.add_argument("--max-errors", type=int, default=60); ap.add_argument("--split", default="val"); ap.add_argument("--what", default="errors", choices=("errors", "dropped", "unknown"))
    ap.add_argument("--n", type=int, default=40); ap.add_argument("--src", default="tiles", choices=("tiles", "crops", "lineas")); ap.add_argument("--seed", type=int, default=1); a = ap.parse_args(argv)
    base = Path(a.base) if a.base else OUT / a.run.replace(",", "+"); mdir = Path(a.measure) if a.measure else base / f"measure-{a.split}"; out = Path(a.out) if a.out else base / f"sheet-{a.split}.png"
    rd = lambda p: json.load(open(p)) if p.is_file() else None; cells = []; R_ = random.Random(a.seed)
    samples = {s["id"]: s for lst in K.alt_samples().values() for s in lst if s["split"] == a.split}
    if a.what != "errors":
        rows = []
        for name in ("tiles", "crops"):
            if a.what == "dropped":   # everything the rules took out (score >= thr), real or not: the prediction files hold it
                for f in sorted((base / f"{name}-{a.split}").glob("*.json")):
                    d = json.load(open(f)); cid = f.stem.split("#")[0]
                    rows += [(name, {"id": f.stem, "crop": cid, **x}) for x in d.get("dropped", []) if x["score"] >= a.thr]
            else:
                p = mdir / f"{a.what}{'s' if a.what == 'unknown' else ''}-{name}.jsonl"
                if p.is_file(): rows += [(name, json.loads(l)) for l in open(p)]
        R_.shuffle(rows)
        for name, e in rows[:a.n]:
            uid = e["id"]; pred = rd(base / f"{name}-{a.split}" / f"{uid}.json"); cid = e["crop"]; box = e["box"]
            if name == "tiles":
                s = samples[uid]; tb = s["tile_box"]; img = cv2.imread(str(T.TILES / s["tile"]), 0); kn = M.context(K.known(cid), tb); c = V.draw(img, pred, kn, a.thr, False)
                cx, cy = int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2); c = c[max(0, cy - 130):cy + 130, max(0, cx - 190):cx + 190]
            else: c = crop_cell(cid, uid, pred, box, a.thr)
            cells.append(cell(c, f"{a.what} {e.get('rule', e.get('class', ''))[:12]} {e['kind'][:6]} s{e['score']:.2f} {cid.split('__p0')[0][:14]}"))
    else:
        rows = []; seen = set()
        for name in ("tiles", "crops"):
            ep = mdir / f"errors-{name}.jsonl"
            if not ep.is_file(): continue
            for l in open(ep):
                e = json.loads(l)
                if e["kind"].startswith("rule:") or (e["id"], e["kind"].split(":")[0], name) in seen: continue
                seen.add((e["id"], e["kind"].split(":")[0], name)); rows.append((name, e))
        for name, e in rows[:a.max_errors]:
            uid = e["id"]; pred = rd(base / f"{name}-{a.split}" / f"{uid}.json"); cid = e["crop"]; box = e.get("pred") or e.get("truth")
            if name == "tiles":
                s = samples[uid]; tb = s["tile_box"]; img = cv2.imread(str(T.TILES / s["tile"]), 0); kn = M.context(K.known(cid), tb); c = V.draw(img, pred, kn, a.thr, False)
                if box: cx, cy = int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2); c = c[max(0, cy - 130):cy + 130, max(0, cx - 190):cx + 190]
            else: c = crop_cell(cid, uid, pred, box, a.thr) if box else np.full((50, 50, 3), 255, np.uint8)
            cells.append(cell(c, f"ERR {name[:-1]} {e['kind'][:24]} {cid.split('__p0')[0][:12]}"))
        err_cells = len(cells); bad = {e["id"] for n, e in rows if n == "tiles"}; good = [i for i in sorted(samples) if (base / f"tiles-{a.split}" / f"{i}.json").is_file() and i not in bad]; R_.shuffle(good)
        for uid in good[:a.n_right]:
            s = samples[uid]; img = cv2.imread(str(T.TILES / s["tile"]), 0); pred = rd(base / f"tiles-{a.split}" / f"{uid}.json")
            cells.append(cell(V.draw(img, pred, M.context(K.known(s["crop"]), s["tile_box"]), a.thr, False), f"ok {s['subgrupo'][:16]} {uid.split('__p0')[0][:12]}"))
    per = max(1, 1500 // 364); rows_img = []
    for i in range(0, len(cells), per):
        r = cells[i:i + per]; r += [np.full_like(cells[0], 255)] * (per - len(r)); rows_img.append(np.hstack(r))
    sheet = np.vstack(rows_img); out.parent.mkdir(parents=True, exist_ok=True); cv2.imwrite(str(out), sheet); print(out, sheet.shape, "cells", len(cells))


if __name__ == "__main__":
    main()
