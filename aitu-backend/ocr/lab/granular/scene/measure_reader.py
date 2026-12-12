"""The reader's measure (3B.3.2, `lab.granular.reader.measure`) on the scenes of any folder, so that a trial version of the scene is judged without
touching the shared scenes in /mnt/ssd2/aimpromptu/ocr/granular/scene/ (the reader's own measure always reads that folder).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.scene.measure_reader --root /mnt/ssd2/aimpromptu/ocr/granular/scene/trial-x --name trial-x

`--root` holds `index-val.json` and `lineas-val/` (the layout of `README.md` section 2). The rows go to `granular/reader/runs/<name>/` (`causes.csv`, `diffs.csv`),
as the reader's own runs; with a root that is not the shared one, the readings go to `runs/<name>/real/` (the reader's `--scene-root`, commit 4441cbc8).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", required=True, help="a folder with index-<split>.json and lineas-<split>/")
    ap.add_argument("--name", required=True)
    ap.add_argument("--split", default="val", choices=("val", "train"))
    ap.add_argument("--crops", default=None)
    a = ap.parse_args(argv)
    root = Path(a.root)
    if not (root / f"index-{a.split}.json").is_file():
        print(f"no index-{a.split}.json in {root}", file=sys.stderr)
        return 2
    from lab.granular.reader import measure as M

    args = ["--split", a.split, "--scenes", "real", "--name", a.name, "--scene-root", str(root)]
    if a.crops:
        args += ["--crops", a.crops]
    return M.main(args) or 0


if __name__ == "__main__":
    sys.exit(main())
