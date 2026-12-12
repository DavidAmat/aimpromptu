"""The user's marks on a review set of unknown predictions -> labels: a tile not marked wrong is a silencio of the kind shown; a tile marked wrong is none.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.silencios.apply_review [--name silencios-nuevos]

Writes /mnt/ssd2/aimpromptu/ocr/granular/det/silencios/user-labels.jsonl (``known.extra_labels`` reads it). ``what`` of a wrong one comes from the comment."""
import argparse, json
from pathlib import Path
OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--name", default="silencios-nuevos"); a = ap.parse_args()
D = OCR / "dataset/granular"; last = {}
for l in open(D / "reviews.jsonl"):
    r = json.loads(l)
    if r["set"] == a.name: last[r["id"]] = r
out = []
for l in open(D / "pilots" / f"{a.name}.jsonl"):
    s = json.loads(l); m = last.get(s["id"]); bad = bool(m and m["mark"] == "wrong"); b, t = s["boxes"][0], s["tile_box"]
    out.append({"crop": s["crop"], "box": [b["x0"] + t[0], b["y0"] + t[1], b["x1"] + t[0], b["y1"] + t[1]], "pred_kind": s["subgrupo"], "score": s["fields"]["score"], "split": s["split"],
                "label": None if bad else s["subgrupo"], "que": "otro" if bad else "silencio", "name": a.name, "by": "user"})
    if bad: out[-1]["what"] = "ligadura" if "ligadura" in m.get("comment", "") else "otro"; out[-1]["que"] = out[-1]["what"]
p = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/silencios/user-labels.jsonl"); p.write_text("".join(json.dumps(x) + "\n" for x in out)); print(len(out), sum(x["label"] is None for x in out), "wrong ->", p)
