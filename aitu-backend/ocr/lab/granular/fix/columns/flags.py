"""The switches of 3B.4.17 (alignment and the symmetry of grupos), all off by default; ``set_flags(True)`` turns them on.

- reader: ``lab.granular.reader.read.COLUMNS_STEM`` (``reader/columns.py``: the stem side of each unit places it; with it ``columns.VOICES``
  and ``columns.SECOND_CHAIN``, on by default inside that module);
- drawing: ``lab.granular.fix.spacing.layout.STEM_X`` (a head moved across its stem by a second does not move its column), ``layout.COLUMN_X``
  = "grupo" (a column takes the x of its units that are in a grupo of at least ``GRUPO_MIN`` members, else the median of its units),
  ``aitu_ocr.drawing.TUCK_SIGN_LEDGER`` (a sign may touch the ledger line of the note before it).

As ``--set-flag`` arguments of ``scene8.run8`` / ``fix.columns.count``: ``FLAG_ARGS``.
"""

from __future__ import annotations

import importlib

READER = {"lab.granular.reader.read": {"COLUMNS_STEM": True}}
DRAWING = {"lab.granular.fix.spacing.layout": {"STEM_X": True, "COLUMN_X": "grupo"}, "aitu_ocr.drawing": {"TUCK_SIGN_LEDGER": True}}
OFF = {"COLUMNS_STEM": False, "STEM_X": False, "COLUMN_X": "heads", "TUCK_SIGN_LEDGER": False}
FLAG_ARGS = [f"{m}:{k}={v}" for part in (READER, DRAWING) for m, kv in part.items() for k, v in kv.items()]


def set_flags(on: bool = True, reader: bool = True, drawing: bool = True) -> None:
    for part, use in ((READER, reader), (DRAWING, drawing)):
        if not use:
            continue
        for mod, kv in part.items():
            m = importlib.import_module(mod)
            for k, v in kv.items():
                setattr(m, k, v if on else OFF[k])
