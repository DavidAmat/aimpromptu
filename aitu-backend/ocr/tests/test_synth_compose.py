"""The composer (aitu_ocr.synth.compose): every recipe writes valid annotations, and the generator draws at least 80 %
of 20 of them with no failed check in two fonts."""

import numpy as np
import pytest

from aitu_ocr.annotation import parse, validate
from aitu_ocr.synth import compose

# the subsections the brief asks for first (plan section 2.7: where a reader fails and real samples are rare)
REQUIRED = [
    "grupos/sub-grupos", "grupos/linea-gruesa-corta-de-una-nota", "grupos/mixtos", "grupos/fusas-y-semifusas",
    "grupos/grupo-entre-las-dos-manos", "grupos/grupo-que-cruza-el-compas", "grupos/palos-arriba-y-abajo-en-el-mismo-grupo",
    "grupos/nota-en-grupo-superior-e-inferior", "grupos/blancas-dentro-de-grupo", "grupos/gancho-y-grupo-en-la-misma-nota",
    "tresillos/tresillo-con-numero", "tresillos/grupo-de-x-con-numero", "tresillos/sin-numero-impreso",
    "adorno/nota-de-adorno-suelta", "adorno/grupo-de-notas-de-adorno", "adorno/notas-pequenas-de-orquesta",
    "adorno/tamano-normal-frente-a-pequeno", "alteraciones/sostenido", "alteraciones/bemol", "alteraciones/becuadro",
    "alteraciones/doble-sostenido", "alteraciones/doble-bemol", "alteraciones/muchas-en-un-acorde",
    "alteraciones/alteracion-en-medio-de-un-grupo", "adorno/alteraciones-pequenas", "claves/cambio-antes-del-compas",
    "claves/en-medio-del-compas", "claves/en-medio-de-un-grupo", "claves/en-una-sola-mano",
    "armaduras/armadura-al-inicio-de-linea", "armaduras/cambio-de-armadura", "trinos/tr", "trinos/zigzag", "trinos/ambos",
    "trinos/alteracion-encima-del-trino", "trinos/con-notas-de-adorno-antes-o-despues", "octavas/8va", "octavas/8vb",
    "octavas/15ma", "lineas-adicionales/muchas-lineas-adicionales",
    "lineas-adicionales/notas-colgando-de-la-mano-izquierda-hacia-arriba",
    "lineas-adicionales/notas-colgando-de-la-mano-derecha-hacia-abajo", "manos/una-mano-parada",
    "puntos/puntillo-frente-a-picado", "compases/barra-de-compas", "compases/doble-barra", "compases/barra-final",
    "compases/repeticion-con-puntos", "figuras/redondas", "figuras/acordes-con-segundas",
]
FONTS = ("Leipzig", "Leland")


def _seed(sub: str) -> int:
    return sum(ord(ch) * (i + 1) for i, ch in enumerate(sub)) % 2**32


def test_required_subsections_are_known():
    assert set(REQUIRED) <= set(compose.SUBSECTIONS)
    with pytest.raises(ValueError):
        compose.compose("grupos/no-such-thing", np.random.default_rng(0))


@pytest.mark.parametrize("sub", compose.SUBSECTIONS)
def test_recipe_valid(sub):
    rng = np.random.default_rng(_seed(sub))
    texts = [compose.compose(sub, rng) for _ in range(20)]
    for t in texts:
        assert not [p for p in validate(parse(t)) if p.level == "error"], t
    assert len(set(texts)) >= 10  # random, not one crop again and again


@pytest.mark.parametrize("sub", compose.SUBSECTIONS)
def test_recipe_drawn(sub):
    pytest.importorskip("verovio")
    from aitu_ocr.synth import make
    from aitu_ocr.synth.mei import Unsupported

    rng = np.random.default_rng(_seed(sub) + 1)
    ok = total = 0
    for _ in range(20):
        text = compose.compose(sub, rng)
        kw = compose.extras(text)
        for font in FONTS:
            total += 1
            try:
                ok += make(text, font=font, **kw).ok
            except Unsupported:
                pass
    assert ok >= 0.8 * total, f"{sub}: {ok} of {total} drawn"


def _make(text, **kw):
    pytest.importorskip("verovio")
    from aitu_ocr.synth import make

    return make(text, **kw)


def test_subjects_are_in_the_text():
    rng = np.random.default_rng(3)
    t = compose.compose("grupos/sub-grupos", rng)
    assert "=" in t and "/" in t  # explicit counts of a sub-grupo
    t = compose.compose("grupos/nota-en-grupo-superior-e-inferior", rng)
    assert " =" in t
    t = compose.compose("armaduras/armadura-al-inicio-de-linea", rng)
    lines = t.splitlines()
    assert lines[2].startswith("clef U") and lines[3].startswith("clef L") and lines[4].startswith("key ")
    for sub, needle in (("octavas/8vb", "8vb L start"), ("octavas/15ma", "15ma U start"), ("trinos/ambos", "zzend"),
                        ("compases/barra-final", "bar final"), ("alteraciones/doble-bemol", "bb")):
        assert needle in compose.compose(sub, rng), sub


def test_extras_hollow_gancho_picado():
    rng = np.random.default_rng(11)
    t = compose.compose("grupos/blancas-dentro-de-grupo", rng)
    ex = compose.extras(t)
    assert ex["variants"]["hollow"]
    s = _make(t, **ex)
    assert s.ok, [str(p) for p in s.problems]
    assert any(o["cls"] == "head_hollow" and o["in_truth"] for o in s.labels["objects"])

    t = compose.compose("grupos/gancho-y-grupo-en-la-misma-nota", rng)
    ex = compose.extras(t)
    assert ex["clutter"]
    s = _make(t, **ex)
    assert s.ok, [str(p) for p in s.problems]
    assert any(o["cls"] == "flag" and not o["in_truth"] for o in s.labels["objects"])
    assert s.ann == _make(t).ann  # the second stem is not in truth

    for seed in range(10):
        t = compose.compose("puntos/puntillo-frente-a-picado", np.random.default_rng(seed))
        if "@stacc" in t:
            break
    s = _make(t, **compose.extras(t))
    assert s.ok
    assert any(o["cls"] == "staccato" for o in s.labels["objects"])
    assert any(o["cls"] == "dot" and o["in_truth"] for o in s.labels["objects"])


def test_new_recipes_write_the_cases_of_the_format_of_today():
    rng = np.random.default_rng(5)
    kinds = {"rest": 0, "three": 0, "key_start": 0}
    for _ in range(30):
        a = parse(compose.compose("ruido/silencios", rng))
        kinds["rest"] += any(getattr(x, "kind", None) == "rest" for x in a.lines)
        a = parse(compose.compose("pentagramas-extra/linea-de-tres-pentagramas", rng))
        kinds["three"] += a.staff_names == ["U", "L", "X"] and not any(s.small for s in a.staves)
        a = parse(compose.compose("armaduras/cambio-de-armadura", rng))
        kinds["key_start"] += getattr(a.lines[0], "kind", None) == "key"
    assert kinds["rest"] == 30 and kinds["three"] == 30 and kinds["key_start"] >= 3


def test_composer_never_writes_a_number_over_notes_with_no_linea_gruesa():
    rng = np.random.default_rng(1)
    for sub in compose.SUBSECTIONS:
        for _ in range(10):
            for x in parse(compose.compose(sub, rng)).lines:
                if hasattr(x, "parts"):
                    for us in x.parts.values():
                        for u in us:
                            assert u.number is None or u.grupo is not None, sub


def test_bracket_hint_gives_a_clutter_bracket_and_no_number_tag():
    rng = np.random.default_rng(2)
    text = compose.compose("tresillos/numero-con-corchete", rng)
    assert "@bracket" in text and " t1=" not in text
    ex = compose.extras(text)
    assert any("tupletSpan" in c.xml for c in ex["clutter"])
