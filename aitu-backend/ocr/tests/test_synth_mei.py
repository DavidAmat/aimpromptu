"""The converter .ann -> MEI of the synthetic crops (aitu_ocr.synth.mei)."""

import re

import pytest

pytest.importorskip("verovio")

from aitu_ocr.annotation import parse, resolve
from aitu_ocr.synth.mei import Clutter, Unsupported, to_mei

H = "ann 1\nctx U=treble L=bass key=0\n"


def _onset_order(mei: str) -> list[str]:
    return re.findall(r'xml:id="(u\d+[A-Z]\d+)"', mei)


def test_truth_equals_input_and_lines_point_to_the_text():
    text = H + "U: C5:8 up b1 L: C3:4\nU: D5:8 up b1\nU: E5:4\nbar\n"
    doc = to_mei(text)
    assert resolve(parse(doc.text)).lines == resolve(parse(text)).lines
    assert doc.changes == []
    # the owner of the first U unit is on line 3 of the truth text
    assert doc.owners["u3U0"] == {"line": 3, "part": "U", "unit": 0, "head": 0}
    assert doc.text.splitlines()[2].startswith("U: C5:8")


def test_every_column_has_its_own_onset_in_order():
    doc = to_mei(H + "U: C5:2 L: C3:8\nL: D3:8\nL: E3:8\nU: G5:4 L: F3:8\nbar\n")
    # the units are written in the layers with spaces; the beamSpan-free text keeps the column order per layer
    assert _onset_order(doc.mei).index("u3U0") < _onset_order(doc.mei).index("u6U0")
    assert "<space" in doc.mei


def test_subgroup_3_3_gets_breaksec():
    doc = to_mei(H + "".join(f"U: {p}:16 up b1{c}\n" for p, c in
                             (("C5", ""), ("D5", ""), ("E5", "=2/1"), ("F5", "=1/2"), ("G5", ""), ("A5", ""))) + "bar\n")
    assert re.search(r'xml:id="u5U0" breaksec="1"', doc.mei)
    assert doc.mei.count("<beamSpan") == 1
    assert doc.expected_counts["u5U0"] == (2, 1)


def test_grupo_from_and_to_outside_uses_neighbour_notes():
    doc = to_mei(H + "U: C5:8 dn b1=1/1\nU: D5:8 dn b1=1/1\nbar\n")
    span = re.search(r'<beamSpan[^>]*plist="([^"]+)"', doc.mei).group(1).split()
    assert span[0] == "#xleftg1" and span[-1] == "#xrightg1"
    assert "xleftg1" not in doc.owners  # a neighbour is not in truth


def test_grupo_from_the_line_before_is_refused():
    with pytest.raises(Unsupported) as e:
        to_mei("ann 1\nctx U=treble L=bass key=0\nclef U treble\nclef L bass\nU: C5:8 up b1=1/1\nU: D5:8 up b1\nbar\n")
    assert e.value.reason == "grupo from the line before"


def test_cross_staff_stem_is_one_chord():
    doc = to_mei(H + "U: E4,G4:8 up b1 L: C3,G3:8 up b1\nU: A4:8 up b1\nbar\n")
    chord = re.search(r'<chord xml:id="u3U0"[^>]*>(.*?)</chord>', doc.mei).group(1)
    assert chord.count('staff="2"') == 2 and chord.count("<note") == 4
    assert doc.also["u3U0"] == [{"line": 3, "part": "L", "unit": 0}]


def test_only_printed_signs_are_drawn():
    doc = to_mei("ann 1\nctx U=treble L=bass key=3b\nU: B4:4 nE5:4\nbar\n")
    assert doc.mei.count("<accid ") == 1 and 'accid="n"' in doc.mei
    assert "accid.ges" not in doc.mei


def test_start_of_line_marks_are_the_staff_definitions():
    doc = to_mei("ann 1\nctx U=treble L=bass key=2#\nclef U treble\nclef L bass\nkey 2#\nU: D5:4\nbar\n")
    assert doc.first_of_line
    assert 'key.sig="2s"' in doc.mei and 'symbol="brace"' in doc.mei
    assert doc.start_marks[(1, "clef")] == 3 and doc.start_marks[(2, "keySig")] == 5
    assert all(mi.role != "left" for mi in doc.measures)


def test_clef_change_goes_into_every_layer():
    doc = to_mei(H + "U: C5:2 up E4:8 dn b1\nU: F4:8 dn b1\nclef U bass\nU: G3:8 dn b1\nU: A3:8 dn b1\nbar\n")
    assert doc.mei.count('shape="F" line="4"/>') >= 1
    assert 'visible="false"' in doc.mei  # the copy in the other layer


def test_tie_from_the_line_before_is_dropped_and_reported():
    doc = to_mei("ann 1\nctx U=treble L=bass key=0\nclef U treble\nclef L bass\nU: ~C5:4\nbar\n")
    assert "~" not in doc.text and doc.changes


def test_tie_from_the_compas_before_in_the_crop():
    doc = to_mei(H + "U: D5:4\nbar\nU: ~D5:2\nbar\n")
    assert re.search(r'<tie xml:id="ti5U0_0" startid="#u3U0" endid="#u5U0"/>', doc.mei)


def test_marks_after_the_last_bar_are_refused():
    with pytest.raises(Unsupported):
        to_mei(H + "U: C5:4\nbar\nclef U bass\n")


def test_trills_octavas_tuplets():
    doc = to_mei(H + "U: C5:4 tr#\nU: D5:4 zz\n8va U start\nU: E6:2 trzz L: C3:8 up b1 t1=3\nL: D3:8 up b1 t1=3\n"
                 "L: E3:8 up b1 t1=3\nzzend U\n8va U end\nU: F5:4\nbar\n")
    assert 'accidupper="s"' in doc.mei and 'form="upper"' in doc.mei and 'extender="true"' in doc.mei
    assert re.search(r'<octave [^>]*dis="8" dis.place="above"', doc.mei)
    assert re.search(r'<tupletSpan [^>]*num="3" numbase="3"[^>]*bracket.visible="false"', doc.mei)


def test_empty_compas():
    doc = to_mei(H + "bar\n")
    assert [mi.role for mi in doc.measures] == ["left", "target", "right"]


def test_hooks_neighbour_and_clutter():
    left = H + "U: D5:4\nU: C5:8\n"
    doc = to_mei(H + "U: C5:4\nU: D5:4\nbar\n", left=left,
                 clutter=[Clutter("control", '<slur startid="#{unit:3:U:0}" endid="#{unit:4:U:0}"/>'),
                          Clutter("attr", 'artic="stacc"', unit=(4, "U", 0))])
    assert 'xml:id="xm0c0U0"' in doc.mei
    assert re.search(r'<slur xml:id="z0" startid="#u3U0" endid="#u4U0"/>', doc.mei)
    assert 'xml:id="u4U0" artic="stacc"' in doc.mei


def test_hollow_variant_does_not_change_the_truth():
    text = H + "U: C5:8 up b1\nU: D5:8 up b1\nbar\n"
    doc = to_mei(text, variants={"hollow": {(3, "U", 0)}})
    assert 'head.fill="void"' in doc.mei and doc.text == to_mei(text).text
