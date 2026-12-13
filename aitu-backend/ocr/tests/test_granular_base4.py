"""The base of 3B.4.0 (``lab/granular/base4/``): sets, the seen / unseen pages of pdev, the reader, the measure, the post hoc one-command (granular val and pasajes dev; nothing of gtest or pval is opened)."""

import copy
import csv
import json
from pathlib import Path

import pytest

BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
pytestmark = pytest.mark.skipif(not (BASE / "pdev" / "reader").exists(), reason="/mnt/ssd2/aimpromptu/ocr/granular/base4 absent")

from lab.granular import base4
from lab.granular.base4 import measure as BM
from lab.granular.base4 import posthoc as PH
from lab.granular.base4 import read as BR
from lab.granular.base4 import seen
from lab.granular.full import sets


def test_set_sizes_and_folders():
    assert (len(base4.crops_of("gval")), len(base4.crops_of("gtrain")), len(base4.crops_of("pdev"))) == (190, 642, 133)
    for s in base4.SETS:
        assert base4.crops_of(s) == sorted(base4.crops_of(s))
        assert len(list(base4.reader_dir(s).glob("*.ann"))) == len(base4.crops_of(s))
        idx = json.loads((base4.scenes_dir(s) / f"index-{base4.SCENE_SPLIT[s]}.json").read_text())
        assert set(base4.crops_of(s)) <= set(idx["crops"]) and idx["version"] == "scene-5"
    assert not set(base4.crops_of("pdev")) & set(sets.crops_of("pval"))
    assert not set(base4.crops_of("pdev")) & set(sets.crops_of("gtest"))  # no granular test crop is in pdev
    assert not set(base4.crops_of("gval")) & set(base4.crops_of("gtrain"))
    assert sets.SETS == ("gval", "gtest", "pval")  # the measured-once sets of 3B.3.5 are untouched
    with pytest.raises(ValueError):
        base4.set_dir("gtest")


def test_pdev_is_pasajes_dev_with_a_truth():
    with open(sets.SPLITS_31, newline="") as f:
        split = {r["crop"]: r["split"] for r in csv.DictReader(f)}
    pd = base4.crops_of("pdev")
    assert all(split[c] == "dev" and (sets.ANN / f"{c}.ann").is_file() for c in pd)
    assert sum(1 for s in split.values() if s == "dev") == 154  # 4 have no truth
    assert len(pd) == 133 and len(sets.gtest_in_pdev()) == 17 and len(pd) + 17 + 4 == 154


def test_seen_pages_file_matches_the_rules():
    with open(BASE / "pdev" / "seen-pages.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["crop"] for r in rows] == base4.crops_of("pdev")
    yes = {r["crop"] for r in rows if r["seen"] == "yes"}
    assert len(yes) == 108 and len(rows) - len(yes) == 25
    assert yes == set(base4.crops_of("pdev")) & set(base4.crops_of("gtrain"))  # a pdev crop is seen exactly when it is one of the granular train crops (its page group is train)
    assert seen.load() == {r["crop"]: r["seen"] == "yes" for r in rows}
    assert seen.rows() == [{**r, "page": int(r["page"])} for r in rows]
    assert {r["granular_split"] for r in rows if r["seen"] == "no"} == {"val"}
    assert seen.page_of("a__b__p0012__l3__c2-3") == ("a__b", 12)


def test_the_17_gtest_crops_are_gone_from_pdev():
    g = seen.gtest_crops()
    assert len(g) == 17 and (BASE / "pdev" / "gtest-crops.txt").read_text().split() == g
    assert set(g) <= set(sets.crops_of("gtest")) and not set(g) & set(base4.crops_of("pdev"))
    idx = json.loads((base4.scenes_dir("pdev") / "index-pdev.json").read_text())
    assert not set(g) & set(idx["crops"])
    for c in g:
        for p in (base4.reader_dir("pdev") / f"{c}.ann", base4.reader_dir("pdev") / f"{c}.boxes.json", BASE / "pdev" / "ocr" / f"{c}.json", base4.scenes_dir("pdev") / "crops-pdev" / f"{c}.json"):
            assert not p.exists(), p
    assert {v["linea"] for v in idx["crops"].values()} == set(idx["lineas"])  # no línea is kept only for a deleted crop
    from lab.granular.base4 import ocr_pdev

    assert ocr_pdev.main([]) == 2  # refuses to bring them back


def test_read_set_is_byte_for_byte_the_base(tmp_path):
    cs = base4.crops_of("gval")[10:14] + base4.crops_of("pdev")[:0]
    s = BR.read_set("gval", out=tmp_path, crops=cs)
    assert s["read"] == 4 and s["read_errors"] == 0
    for c in cs:
        assert (tmp_path / f"{c}.ann").read_text() == (base4.reader_dir("gval") / f"{c}.ann").read_text()
        assert (tmp_path / f"{c}.boxes.json").read_text() == (base4.reader_dir("gval") / f"{c}.boxes.json").read_text()


def test_gval_is_the_3b35_scene5_number():
    r = BM.measure_set("gval", base4.reader_dir("gval"))
    g = r["all"]["global"]
    assert (round(g["accuracy"], 4), round(g["accuracy (intra-muestra)"], 4), round(g["accuracy (notas)"], 4)) == BM.EXPECT_GVAL
    # the rules of gate G7 (no ligadura, a puntillo minor): 58 critical and 165 crops right before them
    assert r["all"]["critical"] == 53 and r["all"]["crops_right"] == 167 and sum(r["all"]["critical_by_kind"].values()) == 53
    assert sum(r["all"]["critical_by_group"].values()) == 53 and not r["missing_readings"]


def test_pdev_measure_and_bench_numbers():
    r = BM.measure_set("pdev", base4.reader_dir("pdev"))
    assert r["all"]["crops"] == 133 and r["seen"]["crops"] == 108 and r["unseen"]["crops"] == 25
    assert r["seen"]["critical"] + r["unseen"]["critical"] == r["all"]["critical"]
    b = r["bench"]["all"]
    assert b["samples"] == 554 and b["crops"] == 133 and b["samples"] == r["bench"]["seen"]["samples"] + r["bench"]["unseen"]["samples"]
    stored = json.loads((BASE / "pdev" / "measure.json").read_text())
    # the stored measure is of the rules before gate G7; the new rules (no ligadura, a puntillo minor) only forgive
    assert round(b["accuracy"], 4) >= round(stored["bench"]["all"]["accuracy"], 4)
    md = BM.markdown(r)
    assert "unseen" in md and "The bench" in md


def test_kind_group():
    assert BM.kind_group("head:missing") == "missing note" and BM.kind_group("head:extra") == "extra note"
    assert BM.kind_group("bar:missing") == "bar" and BM.kind_group("key:wrong") == "armadura" and BM.kind_group("head:puntillos") == "puntillo"


def test_compare_with_itself_is_empty():
    r = BM.measure_set("gval", base4.reader_dir("gval"))
    c = BM.compare_with(r, r)
    assert not c["better"] and not c["worse"] and not c["crops_broken"] and not c["crops_fixed"]


def three_lineas():
    idx = json.loads((base4.scenes_dir("gval") / "index-val.json").read_text())
    return idx, set(idx["lineas"][20:23])


def test_posthoc_identity_step_gives_the_base_byte_for_byte(tmp_path):
    _idx, only = three_lineas()
    res = PH.run("gval", "identity", tmp_path / "t", step=lambda sc, img: sc, only=only)
    assert res["step"]["changed"] == 0 and res["compare"]["better"] == [] and res["compare"]["worse"] == []
    assert res["new"]["all"]["critical"] == res["base"]["all"]["critical"] == 53  # 58 before the rules of gate G7
    for c in base4.crops_of("gval"):
        assert (tmp_path / "t" / "reader" / f"{c}.ann").read_text() == (base4.reader_dir("gval") / f"{c}.ann").read_text()
    assert (tmp_path / "t" / "measure.md").read_text().startswith("# identity on gval")
    for n in only:  # the scenes of the trial are the base's, line and image
        assert (tmp_path / "t" / "scenes" / "lineas-val" / f"{n}.json").read_text() == (base4.scenes_dir("gval") / "lineas-val" / f"{n}.json").read_text()
        assert (tmp_path / "t" / "scenes" / "lineas-val" / f"{n}.png").read_bytes() == (base4.scenes_dir("gval") / "lineas-val" / f"{n}.png").read_bytes()


def test_posthoc_a_step_that_drops_every_head_makes_only_its_crops_worse(tmp_path):
    idx, only = three_lineas()

    def drop(scene, img):
        s = copy.deepcopy(scene)
        s["heads"], s["grupos"], s["figuras"], s["adornos"], s["orphans"] = [], [], [], [], []
        s["alteraciones"], s["puntillos"], s["numeros"] = [], [], []
        return s, {"dropped": "all heads"}

    res = PH.run("gval", "drop", tmp_path / "t", step=drop, only=only)
    in_lineas = {c for c, v in idx["crops"].items() if v["linea"] in only}
    assert res["step"]["changed"] == len(only) and set(res["step"]["info"]) == only
    assert set(res["compare"]["worse"]) <= in_lineas and res["compare"]["worse"], "the crops of the three líneas must get worse"
    assert res["new"]["all"]["critical"] > res["base"]["all"]["critical"]
    other = set(base4.crops_of("gval")) - in_lineas
    for c in sorted(other)[:20]:
        assert (tmp_path / "t" / "reader" / f"{c}.ann").read_text() == (base4.reader_dir("gval") / f"{c}.ann").read_text()


def test_posthoc_refuses_to_write_into_the_base_or_the_shared_scenes(tmp_path):
    for bad in (base4.scenes_dir("gval") / "x", base4.reader_dir("gval"), Path("/mnt/ssd2/aimpromptu/ocr/granular/scene/trial-x"), Path("/mnt/ssd2/aimpromptu/ocr/granular/full/gval/x")):
        with pytest.raises(SystemExit):
            PH.run("gval", "x", bad, step=lambda s, i: s)


def test_scene_pdev_wrapper_tells_the_guard_pdev_is_free(monkeypatch):
    from lab.granular.base4 import scene_pdev
    from lab.granular.full import once

    monkeypatch.setattr(once, "SPLIT_SET", dict(once.SPLIT_SET))
    seen_args = {}
    monkeypatch.setattr(scene_pdev.scene_run, "main", lambda a: seen_args.setdefault("a", a) and 0)
    assert scene_pdev.main(["--resume"]) == 0
    a = seen_args["a"]
    assert a[:2] == ["--split", "pdev"] and "--crops-file" in a and "--resume" in a and a[a.index("--out") + 1] == str(base4.scenes_dir("pdev"))
    assert once.SPLIT_SET["pdev"] == "pdev" and not once.guarded("pdev", "scene")
    assert scene_pdev.main(["--out", "/mnt/ssd2/aimpromptu/ocr/granular/scene"]) == 2
