"""The whole-book decoder (09 task 3.7) on drawn sequences of candidate líneas: what the print says at each (the heading above the
staff, the label at its left) and the layout cues, no PDF. The weights are the shipped ones, trained on the dev books."""

from aitu_backend.skeleton.decoder import (CandEv, ContentsEntry, Item, advance_state, decode, ev_features, INIT_STATE,
                                           contents_features, state_features)
from aitu_backend.skeleton.labels import Side, cat_of, parse_info, parse_side, roman_value, typo_sim
from aitu_backend.skeleton.split import default_model

# layout of a candidate as the layout stage scores it: (cues, layout work logit, layout part logit)
WORK_LAYOUT = ({"L_final": 1.0, "L_first": 1.0, "L_indent": 1.0, "L_time": 1.0, "L_key": 1.0, "L_gapbox": 1.0, "L_gapbig": 1.0}, 6.0, -4.0)
PART_LAYOUT = ({"L_double": 1.0, "L_indent": 1.0, "L_time": 1.0, "L_first": 1.0}, -1.0, 3.0)
MOVE_LAYOUT = ({"L_final": 1.0, "L_first": 1.0, "L_indent": 1.0, "L_time": 1.0, "L_key": 1.0, "L_gapbox": 1.0}, 4.0, 5.0)  # a movement printed like a start (the layout cannot tell it from a work: both scores high)
BAR_LAYOUT = ({"L_final": 1.0, "L_first": 1.0, "L_indent": 1.0, "L_time": 1.0, "L_key": 1.0}, 4.0, -2.0)  # a Trio: final bar, first on the page


def line(text, y=40.0, h=14.0, x0=150.0, x1=450.0):
    return {"text": text, "box": [x0, y, x1, y + h], "conf": 0.95}


def cand(idx, lines=(), side=None, layout=WORK_LAYOUT):
    """One candidate: ``lines`` are the strip lines above the staff, ``side`` the text read at the left of the staff."""
    lines = [line(t, 30.0 + 20 * k) if isinstance(t, str) else t for k, t in enumerate(lines)]
    text = " / ".join(x["text"] for x in lines)
    sl = [{"text": side, "box": [30.0, 100.0, 70.0, 110.0], "conf": 0.9}] if side else []
    ev = CandEv((idx + 1, 1), idx, False, dict(layout[0]), text, lines, sl, parse_info(text, lines, 6.0, 600.0), parse_side(sl))
    ev.layout = layout
    ev.lw, ev.lp = layout[1], layout[2]
    return ev


def run(rows):
    items = []
    for i, ev in enumerate(rows):
        _, lw, lp = ev.layout
        items.append(Item(ev, ev_features(ev, lw, lp), i == 0, "none", True))
    return decode(items, default_model().dec)[0].labels


def test_label_at_the_left_of_the_staff_is_read_as_data():
    v = parse_side([{"text": "Var. XVIII.", "box": [0, 0, 1, 1], "conf": 0.2}])
    assert (v.kind, v.value) == ("var", 18)  # the word decides, not the OCR confidence
    assert parse_side([{"text": "Var.XXXITI", "box": [0, 0, 1, 1], "conf": 0.5}]).value == 33  # I read as I, T, l
    s = parse_side([{"text": "TEMA.", "box": [0, 0, 1, 1], "conf": 0.9}])
    assert (s.kind, s.value) == ("thema", 0)
    assert parse_side([{"text": "33", "box": [0, 0, 1, 1], "conf": 0.9}]).dot is False  # a bare number is no variation and no piece number
    assert parse_side([{"text": "5.", "box": [0, 0, 1, 1], "conf": 0.9}]).dot is True
    assert parse_side([{"text": "Ill.", "box": [0, 0, 1, 1], "conf": 0.9}]).value == 3
    assert parse_side([]).empty
    assert roman_value("IL") == 2 and roman_value("hello") is None and roman_value("XXXVIII") == 38


def test_numbered_catalogue_heading_is_read_apart():
    i = parse_info("11. Menuett in A / D 334 / Allegretto / vor Herbst 1815")
    assert (i.lead, i.item, i.in_key, i.date, i.cat2) == (11, 11, True, True, "334")
    assert i.fmt == (True, True, True, True, False)
    assert cat_of("D 24 B") == "24b" and cat_of("D 24D") == "24d" and cat_of("Köchel-Verz. 315g") == "315g"
    assert parse_info("Trio / Più tardo").trio and not parse_info("Sonate / Op. 5").trio
    assert parse_info("Vier Fugenentwürfe / D 37 A").counted
    assert parse_info("ariationen / 13 / über das Thema").head.multi  # letters lost by a letter-spaced title: the form word is read fuzzily
    assert typo_sim((8, "center", False), (8, "center", False)) == 1.0 and typo_sim(None, (8, "left", True)) == 0.0


def test_variation_set_with_side_labels_and_a_second_set():
    # the first staff of a variation shows only a tempo word or noise above it: the label at the left says what it is
    rows = [cand(0, ["Dem Fürsten gewidmet.", "Sechs Variationen", "Op. 34."], "TEMA."),
            cand(1, ["Adagio"], "Var. I.", PART_LAYOUT), cand(2, ["Allegro"], "Var. II.", PART_LAYOUT),
            cand(3, [], "Var. III.", PART_LAYOUT), cand(4, ["Marcia."], "Var. IV.", PART_LAYOUT),
            cand(5, ["Presto."], "Var. V.", PART_LAYOUT),
            cand(6, ["Dem Grafen zugeeignet.", "Zwölf Variationen", "Op. 35."], "TEMA.")]
    assert run(rows) == ["work", "part", "part", "part", "part", "part", "work"]  # a new theme after the variations starts a new set


def test_volume_of_numbered_catalogue_pieces_with_movement_like_titles():
    heads = [["1. Fuge in C", "D 24 D", "Sommer 1812 (?)"], ["2. Andante in C", "D 29", "9. September 1812"],
             ["3. Adagio in G", "D 178", "8. April 1815"], ["4. Allegro moderato in C", "D 347", "1813 (?)"],
             ["5. Marsch in h", "D deest", "15. August 1822"]]
    assert run([cand(i, h) for i, h in enumerate(heads)]) == ["work"] * 5  # Fuge, Andante, Adagio, Allegro, Marsch: each its own work


def test_sonata_with_tempo_movements_and_a_new_opus():
    rows = [cand(0, ["Joseph Joachim zugeeignet.", "Sonate", "Op. 5"]), cand(1, ["II.", "Andante"], None, MOVE_LAYOUT),
            cand(2, ["III.", "Scherzo", "Allegro energico"], None, MOVE_LAYOUT), cand(3, ["Finale"], None, MOVE_LAYOUT),
            cand(4, ["Scherzo", "Op. 4"])]
    labels = run(rows)
    assert labels[0] == "work" and labels[4] == "work"  # the sonata and a new opus
    assert "work" not in labels[1:4]  # "II. Andante", "III. Scherzo" and "Finale" are movements of the sonata, not works


def test_set_of_roman_numeral_pieces_is_one_work_with_pieces_as_parts():
    # truth rule 16: a set the print numbers only with Roman numerals under one set heading is ONE work, its pieces are parts
    rows = [cand(0, ["12. Drei Klavierstücke", "D 459 A", "I.", "1816 (?)"]), cand(1, ["II."], None, PART_LAYOUT),
            cand(2, ["III."], None, PART_LAYOUT)]
    assert run(rows) == ["work", "part", "part"]
    rows = [cand(0, ["Zwölf Walzer", "D 145", "I."]), cand(1, ["II."], None, WORK_LAYOUT), cand(2, ["III."], None, WORK_LAYOUT),
            cand(3, ["IV."], None, WORK_LAYOUT)]  # the layout cannot tell a dance from a work: the numerals and the open set decide
    assert run(rows) == ["work", "part", "part", "part"]
    st = advance_state(INIT_STATE, "work", rows[0])
    assert st.setf and st.form == "coll" and st.roman == 1
    f = state_features(st, rows[1])
    assert f["set_open"] == 1.0 and f["set_seq_roman"] == 1.0


def test_a_set_ends_at_an_arabic_numbered_piece_or_a_new_set_heading():
    rows = [cand(0, ["Drei Klavierstücke", "D 459 A", "I."]), cand(1, ["II."], None, PART_LAYOUT), cand(2, ["III."], None, PART_LAYOUT),
            cand(3, ["Sechs Moments musicaux", "Op. 94", "D 780", "No. 1"]), cand(4, ["No. 2", "Allegretto"], None, WORK_LAYOUT),
            cand(5, ["Zwei Scherzi", "D 593", "I."]), cand(6, ["II."], None, PART_LAYOUT)]
    labels = run(rows)
    assert labels[:3] == ["work", "part", "part"]
    assert labels[3] == "work" and labels[5] == "work" and labels[6] == "part"  # a new set heading starts a new work
    assert labels[4] == "work"  # a piece with its own Arabic number (No. 2 of the Moments musicaux) is a work
    st = advance_state(INIT_STATE, "work", rows[3])
    assert not st.setf  # a collective heading whose first piece prints "No. 1" is a collection of works
    st = advance_state(INIT_STATE, "work", rows[0])
    f = state_features(st, rows[3])
    assert f["set_newhead"] == 1.0 and f["set_new_opus"] == 1.0


def test_a_title_printed_again_on_every_piece_does_not_end_the_set():
    rows = [cand(0, ["Liebesträume", "Love-Dreams", "Notturno I", "Hohe Liebe"]),
            cand(1, ["Liebesträume", "Notturno II", "Seliger Tod"], None, WORK_LAYOUT),
            cand(2, ["Liebesträume", "Notturno III", "O lieb"], None, WORK_LAYOUT)]
    st = advance_state(INIT_STATE, "work", rows[0])
    assert st.setf and st.roman == 1
    assert state_features(st, rows[1])["set_same_title"] == 1.0 and "set_newhead" not in state_features(st, rows[1])
    assert run(rows) == ["work", "part", "part"]


def test_a_movement_after_a_final_bar_is_no_work_when_its_part_evidence_is_certain():
    # Beethoven Op. 57 / Op. 111: the second movement starts after a final bar, with a new key and a time signature (the layout says
    # work as loudly as it says part), but it is "II. Adagio" in an open sonata: a part
    rows = [cand(0, ["Sonate", "Op. 57"]), cand(1, ["II.", "Andante con moto"], None, MOVE_LAYOUT),
            cand(2, ["III.", "Allegro ma non troppo"], None, MOVE_LAYOUT), cand(3, ["Sonate", "Op. 90"])]
    labels = run(rows)
    assert labels == ["work", "part", "part", "work"]
    f = state_features(advance_state(INIT_STATE, "work", rows[0]), rows[1])
    assert f["multi_lw"] > 0 and "multi_L_final" in f  # the layout cues are weighed separately inside an open multi-movement work


def test_near_certain_evidence_is_not_outvoted_by_what_comes_later():
    from aitu_backend.skeleton import decoder as D

    # item 1 is "Drei Stücke": labelled a work it opens a collection (form coll), labelled a part the sonata stays open (form multi).
    # The weights: part on its own evidence 0.9993, work 0.0003; but the 14 headless candidates after it are explained 3 nats better
    # when the form is coll. Whole-book lookahead alone pays the 8 nats and wins; the guard keeps the near-certain label.
    n_after = 14
    rows = [cand(0, ["Sonate", "Op. 57"]), cand(1, ["Drei Stücke"])] + [cand(i + 2) for i in range(n_after)]
    items = [Item(rows[0], {}, True, "none", True), Item(rows[1], {"X": 1.0}, False, "none", True)]
    items += [Item(rows[i + 2], {}, False, "none", True) for i in range(n_after)]
    w = D.DecoderWeights({"f_coll": 6.0}, {"X": 8.0}, {"norm": True})
    old = D.NEAR_CERTAIN
    try:
        D.NEAR_CERTAIN = 2.0  # the guard off: whole-book lookahead alone
        free = D.decode(items, w)[0].labels
    finally:
        D.NEAR_CERTAIN = old
    guarded = D.decode(items, w)[0].labels
    assert guarded[1] == "part"  # P(part) = 0.9993 on its own evidence and the path before it
    assert free[1] == "work"  # the lookahead alone trades 8 nats now for a better explanation of the next items


def test_roman_numerals_are_movements_in_a_form_with_movements():
    rows = [cand(0, ["Acht Menuette mit Trios", "Komponiert Anfang 1779", "Köchel-Verz. 315g"]), cand(1, ["II."], None, MOVE_LAYOUT),
            cand(2, ["III."], None, MOVE_LAYOUT)]
    assert run(rows) == ["work", "part", "part"]


def test_trio_inside_a_scherzo_continues_the_piece():
    rows = [cand(0, ["Scherzo", "Op. 31"]), cand(1, ["Trio", "Più tardo"], None, BAR_LAYOUT),
            cand(2, ["Ballade", "Op. 38"])]
    assert run(rows) == ["work", "none", "work"]


def test_the_state_follows_the_numbering_at_each_level():
    ev = cand(0, ["Zehn Variationen in F", "D 156"], "TEMA.")
    st = advance_state(INIT_STATE, "work", ev)
    assert st.form == "multi" and st.var == 0 and st.cat == "156"
    st = advance_state(st, "part", cand(1, [], "Var. I."))
    assert st.var == 1 and st.n_parts == 1
    f = state_features(st, cand(2, [], "Var. II."))
    assert f["seq_var"] == 1.0 and f["var_open"] == 1.0
    f = state_features(st, cand(3, ["Dreizehn Variationen"], "TEMA."))
    assert f["restart_var"] == 1.0  # a theme after variations: a new set


def test_contents_hook_is_optional_and_nominates_pages():
    assert contents_features(5, 0, "Andante", None) == {} and contents_features(5, 0, "Andante", []) == {}
    f = contents_features(5, 0, "2. Andante in C / D 29", [ContentsEntry(5, 0.9, "Andante in C")])
    assert f["ct_page"] == 0.9 and f["ct_first"] == 0.9 and f["ct_sim"] > 0.5
    assert contents_features(6, 0, "x", [ContentsEntry(5, 0.9, "Andante")]) == {"ct_none_on_page": 0.0}
    rows = [cand(0, ["Sonate", "Op. 5"]), cand(1, ["Andante"], None, PART_LAYOUT)]
    items = [Item(ev, ev_features(ev, ev.layout[1], ev.layout[2], False, [ContentsEntry(2, 1.0, "Andante")]), i == 0, "none", True)
             for i, ev in enumerate(rows)]
    assert "ct_page" in items[1].ef and "ct_page" not in items[0].ef
    assert decode(items, default_model().dec)[0].labels[0] == "work"
