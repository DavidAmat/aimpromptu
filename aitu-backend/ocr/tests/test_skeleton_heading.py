"""parse_heading: opus, number, key, catalogue and title words of a printed heading (09 Phase 3, task 3.3)."""

import pytest

from lab.skeleton.ocrcmp.heading import norm_words, parse_heading, roman_to_int


@pytest.mark.parametrize("text, opus, number", [
    ("Nocturne Op. 9 No. 2", "9", "2"),
    ("Op.9, N°2", "9", "2"),
    ("Opus 32 Nr. 1", "32", "1"),
    ("NOCTURNE / Op. 48 N° 1", "48", "1"),
    ("Mazurka Op.6 Nº 1", "6", "1"),
    ("OPUS 25 No.12", "25", "12"),
    ("Etude Op. 10, No. III", "10", "3"),
    ("Op. 28a No. 4", "28a", "4"),
    ("Prélude Op.28 N. 15", "28", "15"),
    ("Valse brillante Op. 34 N° 2", "34", "2"),
    ("Polonaise Op. posth. 71 No. 2", "71 posth", "2"),
    ("Moments musicaux / No. IV", None, "4"),
    ("Sonata n. 3", None, "3"),
    ("0p. 15 No. 3", "15", "3"),          # OCR: zero for the letter O
    ("Op. 2l No. 1", "21", "1"),          # OCR: l for 1
    ("Scherzo / Op. 31", "31", None),
    ("FR.CHOPIN / Op. : 20 / O*", "20", None),   # docTR read a colon after the dot
    ("Barcarolle Op. 60", "60", None),
    ("Nocturnes", None, None),
    ("Number of pages 12", None, None),   # "No" is not read inside words
    ("Allegro con fuoco, 1 verse", None, None),
])
def test_opus_and_number(text, opus, number):
    r = parse_heading(text)
    assert r["opus"] == opus
    assert r["number"] == number


@pytest.mark.parametrize("text, catalogue", [
    ("Sonate K. 331", "K 331"),
    ("Sonate KV 331", "K 331"),
    ("Sonata in C, K.545", "K 545"),
    ("Impromptu D. 899 No. 3", "D 899"),
    ("Das wohltemperierte Klavier BWV 846", "BWV 846"),
    ("Fuge in c-moll BWV 847", "BWV 847"),
    ("Bagatelle WoO 59", "WoO 59"),
    ("Liebestraum S. 541", "S 541"),
    ("Sonata Hob. XVI:52", "Hob XVI:52"),
    ("Mazurka B. 134", "B 134"),
])
def test_catalogue(text, catalogue):
    assert parse_heading(text)["catalogue"] == catalogue


def test_catalogue_number_is_not_a_number():
    r = parse_heading("Impromptu D. 899 No. 3")
    assert r["number"] == "3" and r["opus"] is None


@pytest.mark.parametrize("text, key", [
    ("Sonate in Es-dur", "Eb major"),
    ("Sonate in B-moll", "Bb minor"),
    ("Praeludium in cis-moll", "C# minor"),
    ("Fantasie in As-Dur", "Ab major"),
    ("Sonate in H-moll", "B minor"),
    ("Sonate in Fis-dur", "F# major"),
    ("Sonate en ut mineur", "C minor"),
    ("Nocturne en ré bémol majeur", "Db major"),
    ("Scherzo en si bémol mineur", "Bb minor"),
    ("Ballade en fa mineur", "F minor"),
    ("Sonata in E-flat major", "Eb major"),
    ("Sonata in F sharp minor", "F# minor"),
    ("Sonata in C minor", "C minor"),
    ("Concerto in Mi bemolle maggiore", "Eb major"),
    ("Sonata in do diesis minore", "C# minor"),
    ("Sonata in re minore", "D minor"),
    ("Nocturne", None),
    ("Etude in D", None),
])
def test_key(text, key):
    assert parse_heading(text)["key"] == key


def test_full_heading_with_key_opus_number():
    r = parse_heading("NOCTURNE / en mi bémol majeur / Op. 9 N° 2 / à Madame Camille Pleyel")
    assert r["opus"] == "9" and r["number"] == "2" and r["key"] == "Eb major"
    assert "nocturne" in r["title_words"] and "camille" in r["title_words"] and "pleyel" in r["title_words"]


def test_title_words_exclude_fields():
    r = parse_heading("Sonate in Es-dur Op. 31 No. 3")
    assert r["title_words"] == ["sonate"]


def test_title_words_accents_and_stopwords():
    r = parse_heading("Fantaisie-Impromptu / Études pour le piano / Würzburg")
    assert "wurzburg" in r["title_words"] and "etudes" in r["title_words"] and "pour" not in r["title_words"]


def test_empty_and_none():
    assert parse_heading("")["opus"] is None
    assert parse_heading(None)["title_words"] == []


def test_roman():
    assert roman_to_int("XIV") == 14 and roman_to_int("iv") == 4 and roman_to_int("abc") is None


def test_norm_words():
    assert norm_words("Étude Łódź ŒUVRE") == ["etude", "lodz", "oeuvre"]
