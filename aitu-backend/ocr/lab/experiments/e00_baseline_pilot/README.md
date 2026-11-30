# e00: the baseline (reader of implementation 07) on the 60 pilot crops

Phase 4, first measure of today's OCR on the crops that have a ground truth.

- Snapshot of the dataset (frozen): `/mnt/ssd2/aimpromptu/ocr/runs/phase4/pilot-snapshot/` (60 crops, 224 samples).
- `run.py` replaces each crop's `pdf` by the inventory `path`, reads page by page with `lab.ocrs.baseline07.read` (CPU),
  writes `<crop id>.ann` into `/mnt/ssd2/aimpromptu/ocr/runs/phase4/baseline07-pilot/ann/`, then runs the benchmark
  (`--ocr folder`, run name `baseline07-pilot`).
- It ends by writing `DONE` (or `FAILED` with the error) in `baseline07-pilot/`. Log: `run.log` in the same folder.
- Pages are cached in `/mnt/ssd2/aimpromptu/ocr/runs/_cache/baseline07/`; a rerun reads no page again.
- Start: `AITU_B07_THREADS=4 OMP_NUM_THREADS=4 PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.experiments.e00_baseline_pilot.run`
