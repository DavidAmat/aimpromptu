"""Mutations (aitu_ocr.synth.mutate): every output is a valid annotation that differs from the input; each mutation
keeps what it must keep; the generator draws most outputs."""

from pathlib import Path

import numpy as np
import pytest

from aitu_ocr.annotation import parse, placed_heads, validate, write
from aitu_ocr.synth import mutate

EXAMPLES = Path(__file__).resolve().parents[1] / "dataset" / "examples" / "ann"
FILES = sorted(p for p in EXAMPLES.glob("*.ann") if not p.name.startswith("14-"))  # 14 is a PDF of the test split
TEXT = """ann 1
ctx U=treble L=bass key=2b
U: #C5:8 up b1 L: C3,E3,G3:4 dn
U: D5:16 up b1
U: E5:16 up b1
U: F5:16 up b1
U: G5:16 up b1
U: A5:16 up b1
U: B5:16 up b1
bar
U: G5:4 dn tr L: G2:8 up b2
L: D3:8 up b2
U: A4,C5,#E5:4. up L: C3:2 dn
U: B4:8 gr/
U: C5:8 dn
bar
"""


def _errors(text):
    return [p for p in validate(parse(text)) if p.level == "error"]


@pytest.mark.parametrize("name", list(mutate.MUTATIONS))
def test_each_mutation_valid_and_different(name):
    applied = 0
    for f in [None, *FILES]:
        text = TEXT if f is None else f.read_text()
        for seed in range(3):
            try:
                out = mutate.mutate(text, np.random.default_rng(seed), strength=0.0, only=[name])
            except ValueError:
                continue
            applied += 1
            assert not _errors(out), (name, f, out)
            assert write(parse(out)) != write(parse(text))
    assert applied >= 10, f"{name} applied only {applied} times"


def test_mutations_lists_what_applies():
    names = mutate.mutations(TEXT)
    assert {"shift_staff", "signs", "regroup", "chord_head", "barlines", "octava", "trill"} <= set(names)
    # no grupo of three or more stems and no three equal units: no printed number can be added
    plain = "ann 1\nctx U=treble L=bass key=0\nU: C5:4\nU: D5:2\nbar\n"
    assert "tuplet" not in mutate.mutations(plain)
    assert "regroup" not in mutate.mutations(plain)


def test_mutate_is_repeatable_and_strength_adds():
    a = mutate.mutate(TEXT, np.random.default_rng(5))
    b = mutate.mutate(TEXT, np.random.default_rng(5))
    assert a == b
    with pytest.raises(ValueError):
        mutate.mutate("ann 1\nctx U=treble L=bass key=0\nbar\n", np.random.default_rng(0), only=["regroup"])


def _places(text):
    return [(ph.staff, ph.place) for ph in placed_heads(parse(text))]


def test_shift_staff_moves_every_head_of_one_staff_alike():
    for seed in range(10):
        out = mutate.mutate(TEXT, np.random.default_rng(seed), strength=0.0, only=["shift_staff"])
        before, after = _places(TEXT), _places(out)
        assert len(before) == len(after)
        deltas = {}
        for (s0, p0), (s1, p1) in zip(before, after):
            assert s0 == s1
            deltas.setdefault(s0, set()).add(p1 - p0)
        assert all(len(d) == 1 for d in deltas.values())
        assert sum(1 for d in deltas.values() if d != {0}) == 1
        assert all(-10 <= p <= 18 for _, p in after)


def test_shift_staff_reaches_ledger_lines_often():
    far = 0
    for seed in range(40):
        out = mutate.mutate(TEXT, np.random.default_rng(seed), strength=0.0, only=["shift_staff"])
        if any(p >= 14 or p <= -4 for _, p in _places(out)):
            far += 1
    assert far >= 12  # 3 ledger lines or more in at least 30 % of the outputs


@pytest.mark.parametrize("name", ["context_clef", "clef_change"])
def test_clefs_keep_the_places(name):
    for seed in range(10):
        out = mutate.mutate(TEXT, np.random.default_rng(seed), strength=0.0, only=[name])
        assert _places(out) == _places(TEXT)
        assert out != TEXT


def test_regroup_sub_grupo_and_short_beam():
    seen = set()
    for seed in range(30):
        out = mutate.mutate(TEXT, np.random.default_rng(seed), strength=0.0, only=["regroup"])
        if "=2/1" in out or "=1/2" in out or "=2/0" in out or "=0/2" in out:
            seen.add("counts")
        if " b3" in out:
            seen.add("cut")
    assert seen == {"counts", "cut"}


def test_trzz_gets_its_zzend():
    text = "ann 1\nctx U=treble L=bass key=0\nU: C5:2 L: C3:8\nL: D3:8\nL: E3:8\nbar\n"
    for seed in range(30):
        out = mutate.mutate(text, np.random.default_rng(seed), strength=0.0, only=["trill"])
        if "trzz" in out:
            staff = "U" if "U: C5:2 trzz" in out or "C5:2 trzz" in out else "L"
            assert f"zzend {staff}" in out
            assert not [p for p in validate(parse(out)) if p.level == "warning"]


def test_drawn_share_per_mutation():
    """Each mutation: at least half of its outputs drawn with no failed check (on the examples the generator draws)."""
    pytest.importorskip("verovio")
    from aitu_ocr.synth import make
    from aitu_ocr.synth.mei import Unsupported

    sources = []
    for f in FILES[:12]:
        text = f.read_text()
        try:
            if make(text).ok:
                sources.append(text)
        except Unsupported:
            pass
    shares = {}
    for name in mutate.MUTATIONS:
        ok = total = 0
        for i, text in enumerate(sources):
            try:
                out = mutate.mutate(text, np.random.default_rng(i), strength=0.0, only=[name])
            except ValueError:
                continue
            total += 1
            try:
                ok += make(out).ok
            except Unsupported:
                pass
        shares[name] = ok / total if total else 1.0
    assert all(v >= 0.5 for v in shares.values()), shares


def test_rest_column_mutation_writes_a_rest_line_not_inside_a_grupo():
    seen = 0
    for seed in range(20):
        out = mutate.mutate(TEXT, np.random.default_rng(seed), strength=0.0, only=["rest_column"])
        ann = parse(out)
        lines = ann.lines
        for i, x in enumerate(lines):
            if getattr(x, "kind", None) == "rest":
                seen += 1
                before = {u.grupo for y in lines[:i] if hasattr(y, "parts") for us in y.parts.values() for u in us if u.grupo}
                after = {u.grupo for y in lines[i + 1:] if hasattr(y, "parts") for us in y.parts.values() for u in us if u.grupo}
                assert not (before & after), out
        assert not _errors(out)
        assert not [p for p in validate(ann) if p.code == "rest-in-grupo"], out
    assert seen >= 10


def test_third_staff_mutation_makes_three_normal_pentagramas():
    out = parse(mutate.mutate(TEXT, np.random.default_rng(3), strength=0.0, only=["third_staff"]))
    assert out.staff_names == ["U", "L", "X"] and not any(s.small for s in out.staves)
    assert any("X" in x.parts for x in out.lines if hasattr(x, "parts"))


def test_key_mark_at_the_start_of_the_crop_keeps_the_context_key():
    found = 0
    for seed in range(40):
        try:
            out = mutate.mutate(TEXT, np.random.default_rng(seed), strength=0.0, only=["key_mark"])
        except ValueError:
            continue
        ann = parse(out)
        if getattr(ann.lines[0], "kind", None) == "key":
            found += 1
            assert ann.key == "2b" and ann.lines[0].value != "2b"
    assert found >= 3


def test_no_mutation_writes_a_number_over_notes_with_no_linea_gruesa():
    for seed in range(40):
        try:
            out = mutate.mutate(TEXT, np.random.default_rng(seed), strength=1.0, only=["tuplet"])
        except ValueError:
            continue
        for x in parse(out).lines:
            if hasattr(x, "parts"):
                for us in x.parts.values():
                    for u in us:
                        assert u.number is None or u.grupo is not None, out
