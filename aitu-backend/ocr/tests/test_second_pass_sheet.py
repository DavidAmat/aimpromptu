"""The second pass: the fields of the app's sheet "as printed" (README.md of aitu_ocr.second_pass, "Sheet").

Each annotation is made up; the expected values are written by hand. One negra is 500 ms; a column is 40 ms.
"""

from __future__ import annotations

from textwrap import dedent

from aitu_backend.sheet.sheet import frames

from aitu_ocr.second_pass import second_pass


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def at(r, ci: int, staff: str = "U", ui: int = 0, hi: int = 0, ai: int = 0):
    return r.note_of[(ai, ci, staff, ui, hi)]


def clean(r) -> None:
    assert [str(p) for p in r.problems if p.level != "info"] == []
    assert frames.check(r.sheet) == []


def test_counts_and_stems_of_a_sub_grupo():
    r = second_pass([ann("""
        U: C5:16 up b1
        U: D5:16 up b1
        U: E5:16 up b1=2/1
        U: F5:16 up b1=1/2
        U: G5:16 up b1
        U: A5:16 up b1
        bar
    """)])
    clean(r)
    notes = [at(r, i) for i in range(6)]
    assert [n.beam_counts for n in notes] == [(0, 2), (2, 2), (2, 1), (1, 2), (2, 2), (2, 0)]
    assert (
        {n.beam for n in notes} == {1}
        and {n.stem for n in notes} == {1}
        and {n.figure for n in notes} == {16}
    )
    assert "b1=2/1 up" in r.f1_text


def test_stems_down_and_a_unit_with_no_grupo_keep_their_stem():
    r = second_pass([ann("""
        U: C5:4 dn L: C3:8 dn b1
        L: D3:8 dn b1
        U: D5:4
        bar
    """)])
    clean(r)
    assert (at(r, 0).stem, at(r, 2).stem, at(r, 0, "L").stem) == (-1, None, -1)
    assert (at(r, 0).beam, at(r, 0).beam_counts) == (None, None)
    assert [at(r, 0, "L").beam_counts, at(r, 1, "L").beam_counts] == [(0, 1), (1, 0)]


def test_a_head_in_an_upper_and_a_lower_grupo_is_one_head_and_a_second_stem():
    r = second_pass([ann("""
        U: E5:16 dn b1 =E5:8 up b2
        U: G5:16 dn b1
        U: C6:16 dn b1 =C6:8 up b2
        U: G5:16 dn b1
        bar
    """)])
    clean(r)
    e5, e5_stem = at(r, 0), at(r, 0, ui=1)
    assert (e5.stem2, e5.figure, e5.stem, e5.beam_counts) == (False, 16, -1, (0, 2))
    assert (e5_stem.stem2, e5_stem.figure, e5_stem.stem, e5_stem.beam_counts) == (
        True,
        8,
        1,
        (0, 1),
    )
    assert (e5_stem.step, e5_stem.octave, e5_stem.frame) == ("E", 5, e5.frame)
    assert e5.beam != e5_stem.beam
    assert len(r.sounding) == 4 and len(r.sheet.notes) == 6
    assert len(r.pmn["key"]) == 4
    assert r.pmn["lenMs"][0] == 250  # the head sounds as long as its longer stem (the corchea)
    assert "E5:8 b2=0/1 up stem2" in r.f1_text


def test_bar_lines_of_every_kind():
    r = second_pass([ann("""
        U: C5:4
        bar
        U: D5:4
        bar double
        U: E5:4
        bar final
        U: F5:4
        bar repeat-start
        U: G5:4
        bar repeat-end
        U: A5:4
        bar repeat-both
    """)])
    clean(r)
    # 500 ms per compás: 12.5 -> 13, 25, 37.5 -> 38, 50, 62.5 -> 63, 75
    assert r.sheet.bar_lines == [
        (13, "normal"),
        (25, "double"),
        (38, "final"),
        (50, "repeat-start"),
        (63, "repeat-end"),
        (75, "repeat-both"),
    ]
    assert "f25 bar=double" in r.f1_text and "f13 bar\n" in r.f1_text


def test_a_trino_with_its_wavy_line_and_the_notas_de_adorno_after_it():
    """The example of section 8 of the format."""
    r = second_pass([ann("""
        U: E5:2 trzz# L: A2:8 up b1
        L: E3:8 up b1
        L: A3:8 up b1
        L: E3:8 up b1
        zzend U
        U: D5:16 up b2 gr
        U: E5:16 up b2 gr
        bar
    """)])
    clean(r)
    trill = at(r, 0)
    assert (trill.ornaments, trill.trill_acc) == (("trill",), 1)
    assert [at(r, i, "L").frame for i in range(4)] == [0, 6, 13, 19]
    graces = [at(r, 4), at(r, 5)]
    assert [(g.on_ms, g.frame, g.grace, g.grace_after, g.beam) for g in graces] == [
        (880, 22, "unacc", True, 2),  # their own grupo (review 3 of 08): a beam of grace notes only
        (940, 24, "unacc", True, 2),
    ]
    assert trill.trill_end == 20.5  # between the last column it covers (f19) and the next one (f22)
    assert r.sheet.bar_lines == [(25, "normal")]
    assert "trzz" not in r.f1_text and "tr# ~>f20.5" in r.f1_text


def test_tr_zz_and_the_sign_above():
    r = second_pass([ann("""
        U: C5:4 tr
        U: D5:4 zz
        U: E5:4 trn
        U: F5:4 zzb
        bar
    """)])
    clean(r)
    got = [(at(r, i).ornaments, at(r, i).trill_acc, at(r, i).trill_end) for i in range(4)]
    assert got == [
        (("trill",), None, None),
        (("shorttrill",), None, None),
        (("trill",), 0, None),
        (("shorttrill",), -1, None),
    ]


def test_a_wavy_line_with_no_zzend_ends_after_its_own_column():
    r = second_pass([ann("""
        U: C5:4 trzz
        U: D5:4
        bar
        U: E5:4
        U: F5:4 trzz
        bar
    """)])
    clean(r)
    assert at(r, 0).trill_end == 6.5  # between f0 and f13
    assert at(r, 3).trill_end == 44  # between f38 and the end of the passage, f50


def test_small_notes_in_time():
    r = second_pass([ann("""
        U: C5:8 up b1 sm L: C3:4
        U: D5:8 up b1 sm
        U: E5:4
        bar
    """)])
    clean(r)
    assert [at(r, i).print_small for i in range(3)] == [True, True, False]
    assert [at(r, i).on_ms for i in range(3)] == [0, 250, 500]
    assert all(n.grace is None for n in r.sheet.notes)


def test_the_pentagrama_extra_below():
    r = second_pass(
        [
            ann(
                """
        U: C5:4 L: C3:4 X: E3:4
        U: D5:4 L: D3:4 X: F3:4
        bar
    """,
                "U=treble L=bass X=bass,small key=0",
            )
        ]
    )
    clean(r)
    assert (r.sheet.extra_staff.place, r.sheet.extra_staff.small, r.sheet.extra_staff.hand) == (
        "below",
        True,
        2,
    )
    assert r.sheet.clefs == {1: "G2", 2: "F4", 3: "F4"}
    assert (at(r, 0, "X").staff, at(r, 0, "X").midi) == (3, 52)
    assert len(r.sounding) == 6 and len(r.pmn["key"]) == 4
    assert [(p.kind, p.level) for p in r.problems] == [("extra-not-in-pmn", "info")]
    assert "extra X=below,small" in r.f1_text and "X: E3:4" in r.f1_text


def test_the_place_of_the_pentagrama_extra_comes_from_the_context():
    above = second_pass([ann("X: C6:4 U: C5:4\nbar", "X=treble U=treble L=bass key=0")])
    between = second_pass([ann("U: C5:4 X: C4:4\nbar", "U=treble X=treble L=bass key=0")])
    assert (
        above.sheet.extra_staff.place,
        above.sheet.extra_staff.hand,
        above.sheet.extra_staff.small,
    ) == ("above", 1, False)
    assert between.sheet.extra_staff.place == "between"


def test_a_grupo_across_a_bar_line_inside_a_crop():
    r = second_pass([ann("""
        U: C5:8 up b1
        U: D5:8 up b1
        bar
        U: E5:8 up b1
        U: F5:8 up b1
        bar
    """)])
    clean(r)
    notes = [at(r, i) for i in range(4)]
    assert len({n.beam for n in notes}) == 1
    assert [n.beam_counts for n in notes] == [(0, 1), (1, 1), (1, 1), (1, 0)]
    assert r.sheet.bar_lines == [(13, "normal"), (25, "normal")]


def test_a_grupo_of_one_stem_that_goes_on_outside_the_passage_has_no_grupo_in_the_sheet():
    r = second_pass([ann("""
        U: C5:4
        U: D5:8 up b1=0/1
        bar
    """)])
    assert (at(r, 1).beam, at(r, 1).beam_counts) == (None, None)
    assert [p.kind for p in r.problems] == ["grupo-cut"]
    assert frames.check(r.sheet) == []


def test_a_key_change_and_its_column():
    r = second_pass([ann("""
        U: B4:4
        bar
        key 2b
        U: B4:4
        bar
    """)])
    clean(r)
    assert (r.sheet.key, r.sheet.key_changes) == (0, [(13, -2)])
    assert [at(r, 0).alter, at(r, 1).alter] == [0, -1]


def test_marks_at_the_start_of_a_linea_that_agree_with_the_context_change_nothing():
    r = second_pass(
        [
            ann(
                """
        clef U treble
        clef L bass
        key 3b
        U: E5:4
        bar
    """,
                "U=treble L=bass key=3b",
            )
        ]
    )
    clean(r)
    assert (r.sheet.key, r.sheet.key_changes, r.sheet.clef_changes) == (-3, [], [])
    assert "key=3b clefs: R=treble L=bass" in r.f1_text


# ------------------------------------------------------------------ e5: what the drawing needs from the sheet


def test_a_clef_change_before_the_last_bar_is_in_the_sheet_at_the_bar_line():
    """`clef L bass` with no note after it (the print shows it at the end of the compás): the sheet keeps it at the
    frame of the bar line, after the last column (the frames engine draws it before that bar line)."""
    r = second_pass([ann("""
        U: C5:4 L: E4:4
        clef L bass
        bar
    """, "U=treble L=treble key=0")])
    clean(r)
    assert r.sheet.bar_lines == [(13, "normal")]
    assert r.sheet.clef_changes == [(13, 2, "F4")]
    assert max(n.frame for n in r.sheet.notes) < 13
    assert "f13      L: clef=bass" in r.f1_text


def test_notas_de_adorno_keep_their_figures():
    r = second_pass([ann("""
        U: F5:4 up gr
        U: E5:4 dn
        U: C5:16 up gr
        U: A4:4 dn
        U: G4:2 up gr/
        U: F4:4 dn
        bar
    """)])
    clean(r)
    graces = [at(r, 0), at(r, 2), at(r, 4)]
    assert [(g.figure, g.grace, g.beam) for g in graces] == [(4, "unacc", None), (16, "unacc", None), (2, "acc", None)]
    assert "F5:4 up grace" in r.f1_text and "G4:2 up grace/" in r.f1_text


def test_a_grupo_of_notas_de_adorno_after_a_note_keeps_its_figures():
    """chopin, sonatas, p. 72, l5 c5: two grace semicorcheas in their own grupo after a trino."""
    r = second_pass([ann("""
        U: C4:2 up L: #A1:2 up trzz
        L: xG1:16 up b1 gr
        zzend L
        L: A1:16 up b1 gr
        bar
    """)])
    clean(r)
    graces = [at(r, 1, "L"), at(r, 2, "L")]
    assert [(g.figure, g.grace_after, g.beam, g.beam_counts) for g in graces] == [
        (16, True, 1, None),  # the grupo of the notas de adorno is kept (review 3 of 08)
        (16, True, 1, None),
    ]
