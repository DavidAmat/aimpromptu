"""Run scene-8 on a set against scene-7: the reader switches of 3B.4.13 on (``--no-reader-flags`` leaves them off), then ``scene7.run7`` with the step ``scene8.chain:apply``.

    cd aitu-backend && OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.scene8.run --set gval --name final --steps frame,figuras,signs --rules
    ... --steps '' --no-reader-flags --name identity        # = scene-7 byte for byte

Output default ``/mnt/ssd2/aimpromptu/ocr/granular/scene8/<set>/<name>/``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=("gval", "gtrain", "pdev"), dest="set_name")
    ap.add_argument("--name", required=True)
    ap.add_argument("--steps", default="frame,figuras,signs")
    ap.add_argument("--no-reader-flags", action="store_true")
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    from ..base4 import posthoc as PH
    from ..fix.signs import chain as signs
    from ..scene7 import run7
    from . import chain

    chain.STEPS = a.steps
    if not a.no_reader_flags:
        signs.set_reader_flags(True)
    step = PH.load_step("lab.granular.scene8.chain:apply") if a.steps else None
    out = Path(a.out) if a.out else OUT / a.set_name / a.name
    res = run7.run(a.set_name, a.name, out, step, None, None, a.rules, a.workers)
    b, n = res["base_measure"]["all"], res["new"]["all"]
    print(f"[{a.set_name}] {a.name} ({a.steps or 'none'}, reader flags {'off' if a.no_reader_flags else 'on'}): critical {b['critical']} -> {n['critical']}, "
          f"better {len(res['compare']['better'])} worse {len(res['compare']['worse'])}, {res['seconds']} s -> {out}/measure.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
