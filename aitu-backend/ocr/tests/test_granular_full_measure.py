"""full/measure.py and full/read.py on three crops of granular val (the truths of val are open; nothing of gtest or pval is touched)."""

import json
from pathlib import Path

import pytest

from aitu_ocr.metrics import ACCURACY, aggregate, compare

DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular")
pytestmark = pytest.mark.skipif(not (DATA / "reader" / "real").exists(), reason="/mnt/ssd2 granular data absent")

from lab.granular.full import measure as M  # noqa: E402
from lab.granular.full import read as R  # noqa: E402
from lab.granular.full import sets  # noqa: E402

REAL = DATA / "reader" / "real"


def three():
    c = sets.crops_of("gval")
    return [c[0], c[len(c) // 2], c[-1]]


def test_read_equals_the_readers_real_files(tmp_path):
    s = R.run("gval", three(), tmp_path)
    assert s["read"] == 3 and s["read_errors"] == 0 and s["missing_scenes"] == 0
    for c in three():
        assert (tmp_path / f"{c}.ann").read_bytes() == (REAL / f"{c}.ann").read_bytes()
        assert (tmp_path / f"{c}.boxes.json").read_bytes() == (REAL / f"{c}.boxes.json").read_bytes()


def test_read_missing_scene_is_listed(tmp_path):
    s = R.run("gtest", [sets.crops_of("gtest")[0]], tmp_path, scene_root=tmp_path / "no-root")
    assert s["missing_scenes"] == 1 and not list(tmp_path.glob("*.ann"))


def test_score_folder(tmp_path):
    crops = three()
    for c in crops:
        (tmp_path / f"{c}.ann").write_text((REAL / f"{c}.ann").read_text())
    r = M.score_folder(tmp_path, crops)
    rows = [(c, "all", "all", compare((M.ANN / f"{c}.ann").read_text(), (REAL / f"{c}.ann").read_text())) for c in crops]
    g = aggregate(rows)["global"]
    assert r["global"][ACCURACY] == pytest.approx(g[ACCURACY], abs=1e-6)
    assert r["critical"] == g["critical"] and r["crops"] == 3 and r["missing_readings"] == []
    assert r["crops_right"] + r["crops_with_critical"] == 3


def test_truth_as_the_reading_is_perfect_and_a_missing_one_is_empty(tmp_path):
    crops = three()
    for c in crops[:2]:
        (tmp_path / f"{c}.ann").write_text((M.ANN / f"{c}.ann").read_text())
    r = M.score_folder(tmp_path, crops)
    assert r["missing_readings"] == [crops[2]] and r["crops_right"] == 2 and r["crops_with_critical"] == 1


def test_run_writes_md_and_json(tmp_path):
    crops = three()
    stage = tmp_path / "gval" / "reader"
    stage.mkdir(parents=True)
    for c in crops:
        (stage / f"{c}.ann").write_text((REAL / f"{c}.ann").read_text())
    import lab.granular.full.sets as S

    old = S.crops_of
    S.crops_of = lambda name: tuple(crops)  # noqa: E731
    try:
        res = M.run("gval", root=tmp_path)
    finally:
        S.crops_of = old
    assert list(res["stages"]) == ["reader"] and "bench" not in res["stages"]["reader"]
    assert json.loads((tmp_path / "gval" / "measure.json").read_text())["crops"] == 3
    assert "| reader |" in (tmp_path / "gval" / "measure.md").read_text()
