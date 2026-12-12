"""A review set of the grupos that a detector got wrong on whole crops: one tile per wrong grupo, cut around the predicted grupo, its boxes the PREDICTED ones.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.review_crops --pred DIR --errors errors.jsonl --name NAME

Writes ``dataset/granular/pilots/<name>.jsonl`` and the tiles in ``/mnt/ssd2/aimpromptu/ocr/granular/pilots/<name>/`` (served as ``?set=<name>``). The wrong grupo is ``main``, its neighbours dashed."""
import argparse, json
from pathlib import Path
import cv2
from lab.granular.det.review_set import DATA, TILES
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")


def boxes_of(g, main, ox, oy, w, h):
    out = []
    def add(label, b, **kw):
        x0, y0, x1, y1 = max(0, b[0] - ox), max(0, b[1] - oy), min(w, b[2] - ox), min(h, b[3] - oy)
        if x1 > x0 and y1 > y0: out.append({"label": label, "x0": round(x0, 1), "y0": round(y0, 1), "x1": round(x1, 1), "y1": round(y1, 1), "main": main, "ink": True, **kw})
    add("grupo", g["box"])
    for m in g["members"]:
        add("palo", m["palo"])
        for hb in m["heads"]: add("cabeza", hb)
    pts = [q for p in g["polys"] for q in p["points"]]
    if pts:
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        add("linea-gruesa", (min(xs), min(ys), max(xs), max(ys)), polys=[{"level": p["level"], "stub": p["stub"], "points": [[round(q[0] - ox, 1), round(q[1] - oy, 1)] for q in p["points"]]} for p in g["polys"]])
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--pred", required=True, type=Path); ap.add_argument("--errors", required=True); ap.add_argument("--name", required=True); ap.add_argument("--pad", type=int, default=50)
    a = ap.parse_args(); out = TILES / "pilots" / a.name; out.mkdir(parents=True, exist_ok=True); lines, seen, n = [], set(), {}
    for l in open(a.errors):
        r = json.loads(l)
        if r["what"] != "truth-grupo" or r.get("predicted_grupo") is None or (r["crop"], r["predicted_grupo"]) in seen: continue
        seen.add((r["crop"], r["predicted_grupo"])); gs = json.load(open(a.pred / f"{r['crop']}.json"))["grupos"]; g = gs[r["predicted_grupo"]]
        im = cv2.imread(str(CROPS / f"{r['crop']}.png"), 0); b = g["box"]; x0, y0, x1, y1 = max(0, int(b[0]) - a.pad), max(0, int(b[1]) - a.pad), min(im.shape[1], int(b[2]) + a.pad), min(im.shape[0], int(b[3]) + a.pad)
        n[r["crop"]] = n.get(r["crop"], 900) + 1; sid = f"{r['crop']}#grupos-{n[r['crop']]}"; cv2.imwrite(str(out / f"{sid}.png"), im[y0:y1, x0:x1]); bx = []
        for i, q in enumerate(gs):
            bx += boxes_of(q, i == r["predicted_grupo"], x0, y0, x1 - x0, y1 - y0)
        lines.append(json.dumps({"id": sid, "categoria": "grupos", "subgrupo": r["subgrupo"], "rasgos": [], "crop": r["crop"], "tile": f"{sid}.png", "tile_box": [x0, y0, x1, y1], "boxes": bx, "source": "auto", "status": "to-review",
                                 "split": None, "order": len(lines), "fields": {"kind": r["kind"], "cause": r["cause"], "detail": r.get("detail"), "figures": r["figures"], "got": [m["figure"] for m in g["members"]]}}))
    (DATA / "pilots" / f"{a.name}.jsonl").write_text("\n".join(lines) + "\n"); print(len(lines))


if __name__ == "__main__":
    main()
