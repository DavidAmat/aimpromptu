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


def test_scene_root_flag_leaves_the_shared_real_folder_alone(tmp_path):
    """A temporary scene root with one copied val crop scene gives the numbers of the default root, and reader/real/ is not touched."""
    import shutil

    from aitu_ocr.metrics import compare, metrics

    from lab.granular.reader.read import crop_bounds, read

    default = M.DEFAULT_SCENE_ROOT
    if not (default / "index-val.json").exists():
        pytest.skip("no real scenes")
    index = json.loads((default / "index-val.json").read_text())
    crop = None
    for c in P.crops_of("val"):
        e = index["crops"].get(c)
        if e and (default / "lineas-val" / f"{e['linea']}.json").exists():
            crop = c
            break
    if crop is None:
        pytest.skip("no val crop with a real scene")
    e = index["crops"][crop]
    root = tmp_path / "scene"
    (root / "lineas-val").mkdir(parents=True)
    shutil.copy(default / "lineas-val" / f"{e['linea']}.json", root / "lineas-val")
    (root / "index-val.json").write_text(json.dumps({**index, "crops": {crop: e}, "lineas": [e["linea"]]}))
    shared = DATA / "reader" / "real"
    before = {p.name: p.stat().st_mtime_ns for p in shared.glob(f"{crop}.*")}

    s = M.run([crop], scenes="real", name="root", split="val", out_root=tmp_path / "runs", scene_root=root)
    assert s["scene_root"] == str(root) and s["scenes_out"] == str(tmp_path / "runs" / "root" / "real")
    assert (tmp_path / "runs" / "root" / "real" / f"{crop}.ann").exists()
    assert {p.name: p.stat().st_mtime_ns for p in shared.glob(f"{crop}.*")} == before

    # the same crop on the default root, in memory (nothing written)
    ri = M.real_inputs(crop, "val")
    lo, hi = crop_bounds(ri["linea"], ri["box"])
    ann, _ = read(ri["linea"], P._crops()[crop]["ctx"], lo, hi)
    from aitu_ocr.annotation import write

    want = metrics(compare((P.ANN / f"{crop}.ann").read_text(), write(ann)))
    for k in ("accuracy", "accuracy (intra-muestra)", "accuracy (notas)"):
        assert s["all"][k] == pytest.approx(want[k], abs=1e-6)

    # causes and draw read the scenes from the root of the run
    from lab.granular.reader import draw as D

    assert D.draw_crop("root", crop, s, tmp_path / "runs" / "root" / "draw").exists()


def test_scene_root_env(monkeypatch):
    monkeypatch.setenv("AITU_SCENE_ROOT", "/tmp/somewhere")
    assert str(M.resolve_scene_root()) == "/tmp/somewhere"
    assert str(M.resolve_scene_root("/x")) == "/x"
    monkeypatch.delenv("AITU_SCENE_ROOT")
    assert M.resolve_scene_root() == M.DEFAULT_SCENE_ROOT
