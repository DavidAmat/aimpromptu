"""The OCR of today (``lab.granular.run_ocr``: the D3L maps + the rules of layer 1) on the ``pdev`` crops -> ``base4/pdev/ocr/<crop>.json`` (+ ``masks/``, ``index.json``).

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.base4.ocr_pdev [--force]

For the checker's patches later (they keep the staff lines and bars of this OCR): ``run_ocr --split dev`` is run with its output folder moved off the shared ``granular/ocr/``. The maps are read from
``runs/l1-cache/D3L`` and ``granular/maps`` as ``run_ocr`` does (a missing one is computed on the CPU and kept in ``granular/maps``, as ``run_ocr`` does). Nothing else is written. Done once (150 crops); the 17 that are granular test crops (``full.sets.gtest_in_pdev``) were deleted afterwards, so the command now refuses to run again over a written folder.
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("OMP_NUM_THREADS", "3")

from . import ROOT


def main(argv=None) -> int:
    from .. import run_ocr

    out = ROOT / "pdev" / "ocr"
    if any(out.glob("*.json")):
        print(f"refused: {out} is written (133 crops). ``run_ocr --split dev`` takes all 150 dev crops with a truth, the 17 granular test crops of pdev included: they were deleted and must not come back", file=sys.stderr)
        return 2
    run_ocr.OCR_DIR = out
    sys.argv = [sys.argv[0], "--split", "dev"] + list(sys.argv[1:] if argv is None else argv)
    run_ocr.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
