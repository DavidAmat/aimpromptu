"""The OCRs that `lab.bench` can measure: one module per OCR in this folder, found by its name.

Every module has::

    def read(crops: list[Crop], images_root: Path, **options) -> dict[str, str]

`crops` is a batch (a GPU OCR reads many at once); the result maps a crop id to the text of its annotation. A crop that
the OCR cannot read is left out or given an empty text (the runner counts it as unreadable). `options` are the options of
the runner that an OCR may use (today `ann_dir`, the folder of `--ann-dir`); an OCR ignores the others. A new OCR is one
more file here (`baseline07.py`), with no change of the runner.
"""

from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType


def names() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(__path__) if not m.name.startswith("_"))


def get(name: str) -> ModuleType:
    if name not in names():
        raise SystemExit(f"no OCR `{name}`: the OCRs are {', '.join(names())} (lab/ocrs/<name>.py)")
    module = importlib.import_module(f"{__name__}.{name}")
    if not callable(getattr(module, "read", None)):
        raise SystemExit(f"lab/ocrs/{name}.py has no function read(crops, images_root, **options)")
    return module
