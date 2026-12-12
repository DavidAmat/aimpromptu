"""measure.py: the identity reading, stub readers, the outputs of a run (train crops, a temporary scenes folder)."""

import csv
import json
from pathlib import Path

import pytest

from aitu_ocr.annotation import parse

DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular")
pytestmark = pytest.mark.skipif(not (DATA / "match").exists(), reason="/mnt/ssd2 granular data absent")

from lab.granular.reader import measure as M  # noqa: E402
from lab.granular.reader import perfect as P  # noqa: E402

CROPS = None


def crops():
    global CROPS
    if CROPS is None:
        ids = P.crops_of("train")
        CROPS = ids[:: len(ids) // 8][:8]
    return CROPS


def truth_of(scene):
    return parse((P.ANN / f"{scene['image']['id']}.ann").read_text())


def stub_truth(scene, ctx, lo, hi):
    """A stub reader that is right: gives the truth back."""
    return truth_of(scene), {"crop": scene["image"]["id"], "heads": [], "marks": []}


def stub_figure(scene, ctx, lo, hi):
    """A stub that changes the figure of the first unit (head figure, critical) and drops the first bar (mark missing)."""
    ann = truth_of(scene)
    cols = ann.columns
    unit = next(iter(cols[0].parts.values()))[0]
    unit.figure = 8 if unit.figure != 8 else 4
    unit.grupo = None
    unit.counts = None
    bars = [i for i, m in enumerate(ann.lines) if not hasattr(m, "parts") and m.kind == "bar"]
    if bars:
        del ann.lines[bars[0]]
    return ann, None


def stub_raises(scene, ctx, lo, hi):
    raise ValueError("boom")


def test_identity_gives_one_and_no_rows(tmp_path):
    s = M.run(crops(), scenes=str(tmp_path / "perfect"), name="identity", identity=True, out_root=tmp_path / "runs")
    for part in ("all", "complete"):
        for k in M.ALL_METRICS:
            assert s[part][k] == 1.0, (part, k)
    assert s["differences"] == 0 and s["read_errors"] == 0
    rows = list(csv.DictReader(open(tmp_path / "runs" / "identity" / "diffs.csv")))
    assert rows == []
    assert (tmp_path / "runs" / "identity" / "summary.json").exists()
    # nothing is written beside the scenes in this mode
    assert not list((tmp_path / "perfect").glob("*.ann"))


def test_stub_that_is_right(tmp_path):
    s = M.run(crops(), scenes=str(tmp_path / "perfect"), name="right", reader=stub_truth, out_root=tmp_path / "runs")
    assert s["all"]["accuracy"] == 1.0 and s["differences"] == 0
    c = crops()[0]
    assert (tmp_path / "perfect" / f"{c}.ann").read_text().startswith("ann 1\nctx ")
    assert json.loads((tmp_path / "perfect" / f"{c}.boxes.json").read_text())["crop"] == c


def test_stub_with_faults_gives_rows_by_kind(tmp_path):
    s = M.run(crops(), scenes=str(tmp_path / "perfect"), name="bad", reader=stub_figure, out_root=tmp_path / "runs")
    assert s["all"]["accuracy"] < 1.0 and s["differences"] > 0
    run = tmp_path / "runs" / "bad"
    rows = list(csv.DictReader(open(run / "diffs.csv")))
    kinds = {r["kind"] for r in rows}
    assert "head:figure" in kinds
    assert any(k.startswith("bar:") for k in kinds)
    assert set(rows[0]) == {"crop", "complete", "severity", "kind", "truth_line", "read_line", "cause", "detail"}
    assert {r["severity"] for r in rows} <= {"critical", "minor"}
    by = list(csv.DictReader(open(run / "by_kind.csv")))
    assert by and all(len(r["examples"].split(";")) <= 5 for r in by)
    assert sum(int(r["count"]) for r in by) == len(rows)
    # the numbers of summary.json have the six metrics, for all and for the complete crops
    for part in ("all", "complete"):
        assert set(M.ALL_METRICS) <= set(s[part])
    assert s["crops"] == len(crops())


def test_a_crash_is_an_empty_reading(tmp_path):
    s = M.run(crops()[:3], scenes=str(tmp_path / "perfect"), name="crash", reader=stub_raises, out_root=tmp_path / "runs")
    assert s["read_errors"] == 3
    assert "ValueError: boom" in (tmp_path / "runs" / "crash" / "errors.txt").read_text()
    assert s["all"]["accuracy (notas)"] == 0.0
    rows = list(csv.DictReader(open(tmp_path / "runs" / "crash" / "diffs.csv")))
    assert any(r["kind"] == "head:missing" for r in rows)


def test_split_guard_and_workers_cap(tmp_path):
    assert M.MAX_WORKERS == 3
    s = M.run(crops()[:2], scenes=str(tmp_path / "perfect"), name="w", identity=True, workers=99, out_root=tmp_path / "runs")
    assert s["crops"] == 2
