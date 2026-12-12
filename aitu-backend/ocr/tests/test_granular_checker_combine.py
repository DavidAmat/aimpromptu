"""agree.py and combine.py of the checker (Phase 3B.3.4): pure functions, no files, no network."""

from lab.granular.checker import agree as A
from lab.granular.checker import combine as C


def test_agree_same_op_head_value_why_ignored():
    first = [{"op": "place", "head": "h3", "to": "D5", "why": "a"}, {"op": "sign", "head": "h4", "to": "#"}]
    second = [{"op": "place", "head": "H3", "to": "d5", "why": "b"}, {"op": "sign", "head": "h4", "to": "n"}]
    assert A.agree(first, second) == [first[0]]


def test_agree_add_needs_same_where_and_note():
    a = {"op": "add", "beside": "h1", "where": "chord", "note": "E5"}
    assert A.agree([a], [dict(a, where="column", staff="U", figure="4")]) == []
    assert A.agree([a], [dict(a)]) == [a]


def test_combine_first_per_head_wins_and_drop_ops():
    v = [{"op": "figure", "head": "h2", "to": "8"}]
    d = [{"op": "figure", "head": "h2", "to": "16"}, {"op": "sign", "head": "h5", "to": "#"}]
    assert C.combine([v, d]) == [v[0], d[1]]
    assert C.parse_run("sonnetdoubt-v2:-add,-sign") == ("sonnetdoubt-v2", {"add", "sign"})
    assert C.parse_run("sonnetver-v2") == ("sonnetver-v2", set())


def test_combine_adds_keyed_by_beside_where_staff_note():
    a1 = {"op": "add", "beside": "h1", "where": "chord", "note": "E5"}
    a2 = {"op": "add", "beside": "h1", "where": "chord", "note": "G5"}
    assert C.combine([[a1], [a2, dict(a1)]]) == [a1, a2]
