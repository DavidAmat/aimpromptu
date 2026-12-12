"""3B.4.1: the scene root written by ``fix/pentagramas/run.py --scene`` for gval: a línea with nothing added is the base file itself (a symlink: byte-identical)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/pentagramas/gval")
BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4/gval/scenes")


@pytest.mark.skipif(not (OUT / "scenes" / "index-val.json").is_file() or not (OUT / "report.jsonl").is_file(), reason="run.py --set gval --scene not run")
def test_unchanged_lineas_are_the_base_files_and_changed_ones_are_new():
    rep = [json.loads(l) for l in (OUT / "report.jsonl").read_text().splitlines()]
    assert rep
    for r in rep:
        n = r["linea"]
        j, p = OUT / "scenes" / "lineas-val" / f"{n}.json", OUT / "scenes" / "lineas-val" / f"{n}.png"
        assert p.is_symlink() and p.resolve() == (BASE / "lineas-val" / f"{n}.png").resolve()
        if r["added"]:
            assert j.is_file() and not j.is_symlink()
            new, old = json.loads(j.read_text()), json.loads((BASE / "lineas-val" / f"{n}.json").read_text())
            assert len(new["staffs"]) == len(old["staffs"]) + len(r["added"])
            assert any(s["role"] == "extra" for s in new["staffs"])
        else:
            assert j.is_symlink() and j.resolve() == (BASE / "lineas-val" / f"{n}.json").resolve()
            assert j.read_bytes() == (BASE / "lineas-val" / f"{n}.json").read_bytes()
    assert (OUT / "scenes" / "index-val.json").read_bytes() == (BASE / "index-val.json").read_bytes()
