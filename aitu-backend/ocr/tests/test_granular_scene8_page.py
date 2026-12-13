"""scene8/page.py (the G7 page): the order (worse, better, other changes, then errors first), the tags of a known crop, the family attribution from stored readings; CPU, no LLM, no pval / gtest."""

import json
from pathlib import Path

import pytest

from lab.granular.scene8 import page as P


def test_order_items():
    items = [{"id": "e1", "critical": 3, "minor": 0}, {"id": "b1", "critical": 2, "minor": 0}, {"id": "w1", "critical": 1, "minor": 0}, {"id": "o1", "critical": 0, "minor": 4},
             {"id": "m1", "critical": 0, "minor": 2}, {"id": "ok", "critical": 0, "minor": 0}, {"id": "b2", "critical": 0, "minor": 0}]
    tags = {"w1": ["signos", "peor", "gval"], "b1": ["figuras", "mejor", "gval"], "b2": ["marco", "mejor", "gval"], "o1": ["otro", "gval"], "e1": ["gval"], "m1": ["gval"], "ok": ["gval"]}
    assert [d["id"] for d in P.order_items(items, tags)] == ["w1", "b1", "b2", "o1", "e1", "m1", "ok"]  # worse, better (critical rows first), other change, then errors first


def test_tags_of_a_known_crop():
    # beethoven sonatas_32 p0216 l9 c1: the signs chain writes the dot of an ignored stem the truth also writes: worse, doubtful truth
    assert P.crop_tags(changed=True, fams=["signos"], crit7=0, crit8=1, doubtful=True, set_names=["gval"]) == ["signos", "peor", "dudosa", "gval"]
    assert "beethoven__sonatas_32__p0216__l9__c1" in P.DOUBTFUL
    # two families, better, a crop of both sets
    assert P.crop_tags(changed=True, fams=["signos", "figuras"], crit7=3, crit8=1, doubtful=False, set_names=["gval", "pdev"]) == ["figuras", "signos", "mejor", "gval", "pdev"]
    # changed, no family alone changed it: otro cambio; equal critical rows: neither better nor worse
    assert P.crop_tags(changed=True, fams=[], crit7=1, crit8=1, doubtful=False, set_names=["pdev"]) == ["otro", "pdev"]
    # an unchanged crop gets the set only
    assert P.crop_tags(changed=False, fams=["marco"], crit7=1, crit8=0, doubtful=False, set_names=["gval"]) == ["gval"]


def test_labels_are_spanish_and_unique():
    keys = [k for k, _ in P.LABELS]
    assert len(keys) == len(set(keys)) and set(P.FAMILIES) <= set(keys)
    lab = dict(P.LABELS)
    assert lab["marco"] == "cabezas y marco" and lab["signos"] == "puntillos y alteraciones" and lab["otro"] == "otro cambio" and lab["peor"] == "peor que antes"


def test_families_changed(tmp_path, monkeypatch):
    s7 = tmp_path / "s7"
    s7.mkdir()
    (s7 / "x.ann").write_text("A")
    for fam, text in (("figuras", "A"), ("marco", "B"), ("signos", None)):  # figuras equal, marco different, signos has no file
        d = tmp_path / fam
        d.mkdir()
        if text is not None:
            (d / "x.ann").write_text(text)
    monkeypatch.setattr(P, "scene7_dir", lambda s: s7)
    monkeypatch.setattr(P, "family_dir", lambda s, f: tmp_path / f)
    assert P.families_changed("gval", "x") == ["marco"]


def test_known_crop_from_the_stored_readings():
    s = "gval"
    c = "beethoven__sonatas_32__p0216__l9__c1"
    if not (P.reader_dir(s) / f"{c}.ann").is_file():
        pytest.skip("scene-8 readings not on this machine")
    assert P.families_changed(s, c) == ["signos"]
    tags, why = P.tag_file({c: s})
    # since gate G7 a puntillo is minor: the doubtful truth no longer makes the crop worse
    assert tags["crops"][c] == ["signos", "dudosa", "gval"] and why[c]["crit7"] == 0 and why[c]["crit8"] == 0
