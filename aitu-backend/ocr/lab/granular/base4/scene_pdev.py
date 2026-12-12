"""The scenes (``scene-5``) of ``pdev`` (pasajes dev with a truth, 150 crops) into ``base4/pdev/scenes/``: ``lab.granular.scene.run`` in its fast mode, nothing else changes.

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.base4.scene_pdev [--resume] [--pages-in-flight 1 --worker-gpu-mb 6000] [--only-pdfs a,b]

``scene/run.py`` sends the extra splits (``C.EXTRA_SPLITS``) through the write-once guard of ``full/once.py``, which knows only ``test`` and ``pval``: ``pdev`` is a tuning set, so the guard is
told here that it is no guarded set (the guard then returns "free"; nothing in ``scene/`` or ``full/`` is edited). The shared scene root and ``full/*`` are never written.
"""

from __future__ import annotations

import sys
from pathlib import Path

from ..full import once
from ..scene import crop as C
from ..scene import run as scene_run
from . import ROOT, crops_of, scenes_dir

FAST = ["--workers", "1", "--pages-in-flight", "3", "--helpers", "5"]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    once.SPLIT_SET.setdefault("pdev", "pdev")  # "pdev" is no guarded set: ``once.claim`` returns "free"
    out = scenes_dir("pdev")
    cf = ROOT / "pdev" / "crops.txt"
    cf.parent.mkdir(parents=True, exist_ok=True)
    cf.write_text("\n".join(crops_of("pdev")) + "\n")
    if "--out" in argv and Path(argv[argv.index("--out") + 1]).resolve() == C.ROOT.resolve():
        print("refused: the shared scene root is not written here", file=sys.stderr)
        return 2
    args = ["--split", "pdev", "--crops-file", str(cf)]
    if "--out" not in argv:
        args += ["--out", str(out)]
    if not any(a in argv for a in ("--workers", "--pages-in-flight", "--helpers")):
        args += FAST
    return scene_run.main(args + argv)


if __name__ == "__main__":
    sys.exit(main())
