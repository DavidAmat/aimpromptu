"""The accuracy gate of 09 (``lab.fast.gate``): the comparison of readings and the small-loss rule on fake readings and scores (no weights, no GPU)."""

from __future__ import annotations

import json

import pytest

from lab.fast import gate as G


def _w(d, name, ann, boxes=None):
    (d / f"{name}.ann").write_text(ann)
    if boxes is not None:
        (d / f"{name}.boxes.json").write_text(json.dumps(boxes))


ANN = "ann 1\nctx U=treble L=bass key=0\nU: C4:4 up\nbar\n"
BOX = {"heads": [{"name": "C4", "box": [10.0, 20.0, 30.0, 40.0]}]}


def test_critical_limit_is_plus_ten_percent_rounded_down():
    assert [G.critical_limit(x) for x in (20, 22, 140)] == [22, 24, 154]
    assert G.critical_limit(0) == 0 and G.critical_limit(9) == 9


@pytest.mark.parametrize("critical, notas, ok", [(22, 0.9953, True), (23, 0.9953, False), (20, 0.9933, True), (20, 0.9932, False), (15, 0.9990, True), (30, 0.9, False)])
def test_small_loss_gval(critical, notas, ok):
    r = G.small_loss({"critical": 20, "notas": 0.9953}, {"critical": critical, "notas": notas})
    assert r["ok"] is ok
    assert r["limit_critical"] == 22 and r["notas_floor"] == pytest.approx(0.9933)
    assert bool(r["reasons"]) is (not ok)


def test_small_loss_names_both_reasons():
    r = G.small_loss({"critical": 140, "notas": 0.9919}, {"critical": 155, "notas": 0.98})
    assert not r["ok"] and len(r["reasons"]) == 2 and r["limit_critical"] == 154


def test_boxes_relation():
    a = json.dumps(BOX)
    assert G.boxes_relation(a, a) == ("equal", 0.0)
    noisy = json.dumps({"heads": [{"name": "C4", "box": [10.1, 20.0, 30.0, 40.1]}]})
    rel, gap = G.boxes_relation(a, noisy)
    assert rel == "noise" and gap == pytest.approx(0.1)
    moved = json.dumps({"heads": [{"name": "C4", "box": [14.0, 20.0, 30.0, 40.0]}]})
    assert G.boxes_relation(a, moved)[0] == "differs"
    renamed = json.dumps({"heads": [{"name": "D4", "box": [10.0, 20.0, 30.0, 40.0]}]})
    assert G.boxes_relation(a, renamed)[0] == "differs"
    assert G.boxes_relation(None, None)[0] == "absent" and G.boxes_relation(a, None)[0] == "differs"


def test_reading_relation_kinds():
    assert G.reading_relation(ANN, ANN)["kind"] == "equal"
    assert G.reading_relation(ANN + "\n", ANN)["kind"] == "format"
    assert G.reading_relation(ANN.replace("C4", "D4"), ANN)["kind"] == "differs"
    assert G.reading_relation(None, ANN)["kind"] == "missing"
    noisy = G.reading_relation(ANN, ANN, json.dumps({"b": [1.0, 2.0]}), json.dumps({"b": [1.1, 2.0]}))
    assert noisy["kind"] == "equal" and noisy["boxes"] == "noise"


def test_compare_readings_lists_the_not_equal_crops(tmp_path):
    new, ref = tmp_path / "new", tmp_path / "ref"
    new.mkdir()
    ref.mkdir()
    for d in (new, ref):
        _w(d, "a", ANN, BOX)
        _w(d, "b", ANN, BOX)
        _w(d, "c", ANN, BOX)
        _w(d, "d", ANN, BOX)
    _w(new, "b", ANN, {"heads": [{"name": "C4", "box": [10.2, 20.0, 30.0, 40.0]}]})  # box noise only
    _w(new, "c", ANN.replace("C4", "E4"), BOX)  # a different note
    (new / "d.ann").unlink()  # no reading
    r = G.compare_readings(new, ref, ["a", "b", "c", "d"])
    assert r["not_equal"] == ["c", "d"]
    assert r["counts"] == {"equal": 2, "differs": 1, "missing": 1}
    assert r["box_noise"] == ["b"] and r["boxes_differ"] == []
    assert r["max_box_gap"] == pytest.approx(0.2)


def test_same_folders_classes(tmp_path):
    a, b = tmp_path / "a" / "anns", tmp_path / "b"
    a.mkdir(parents=True)
    b.mkdir()
    for n in ("same", "fmt", "diff", "onlya"):
        _w(a, n, ANN)
    for n in ("same", "fmt", "diff", "onlyb"):
        _w(b, n, ANN)
    _w(b, "fmt", ANN + "\n")
    _w(b, "diff", ANN.replace("up", "dn"))
    r = G.same_folders(tmp_path / "a", b)  # a folder without .ann but with anns/ stands for its anns/
    assert (r["equal"], r["format"], r["differs"], r["only_a"], r["only_b"]) == (["same"], ["fmt"], ["diff"], ["onlya"], ["onlyb"])


def test_same_command_exit_code(tmp_path, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    _w(a, "x", ANN)
    _w(b, "x", ANN)
    assert G.main(["same", str(a), str(b)]) == 0
    _w(b, "x", ANN.replace("C4", "D4"))
    assert G.main(["same", str(a), str(b)]) == 1
    assert "differs: x" in capsys.readouterr().out


def test_parse_linea_and_gate_table():
    assert G.parse_linea("beethoven__piano-compositions-i__p0050__l5") == ("beethoven__piano-compositions-i", 50, 5)
    with pytest.raises(ValueError):
        G.parse_linea("nonsense")
    ref = {"critical": 20, "accuracy": 0.9316, "intra": 0.9963, "notas": 0.9953}
    rec = {"set": "gval", "reference": ref, "new": ref, "better": [], "worse": [], "not_equal": [], "crops": 190, "box_noise": 0, "small_loss": G.small_loss(ref, ref), "minutes": 1.5, "device": "cuda", "workers": 3}
    md = G.gate_md([rec], "x")
    assert "| gval | 20 (20) |" in md and "PASS" in md and "0 of 190" in md
