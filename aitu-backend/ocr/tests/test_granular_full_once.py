"""The write-once guard of the full chain (3B.3.5): gtest and pval run a guarded step once; gval is free."""

import json

import pytest

from lab.granular.full import once


@pytest.fixture
def rec(tmp_path, monkeypatch):
    p = tmp_path / "once.json"
    monkeypatch.setenv("AITU_FULL_ONCE", str(p))
    return p


def test_gval_is_free_and_leaves_no_record(rec):
    for _ in range(3):
        assert once.claim("gval", "scene") == "free"
    assert not rec.exists()


def test_first_run_then_refused(rec):
    assert once.claim("gtest", "scene") == "first"
    with pytest.raises(once.OnceRefused, match="--again"):
        once.claim("gtest", "scene")
    assert once.claim("gtest", "read") == "first"  # another step, another set: each has its own record
    assert once.claim("pval", "scene") == "first"


def test_again_needs_a_reason_and_logs_it(rec):
    once.claim("pval", "ocr")
    for bad in ("", "   ", None):
        with pytest.raises(once.OnceRefused):
            once.claim("pval", "ocr", bad)
    assert once.claim("pval", "ocr", "the GPU was taken") == "again"
    assert once.claim("pval", "ocr", "second retry") == "again"
    log = json.loads(rec.read_text())["pval:ocr"]
    assert [a["reason"] for a in log["again"]] == ["the GPU was taken", "second retry"]


def test_unguarded_steps_are_free(rec):
    for step in ("inputs", "final"):
        assert once.claim("pval", step) == "free"
        assert once.claim("pval", step) == "free"
    assert not rec.exists()


def test_cli(rec, capsys):
    assert once.main(["claim", "gtest", "checker"]) == 0
    assert once.main(["claim", "gtest", "checker"]) == 2
    assert once.main(["claim", "gtest", "checker", "--again", "the run broke"]) == 0
    once.main(["status"])
    assert "gtest:checker" in capsys.readouterr().out


def test_scene_run_goes_through_the_guard(rec, tmp_path):
    from lab.granular.scene import run as scene_run

    crops = tmp_path / "crops.txt"
    crops.write_text("")
    assert scene_run.main(["--split", "test"]) == 2  # no crop list: refused before anything
    assert scene_run.main(["--split", "dev", "--crops-file", str(crops)]) == 2  # not a split of the scene root
    once.claim("gtest", "scene")
    assert scene_run.main(["--split", "test", "--crops-file", str(crops), "--out", str(tmp_path / "out")]) == 2  # the guard says no
    assert not (tmp_path / "out").exists()
