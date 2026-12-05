# Mixed reader (08 Phase 4, try 1)

`hints.py` draws the e00b findings (07 page record, cut by the segmenter) on a 2x copy of a crop and writes the hint text; `prompt.md` is the
prompt; `run.py` runs one `cursor-agent` call (`gpt-6.2-sol-low`, at most 3 at once, 2 tries per crop) per crop and logs `calls.jsonl`
(`--no-hints` = control). Results of try 1: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/mixed/try1/` (`hints/`, `nohints/`, `runs/<name>/val/report.html`).
Usage: `PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.mixed.run --crops <list> --out <folder> [--no-hints]`.

m5 (`judge.py`, `judge_prompt.md`): two readings (try 2 = A, m3 = B) are compared with `gold.diff_lines`; agreeing crops keep A, the others get one `gpt-6.2-sol-medium` judge call. Usage: `PYTHONPATH=ocr:src taskset -c 16-31 uv run python -m lab.mixed.judge --crops <list> --a <dir> --b <dir> --out <folder>`.
