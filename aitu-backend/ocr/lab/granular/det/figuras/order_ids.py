"""Gives the rows of a review set ids whose fixed pseudo-random order on the review page (``review.order_key``: sha1 of the seed and the id) is the order of the rows: the server that runs on 8103 does not know the ``order`` field.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.figuras.order_ids figuras-sueltas"""
import hashlib, json, sys
from pathlib import Path
from ...review import SEED

name = sys.argv[1]; p = Path(__file__).resolve().parents[4] / "dataset/granular/pilots" / f"{name}.jsonl"; d = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / name
R = [json.loads(l) for l in open(p)]; N = len(R); used = set()
for i, r in enumerate(R):
    base = r["id"].rsplit("-", 1)[0]
    for n in range(900, 99999):
        sid = f"{base}-{n}"; f = int(hashlib.sha1((SEED + sid).encode()).hexdigest()[:12], 16) / 16 ** 12
        if sid not in used and i / N <= f < (i + 1) / N: break
    used.add(sid); (d / r["tile"]).rename(d / f"tmp-{i}.png"); r["id"], r["tile"] = sid, f"{sid}.png"
for i, r in enumerate(R): (d / f"tmp-{i}.png").rename(d / r["tile"])
p.write_text("\n".join(json.dumps(r) for r in R) + "\n"); print(N)
