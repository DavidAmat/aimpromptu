"""3B.4.14: the key-change step (``fix/frame/keys.py``), the family chain (``fix/frame/chain.py``) switches, and the rule checks (``fix/frame/rules.py``). CPU, synthetic scenes."""

import copy

from lab.granular.fix.frame import chain, keys, rules


def _staff(i, y0):
    return {"index": i, "x0": 0, "x1": 1000, "lines": [[0] + [y0 + 24 * k for k in range(5)], [1000] + [y0 + 24 * k for k in range(5)]]}


def _scene(arms=(), heads=(), grupos=(), figuras=()):
    return {"staffs": [_staff(0, 100), _staff(1, 300)], "armaduras": list(arms), "heads": list(heads), "grupos": list(grupos), "figuras": list(figuras), "adornos": [],
            "dropped": [], "claves": [], "params": {}}


def _sign(kind, x):
    return {"box": [x, 100, x + 20, 160], "kind": kind}


CAMBIO = {"box": [500, 90, 700, 170], "kind": "cambio-con-becuadros", "count": 8, "pentagrama": 0, "score": 0.9,
          "signs": [_sign("becuadro", 500 + 25 * i) for i in range(4)] + [_sign("bemol", 600 + 25 * i) for i in range(4)]}


def test_keys_split_and_input_unchanged():
    sc = _scene([CAMBIO])
    before = copy.deepcopy(sc)
    new, info = keys.apply(sc)
    assert sc == before
    kinds = [(a["kind"], a["count"]) for a in new["armaduras"]]
    assert kinds == [("becuadros", 4), ("bemoles", 4)]
    assert info["keys"] and new["params"]["keys"]


def test_keys_only_naturals_is_key_0():
    a = dict(CAMBIO, count=4, signs=[_sign("becuadro", 500 + 25 * i) for i in range(4)])
    new, _ = keys.apply(_scene([a]))
    assert [(x["kind"], x["count"]) for x in new["armaduras"]] == [("becuadros", 4)]


def test_keys_switch_off_and_nothing_to_do():
    sc = _scene([CAMBIO])
    assert keys.apply(sc, on=False)[0] is sc
    plain = _scene([{"box": [50, 90, 90, 170], "kind": "bemoles", "count": 2, "pentagrama": 0, "signs": []}])
    assert keys.apply(plain)[0] is plain


def test_chain_off_returns_input():
    sc = _scene([CAMBIO])
    assert chain.apply(sc, None, on=False) == (sc, {})


def test_chain_keys_only():
    old = chain.STEPS
    try:
        chain.STEPS = "keys"
        new, info = chain.apply(_scene([CAMBIO]), None)
        assert "keys" in info and new["armaduras"][1]["kind"] == "bemoles"
    finally:
        chain.STEPS = old


def _head(i, pent, place, x, y):
    return {"id": i, "pentagrama": pent, "place": place, "box": [x, y - 12, x + 30, y + 12], "small": False}


def test_rule_second_same_side_and_key_change():
    hs = [_head("h1", 0, 6, 100, 160), _head("h2", 0, 7, 102, 148)]
    sc = _scene([CAMBIO], hs, figuras=[{"id": "f0", "heads": ["h1", "h2"]}])
    v = rules.check(sc, "", None)
    names = sorted(x["rule"] for x in v)
    assert names == ["key-change-unread", "second-same-side"]
    # a third on one side, or a second across the stem: no violation
    hs2 = [_head("h1", 0, 6, 100, 160), _head("h2", 0, 8, 100, 136)]
    hs3 = [_head("h1", 0, 6, 100, 160), _head("h2", 0, 7, 128, 148)]
    for h in (hs2, hs3):
        assert rules.check(_scene([], h, figuras=[{"id": "f0", "heads": ["h1", "h2"]}]), "", None) == []


def test_rule_gap_head_alone():
    # staff 0 lines 100..196, staff 1 300..396: gap 196..300
    hs = [_head("h1", 0, -4, 100, 250), _head("h2", 1, 6, 140, 324), _head("h3", 1, 4, 180, 348)]
    g = {"id": "g0", "members": [{"heads": ["h1"]}, {"heads": ["h2"]}, {"heads": ["h3"]}]}
    v = rules.check(_scene([], hs, grupos=[g]), "", None)
    assert [x["rule"] for x in v] == ["gap-head-alone"]
    hs[0]["pentagrama"] = 1
    assert rules.check(_scene([], hs, grupos=[g]), "", None) == []
