"""Run the baseline 07 on the pilot snapshot and score it (see README.md)."""

from __future__ import annotations

import csv
import dataclasses
import subprocess
import sys
import time
import traceback
from pathlib import Path

from aitu_ocr import dataset
from lab.ocrs import baseline07

OCR_ROOT = Path(__file__).resolve().parents[3]  # aitu-backend/ocr
INVENTORY = OCR_ROOT / "dataset" / "inventory" / "pdfs.csv"
SNAPSHOT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4/pilot-snapshot")
IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4/baseline07-pilot")


def main() -> None:
    ann = OUT / "ann"
    ann.mkdir(parents=True, exist_ok=True)
    try:
        paths = {r["pdf_id"]: r["path"] for r in csv.DictReader(INVENTORY.open(encoding="utf-8"))}
        ds = dataset.load(SNAPSHOT, "all")
        crops = [dataclasses.replace(c, pdf=paths[c.pdf]) for c in ds.crops.values()]
        by_page: dict[tuple[str, int], list] = {}
        for c in crops:
            by_page.setdefault((c.pdf, c.page), []).append(c)
        print(f"{len(crops)} crops on {len(by_page)} pages", flush=True)
        t_all = time.perf_counter()
        for i, ((pdf, page), cs) in enumerate(by_page.items(), 1):
            t0 = time.perf_counter()
            out = baseline07.read(cs, IMAGES, device="cpu", threads=4)
            for cid, text in out.items():
                (ann / f"{cid}.ann").write_text(text, encoding="utf-8")
            print(
                f"page {i}/{len(by_page)} {pdf} p{page}: {len(out)}/{len(cs)} crops, "
                f"{time.perf_counter() - t0:.1f} s (total {time.perf_counter() - t_all:.0f} s)",
                flush=True,
            )
    except Exception:
        (OUT / "FAILED").write_text(traceback.format_exc())
        raise
    cmd = [
        sys.executable, "-m", "lab.bench", "--ocr", "folder", "--split", "all",
        "--ann-dir", str(ann), "--dataset", str(SNAPSHOT), "--images", str(IMAGES),
        "--run", "baseline07-pilot",
    ]  # fmt: skip
    res = subprocess.run(cmd, capture_output=True, text=True)
    print(res.stdout, res.stderr, flush=True)
    if res.returncode:
        (OUT / "FAILED").write_text(res.stdout + res.stderr)
    else:
        (OUT / "DONE").write_text("")


if __name__ == "__main__":
    main()
