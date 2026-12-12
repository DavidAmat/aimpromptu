"""The runner of the rule checks (``lab/granular/rules/run.py``, 3B.4.0) on a few crops of the base (granular val; no truth is opened, nothing of gtest or pval).

The sample rules live here, not in ``fix/``: a rule that flags the orphan heads of the crop scene, one that reads ``scene["_linea"]`` and the boxes, one that raises."""

import json
import sys
import types
from pathlib import Path

import pytest

BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
pytestmark = pytest.mark.skipif(not (BASE / "gval" / "reader").exists(), reason="/mnt/ssd2/aimpromptu/ocr/granular/base4 absent")

from lab.granular import base4
from lab.granular.rules import run as RR


def sample_check(scene, reading, boxes):
    out = []
    for h in scene["heads"]:
        if h["owner"] == "orphan":
            out.append({"rule": "orphan-head", "detail": f"orphan head {h['id']} in pentagrama {h['pentagrama']}", "box": h["box"]})
    # the whole línea is there, in línea pixels, and the reading is the .ann text
    assert scene["_linea"]["image"]["kind"] == "linea" and scene["image"]["kind"] == "crop"
    assert scene["_crop"] == scene["image"]["id"] and isinstance(reading, str) and reading.startswith("ann")
    if boxes is not None and len(boxes) < 0:  # never
        out.append({"detail": "x"})
    return out


def mod(check, rules=None):
    m = types.ModuleType("sample_rules")
    m.check = check
    if rules is not None:
        m.RULES = rules
    return m


def crops(n=40):
    return base4.crops_of("gval")[:n]  # the first 40 hold 2 orphan heads


def direct_orphans(cs):
    n = 0
    for c in cs:
        scene, _text, _boxes = RR.crop_inputs(c, "val", base4.scenes_dir("gval"), base4.reader_dir("gval"))
        n += sum(1 for h in scene["heads"] if h["owner"] == "orphan")
    return n


def test_run_rules_counts_match_a_direct_count(tmp_path):
    cs = crops()
    res = RR.run_rules(cs, "val", base4.scenes_dir("gval"), base4.reader_dir("gval"), {"sample": mod(sample_check, {"orphan-head": "x", "never": "a rule with no violation"})}, "gval")
    assert res["crops"] == len(cs) and not res["errors"] and not res["missing"]
    assert res["violations"], "the sample rule must fire on these crops, else the test proves nothing"
    assert len(res["violations"]) == direct_orphans(cs)
    assert res["counts"]["sample"]["never"] == {"violations": 0, "crops": 0}
    assert res["counts"]["sample"]["orphan-head"]["violations"] == len(res["violations"])
    for v in res["violations"]:
        assert v["family"] == "sample" and v["rule"] == "orphan-head" and v["set"] == "gval" and v["crop"] in cs
    RR.write(res, tmp_path, {"set": "gval", "readings": "r", "scenes": "s", "split": "val", "families": ["sample"], "skipped": []})
    lines = (tmp_path / "violations.jsonl").read_text().splitlines()
    assert len(lines) == len(res["violations"]) and all(json.loads(x)["crop"] in cs for x in lines)
    counts = json.loads((tmp_path / "counts.json").read_text())
    assert counts["violations"] == len(lines) and counts["counts"]["sample"]["never"]["violations"] == 0
    assert "| sample | never | 0 | 0 |" in (tmp_path / "counts.md").read_text()


def test_default_rule_name_is_the_family_and_a_crash_is_an_error_not_a_stop():
    cs = crops(3)

    def boom(scene, reading, boxes):
        raise RuntimeError("bad rule")

    def always(scene, reading, boxes):
        return [{"detail": "one a crop"}]

    res = RR.run_rules(cs, "val", base4.scenes_dir("gval"), base4.reader_dir("gval"), {"boom": mod(boom), "always": mod(always)}, "gval")
    assert len(res["errors"]) == len(cs) and {e[0] for e in res["errors"]} == {"boom"} and "bad rule" in res["errors"][0][2]
    assert [v["rule"] for v in res["violations"]] == ["always"] * len(cs)


def test_a_module_without_check_is_refused():
    with pytest.raises(TypeError):
        RR.run_rules(crops(1), "val", base4.scenes_dir("gval"), base4.reader_dir("gval"), {"x": types.ModuleType("x")}, "gval")


def test_missing_reading_and_missing_scene_are_listed(tmp_path):
    cs = crops(2)
    res = RR.run_rules(cs + ["nope__p0001__l1__c1"], "val", base4.scenes_dir("gval"), tmp_path, {"s": mod(lambda s, r, b: [])}, "gval")
    assert res["crops"] == 0 and len(res["missing"]) == 3  # no reading in tmp_path for any


def test_discover_with_no_rules_py(tmp_path, monkeypatch):
    (tmp_path / "alpha").mkdir()
    (tmp_path / "beta").mkdir()
    monkeypatch.setattr(RR, "FIX_DIR", tmp_path)
    mods, skipped = RR.discover()
    assert mods == {} and skipped == ["alpha", "beta"]
    mods, skipped = RR.discover(["alpha"])
    assert skipped == ["alpha"]


def test_discover_imports_a_rules_py_and_lists_a_broken_one(tmp_path, monkeypatch):
    pkg = tmp_path / "fixpkg"
    for fam, body in (("good", "def check(scene, reading, boxes):\n    return []\n"), ("broken", "import nonexistent_module_xyz\n"), ("empty", None)):
        (pkg / fam).mkdir(parents=True)
        (pkg / fam / "__init__.py").write_text("")
        if body:
            (pkg / fam / "rules.py").write_text(body)
    (pkg / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(RR, "FIX_DIR", pkg)
    real_import = RR.importlib.import_module
    monkeypatch.setattr(RR.importlib, "import_module", lambda name: real_import(name.replace("lab.granular.fix.", "fixpkg.")))
    mods, skipped = RR.discover()
    assert list(mods) == ["good"] and callable(mods["good"].check)
    assert any(s.startswith("broken (import failed") for s in skipped) and "empty" in skipped
    for k in [k for k in sys.modules if k.startswith("fixpkg")]:
        del sys.modules[k]


def test_cli_with_readings_and_scenes(tmp_path, monkeypatch, capsys):
    m = mod(sample_check, {"orphan-head": "x"})
    monkeypatch.setitem(sys.modules, "sample_rules_cli", m)
    cs = crops(3)
    rd = tmp_path / "readings"
    rd.mkdir()
    for c in cs:
        (rd / f"{c}.ann").write_text((base4.reader_dir("gval") / f"{c}.ann").read_text())
    monkeypatch.setattr(RR, "FIX_DIR", tmp_path / "nofix")
    out = tmp_path / "out"
    assert RR.main(["--readings", str(rd), "--scenes", str(base4.scenes_dir("gval")), "--out", str(out), "--rules-module", "sample_rules_cli"]) == 0
    counts = json.loads((out / "counts.json").read_text())
    assert counts["crops_checked"] == 3 and counts["split"] == "val" and counts["families"] == ["sample_rules_cli"]
    assert counts["violations"] == direct_orphans(cs)
