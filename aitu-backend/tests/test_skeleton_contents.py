"""Task 3.7: the table of contents of a music PDF (``aitu_backend.skeleton.contents``). No corpus file, no OCR engine: the parser takes
the text lines Tesseract gives, the offset fit takes ``(pdf_page, printed)`` reads."""

import random

import pytest

from aitu_backend.skeleton.contents import (ContentsEntry, Segment, _digits_of, _repair, fit_offsets, map_printed, parse_contents_line,
                                            parse_rows)


# ------------------------------------------------------------------------------------------------------------ one line


@pytest.mark.parametrize("text,head_has,page,strong", [
    ("Op. 1. Sonate C dur — Ut majeur - C major............... 3", "Sonate C dur", 3, True),
    ("Op.24. Variationen und Fuge über ein Thema von Händel....162", "Variationen und Fuge", 162, True),
    ("N° 3. Intermezzo As dur — Lab maj. — Ab maj.....14", "Intermezzo", 14, True),
    ("4. Album für die Jugend, Opus 68 ............ Pag. 4", "Album für die Jugend", 4, True),
    ("2. Kinderscenen, Opus 15 .......... „ 60", "Kinderscenen", 60, True),
    ("Sonate en ut majeur, Op. 7 ........ 12", "Sonate en ut majeur", 12, True),
    ("Nocturne en mi bémol majeur, Op. 9 No 2 ......... 14", "Nocturne", 14, True),
    ("Nocturne in E flat, Op. 9 No. 2 ............ 14", "Nocturne in E flat", 14, True),
    ("Fantasia in C major, Op. 17  Page 81", "Fantasia in C major", 81, True),
    ("Sonatensatz g-moll KV Anh. 109b Nr. 3 ...... 23", "Sonatensatz", 23, True),
])
def test_line_with_a_page(text, head_has, page, strong):
    r = parse_contents_line(text)
    assert r is not None and r["page"] == page, r
    assert head_has in r["head"]
    assert r["strong"] is strong
    assert not r["head"].rstrip().endswith(".")


def test_line_without_leaders_is_weak():
    """A title that ends with a number by chance is not a page: no leaders, no mark."""
    r = parse_contents_line("Op. 10 N° 2")
    assert r["page"] == 2 and r["strong"] is False


def test_line_digit_confusions_in_the_page():
    assert parse_contents_line("Sonate Fis moll .......... l04")["page"] == 104
    assert parse_contents_line("Scherzo Es moll ........ 5O")["page"] == 50


def test_pageless_headers_and_front_matter():
    r = parse_contents_line("Op.10. Balladen")
    assert r["page"] is None and r["head"] == "Op.10. Balladen" and r.get("pageless")
    r = parse_contents_line("Vorwort ........ IX")  # a Roman page of the front matter: no page number
    assert r["page"] is None and r.get("roman")
    assert parse_contents_line("   ") is None


def test_list_number():
    assert parse_contents_line("3. Allegro B-dur KV 3 ..... 8")["enum"] == "3"
    assert parse_contents_line("Op. 1. Sonate ..... 3")["enum"] is None


def test_digits_of_a_margin_box():
    assert _digits_of("12") == 12
    assert _digits_of("- 12 -") == 12
    assert _digits_of("(7)") == 7
    assert _digits_of("l5") == 15
    assert _digits_of("O9") == 9
    assert _digits_of("Op. 19") is None
    assert _digits_of("76 Edition Peters.") == 76  # a number beside the imprint
    assert _digits_of("SCHUBERT 12") == 12
    assert _digits_of("Edition Peters.") is None
    assert _digits_of("SCHUBERT") is None
    assert _digits_of("") is None


# ------------------------------------------------------------------------------------------------------------ a page of rows


def _rows(lines, x0=100.0, dy=20.0, y0=100.0, w=400.0):
    return [(t, (x0 + ind, y0 + i * dy, x0 + ind + w, y0 + i * dy + 14), 0.9) for i, (t, ind) in enumerate(lines)]


def test_german_table_with_a_header_and_sub_entries():
    rows = _rows([("Inhalt.", 150), ("Op. 1. Sonate C dur — Ut majeur — C major ........ 3", 0),
                  ("Op. 2. Sonate Fis moll — Fa# min. — F# min ........ 32", 0),
                  ("Op.10. Balladen", 0),
                  ("N° 1. D moll — Ré min. — D min ........ 120", 90),
                  ("N° 2. D dur — Ré maj. — D maj ........ 123", 90),
                  ("Op. 21. N° 1. Variationen über ein eigenes Thema ........ 140", 0)], w=500)
    es = parse_rows(rows, width=700)
    pages = [(e.opus, e.number, e.printed_page, e.level) for e in es]
    assert ("1", None, 3, 0) in pages and ("2", None, 32, 0) in pages
    hdr = [e for e in es if e.evidence.get("header")]
    assert hdr and hdr[0].opus == "10" and hdr[0].printed_page == 120  # the header takes the page of its first sub-entry
    sub = [e for e in es if e.number in ("1", "2") and e.opus is None]
    assert [(e.printed_page, e.level) for e in sub] == [(120, 1), (123, 1)]
    assert any(e.opus == "21" and e.number == "1" and e.printed_page == 140 and e.level == 0 for e in es)
    assert all(e.pdf_page is None for e in es)  # the mapping is a later step


def test_henle_table_without_leaders_and_a_wrapped_entry():
    rows = _rows([("1. Fantasie in c    D 2 E        2", 0), ("2. Andante in C    D 29        6", 0), ("3. Fuge in G    D 24 B        8", 0),
                  ("4. Fuge in C    D 24 A        11", 0), ("5. Fuge in d    D 24 C        15", 0),
                  ("6. Andante, Entwurf eines Sinfonie-", 0), ("satzes As-dur KV 154a ........ 45", 0)], w=450)
    es = parse_rows(rows, width=620)
    assert [e.printed_page for e in es] == [2, 6, 8, 11, 15, 45]
    assert es[0].catalogue == "D 2 E" or es[0].catalogue is None or es[0].catalogue.startswith("D")
    assert es[1].catalogue == "D 29" and es[1].number == "2"
    wrapped = es[-1]
    assert "Entwurf" in wrapped.title and "satzes" in wrapped.title and wrapped.number == "6"


def test_two_columns_are_read_one_after_the_other():
    left = [(f"N° {i}. Capriccio ........ {i * 3}", (60.0, 100.0 + 20 * i, 330.0, 114.0 + 20 * i), 0.9) for i in range(1, 5)]
    right = [(f"N° {i}. Intermezzo ........ {70 + i * 3}", (370.0, 100.0 + 20 * i, 640.0, 114.0 + 20 * i), 0.9) for i in range(1, 5)]
    # shuffled the way a line-by-line reader gives them (left, right, left, right ...)
    mixed = [r for pair in zip(left, right) for r in pair]
    es = parse_rows(mixed, width=700)
    assert [e.printed_page for e in es] == [3, 6, 9, 12, 73, 76, 79, 82]


def test_a_misread_page_between_two_neighbours_is_dropped():
    rows = _rows([("Alpha ........ 10", 0), ("Bravo ........ 20", 0), ("Charlie ........ 3", 0), ("Delta ........ 40", 0), ("Echo ........ 50", 0)])
    es = parse_rows(rows, width=600)
    assert [e.printed_page for e in es] == [10, 20, None, 40, 50]
    assert "dropped" in es[2].evidence


def test_noise_lines_are_not_entries():
    rows = _rows([("Edition Peters.", 0), ("9487.9488", 0), ("— + ste ——", 0)])
    assert parse_rows(rows, width=600) == []


# ------------------------------------------------------------------------------------------------------------ the offset


def test_offset_fit_plain():
    obs = [(p, p - 2) for p in range(5, 60)]
    segs = fit_offsets(obs)
    assert len(segs) == 1 and segs[0].offset == 2 and segs[0].n == 55
    assert (segs[0].p0, segs[0].p1) == (3, 57)


def test_offset_fit_with_misreads_and_a_change():
    """A volume whose offset changes at PDF page 41 (two plates inserted) and 12 % of the numbers misread."""
    rng = random.Random(3)
    obs = []
    for p in range(5, 100):
        off = 2 if p < 41 else 5
        v = p - off
        if rng.random() < 0.12:
            v = rng.choice([v + 10, v - 7, 1, 88, v * 10 % 97 + 1])  # a misread
        obs.append((p, v))
    segs = fit_offsets(obs)
    assert [s.offset for s in segs] == [2, 5]
    assert segs[0].pdf1 <= 40 and segs[1].pdf0 >= 41
    # the stretches are monotone: the printed numbers inside one increase with the PDF page
    for s in segs:
        assert s.p0 <= s.p1


def test_offset_fit_isolated_misread_is_not_a_stretch():
    obs = [(p, p - 3) for p in range(4, 30)] + [(30, 77)] + [(p, p - 3) for p in range(31, 50)]
    segs = fit_offsets(obs)
    assert len(segs) == 1 and segs[0].offset == 3


def test_offset_fit_nothing():
    assert fit_offsets([]) == []


def test_map_inside_gap_and_ends():
    segs = [Segment(2, 5, 40, 3, 38, 30), Segment(5, 44, 99, 39, 94, 50)]
    assert map_printed(segs, 10, 120) == (12, "fit")
    assert map_printed(segs, 60, 120) == (65, "fit")
    # printed 38 -> 40 (end of the first), 39 -> 44 (start of the second): printed 38.5 does not exist, but a PDF gap does
    assert map_printed(segs, 1, 120) == (3, "extrapolate")
    assert map_printed(segs, 100, 120) == (105, "extrapolate")
    assert map_printed(segs, 100, 100) == (None, "none")  # beyond the PDF
    assert map_printed([], 5, 100) == (None, "none")


def test_map_gap_between_stretches():
    # the first stretch ends at printed 20 (PDF 22), the second begins at printed 30 (PDF 36): printed 25 is PDF 27 or 31, both in the gap
    segs = [Segment(2, 5, 22, 3, 20, 10), Segment(6, 36, 60, 30, 54, 10)]
    pdf, how = map_printed(segs, 25, 100)
    assert how == "gap" and pdf in (27, 31)


def test_map_restarted_numbering_uses_the_order():
    """Two works numbered from 1 each: the second entry for printed page 3 is the later stretch."""
    segs = [Segment(2, 3, 20, 1, 18, 15), Segment(24, 26, 50, 2, 26, 20)]
    first, _ = map_printed(segs, 3, 80, after=0)
    later, _ = map_printed(segs, 3, 80, after=first + 1)
    assert first == 5 and later == 27


def test_entry_to_json():
    e = ContentsEntry("Sonate", "1", None, 3, 5, 0, 0.9, {"page": 4})
    d = e.to_json()
    assert d["title"] == "Sonate" and d["pdf_page"] == 5 and d["evidence"] == {"page": 4}


def test_misread_page_repaired_when_one_confusable_digit_fits():
    assert _repair(400, 73, 135) == 100  # "100" read as "400"
    assert _repair(450, 142, 168) == 150
    assert _repair(99, 10, 20) is None  # nothing close


def test_repaired_in_a_table():
    rows = _rows([("Alpha ........ 60", 0), ("Bravo ........ 73", 0), ("Charlie ........ 400", 0), ("Delta ........ 135", 0), ("Echo ........ 142", 0)])
    es = parse_rows(rows, width=600)
    assert [e.printed_page for e in es] == [60, 73, 100, 135, 142]
    assert "repaired" in es[2].evidence


def test_offset_fit_with_two_readings_per_page():
    """Each page has two candidate boxes (the page number and a bar number); the one that fits the offset counts."""
    obs = [(p, [p - 2, (p * 7) % 31 + 1]) for p in range(5, 60)]
    segs = fit_offsets(obs)
    assert len(segs) == 1 and segs[0].offset == 2 and segs[0].n == 55


def test_restart_of_a_whole_edition_table_is_marked():
    from aitu_backend.skeleton.contents import _mark_restarts

    def e(p):
        return ContentsEntry("t", None, None, p, None, 0, 0.9, {})

    es = [e(3), e(32), e(58), e(70), e(104), e(162), e(4), e(9), e(14), e(16), e(18)]
    _mark_restarts(es)
    assert [bool(x.evidence.get("restart")) for x in es] == [False] * 6 + [True] * 5
    ok = [e(3), e(30), e(62), e(40), e(70)]  # one entry out of order is not a restart
    _mark_restarts(ok)
    assert not any(x.evidence.get("restart") for x in ok)
