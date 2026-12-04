"""Tools changed after the user's review round 2 (2026-12-04): the staff-lines finder of the transcriber, the armadura
check of the pattern finder's JSON, and the review warnings of `gold.py check`."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from lab.prompts import images
from lab.prompts import check_proposals as cp

LAB = Path(__file__).resolve().parents[1] / "lab"
spec = importlib.util.spec_from_file_location("gold_review2", LAB / "gold.py")
gold = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gold)

LINES = [100, 124, 148, 172, 196]


def staff_image(level=0, beam_rows=(), ledger=None, extra=None, width=400):
    """A white image with five staff lines (2 px, dark over the whole width), optional dark rows over part of it."""
    img = np.full((300, width), 255, np.uint8)
    for y in LINES:
        img[y : y + 2, :] = level
    for rows, share in beam_rows:
        img[rows[0] : rows[1], : int(width * share)] = 0
    if ledger is not None:
        y, share = ledger
        img[y : y + 2, : int(width * share)] = 0
    return img


def top_lines(img):
    _, staffs = images.find_lines(img)
    return staffs


def test_lines_plain():
    assert top_lines(staff_image()) == [[100.5, 124.5, 148.5, 172.5, 196.5]]


def test_lines_beam_on_the_top_line_and_ledger_row_below():
    # brahms__works_2__p0019__l5__c4: líneas gruesas over half the width touch the top line (one thick run over 45 %),
    # and a row of ledger lines one space below the pentagrama is dark over about 60 %: the old finder dropped the top
    # line and took the ledger row as the fifth, so every head was read a third high.
    img = staff_image(beam_rows=[((82, 100), 0.55)], ledger=(220, 0.6))
    assert top_lines(img) == [[100.5, 124.5, 148.5, 172.5, 196.5]]


def test_lines_faint_print_with_a_fainter_row_above():
    # chopin__archive__polonaises__p0091__l5__c1: no row is over 80 %; a fainter row one space above the five must not
    # push the bottom line out (the old finder took the first five from the top).
    img = np.full((300, 400), 255, np.uint8)
    for y in LINES:
        img[y : y + 2, :300] = 0  # 75 % dark
    img[76:78, :190] = 0  # 47 % dark, one space above
    assert top_lines(img) == [[100.5, 124.5, 148.5, 172.5, 196.5]]


def test_lines_warning_kept(tmp_path):
    import cv2

    path = tmp_path / "c.png"
    cv2.imwrite(str(path), staff_image(ledger=(220, 0.6)))
    out = images.cmd_lines(SimpleNamespace(image=str(path), ctx="ctx U=treble key=0", x0=None, x1=None))
    assert out["pentagramas"][0]["lines"]["F5"] == 100.5
    assert out["warnings"] and "one space beyond" in out["warnings"][0]


@pytest.mark.parametrize("k,text", [(0, "0"), (3, "3#"), (-4, "4b"), (None, None)])
def test_key_hint(k, text):
    assert images.key_hint(SimpleNamespace(key=k)) == text


@pytest.fixture
def finder_env(monkeypatch):
    ln = SimpleNamespace(index=1, key=-4, flags=[], compases=[object()] * 4,
                         pentagramas=[SimpleNamespace(role="upper", extra=None, small=False),
                                      SimpleNamespace(role="lower", extra=None, small=False)])
    seg = SimpleNamespace(lineas=[ln], version="seg-5", page=73)
    monkeypatch.setattr(images, "load", lambda pdf_id, page: (seg, False))
    slug = sorted(images.ontology_slugs())[0]

    def answer(ctx, note=None):
        data = {"linea": "chopin__archive__waltzes__p0073__l1", "ctx": ctx,
                "proposals": [{"compases": [2], "subsections": [slug], "where": "U: a clear case here", "confidence": "high"}]}
        if note is not None:
            data["note"] = note
        return cp.check(data)[0]

    return answer


def test_finder_key_equal_to_segmenter(finder_env):
    assert finder_env("ctx U=treble L=bass key=4b") == []


def test_finder_key_differs_is_an_error(finder_env):
    problems = finder_env("ctx U=treble L=bass key=3b")
    assert len(problems) == 1 and problems[0].startswith("error") and "4b" in problems[0] and "KEY HINT" in problems[0]


def test_finder_key_recount_in_note_is_a_warning(finder_env):
    problems = finder_env("ctx U=treble L=bass key=3b", note="key: counted 3b (B E A in both pentagramas), KEY HINT 4b")
    assert len(problems) == 1 and problems[0].startswith("warning")
    # a note that names another count is no recount of this key
    assert finder_env("ctx U=treble L=bass key=3b", note="key: counted 4b")[0].startswith("error")


def warnings_of(text, tmp_path):
    f = tmp_path / "x.ann"
    f.write_text(text)
    lines, failed = gold.check_lines([str(f)])
    return lines, failed


def test_check_number_on_notes_with_no_grupo(tmp_path):
    lines, failed = warnings_of("ann 1\nctx U=treble L=bass key=0\nU: C5:4 t1=3\nU: D5:4 t1=3\nU: E5:4 t1=3\nbar\n", tmp_path)
    assert not failed
    assert sum("warning number-no-grupo" in x for x in lines) == 1


def test_check_number_count(tmp_path):
    # a "3" over a grupo of two corcheas (fingering read as a tresillo)
    lines, failed = warnings_of("ann 1\nctx U=treble L=bass key=0\nU: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nbar\n", tmp_path)
    assert not failed and any("warning number-count" in x for x in lines)
    # a real tresillo: no warning
    ok = "ann 1\nctx U=treble L=bass key=0\nU: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nbar\n"
    assert warnings_of(ok, tmp_path)[0][-1].endswith(": ok")
    # a grupo that goes on into the next compás: its number may cover notes outside the crop
    cont = "ann 1\nctx U=treble L=bass key=0\nU: C5:8 up b1 t1=3\nU: D5:8 up b1=1/1 t1=3\n"
    assert not any("number-count" in x for x in warnings_of(cont, tmp_path)[0])


def test_check_key_mark_of_a_first_compas(tmp_path):
    head = "ann 1\nctx U=treble L=bass key=3b\nclef U treble\nclef L bass\n"
    lines, failed = warnings_of(head + "key 4b\nU: C5:4\nbar\n", tmp_path)
    assert not failed and any("warning key-start" in x for x in lines)
    lines, _ = warnings_of(head + "U: C5:4\nbar\n", tmp_path)  # ctx 3b, no armadura printed
    assert any("warning key-start" in x for x in lines)
    lines, _ = warnings_of(head + "key 3b\nU: C5:4\nbar\n", tmp_path)
    assert lines[-1].endswith(": ok")
    # a `key` mark at the start of a crop that does not start the línea is a change: no warning
    lines, _ = warnings_of("ann 1\nctx U=treble L=bass key=3b\nkey 4b\nU: C5:4\nbar\n", tmp_path)
    assert not any("key-start" in x for x in lines)


def _linea(*pents):
    return SimpleNamespace(pentagramas=[SimpleNamespace(role=r, small=sm, extra=ex) for r, sm, ex in pents])


@pytest.mark.parametrize("pents,names,text", [
    ((("upper", False, None), ("lower", False, None)), ["U", "L"], "U L"),
    # the piano on three pentagramas (Debussy), whatever the segmenter's roles
    ((("upper", False, None), ("lower", False, None), ("extra", False, "third")), ["U", "L", "X"], "U L X"),
    ((("extra", False, "third"), ("upper", False, None), ("lower", False, None)), ["U", "L", "X"], "U L X"),
    # a `single` with an extra of the same size is a línea of two pentagramas
    ((("single", False, None), ("extra", False, "ossia")), ["U", "L"], "U L"),
    # a small ossia above keeps X; with three piano pentagramas the small one is Y
    ((("extra", True, "ossia"), ("upper", False, None), ("lower", False, None)), ["X", "U", "L"], "X(ossia,small) U L"),
    ((("upper", False, None), ("lower", False, None), ("extra", False, None), ("extra", True, "ossia")),
     ["U", "L", "X", "Y"], "U L X Y(ossia,small)"),
])
def test_pentagrama_names(pents, names, text):
    ln = _linea(*pents)
    assert images.pentagrama_names(ln) == names
    assert images.pentagramas_text(ln) == text


def test_check_number_mixed(tmp_path):
    # review round 3 (schumman__piano_works_4__p0131__l1__c1): a "4" over a grupo of two corcheas and a corchea with a
    # gancho is not a grupo: one number-mixed warning, no number-no-grupo
    head = "ann 1\nctx U=treble L=bass key=0\n"
    lines, failed = warnings_of(head + "U: C5:8 dn b1 t1=4\nU: B4:8 dn b1 t1=4\nU: G5:2. up\nU: B4:8 dn t1=4\nbar\n", tmp_path)
    assert not failed
    assert sum("warning number-mixed" in x for x in lines) == 1
    assert not any("number-no-grupo" in x for x in lines)
    # a bracket "6" over a negra and a grupo of two semicorcheas
    lines = warnings_of(head + "U: C5:4 up t1=6\nU: D5:16 up b1 t1=6\nU: E5:16 up b1 t1=6\nbar\n", tmp_path)[0]
    assert any("warning number-mixed" in x for x in lines)
    # two grupos of different figures under one number
    lines = warnings_of(head + "U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:16 up b2 t1=3\nU: F5:16 up b2 t1=3\nbar\n",
                        tmp_path)[0]
    assert any("warning number-mixed" in x for x in lines)
    # real grupos: a dotted tresillo inside one grupo, a bracket "3" over three grupos of the same figure
    dotted = head + "U: C5:8. up b1=0/1 t1=3\nU: D5:16 up b1=2/1 t1=3\nU: E5:8 up b1=1/0 t1=3\nbar\n"
    assert warnings_of(dotted, tmp_path)[0][-1].endswith(": ok")
    three = head + "".join(f"U: C5:32 up b{g} t1=3\nU: D5:32 up b{g} t1=3\n" for g in (1, 2, 3)) + "bar\n"
    assert not any("number-mixed" in x for x in warnings_of(three, tmp_path)[0])
    # notes with no grupo only: the old warning, not this one
    lines = warnings_of(head + "U: C5:4 t1=3\nU: D5:4 t1=3\nU: E5:4 t1=3\nbar\n", tmp_path)[0]
    assert not any("number-mixed" in x for x in lines) and any("number-no-grupo" in x for x in lines)
