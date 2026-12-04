"""The frames engine, review 3 of the OCR dataset (implementation 08, Phase 3, group ``r3-lineas-gruesas``).

The user: "las líneas de las semifusas lo rompen y pasan por encima de ese do ... cada nota debe tener una bounding box
alrededor y las líneas gruesas de un grupo también deben ser formuladas como rectángulos. Debemos evitar cualquier
overlap ... A muy malas, en el caso de que no haya casi espacio, hay que hacerlas un poco menos gruesas y más juntas".

1. On a printed sheet no línea gruesa crosses a head (of the grupo or of another voice): the lines move first (the stems
   grow with them), then they tilt, and only with no room they get thinner and closer (``layout._fit_beam``).
2. A sheet that is not printed draws as before.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout, vrv
from aitu_backend.sheet.sheet import f1

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"
AUDIO = "F1 frames frameMs=40 quarterMs=500\nkey=0 clefs: R=treble L=bass\n"


def two_voices(counts: bool) -> str:
    """Schumann (piano works 4, p0143): grupos of three semicorcheas stems down, the first note of each also a corchea
    of a grupo stems up; the second semicorchea (B5, A5 ...) stands under the corcheas' línea gruesa."""
    notes = [("F5", "B5", "B4"), ("E5", "A5", "A4"), ("D5", "G5", "G4"), ("C5", "F5", "F4"), ("B4", "F5", "F4")]
    out, f = "", 0
    for i, (a, b, c) in enumerate(notes):
        mark = f"b1={0 if i == 0 else 1}/{0 if i == len(notes) - 1 else 1}" if counts else "b1"
        out += f"f{f:<8}R: {a}:16 b{i + 2} dn {a}:8 {mark} up\n"
        out += f"f{f + 3:<8}R: {b}:16 b{i + 2} dn\n"
        out += f"f{f + 6:<8}R: {c}:16 b{i + 2} dn\n"
        f += 9
    return out + f"f{f} bar=final\n"


def heads_under_lines(t: str) -> list[tuple[float, float]]:
    """The heads a línea gruesa passes over (the inner 60 % of a head's width, its height less 0.05)."""
    lay = engine.plan(f1.read(t), engine.Options(width=40.0))
    s = engine.draw(lay).systems[0]
    beams = [p for p in s.prims if p.kind == "p" and "beam" in p.cls.split()]
    out = []
    for p in s.prims:
        if p.kind != "g" or not p.data[0].startswith("notehead"):
            continue
        name, x, y, _, _ = p.data
        w = layout.box(name).width
        for b in beams:
            if b.staff != p.staff:
                continue
            sp = layout._poly_span(b.data, x + 0.2 * w, x + 0.8 * w)
            if sp and sp[0] < y + 0.45 and sp[1] > y - 0.45:
                out.append((round(x, 2), y))
    return out


@pytest.mark.parametrize("counts", [False, True])
def test_a_línea_gruesa_moves_off_a_head_of_the_other_voice(counts, monkeypatch):
    t = PRINTED + two_voices(counts)
    assert heads_under_lines(t) == []
    monkeypatch.setattr(layout, "_fit_beam", lambda *a, **k: None)
    assert heads_under_lines(t), "without the rule the corcheas' line crosses the B5"


def test_a_sheet_that_is_not_printed_draws_as_before(monkeypatch):
    t = AUDIO + two_voices(False)
    svg = engine.render_frames(t, engine.Options(width=40.0)).svg
    monkeypatch.setattr(layout, "_fit_beam", lambda *a, **k: None)
    assert engine.render_frames(t, engine.Options(width=40.0)).svg == svg
    assert not layout.CLEAR_HEADS


def test_the_rule_is_on_only_while_a_printed_sheet_is_drawn():
    seen = []
    orig = layout._fit_beam

    def spy(*a, **k):
        seen.append(layout.CLEAR_HEADS)
        return orig(*a, **k)

    layout._fit_beam = spy
    try:
        engine.render_frames(PRINTED + two_voices(False), engine.Options(width=40.0))
        engine.render_frames(AUDIO + two_voices(False), engine.Options(width=40.0))
    finally:
        layout._fit_beam = orig
    assert True in seen and False in seen
    assert not layout.CLEAR_HEADS


# ------------------------------------------------------------------ the fit itself


def _band(monkeypatch):
    """A grupo of two notes (a stem up from a low head on the left, a stem down from a high head on the right) with three
    líneas gruesas between them, and two heads of another voice in the middle, 1.94 staff spaces apart: the lines can
    not pass over or under them (the stems keep ``BEAM_STEM_KEEP``) and three lines do not fit between them."""
    monkeypatch.setattr(layout, "CLEAR_HEADS", True)
    k = vrv.VU
    pen = layout.Pen()
    a = SimpleNamespace(x=0.0, shift=0.0, staff=1, stem=1, heads=[SimpleNamespace(pos=-8)])
    b = SimpleNamespace(x=6.0, shift=0.0, staff=1, stem=-1, heads=[SimpleNamespace(pos=12)])
    for c in (a, b):
        pen.g(1, "noteheadBlack", c.x, layout.y_of(c.heads[0].pos))
    pen.g(1, "noteheadBlack", 2.4, 1.5)  # another voice
    pen.g(1, "noteheadBlack", 2.4, 4.5)
    xa, xb = (a.x + layout.HEAD_W) * k, b.x * k
    coords = [vrv.Coord(round(xa), [-8], 6), vrv.Coord(round(xb), [12], 6)]
    for co in coords:
        co.y_beam = -2.0 * k
    polys = [
        [(xa, -y * k), (xb, -y * k), (xb, -(y + 0.5) * k), (xa, -(y + 0.5) * k)] for y in (2.0, 2.75, 3.5)
    ]
    return pen, [a, b], coords, polys


def test_with_no_room_the_lines_get_thinner_and_closer(monkeypatch):
    pen, members, coords, polys = _band(monkeypatch)
    fit = layout._fit_beam(pen, members, coords, polys, 0.0, lambda c: c.stem > 0)
    assert fit is not None and fit.size < 1.0
    k = vrv.VU
    ys = [fit.y(x, y) / -k for p in polys for x, y in p]  # staff y, down
    white = layout.BEAM_HEAD_WHITE - 1e-6
    top_head = layout.box("noteheadBlack")
    assert min(ys) >= 1.5 - top_head.bottom + white  # under the upper head
    assert max(ys) <= 4.5 - top_head.top - white  # over the lower one


def test_lines_already_clear_stay(monkeypatch):
    pen, members, coords, polys = _band(monkeypatch)
    pen.prims = pen.prims[:2]  # no other voice
    assert layout._fit_beam(pen, members, coords, polys, 0.0, lambda c: c.stem > 0) is None


def test_with_room_the_lines_only_move(monkeypatch):
    pen, members, coords, polys = _band(monkeypatch)
    pen.prims = pen.prims[:3]  # one head of another voice, on the lines
    fit = layout._fit_beam(pen, members, coords, polys, 0.0, lambda c: c.stem > 0)
    assert fit is not None and fit.size == 1.0 and fit.tilt == 0.0 and fit.d != 0.0
