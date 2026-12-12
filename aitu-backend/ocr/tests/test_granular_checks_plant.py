"""lab.granular.checks.plant: hand cases per kind, and the property over every truth of granular train and val."""

import difflib
import random
from collections import Counter

import pytest
from aitu_ocr.annotation import Column, canonical, parse, validate

from lab.granular.checks import data
from lab.granular.checks.edits import apply
from lab.granular.checks.plant import FREQ, KINDS, plant, plant_mixed

T = """ann 1
ctx U=treble L=bass key=0
U: C5:8 up b1 L: C3:4 up
U: E5,G5:8 up b1 L: G1:4 up
bar
clef L treble
U: C5:4. dn L: C4,E4:4 up
U: E6:8 gr up
bar
U: A4:4
"""


def probs(text):
    return Counter((p.level, p.code) for p in validate(parse(text)))


def check(truth, planted, rec):
    assert canonical(parse(planted)) != canonical(parse(truth))
    assert canonical(parse(apply(planted, rec["fix"]))) == canonical(parse(truth))
    assert not probs(planted) - probs(truth)
    assert set(rec) == {"kind", "variant", "column", "pentagrama", "unit", "head", "line", "compas", "before", "after", "fix"}


def seeds(kind, n=30):
    for s in range(n):
        out = plant(T, kind, random.Random(s))
        assert out is not None, (kind, s)
        yield out


@pytest.mark.parametrize("kind", KINDS)
def test_each_kind_plants_and_fixes(kind):
    variants = set()
    for planted, rec in seeds(kind):
        check(T, planted, rec)
        assert rec["kind"] == kind
        variants.add(rec["variant"])
    assert variants


def test_kinds_and_freq():
    assert set(FREQ) == set(KINDS)
    assert abs(sum(FREQ.values()) - 1.0) < 1e-9


def test_same_seed_same_result():
    assert plant(T, "place", random.Random(5)) == plant(T, "place", random.Random(5))


def test_figure_and_puntillo_never_on_grace_units():
    for kind in ("figure", "puntillo"):
        for planted, rec in seeds(kind, 60):
            col = parse(planted).columns[rec["column"]]
            unit = col.parts[rec["pentagrama"]][rec["unit"]]
            assert unit.size not in ("gr", "gr/")


def test_figure_on_a_grupo_keeps_the_grupo_valid():
    seen = 0
    for planted, rec in seeds("figure", 80):
        if rec["variant"].startswith("linea"):
            seen += 1
            assert not [p for p in validate(parse(planted)) if p.level == "error"]
    assert seen


def test_place_is_a_step_or_two_and_keeps_the_sign():
    t = "ann 1\nctx U=treble L=bass key=0\nU: #C6:4\n"
    for s in range(10):
        planted, rec = plant(t, "place", random.Random(s))
        head = parse(planted).columns[0].parts["U"][0].heads[0]
        assert head.sign == "#"
        assert abs(head.step - 42) in (1, 2)


def test_bar_lost_is_not_the_last_line_and_added_is_inside_a_compas():
    for planted, rec in seeds("bar", 60):
        a, b = parse(T), parse(planted)
        if rec["variant"] == "lost":
            assert len(b.lines) == len(a.lines) - 1
            assert rec["line"] < len(a.lines) - 1
        else:
            assert len(b.lines) == len(a.lines) + 1
            assert b.lines[rec["line"]].kind == "bar"
            assert isinstance(b.lines[rec["line"] + 1], Column) and isinstance(b.lines[rec["line"] - 1], Column)


def test_lost_clef_renames_the_heads_after_it():
    t = "ann 1\nctx U=treble L=bass key=0\nL: C3:4\nclef L treble\nL: C5:4\n"
    for s in range(20):
        out = plant(t, "clave", random.Random(s))
        planted, rec = out
        check(t, planted, rec)
        if rec["variant"] == "lost":
            assert "clef" not in planted
            assert planted.strip().split("\n")[-1] == "L: E3:4"  # C5 on the treble pentagrama (place 5) is E3 under the old bass clef
            return
    pytest.fail("no lost clef planted")


def test_no_site_gives_none():
    t = "ann 1\nctx U=treble key=0\nU: C5:1\n"
    assert plant(t, "bar", random.Random(0)) is None
    assert plant(t, "puntillo", random.Random(0)) is not None
    assert plant(t, "clave", random.Random(1)) is not None


def test_unknown_kind_refused():
    with pytest.raises(ValueError):
        plant(T, "nope", random.Random(0))


def test_mixed_follows_freq():
    kinds = Counter(plant_mixed(T, random.Random(s))[1]["kind"] for s in range(400))
    assert set(kinds) <= set(KINDS)
    assert kinds["extra-note"] > kinds["bar"]


def test_data_splits():
    assert len(data.crops("train")) == 642
    assert len(data.crops("val")) == 190
    assert not set(data.crops("train")) & set(data.crops("val"))
    with pytest.raises(ValueError):
        data.crops("test")


def test_property_every_truth_every_kind(capsys):
    """THE KEY TEST: for every truth of train and val and every kind, the fix of the planted text gives the truth back."""
    cases = fails = 0
    widest: Counter = Counter()
    no_site: Counter = Counter()
    per_kind: Counter = Counter()
    for split in ("train", "val"):
        for crop in data.crops(split):
            truth = data.truth(crop)
            norm = canonical(parse(truth))
            base = probs(truth)
            for kind in KINDS:
                out = plant(truth, kind, random.Random(f"20261212:{split}:{crop}:{kind}"))
                if out is None:
                    no_site[kind] += 1
                    continue
                planted, rec = out
                cases += 1
                per_kind[kind] += 1
                ok = (
                    canonical(parse(planted)) != norm
                    and canonical(parse(apply(planted, rec["fix"]))) == norm
                    and not probs(planted) - base
                )
                a, b = apply(truth, []).splitlines(), planted.splitlines()
                changed = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal")
                widest[kind] = max(widest[kind], changed)
                ok = ok and changed >= 1 and (kind == "clave" or changed <= 6)
                if not ok:
                    fails += 1
                    print("FAIL", crop, kind, rec["variant"])
    with capsys.disabled():
        print(f"\nproperty: {cases} cases, {fails} failures; planted per kind {dict(per_kind)}; no site {dict(no_site)}; widest diff in lines {dict(widest)}")
    assert fails == 0
    assert cases > 5000
    assert sum(no_site.values()) < 0.05 * (cases + sum(no_site.values()))
