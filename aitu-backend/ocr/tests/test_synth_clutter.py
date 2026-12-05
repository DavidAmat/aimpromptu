"""Clutter (aitu_ocr.synth.clutter): every kind is drawn, labelled by its class, fails no check and leaves the truth as
it is without clutter."""

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("verovio")

from aitu_ocr.synth import clutter, make
from aitu_ocr.synth.mei import Clutter, to_mei

# not the first compás of a línea (a left neighbour), a bar line at the end (a right neighbour); chords, signs, a
# puntillo, a printed number, two equal heads in a row, a column where the upper hand is silent
TEXT = """ann 1
ctx U=treble L=bass key=1#
U: #C5:8. up b1 L: C3,E3,G3:4 dn
U: D5:16 up b1
U: E5:8 dn b2 t1=3 L: G2:4 up
U: E5:8 dn b2 t1=3
U: G5:8 dn b2 t1=3
bar
U: G5:8 dn L: C3,G3:4 dn
L: E3:8 up
U: A4,C5,#E5:4 up L: C3:4 up
U: bB4:8 up b3
U: B4:8 up b3
bar
"""
CLS = {"rests": {"rest"}, "slurs": {"slur"}, "ties": {"tie"}, "dynamics": {"dynamic"}, "hairpins": {"hairpin"},
       "articulations": {"staccato", "accent"}, "fingering": {"fingering"}, "text": {"text"}, "pedal": {"pedal"},
       "arpeggio": {"arpeggio"}, "fermata": {"fermata"}, "timesig": {"timesig"}, "tuplet_bracket": {"tuplet_bracket"}}
EXAMPLES = Path(__file__).resolve().parents[1] / "dataset" / "examples" / "ann"


@pytest.fixture(scope="module")
def base():
    s = make(TEXT)
    assert s.ok, [str(p) for p in s.problems]
    return s


def _clutter_classes(s) -> set[str]:
    return {o["cls"] for o in s.labels["objects"] if not o["in_truth"]}


@pytest.mark.parametrize("kind", clutter.KINDS)
def test_each_kind_alone(kind, base):
    if kind == "tuplet_bracket" and not clutter._ok_render_polyline():
        pytest.skip("render.patch gives SVG polylines no stroke: a tuplet bracket would be a label with no ink")
    for seed in range(3):
        plan = clutter.plan(TEXT, np.random.default_rng(seed), density=0.8, kinds={kind})
        assert plan, f"{kind}: nothing planned"
        s = make(TEXT, clutter=plan)
        assert s.problems == [], [str(p) for p in s.problems]
        assert s.ann == base.ann  # the truth is the same as without clutter
        if kind == "parens":  # the parentheses are drawn inside the sign's group (no class of their own)
            assert "E26A" in s.svg or "E26C" in s.svg
        else:
            assert _clutter_classes(s) & CLS[kind], f"{kind}: no object of its class"
        assert not any(o["in_truth"] and o["cls"] in CLS.get(kind, set()) for o in s.labels["objects"])


def test_all_kinds_together(base):
    for seed in range(4):
        plan = clutter.plan(TEXT, np.random.default_rng(seed), density=1.0)
        s = make(TEXT, clutter=plan, font=["Leipzig", "Leland", "Bravura", "Petaluma"][seed])
        assert s.problems == [], [str(p) for p in s.problems]
        assert s.ann == make(TEXT, font=["Leipzig", "Leland", "Bravura", "Petaluma"][seed]).ann
        assert len(_clutter_classes(s)) >= 6


def test_density_scales_and_seed_repeats():
    few = [len(clutter.plan(TEXT, np.random.default_rng(s), density=0.1)) for s in range(10)]
    many = [len(clutter.plan(TEXT, np.random.default_rng(s), density=0.9)) for s in range(10)]
    assert sum(many) > 2 * sum(few)
    a = clutter.plan(TEXT, np.random.default_rng(7), density=0.5)
    b = clutter.plan(TEXT, np.random.default_rng(7), density=0.5)
    assert a == b


def test_unknown_kind():
    with pytest.raises(ValueError):
        clutter.plan(TEXT, np.random.default_rng(0), kinds={"confetti"})


def test_rests_only_in_gaps():
    """A rest at a column goes only where its pentagrama has no head and nothing sounds (U at line 10; L at lines 7,
    12 and 13, after its negras), never on a pentagrama that holds a head of that column."""
    from aitu_ocr.annotation import parse, write

    lines = write(parse(TEXT)).splitlines()
    seen = set()
    for seed in range(10):
        for c in clutter.plan(TEXT, np.random.default_rng(seed), density=1.0, kinds={"rests"}):
            if c.line is not None:
                assert f"{c.staff}:" not in lines[c.line - 1], (c, lines[c.line - 1])
                seen.add((c.line, c.staff))
    assert seen <= {(10, "U"), (7, "L"), (12, "L"), (13, "L")}
    assert (10, "U") in seen


def test_no_tie_into_the_first_head_after_a_bar_line():
    """Such an arc is the `~` of the format: never clutter."""
    text = "ann 1\nctx U=treble L=bass key=0\nU: C5:4\nU: C5:4\nbar\nU: C5:4\nU: D5:4\nbar\n"
    for seed in range(20):
        for c in clutter.plan(text, np.random.default_rng(seed), density=1.0, kinds={"ties", "slurs"}):
            assert 'endid="#{unit:6:U:0}"' not in c.xml and 'endid="#u6U0"' not in c.xml, c.xml


def test_parens_hook_reaches_the_sign_of_one_head():
    doc = to_mei("ann 1\nctx U=treble L=bass key=0\nU: #C5,E5,bG5:4\nbar\n",
                 clutter=[Clutter("attr", 'enclose="paren"', unit=(3, "U", 0, 2))])
    assert doc.mei.count('enclose="paren"') == 1
    assert '<note xml:id="h3U0_2" pname="g" oct="5"><accid enclose="paren" accid="f"/>' in doc.mei


def test_timesig_never_before_a_wavy_line():
    text = "ann 1\nctx U=treble L=bass key=0\nU: C5:4\nbar\nU: C5:2 trzz L: C3:8\nL: D3:8\nzzend U\nU: D5:4\nbar\n"
    for seed in range(10):
        assert clutter.plan(text, np.random.default_rng(seed), density=1.0, kinds={"timesig"}) == []


@pytest.mark.parametrize("name", sorted(p.name for p in EXAMPLES.glob("*.ann") if not p.name.startswith("14-"))[:12])
def test_real_examples_every_kind(name):
    """On the example annotations (not of the test split) every kind together fails no check."""
    text = (EXAMPLES / name).read_text()
    base = make(text)
    if not base.ok:
        pytest.skip("the example itself is not drawn")
    plan = clutter.plan(text, np.random.default_rng(1), density=0.9)
    s = make(text, clutter=plan)
    assert s.problems == [], [str(p) for p in s.problems]
    assert s.ann == base.ann


def test_clutter_rests_never_on_a_column_of_silencios():
    text = "ann 1\nctx U=treble L=bass key=0\nU: C5:8 up L: C3:8 up\nrest 8\nrest 4\nU: E5:8 up L: E3:8 up\nbar\n"
    for seed in range(10):
        plan = clutter.plan(text, np.random.default_rng(seed), density=1.0, kinds={"rests"})
        s = make(text, clutter=plan)
        assert s.problems == [], (seed, [str(p) for p in s.problems])
