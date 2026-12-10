"""Tests of three box fixes of lab/granular/tiles.py (2026-12-09): the whole flag of a palo, the whole hollow head on a staff line, the octava
line to its real end (the signs: ``test_granular_alteraciones.py``). Made-up arrays only.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_fix4.py -q
"""

from types import SimpleNamespace

import cv2
import numpy as np

from lab.granular import tiles as T

SP = 24


def crop_stub(ink, heads=(), bands=(), lw=3):
    """What ``flag_on_ink`` reads of a ``Crop``."""
    img = np.where(ink, 0, 255).astype(np.uint8)
    return SimpleNamespace(nls_loose=ink, nl=ink, img=img, ink=ink, thr_loose=170, lw=lw, heads=list(heads), stems=[], bands_at=lambda x: list(bands))


def flag_ink(H=260, W=120, tail_to=150, gap=None):
    """A stem going down from y=20 (the head at its foot is not drawn), a flag that hangs from the tip: a thick start and a thin curved tail."""
    ink = np.zeros((H, W), bool)
    ink[20:200, 40:44] = True  # the palo (up: its tip is at the top)
    for k in range(0, tail_to - 22):  # the flag: down and to the right, thinning
        x = 44 + int(14 * np.sin(k / (tail_to - 22) * 1.4))
        w = max(2, 7 - k // 6)
        ink[22 + k, x:x + w] = True
    if gap is not None:  # a staff line took a piece of the tail out
        ink[gap[0]:gap[1], 44:] = False
    return ink


def test_the_whole_flag_not_only_its_top():
    ink = flag_ink(tail_to=110)
    cr = crop_stub(ink)
    fb = T.flag_on_ink(cr, {"x0": 40, "x1": 44, "y0": 20, "y1": 200}, True, 1)
    assert fb is not None
    assert fb[1] <= 24 and fb[3] >= 105  # from the tip to the end of the tail (the old box held 1 sp = 24 px)
    assert 40 <= fb[0] <= 46 and fb[2] >= 56


def test_a_tail_cut_by_a_staff_line_is_joined_across_the_line():
    ink = flag_ink(tail_to=110, gap=(60, 69))
    cr = crop_stub(ink, bands=[(60, 69)])
    fb = T.flag_on_ink(cr, {"x0": 40, "x1": 44, "y0": 20, "y1": 200}, True, 1)
    assert fb is not None and fb[3] >= 105


def test_the_flag_stops_at_its_head_and_leaves_a_flat_slur_out():
    ink = flag_ink(tail_to=110)
    ink[150:153, 46:110] = True  # a slur's flat part, 6 px below the flag's end
    ink[100:140, 70:94] = True  # a head of another note, in the OCR's heads
    cr = crop_stub(ink, heads=[{"x": 82, "y": 120, "w": 24, "h": 40}])
    fb = T.flag_on_ink(cr, {"x0": 40, "x1": 44, "y0": 20, "y1": 200}, True, 1)
    assert fb is not None and fb[3] < 135 and fb[2] < 70  # neither the head nor the slur


def test_a_flag_never_goes_past_the_end_of_its_palo():
    ink = flag_ink(tail_to=110)
    cr = crop_stub(ink)
    fb = T.flag_on_ink(cr, {"x0": 40, "x1": 44, "y0": 20, "y1": 60}, True, 1)  # a palo only 40 px long (a grace note)
    assert fb is not None and fb[3] <= 60


def test_a_hollow_head_on_a_staff_line_keeps_both_arcs():
    ink = np.zeros((140, 120), bool)
    cv2.ellipse(ink.view(np.uint8), (40, 70), (14, 10), -20, 0, 360, 1, 3)  # a blanca: a ring
    band = (66, 75)
    nl = ink.copy()
    nl[band[0]:band[1]] = False  # the line through the head took its middle rows out (and the arc that lies along it)
    plain = T.head_on_ink(nl, [26, 58, 54, 82], None, lw=3, bands=[band], hollow=True)
    whole = T.head_on_ink(nl, [26, 58, 54, 82], None, lw=3, bands=[band], hollow=True, bridge=True)
    assert whole is not None and whole[3] - whole[1] >= 0.75 * SP * 0.9 and whole[3] - whole[1] <= 30
    assert plain is None or (whole[3] - whole[1]) >= (plain[3] - plain[1])


def test_the_bridge_is_for_hollow_heads_only():
    ink = np.zeros((140, 120), bool)
    cv2.ellipse(ink.view(np.uint8), (40, 70), (14, 10), -20, 0, 360, 1, -1)  # a filled head
    a = T.head_on_ink(ink, [26, 58, 54, 82], None, lw=3, bands=[(66, 75)], hollow=False, bridge=True)
    b = T.head_on_ink(ink, [26, 58, 54, 82], None, lw=3, bands=[(66, 75)], hollow=False, bridge=False)
    assert a == b


def test_an_octava_line_goes_on_to_its_last_dash_and_the_crop_edge():
    ink = np.zeros((80, 600), bool)
    for x in range(40, 560, 24):  # dashes 14 px long, 3 px thick, on y = 30
        ink[29:32, x:x + 14] = True
    cr = crop_stub(ink)
    cr.ink = ink
    start = [38, 28, 200, 33]  # what the chain of marks.py found (it stopped early)
    out = T.octava_line_to_its_end(cr, start)
    assert out[2] >= 546  # the last dash, 14 px of it
    # a gap longer than 2 sp ends the line: the dashes after it are another thing
    ink[20:40, 300:420] = False
    out2 = T.octava_line_to_its_end(cr, start)
    assert out2[2] < 300


def test_an_octava_line_does_not_take_a_note_that_crosses_its_level():
    ink = np.zeros((80, 400), bool)
    for x in range(40, 200, 24):
        ink[29:32, x:x + 14] = True
    ink[10:60, 230:236] = True  # a stem: tall, not a dash
    cr = crop_stub(ink)
    out = T.octava_line_to_its_end(cr, [38, 28, 200, 33])
    assert out[2] <= 200 + 1 and out[3] <= 34


def test_the_box_checks_count_a_short_hollow_head():
    from lab.granular import box_checks as B

    s = {"categoria": "figuras-sueltas", "fields": {"figure": 2}, "boxes": [{"label": "cabeza", "main": True, "x0": 0, "y0": 0, "x1": 34, "y1": 14}]}
    assert B.hollow_short(s)
    s["boxes"][0]["y1"] = 28
    assert not B.hollow_short(s)
    s["fields"]["figure"] = 4  # a filled head is not this check
    s["boxes"][0]["y1"] = 14
    assert not B.hollow_short(s)
