"""The text rules of granular (README section 8): what is text, what is a ``tr``, what is the number of an octava."""
import json

import numpy as np

from lab.granular import texto as X

SP = 24.0


def test_text_ok_keeps_words_and_digits_only():
    for s in ("3", "14231", "riten.", "pp", "poco piu forte", "più mosso", "Ped.", "cresc."):
        assert X.text_ok(s), s
    for s in ("", " ", "?????", "*", "美美美美美", "(.)"):
        assert not X.text_ok(s), s


def test_an_octava_number_or_a_tr_is_never_text():
    for s in ("8", "8va", "8vb", "15", "15ma", "15mb", "8.", "22", "tr", "dtr", "Tr", "tr~", "(b)tr", "tr/ 2"):
        assert not X.text_ok(s), s
    assert X.text_ok("81") and X.text_ok("120") and X.text_ok("transp.")


def test_the_reading_of_a_tr():
    for s in ("tr", "dtr", "dr", "r", "tr.", "t.", "trm", ")tr", "女r", "血", "如"):
        assert X._is_tr_reading(s), s
    for s in ("", "2", "5", "fn", "h", "fp", "D", "L", "23"):
        assert not X._is_tr_reading(s), s


def test_a_zigzag_is_wavy_and_a_slur_is_not():
    m = np.zeros((80, 200), bool)
    xs = np.arange(10, 110)
    ys = (40 + 8 * np.sin(xs / 5.0)).astype(int)
    for x, y in zip(xs, ys):
        m[y:y + 3, x] = True
    assert X._wavy(m, [10, 20, 110, 60])
    m2 = np.zeros((80, 200), bool)
    for x in range(10, 110):
        m2[int(50 - 0.004 * (x - 60) ** 2):int(50 - 0.004 * (x - 60) ** 2) + 3, x] = True
    assert not X._wavy(m2, [10, 20, 110, 60])


def test_load_returns_the_cache_or_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "OUT", tmp_path)
    assert X.load("nope") == []
    (tmp_path / "c.json").write_text(json.dumps([{"box": [1, 2, 3, 4], "text": "3", "conf": 1.0, "source": "truth"}]))
    assert X.load("c")[0]["text"] == "3"
