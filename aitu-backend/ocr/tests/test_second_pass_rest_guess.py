"""The second pass, review 2 (group render-espaciado): a voice that rests (a silencio is not written) comes back after
a silencio of the figure of its note before, not when a note of another voice of its pentagrama ends. One negra is
500 ms."""

from __future__ import annotations

from textwrap import dedent

from aitu_ocr.second_pass import second_pass


def ann(body: str, ctx: str = "U=treble L=treble key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def column_ms(r) -> list[float]:
    out: dict[int, float] = {}
    for k, n in r.note_of.items():
        out.setdefault(k[1], n.on_ms)
    return [round(out[i], 3) for i in sorted(out)]


def test_a_voice_comes_back_after_a_silencio_of_its_figure():
    # L: F G F (corcheas, stems up), a silencio de corchea (not written) under a blanca con puntillo (stem down),
    # then G F again: the G comes one corchea after the blanca, not when the blanca ends (Schumann, p0131 c1)
    r = second_pass([ann("""
        L: F4:8 up b1
        L: G4:8 up b1
        L: F4:8 up b1
        L: D4:2. dn
        L: G4:8 up b2
        L: F4:8 up b2
        bar
    """)])
    assert column_ms(r) == [0, 250, 500, 750, 1000, 1250]


def test_a_voice_after_the_end_of_another_voice_keeps_its_time():
    # the stem-up voice rests longer than a corchea: the note of the other voice that ends first still bounds it
    r = second_pass([ann("""
        L: F4:8 up b1
        L: G4:8 up b1
        L: D4:8 dn
        L: G4:4 up
        bar
    """)])
    assert column_ms(r)[:4] == [0, 250, 500, 750]
