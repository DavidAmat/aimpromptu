#!/bin/sh
# The six trials (v1 v6 v2 v3 v5 v4, most informative first; v6 = v1 + the geometry text), then the table. At most 22 calls per variant (132 together), 3 at a time. Each variant first reads the usage meter
# and stops (exit 3) when the 5-hour or the weekly window is at 80 % or more; during a variant it stops starting calls at 80 % too (exit 4).
# A rerun skips the crops that have their answer. Run from aitu-backend/.
R=/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials
for v in v1 v6 v2 v3 v5 v4; do
  PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.trials --variant $v --out $R/$v --budget 22 || { echo "stopped at $v (exit $?)"; break; }
done
PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llm.trials_score --root $R --match 'v?' --out $R/table.md
