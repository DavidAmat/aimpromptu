"""The synthetic crops end to end (aitu_ocr.synth.make): every hard case of the format draws and passes the checks,
and the labels have the form of synth-spec.md section 4."""

import pytest

pytest.importorskip("verovio")

from aitu_ocr.annotation import parse, placed_heads
from aitu_ocr.synth import make
from aitu_ocr.synth.classes import CLASSES, HEADS

H = "ann 1\nctx U=treble L=bass key=0\n"
CASES = {
    "partial_left": H + "U: C5:8 up b1\nU: D5:16 up b1=2/1\nU: E5:8 up b1\nbar\n",
    "partial_right": H + "U: C5:8 up b1\nU: D5:16 up b1=1/2\nU: E5:8 up b1\nbar\n",
    "dotted_rhythm": H + "U: C5:8. up b1\nU: D5:16 up b1\nU: E5:16 dn b2\nU: F5:8. dn b2\nbar\n",
    "sub_3_3": H + "".join(f"U: {p}:16 up b1{c}\n" for p, c in (("C5", ""), ("D5", ""), ("E5", "=2/1"),
                                                                ("F5", "=1/2"), ("G5", ""), ("A5", ""))) + "bar\n",
    "from_left": H + "U: C5:8 dn b1=1/1\nU: D5:8 dn b1=1/0\nU: E5:4 dn\nbar\n",
    "to_right": H + "U: E5:4 dn\nU: C5:16 up b1\nU: D5:16 up b1=2/2\nbar\n",
    "across_bar": H + "U: C5:4 up\nU: D5:8 up b1\nbar\nU: E5:8 up b1\nU: F5:4 up\nbar\n",
    "cross_staff": H + "U: E4:8 dn b1\nL: G3:8 up b1\nU: C5:8 dn b1\nL: C3:8 up b1\nbar\n",
    "cross_stem": H + "U: E4,G4:8 up b1 L: C3,G3:8 up b1\nU: A4:8 up b1\nbar\n",
    "two_voices": H + "U: C5:2 up E4:8 dn b1\nU: F4:8 dn b1\nU: G4:8 dn b1\nU: A4:8 dn b1\nbar\n",
    "again": H + "U: E5:16 dn b1 =E5:8 up b2\nU: G5:16 dn b1\nU: C6:16 dn b1 =C6:8 up b2\nU: G5:16 dn b1\nbar\n",
    "grace": H + "U: B4:8 up gr/\nU: C5:4 dn\nU: D5:16 up b1 gr\nU: E5:16 up b1 gr\nU: F5:4 dn\nbar\n",
    "small_in_time": H + "U: C5:8 up b1 sm L: C3:4 up\nU: D5:8 up b1 sm\nbar\n",
    "redonda_beside_chord": H + "U: C4,E4:2 up G4:1\nU: F4:2 up\nbar\n",
    "clef_in_grupo": H + "U: C5:8 dn b1\nU: A4:8 dn b1\nclef U bass\nU: C4:8 dn b1\nU: A3:8 dn b1\nbar\n",
    "clef_before_bar": H + "L: C3:2 up\nclef L treble\nbar\n",
    "start_of_line": "ann 1\nctx U=treble L=bass key=3b\nclef U treble\nclef L bass\nkey 3b\nU: G4:4 L: E2:4\nbar\n",
    "key_change": H + "U: C5:2 L: C3:2\nbar double\nkey 2#\nU: D5:2 L: D3:2\nbar\n",
    "key_in_compas": H + "U: C5:4 L: C3:4\nkey 3b\nU: D5:4 L: D3:4\nbar\n",
    "key_cancel_in_compas": H.replace("key=0", "key=3#") + "U: C5:4 L: C3:4\nkey 0\nU: D5:4 L: D3:4\nbar\n",
    "key_cancel_flats": H.replace("key=0", "key=5b") + "U: C5:4 L: C3:4\nkey 0\nU: D5:4 L: D3:4\nbar\n",
    "trzz_short_last": H + "U: C5:4 L: C3:4\nU: D5:8 L: D3:8\nL: E3:16 trzz\nbar\n",
    "trzz_16th_alone": H + "U: C5:4\nU: D5:16 trzz\nbar\n",
    "bar_kinds": H + "U: C5:4\nbar repeat-end\nU: D5:4\nbar repeat-start\nU: E5:4\nbar final\n",
    "octava": H + "U: C5:4\n8va U start\nU: D6:4\nU: E6:4\n8va U end\nU: C5:4\nbar\n",
    "octava_start_only": H + "U: C5:4\n8va U start\nU: D6:4\nbar\n",
    "octava_end_only": H + "U: D6:4\n8va U end\nU: C5:4\nbar\n",
    "octava_below": H + "L: C3:4\n8vb L start\nL: C2:4\nL: D2:4\n8vb L end\nbar\n",
    "trills": H + "U: C5:4 tr\nU: D5:4 zz#\nU: E5:2 trzzb L: C3:8\nL: E3:8\nL: G3:8\nzzend U\n"
                  "U: D5:16 up b1 gr\nU: E5:16 up b1 gr\nU: F5:4\nbar\n",
    "tuplets": H + "U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nU: F5:4 t2=3 L: C3:4\nU: G5:8 t2=3\nbar\n",
    "tie_in": H + "U: ~C5:4 L: ~C3,~G3:2\nU: D5:4\nbar\nU: ~D5:2 L: C3:2\nbar\n",
    "extra_small_staff": "ann 1\nctx X=treble,small U=treble L=bass key=0\nX: C5:8 up b1 U: C5:4 L: C3:4\nX: D5:8 up b1\nbar\n",
    "ledger_lines": H + "U: C4:4 L: E4:4\nU: A5,C6:4 L: C2:4\nbar\n",
    "accidentals": H + "U: #F4,bB4,nD5:4 L: xF3:4\nU: bbB4:4\nbar\n",
    "empty_compas": H + "bar\n",
}


@pytest.mark.parametrize("font", ["Leipzig", "Leland", "Petaluma"])
@pytest.mark.parametrize("name", sorted(CASES))
def test_hard_case_draws_and_passes(name, font):
    s = make(CASES[name], font=font)
    assert s.problems == [], [str(p) for p in s.problems]


def test_label_form():
    s = make(CASES["trills"], font="Bravura", sample_id="x", seed=7)
    lab = s.labels
    assert lab["id"] == "x" and lab["engine"] == "verovio" and lab["font"] == "Bravura" and lab["seed"] == 7
    assert lab["size"] == [s.image.shape[1], s.image.shape[0]]
    assert [st["name"] for st in lab["staves"]] == ["U", "L"]
    for st in lab["staves"]:
        assert len(st["lines"]) == 5 and abs((st["lines"][4] - st["lines"][0]) / 4 - 24) < 0.5
    w, h = lab["size"]
    for o in lab["objects"]:
        assert o["cls"] in CLASSES
        x0, y0, x1, y1 = o["box"]
        assert 0 <= x0 <= x1 <= w and 0 <= y0 <= y1 <= h
        if o["in_truth"]:
            assert o["ann"] is not None and "line" in o["ann"]
        else:
            assert o["ann"] is None or o["cls"] in ("barline",)
    stems = [o for o in lab["objects"] if o["cls"] == "stem"]
    assert all(o["dir"] in ("up", "dn") and len(o["tip"]) == 2 for o in stems)


def test_heads_one_per_annotation_head():
    text = CASES["two_voices"]
    s = make(text)
    heads = [o for o in s.labels["objects"] if o["cls"] in HEADS and o["in_truth"]]
    assert len(heads) == len([p for p in placed_heads(parse(text)) if not p.head.again])


def test_px_per_space_scales_the_image():
    a = make(CASES["sub_3_3"], px_per_space=24)
    b = make(CASES["sub_3_3"], px_per_space=36)
    assert abs(b.image.shape[1] / a.image.shape[1] - 1.5) < 0.03
    st = b.labels["staves"][0]["lines"]
    assert abs((st[4] - st[0]) / 4 - 36) < 0.5 and b.problems == []


def test_beams_one_object_per_piece():
    s = make(CASES["sub_3_3"])
    beams = [o for o in s.labels["objects"] if o["cls"] == "beam"]
    # one primary over 6 stems, two secondary pieces of 3 stems
    assert len(beams) == 3
    assert sorted(len(b["units"]) for b in beams) == [3, 3, 6]
    assert {b["grupo"] for b in beams} == {1}


def test_partial_beam_mirrored_to_the_annotated_side():
    s = make(CASES["partial_right"])
    assert s.fixes and s.problems == []
    short = [b for b in s.labels["objects"] if b["cls"] == "beam" and len(b["units"]) == 1]
    assert len(short) == 1 and short[0]["units"][0]["line"] == 4


def test_neighbours_and_start_of_system_are_not_in_truth():
    s = make(CASES["from_left"])
    others = [o for o in s.labels["objects"] if not o["in_truth"]]
    assert others and all(o["ann"] is None for o in others)
    # the clef and armadura of Verovio's start of the system are cut away
    assert not any(o["cls"].startswith("clef") for o in s.labels["objects"])


def test_the_whole_example_set_draws():
    """A real ground truth with clefs, armadura, grupos across the hands and a grace note."""
    from pathlib import Path

    path = Path(__file__).parents[1] / "dataset" / "examples" / "ann" / "02-grupos-concerto1-semicorcheas.ann"
    s = make(path.read_text(), font="Gootville")
    assert s.problems == []
    assert sum(o["cls"] == "beam" for o in s.labels["objects"]) == 12


def test_tuplet_bracket_has_ink_and_is_clutter():
    # render.patch strokes SVG polylines: a tuplet bracket is drawn (ink in the image) and labelled as clutter
    import numpy as np

    from aitu_ocr.synth.mei import Clutter
    text = H + "U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nbar\n"
    ref = make(text)
    s = make(text, clutter=[Clutter("control", '<tupletSpan startid="#u3U0" endid="#u5U0" num="3" numbase="3" staff="1" '
                                               'num.visible="false" bracket.visible="true"/>', measure=0)])
    assert s.problems == [], [str(p) for p in s.problems]
    br = [o for o in s.labels["objects"] if o["cls"] == "tuplet_bracket"]
    assert br and not any(o["in_truth"] for o in br)
    assert "<polyline" in s.svg
    x0, y0, x1, y1 = (int(round(v)) for v in br[0]["box"])
    assert (s.image[y0:y1 + 1, x0:x1 + 1] < 128).any()
    assert s.ann == ref.ann
    assert int((s.image < 128).sum()) > int((ref.image < 128).sum())


@pytest.mark.parametrize("key", ["3#", "5b", "7#", "1b"])
def test_key_zero_inside_a_compas_draws_the_cancelling_naturals(key):
    # Verovio draws nothing for `key 0` inside a compás: the converter writes the naturals itself, at the places of
    # the armadura they cancel, owned by the line of the key mark, role "key"
    s = make(H.replace("key=0", f"key={key}") + "U: C5:4 L: C3:4\nkey 0\nU: D5:4 L: D3:4\nbar\n")
    assert s.problems == [], [str(p) for p in s.problems]
    nat = [o for o in s.labels["objects"] if o["cls"] == "accid_natural" and o.get("role") == "key"]
    n = int(key[:-1])
    assert len(nat) == 2 * n and all(o["in_truth"] and o["ann"] == {"line": 4} for o in nat)
    # the same places as the armadura they cancel, when that is drawn inside a compás (Verovio's own places)
    ref = make(H + "U: C5:4 L: C3:4\nkey " + key + "\nU: D5:4 L: D3:4\nbar\n")
    assert ref.problems == []

    def rel(smp, cls):
        st = smp.labels["staves"]
        out = []
        for o in smp.labels["objects"]:
            if o["cls"] == cls and o.get("role") == "key":
                k = 0 if o["c"][1] < (st[0]["lines"][4] + st[1]["lines"][0]) / 2 else 1
                out.append((k, round((o["c"][1] - st[k]["lines"][0]) / 24, 2)))
        return sorted(out)

    got, want = rel(s, "accid_natural"), rel(ref, "accid_sharp" if "#" in key else "accid_flat")
    assert [k for k, _ in got] == [k for k, _ in want]
    # a natural and a sharp are centred alike; a flat's box sits about half a space lower than its place
    tol = 0.05 if "#" in key else 0.75
    assert all(abs(a - b) <= tol for (_, a), (_, b) in zip(got, want)), (got, want)


def test_key_zero_with_no_armadura_to_cancel_is_refused():
    from aitu_ocr.synth.mei import Unsupported
    with pytest.raises(Unsupported):
        make(H + "U: C5:4 L: C3:4\nkey 0\nU: D5:4 L: D3:4\nbar\n")


@pytest.mark.parametrize("fig", ["8", "16", "32", "16."])
def test_trzz_on_a_short_last_column_draws_its_wavy_line(fig):
    s = make(H + f"U: C5:4\nU: D5:{fig} trzz\nbar\n")
    assert s.problems == [], [str(p) for p in s.problems]
    wav = [o for o in s.labels["objects"] if o["cls"] == "trill_wavy" and o["in_truth"]]
    assert len(wav) == 1 and wav[0]["box"][2] > wav[0]["box"][0]
    assert "trzz" in s.ann


GANCHO = H + ("U: F4:16 dn b1 @gancho L: G2,B2:2 up\nU: A4:16 dn b1\nU: B4:16 dn b1 @gancho\nU: E5:16 dn b1\n"
              "U: D5:16 dn b2\nU: C5:16 dn b2\nbar\n")


def test_gancho_note_is_one_head_with_an_ignored_stem_and_flag():
    from aitu_ocr.synth import compose
    s = make(GANCHO.replace(" @gancho", ""), clutter=compose.extras(GANCHO)["clutter"])
    assert s.problems == [], [str(p) for p in s.problems]
    objs = s.labels["objects"]
    heads = [o for o in objs if o["cls"] in HEADS]
    assert len(heads) == 8 and all(o["in_truth"] for o in heads)  # no second head on the true one
    ign = [o for o in objs if o.get("ignored")]
    assert sorted(o["cls"] for o in ign) == ["flag"] * 2 + ["stem"] * 2
    assert all(not o["in_truth"] for o in ign)
    assert {(o["ann"]["line"], o["ann"]["part"], o["ann"]["unit"]) for o in ign} == {(3, "U", 0), (5, "U", 0)}
    assert all(o["dir"] == "up" for o in ign if o["cls"] == "stem")  # opposite to the unit's own stem (dn)
    assert s.ann == make(GANCHO.replace(" @gancho", "")).ann


def test_parentheses_around_a_sign_are_labelled_paren_clutter():
    from aitu_ocr.synth.classes import CLASSES, CLUTTER
    from aitu_ocr.synth.mei import Clutter
    assert "paren" in CLUTTER and CLASSES[-1] == "paren"  # appended: the indices of the other classes did not move
    text = H + "U: #C5,G5:4 L: C3:4\nbar\n"
    ref = make(text)
    s = make(text, clutter=[Clutter("attr", 'enclose="paren"', unit=(3, "U", 0, 0))])
    assert s.problems == [], [str(p) for p in s.problems]
    par = [o for o in s.labels["objects"] if o["cls"] == "paren"]
    assert len(par) == 2 and not any(o["in_truth"] for o in par) and all(o["ann"] is None for o in par)
    sign = next(o for o in s.labels["objects"] if o["cls"] == "accid_sharp")
    assert par[0]["box"][2] <= sign["box"][0] + 2 and par[1]["box"][0] >= sign["box"][2] - 2  # one each side
    assert s.ann == ref.ann


def test_overlay_staff_lines_follow_the_rotation_of_the_noise():
    import numpy as np

    from aitu_ocr.synth import noise
    from aitu_ocr.synth.__main__ import overlay, staff_line_points
    s = make(H + "U: C5:4 L: C3:4\nU: D5:2 L: D3:2\nU: E5:4 L: E3:4\nbar\n")
    p = noise.off_params()
    p["geom"].update(on=True, rotate=2.0)
    img, lab = noise.apply(s.image, s.labels, p, np.random.default_rng(0))

    def ink_share(points):
        hit = 0
        for x, y in points:
            xi, yi = int(round(x)), int(round(y))
            if 1 <= yi < img.shape[0] - 1 and 0 <= xi < img.shape[1]:
                hit += int(img[yi - 1:yi + 2, xi].min() < 140)
        return hit / len(points)

    st = lab["staves"][0]
    tilted = staff_line_points(lab, st, st["lines"][2], img.shape[1])
    flat = [(x, st["lines"][2]) for x, _ in tilted]
    assert tilted[-1][1] - tilted[0][1] > 5  # 2 degrees over the width of the crop
    assert ink_share(tilted) > 0.9 and ink_share(flat) < 0.6
    assert staff_line_points(s.labels, s.labels["staves"][0], 10.0, 100)[0][1] == 10.0  # no noise: flat
    assert overlay(img, lab).size == (img.shape[1] * 2, img.shape[0] * 2)
