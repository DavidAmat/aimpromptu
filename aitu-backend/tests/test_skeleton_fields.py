"""The printed fields, the group and the derived fields of a work (09 Phase 3, text stage of the skeleton)."""

import pytest

from aitu_backend.skeleton.fields import (analyze_heading, derived_fields, genre_of, group_of, printed_fields)
from aitu_backend.skeleton.heading import parse_heading, scan_heading
from aitu_backend.skeleton.model import parse_file_hint


def P(lines, **want):
    """printed_fields(lines) must hold every ``want`` field; the other fields not named must be None / []."""
    printed, _ = printed_fields(lines)
    for k in ("title", "subtitle", "opus", "number", "key", "composer"):
        assert printed[k] == want.get(k), (k, printed)
    assert printed["other"] == want.get("other", []), printed
    return printed


# ------------------------------------------------------------------------------------------------ printed fields, languages
def test_french_nocturne_with_composer_line():
    P(["NOCTURNE", "Op. 9 No. 2", "F. CHOPIN"], title="NOCTURNE", opus="Op. 9", number="No. 2", composer="F. CHOPIN")


def test_one_line_heading_title_opus_number():
    P(["Nocturne Op. 9 No. 2"], title="Nocturne", opus="Op. 9", number="No. 2")


def test_french_dedication_and_composer():
    P(["A Madame la Comtesse E. de Flahaut", "BOLÉRO", "FR. CHOPIN", "Op. 19"], title="BOLÉRO", opus="Op. 19",
      composer="FR. CHOPIN", other=["A Madame la Comtesse E. de Flahaut"])


def test_polish_mazurka_opus_word():
    P(["MAZURKA", "Opus 6, N° 1", "FRYDERYK CHOPIN"], title="MAZURKA", opus="Opus 6", number="N° 1", composer="FRYDERYK CHOPIN")


def test_german_key_stays_in_key_not_in_subtitle():
    P(["Polonaise", "Op. 40 Nr. 1 in A-dur", "Fr. Chopin"], title="Polonaise", opus="Op. 40", number="Nr. 1", key="A-dur",
      composer="Fr. Chopin")


def test_german_dedication_zugeeignet_and_year():
    P(["Joseph Joachim zugeeignet.", "Sonate", "Johannes Brahms, Op. 1. (1853)"], title="Sonate", opus="Op. 1",
      composer="Johannes Brahms", other=["Joseph Joachim zugeeignet.", "(1853)"])


def test_italian_notturno_n_number():
    P(["Notturno", "Op. 9 n. 2", "F. Chopin"], title="Notturno", opus="Op. 9", number="n. 2", composer="F. Chopin")


def test_english_composer_with_years_and_key():
    P(["Sergei Rachmaninoff (1873 - 1943)", "Prelude in C-sharp minor", "Op. 3 No. 2"], title="Prelude in C-sharp minor",
      opus="Op. 3", number="No. 2", key="C-sharp minor", composer="Sergei Rachmaninoff (1873 - 1943)")


def test_compound_line_key_leaves_the_title():
    P(["Concerto No.2 in c-moll, Op.18", "I.", "Sergei Rachmaninoff (1873 - 1943)"], title="Concerto", opus="Op.18", number="No.2",
      key="c-moll", composer="Sergei Rachmaninoff (1873 - 1943)", other=["I."])


def test_key_alone_in_a_title_stays_in_the_title():
    P(["GALOP in A minor"], title="GALOP in A minor", key="A minor")


def test_opus_with_catalogue_on_one_line():
    P(["Moments musicaux", "Opus 94 · D 780", "No. 3"], title="Moments musicaux", opus="Opus 94 · D 780", number="No. 3")


def test_catalogue_line_is_the_opus_when_no_opus():
    P(["Menuett", "Komponiert im Januar 1762 in Salzburg", "Köchel-Verz. 2", "2."], title="Menuett",
      subtitle="Komponiert im Januar 1762 in Salzburg", opus="Köchel-Verz. 2", number="2.")


def test_catalogue_goes_to_other_when_there_is_an_opus():
    P(["Sonate", "Op. 13", "BWV 846"], title="Sonate", opus="Op. 13", other=["BWV 846"])


def test_catalogue_inside_a_line_is_the_opus():
    P(["Sonate K. 331"], title="Sonate", opus="K. 331")


def test_variations_subtitle_and_mention_of_a_composer():
    P(["Variationen", "über ein Thema von Robert Schumann*)", "Op. 9. (1854)"], title="Variationen",
      subtitle="über ein Thema von Robert Schumann*)", opus="Op. 9", other=["(1854)"])


def test_subtitle_in_brackets_and_posthumous_to_other():
    P(["A Madame Sowińska", "VARIATIONS", "(Sur un air national allemand)", "(Oeuvre posthume)"], title="VARIATIONS",
      subtitle="(Sur un air national allemand)", other=["A Madame Sowińska", "(Oeuvre posthume)"])


def test_editor_line_takes_the_name_line():
    P(["Edited and fingered by", "Rafael Joseffy", "Consolations", "I", "Franz Liszt"], title="Consolations", number="I",
      composer="Franz Liszt", other=["Edited and fingered by / Rafael Joseffy"])


def test_number_alone_beside_the_staff():
    P(["A son ami Camille Pleyel", "PRÉLUDES", "FR. CHOPIN", "Op. 28", "1"], title="PRÉLUDES", opus="Op. 28", number="1",
      composer="FR. CHOPIN", other=["A son ami Camille Pleyel"])


def test_title_with_number_in_the_same_line():
    P(["VALSE OUBLIÉE No.2"], title="VALSE OUBLIÉE", number="No.2")


def test_tempo_and_metronome_are_not_heading():
    P(["Andante", "♩ = 60", "Prélude", "Op. 28 No. 7"], title="Prélude", opus="Op. 28", number="No. 7")


def test_tempo_word_as_title_when_nothing_else_is_text():
    P(["LARGO"], title="LARGO")
    P(["Allegro", "Komponiert 4. März 1762 in Salzburg", "Köchel-Verz. 3", "3."], title="Allegro",
      subtitle="Komponiert 4. März 1762 in Salzburg", opus="Köchel-Verz. 3", number="3.")


def test_page_number_and_bar_numbers_are_noise():
    P(["74", "Op. 48 Nr 2", "Andantino", "3", "6"], opus="Op. 48", number="Nr 2")
    boxed = [{"text": t, "box": [x, y, x + 60, y + 20], "conf": 0.99} for t, x, y in
             (("27", 5, 5), ("BALLADE", 200, 60), ("FR. CHOPIN", 200, 100), ("Op. 52", 400, 100))]
    printed, _ = printed_fields(boxed)  # the numeral above all the text is a page number
    assert (printed["title"], printed["opus"], printed["number"], printed["composer"]) == ("BALLADE", "Op. 52", None, "FR. CHOPIN")


def test_nickname_after_the_opus_is_a_subtitle():
    P(["Sonate", "Opus 13", "Pathétique", "Ludwig van Beethoven"], title="Sonate", subtitle="Pathétique", opus="Opus 13",
      composer="Ludwig van Beethoven")


def test_collection_block_then_piece_title():
    P(["Kinderscenen.", "Leichte Stücke.", "Opus 15.", "Componirt 1838.", "Von fremden Ländern und Menschen.", "1."],
      title="Von fremden Ländern und Menschen.", opus="Opus 15.", number="1.",
      other=["Kinderscenen.", "Leichte Stücke.", "Componirt 1838."])


def test_roman_number_and_running_number():
    P(["Winterszeit.", "I.", "38."], title="Winterszeit.", number="I.", other=["38."])


def test_nothing_printed_nothing_invented():
    P([])
    P(["", "  "])
    P(["Allegro con brio"])  # a tempo word alone: no title
    P(["3", "4", "r"])  # noise only


def test_ocr_noise_lines_are_dropped():
    printed, ev = printed_fields([{"text": "r", "box": [1, 1, 5, 5], "conf": 0.2},
                                  {"text": "Op. 9 No. 2", "box": [10, 10, 90, 30], "conf": 0.97},
                                  {"text": "NOCTURNE", "box": [10, 40, 190, 80], "conf": 0.99}])
    assert printed["title"] == "NOCTURNE" and printed["opus"] == "Op. 9"


# ------------------------------------------------------------------------------------------------ evidence
def test_every_saved_field_has_one_evidence_entry():
    lines = [{"text": "A Madame Sowińska", "box": [0, 0, 100, 10], "conf": 0.9},
             {"text": "NOCTURNE", "box": [20, 20, 200, 60], "conf": 0.95},
             {"text": "Op. 9 No. 2", "box": [30, 70, 120, 90], "conf": 0.8, "page": 3},
             {"text": "F. CHOPIN", "box": [150, 70, 250, 90], "conf": 0.99}]
    printed, ev = printed_fields(lines)
    fields = sorted(e["field"] for e in ev)
    assert fields == ["composer", "number", "opus", "other", "title"]
    by = {e["field"]: e for e in ev}
    assert by["title"]["box"] == [20, 20, 200, 60] and by["title"]["text"] == "NOCTURNE" and by["title"]["conf"] == 0.95
    assert by["opus"]["text"] == "Op. 9 No. 2" and by["opus"]["conf"] == 0.8 and by["opus"]["source"] == "ocr"
    assert by["opus"]["page"] == 3
    assert by["opus"]["box"] == by["number"]["box"] == [30, 70, 120, 90]


def test_a_field_without_a_line_has_no_evidence():
    printed, ev = printed_fields(["NOCTURNE"])
    assert [e["field"] for e in ev] == ["title"]
    assert printed["opus"] is None and printed["composer"] is None


def test_title_is_the_tallest_text_line_when_boxes_exist():
    lines = [{"text": "Ein kleines Stück", "box": [0, 0, 100, 12], "conf": 0.9},
             {"text": "SONATE", "box": [0, 20, 200, 70], "conf": 0.95},
             {"text": "Op. 5", "box": [0, 80, 60, 94], "conf": 0.9}]
    printed, _ = printed_fields(lines)
    assert printed["title"] == "SONATE"
    assert printed["other"] == ["Ein kleines Stück"]


# ------------------------------------------------------------------------------------------------ the heading parser
def test_heading_parser_lives_in_the_package_and_in_the_lab():
    lab = pytest.importorskip("lab.skeleton.ocrcmp.heading")  # needs PYTHONPATH=ocr
    assert lab.parse_heading is parse_heading
    assert parse_heading("Nocturne Op. 9 No. 2")["opus"] == "9"
    r, spans = scan_heading("Nocturne Op. 9 No. 2", slash=False)
    assert "Nocturne Op. 9 No. 2"[spans["opus"][0]:spans["opus"][1]] == "Op. 9"


# ------------------------------------------------------------------------------------------------ group
def A(*headings):
    return [analyze_heading(h.split(" / ")) for h in headings]


def groups(*headings):
    return [g["group"] for g in group_of(A(*headings))]


def test_group_title_and_opus_line_carried_to_numbered_pieces():
    g = groups("A son ami Camille Pleyel / PRÉLUDES / FR. CHOPIN / Op. 28 / 1", "2", "3", "4")
    assert g == ["PRÉLUDES / Op. 28"] * 4


def test_group_stops_at_a_standalone_work_with_its_own_opus():
    g = groups("PRÉLUDES / Op. 28 / 1", "2", "3", "PRÉLUDE / Op. 45 / 4", "NOCTURNE / Op. 9 No. 2")
    assert g == ["PRÉLUDES / Op. 28"] * 3 + [None, None]


def test_group_title_only_when_the_opus_line_carries_the_number():
    g = groups("Balladen / Nach der schottischen Ballade / Op. 10 Nº 1.", "Op. 10 Nº 2.", "Op. 10 Nº 3.")
    assert g == ["Balladen"] * 3


def test_group_of_a_standalone_work_is_null():
    assert groups("Sonate / Op. 5", "Scherzo / Op. 4") == [None, None]


def test_group_with_title_date_and_opus_lines():
    g = groups("Vier Impromptus / Komponiert 1827 / Opus 90 · D 899 / 1.", "2.", "3.", "4.",
               "Sechs Moments Musicaux / Komponiert 1823 / Heft 1 / Opus 94 · D 780 / 1.", "2.")
    assert g[:4] == ["Vier Impromptus / Komponiert 1827 / Opus 90 · D 899"] * 4
    assert g[4:] == ["Sechs Moments Musicaux / Komponiert 1823 / Opus 94 · D 780"] * 2


def test_group_block_above_the_first_piece_title():
    g = groups("Kinderscenen. / Leichte Stücke. / Opus 15. / Componirt 1838. / Von fremden Ländern und Menschen. / 1.",
               "Kuriose Geschichte. / 2.", "Hasche-Mann. / 3.")
    assert g == ["Kinderscenen. / Leichte Stücke. / Opus 15. / Componirt 1838."] * 3


def test_group_section_title_and_the_numbering_restart():
    g = groups("A. DIE ERSTEN STÜCKE / Menuett und Trio / Köchel-Verz. 1 / 1.", "Menuett / Köchel-Verz. 2 / 2.",
               "B. DAS LONDONER SKIZZENBUCH / Allegro / Köchel-Verz. Anh. 109b Nr. 1 / 1.", "Allegro / Köchel-Verz. Anh. 109b Nr. 2 / 2.")
    assert g == ["A. DIE ERSTEN STÜCKE"] * 2 + ["B. DAS LONDONER SKIZZENBUCH"] * 2


def test_group_only_printed_text_and_evidence():
    an = [analyze_heading([{"text": "PRÉLUDES", "box": [0, 0, 100, 30], "conf": 0.9, "page": 5},
                           {"text": "Op. 28", "box": [0, 40, 60, 55], "conf": 0.8, "page": 5},
                           {"text": "1", "box": [0, 90, 10, 100], "conf": 0.9, "page": 5}]),
          analyze_heading(["2"])]
    g = group_of(an)
    assert g[0]["group"] == g[1]["group"] == "PRÉLUDES / Op. 28" and g[0]["head"] and not g[1]["head"]
    assert [e["text"] for e in g[0]["evidence"]] == ["PRÉLUDES", "Op. 28"]
    assert g[0]["evidence"][0]["box"] == [0, 0, 100, 30] and g[0]["evidence"][0]["page"] == 5


def test_group_not_started_by_a_work_that_is_followed_by_an_unrelated_number():
    assert groups("MARCHE FUNÈBRE / Op. 72, No 2", "NOCTURNE / Op. 9 No. 3") == [None, None]


# ------------------------------------------------------------------------------------------------ genres and derived fields
@pytest.mark.parametrize("text, genre", [
    ("Nocturne", "Nocturnes"), ("Notturno I", "Nocturnes"), ("VALSE MÉLANCOLIQUE", "Waltzes"), ("Walzer", "Waltzes"),
    ("Mazurek", "Mazurkas"), ("Polacca", "Polonaises"), ("Etüde", "Études"), ("ÉTUDE", "Études"), ("Präludium", "Préludes"),
    ("PRÉLUDES", "Préludes"), ("Impromptu", "Impromptus"), ("Ballade", "Ballades"), ("Sonate", "Sonatas"), ("Sonata", "Sonatas"),
    ("Concerto No.2", "Concertos"), ("Klavierkonzert", "Concertos"), ("Variationen", "Variations"), ("Variazioni", "Variations"),
    ("Fantaisie-Impromptu", "Fantasies"), ("Rondo", "Rondos"), ("Menuett und Trio", "Minuets"),
    ("Sechs deutsche Tänze mit Trios", "German Dances"), ("ALLEGRO DE CONCERT", None), ("Moments musicaux", None), ("", None),
])
def test_genre_words(text, genre):
    assert genre_of(text) == genre


def test_derived_composer_from_folder_genre_from_title():
    hint = parse_file_hint("Chopin/archive/minor_works.pdf")
    d, review = derived_fields({"printed": {"title": "NOCTURNE", "opus": "Op. 9", "number": "No. 2"}, "group": None}, hint, "Chopin/archive")
    assert d["composer"] == "Chopin" and d["composer_source"] == "folder"
    assert d["genre"] == "Nocturnes" and d["genre_source"] == "title"
    assert review is False


def test_derived_genre_order_title_group_filename_folder():
    hint = parse_file_hint("Chopin/nocturnes/nocturne_op9_no2.pdf")
    w = {"printed": {"title": None}, "group": None}
    assert derived_fields(w, hint, "Chopin/nocturnes")[0]["genre_source"] == "filename"
    hint2 = parse_file_hint("Chopin/mazurkas/works_1.pdf")
    d = derived_fields(w, hint2, "Chopin/mazurkas")[0]
    assert (d["genre"], d["genre_source"]) == ("Mazurkas", "folder")
    d = derived_fields({"printed": {"title": "Melodie."}, "group": "Vier Impromptus / Opus 90"}, hint2, "Chopin/mazurkas")[0]
    assert (d["genre"], d["genre_source"]) == ("Impromptus", "group")
    d = derived_fields({"printed": {"title": "Sonate"}, "group": "Vier Impromptus"}, hint2, "Chopin/mazurkas")[0]
    assert (d["genre"], d["genre_source"]) == ("Sonatas", "title")


def test_derived_unknown_genre_is_other_never_invented():
    d, _ = derived_fields({"printed": {"title": "Arabeske."}, "group": None}, parse_file_hint("Schumann/works_1.pdf"), "Schumann")
    assert d["genre"] == "other" and d["genre_source"] == "none" and d["composer"] == "Schumann"


def test_derived_filename_of_a_mixed_volume_is_not_a_genre():
    hint = parse_file_hint("Schubert/impromptus_moments_musicals.pdf")
    d, _ = derived_fields({"printed": {"title": "Sechs Moments Musicaux"}, "group": "Sechs Moments Musicaux"}, hint, "Schubert")
    assert d["genre"] == "other"


def test_derived_composer_without_folder_falls_back_to_the_printed_name():
    d, _ = derived_fields({"printed": {"composer": "F. CHOPIN"}, "group": None}, None, "")
    assert (d["composer"], d["composer_source"]) == ("F. CHOPIN", "printed")
    d, _ = derived_fields({"printed": {}, "group": None}, None, None)
    assert "composer" not in d


def test_review_when_printed_opus_or_number_disagree_with_the_file_name():
    hint = parse_file_hint("Chopin/nocturnes/nocturne_op9_no2.pdf")
    assert hint.one_work
    _, r = derived_fields({"printed": {"opus": "Op. 9", "number": "No. 2"}, "group": None}, hint, "Chopin/nocturnes")
    assert r is False
    _, r = derived_fields({"printed": {"opus": "Op. 15", "number": "No. 2"}, "group": None}, hint, "Chopin/nocturnes")
    assert r is True
    _, r = derived_fields({"printed": {"opus": "Op. 9", "number": "No. 3"}, "group": None}, hint, "Chopin/nocturnes")
    assert r is True
    _, r = derived_fields({"printed": {"opus": None, "number": None}, "group": None}, hint, "Chopin/nocturnes")
    assert r is False


def test_review_not_raised_for_catalogue_numbers_or_a_volume_name():
    hint = parse_file_hint("Mozart/klavierstucke.pdf")
    _, r = derived_fields({"printed": {"opus": "Köchel-Verz. 2", "number": "2."}, "group": None}, hint, "Mozart")
    assert r is False


# ------------------------------------------------------------------------------------------------ numbered catalogue headings (3.7)
def test_item_number_title_catalogue_and_date_are_read_apart():
    # "11. Menuett in A / D 334 / vor Herbst 1815": the number before the title, the catalogue number is the opus (rule 15), the date other
    P(["11. Menuett in A", "D 334", "Allegretto", "vor Herbst 1815"], title="Menuett in A", opus="D 334", number="11.", other=["vor Herbst 1815"])
    P(["2. Andante in C", "D 29", "9. September 1812"], title="Andante in C", opus="D 29", number="2.", other=["9. September 1812"])
    P(["9. Adagio in G", "D 178", "Erste Fassung *)", "8. April 1815"], title="Adagio in G", subtitle="Erste Fassung *)", opus="D 178",
      number="9.", other=["8. April 1815"])  # a title that opens with a tempo word is still the title of a numbered piece
    P(["3. Fuge in G", "D 24 B", "Sommer - Herbst 1812 (?)"], title="Fuge in G", opus="D 24 B", number="3.", other=["Sommer - Herbst 1812 (?)"])


def test_a_set_under_a_running_number_keeps_its_own_numeral_as_the_number():
    # "12. Drei Klavierstücke / D 459 A / I.": the numeral I. is the number, the running number 12. goes to other (rule 7)
    P(["12. Drei Klavierstücke", "D 459 A", "I.", "1816 (?)"], title="Drei Klavierstücke", opus="D 459 A", number="I.",
      other=["12.", "1816 (?)"])


def test_ocr_slips_of_opus_and_number_signs_are_normalized_only_in_front_of_a_number_and_the_evidence_keeps_the_raw_text():
    printed, ev = printed_fields([{"text": "Sergei Rachmaninoff, 0p.23, Ne 9", "box": [10, 10, 300, 28], "conf": 0.9}])
    assert printed["opus"] == "Op.23" and printed["number"] == "No. 9" and printed["composer"] == "Sergei Rachmaninoff"
    assert {e["field"]: e["text"] for e in ev}["opus"] == "Sergei Rachmaninoff, 0p.23, Ne 9"  # the raw reading and its box are kept
    assert all(e["box"] == [10, 10, 300, 28] for e in ev)
    P(["Nera", "Ne"], title="Nera", subtitle="Ne")  # a word that is not in front of a digit is no number sign
    P(["Prelude 0p"], title="Prelude 0p")  # nor "0p" with no number after it


def test_period_dates_are_not_titles():
    for d in ("vor Herbst 1815", "Sommer 1812 (?)", "Zwischen 1821 und 1823", "1815 oder 1816 (?)", "Anfang 1814 (?)", "1816 (?)"):
        P(["Adagio in E", d], title="Adagio in E", other=[d])



# ------------------------------------------------------------------------------------------------ 3.9: title, number, credit, group
def _lines(texts):
    return [{"text": t, "box": [100.0, 40.0 * k, 400.0, 40.0 * k + 24.0], "conf": 0.95} for k, t in enumerate(texts)]


def test_a_numeral_after_a_form_word_is_the_number_not_the_title():
    a = analyze_heading(_lines(["SONATA XIV.", "W. A. MOZART"]))
    assert a.printed["title"] == "SONATA" and a.printed["number"] == "XIV." and a.printed["composer"] == "W. A. MOZART"
    a = analyze_heading(_lines(["Sonate 3", "Op. 31"]))
    assert (a.printed["title"], a.printed["number"], a.printed["opus"]) == ("Sonate", "3", "Op. 31")
    a = analyze_heading(_lines(["Notturno II"]))
    assert (a.printed["title"], a.printed["number"]) == ("Notturno", "II")
    # a title that merely ends with a numeral-like word keeps it, and "Sonata No. 14" still reads as before
    assert analyze_heading(_lines(["Menuett in A"])).printed["title"] == "Menuett in A"
    assert analyze_heading(_lines(["Sonata No. 14", "Op. 27"])).printed["number"] == "No. 14"


def test_a_credit_or_url_line_is_noise():
    a = analyze_heading(_lines(["Courtesy of http://www.example.org/scores", "SONATA XIV.", "Allegro"]))
    assert a.printed["title"] == "SONATA" and a.printed["other"] == []
    assert not any("http" in e["text"] for e in a.evidence)
    for t in ("www.imslp.org", "Public Domain", "© 2004 Some Edition", "Typeset by Someone", "scanned by x"):
        assert analyze_heading(_lines([t, "Nocturne", "Op. 9 No. 2"])).printed["other"] == [], t
    from aitu_backend.skeleton.assemble import clean_lines

    assert [x["text"] for x in clean_lines(_lines(["Courtesy of http://x.org/y", "Sonate", "Op. 5"]))] == ["Sonate", "Op. 5"]


def test_the_title_is_never_the_tempo_line_under_the_composer_line():
    a = analyze_heading(_lines(["W. A. MOZART", "Allegro con brio"]))
    assert a.printed["title"] is None and a.printed["composer"] == "W. A. MOZART"
    a = analyze_heading(_lines(["L. van BEETHOVEN", "Op. 53", "Allegro con brio"]))
    assert a.printed["title"] is None
    a = analyze_heading(_lines(["SONATA", "L. van BEETHOVEN", "Allegro con brio"]))
    assert a.printed["title"] == "SONATA"
    # a tempo direction in words is not a title either
    a = analyze_heading(_lines(["Nicht schnell.", "Schumann"]))
    assert a.printed["title"] is None
    # but a tempo word printed first, with the usual lines after it, is the title of Mozart's pieces
    a = analyze_heading(_lines(["Allegro", "Komponiert 1764 in London", "Köchel-Verz. 15 q"]))
    assert a.printed["title"] == "Allegro" and a.printed["opus"] == "Köchel-Verz. 15 q"
    assert analyze_heading(_lines(["LARGO"])).printed["title"] == "LARGO"
    assert analyze_heading(_lines(["A Mademoiselle", "F. Müller", "ALLEGRO DE CONCERT", "FR. CHOPIN", "Op. 46"])).printed["title"] == "ALLEGRO DE CONCERT"


def test_the_group_text_is_the_set_heading_with_its_opus_and_catalogue_line_as_printed():
    heading = _lines(["Vier Impromptus", "Komponiert 1827", "Opus 90 - D 899", "1. Allegro molto moderato", "Franz Schubert"])
    a = analyze_heading(heading)
    assert [ln.text for ln in a.group_lines] == ["Vier Impromptus", "Komponiert 1827", "Opus 90 · D 899"]  # the dot read as a hyphen
    a = analyze_heading(_lines(["Sechs Moments Musicaux", "Komponiert wahrscheinlich 1823-1828", "Opus 94 · D 780", "1. Moderato"]))
    assert a.group_lines[-1].text == "Opus 94 · D 780"
    a = analyze_heading(_lines(["A. Ziloti", "10 Préludes", "pour Piano", "Sergei Rachmaninoff, Op. 23, N° 1"]))
    assert [ln.text for ln in a.group_lines] == ["10 Préludes", "pour Piano"]  # the line of the piece is no part of the group


def test_a_section_title_holds_the_works_after_it_and_a_list_number_is_no_collection():
    sect_a = _lines(["A. DIE ERSTEN STÜCKE", "Menuett und Trio", "Komponiert 1761 in Salzburg"])
    plain = _lines(["Allegro", "Komponiert 1762 in Salzburg", "Köchel-Verz. 2"])
    sect_b = _lines(["B DAS LONDONER SKIZZENBUCH ”", "Allegro", "Komponiert 1764 in London"])  # the full stop lost, a stray quote glyph
    g = group_of([analyze_heading(x) for x in (sect_a, plain, plain, sect_b, plain)])
    assert [x["group"] for x in g] == ["A. DIE ERSTEN STÜCKE"] * 3 + ["B DAS LONDONER SKIZZENBUCH"] * 2
    # "1. Fantasie / 2. Andante": the running numbers of a list of pieces are not a collection (no group), also for 1, 2, 3
    items = [_lines([f"{k}. Andante in C", "D 29", "1812"]) for k in (1, 2, 3)]
    assert [x["group"] for x in group_of([analyze_heading(x) for x in items])] == [None, None, None]
    # the numbered pieces of a collection with a collective title keep the group
    coll = [_lines(["PRÉLUDES", "Op. 28", "No. 1"]), _lines(["No. 2"]), _lines(["No. 3"])]
    assert [x["group"] for x in group_of([analyze_heading(x) for x in coll])] == ["PRÉLUDES / Op. 28"] * 3
