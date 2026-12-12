"""The scene layers of the OCR viewer (``lab/ocrview/scene_layers``): the draw lists of a made-up crop scene (no GPU, no detector)."""
import copy
import json
from pathlib import Path

import pytest

from lab.ocrview import scene_layers as S

W, H = 400, 300


def _scene():
    h = lambda i, x, owner, of, place=0: {"id": f"h{i}", "box": [x, 100.0, x + 28, 126.0], "pentagrama": 0, "place": place, "hollow": False, "small": False,  # noqa: E731
                                          "score": 0.9, "owner": owner, "of": of}
    return {
        "version": "t", "image": {"kind": "crop", "id": "c", "size": [W, H]},
        "heads": [h(0, 20, "grupo", "g0"), h(1, 80, "grupo", "g0"), h(2, 140, "figura", "f0"), h(3, 200, "adorno", "a0"), h(4, 260, "orphan", None),
                  h(5, 320, "grupo", "g1", 2)],
        "grupos": [{"id": "g0", "box": [20, 60, 108, 130], "score": 0.8, "pentagramas": [0], "polys": [{"level": 1, "stub": False, "points": [[22, 60], [106, 60], [106, 70], [22, 70]]}],
                    "members": [{"palo": [44, 60, 48, 110], "up": True, "tip": [46, 60], "heads": ["h0"], "left": 0, "right": 1, "figure": 8, "score": 0.9},
                                {"palo": [104, 60, 108, 110], "up": True, "tip": [106, 60], "heads": ["h1"], "left": 1, "right": 0, "figure": 8, "score": 0.9}]},
                   {"id": "g1", "box": [320, 60, 350, 130], "score": 0.8, "pentagramas": [0], "polys": [], "members": [
                       {"palo": [344, 60, 348, 110], "up": True, "tip": [346, 60], "heads": ["h5"], "left": 0, "right": 0, "figure": 4, "score": 0.9}]}],
        "figuras": [{"id": "f0", "box": [140, 60, 170, 126], "heads": ["h2"], "palo": [164, 60, 168, 110], "up": True, "ganchos": 1, "gancho": [168, 60, 180, 80], "figure": 8,
                     "subgrupo": "corchea", "pentagrama": 0, "score": 0.8}],
        "adornos": [{"id": "a0", "box": [200, 60, 230, 126], "kind": "figura", "slash": False, "members": [{"heads": ["h3"], "palo": [224, 60, 228, 110], "up": True,
                                                                                                           "ganchos": 0, "figure": 4}], "polys": [], "pentagrama": 0, "score": 0.7}],
        "orphans": ["h4"],
        "silencios": [{"id": "s0", "box": [10, 200, 40, 240], "kind": "negra", "puntillo": [42, 210, 48, 216], "pentagrama": 1, "score": 0.9}],
        "alteraciones": [{"id": "al0", "box": [50, 95, 70, 135], "kind": "sostenido", "small": False, "parens": False, "pentagrama": 0, "place": 0, "head": "h1", "score": 0.9},
                         {"id": "al1", "box": [380, 95, 395, 135], "kind": "bemol", "small": False, "parens": False, "pentagrama": 0, "place": 0, "head": None, "score": 0.9}],
        "puntillos": [{"box": [110, 110, 118, 118], "of": "nota", "head": "h1", "silencio": None, "order": 1, "pentagrama": 0, "score": 0.9},
                      {"box": [50, 215, 58, 223], "of": "silencio", "head": None, "silencio": "s0", "order": 1, "pentagrama": 1, "score": 0.9}],
        "numeros": [{"box": [50, 20, 70, 50], "n": 3, "bracket": [20, 50, 108, 56], "grupo": "g0", "pentagrama": 0, "score": 0.9}],  # no "heads": derived from the grupo
        "claves": [{"id": "c0", "box": [0, 90, 20, 190], "kind": "clave-de-fa", "small": False, "pentagrama": 0, "score": 0.9}],
        "armaduras": [{"box": [100, 150, 140, 190], "kind": "bemoles", "count": 2, "signs": [{"box": [100, 150, 118, 190], "kind": "bemol"}, {"box": [122, 150, 140, 190], "kind": "bemol"}],
                       "pentagrama": 0, "score": 0.9}],
        "octavas": [{"kind": "8va", "numero": [200, 10, 230, 40], "linea": [232, 20, 330, 30], "line": [[232, 25], [330, 25]], "x0": 200, "x1": 330, "has_start": True, "has_end": True,
                     "hook": True, "pentagrama": 0, "side": "above", "score": 0.7}],
        "trinos": [{"box": [140, 20, 170, 50], "kind": "tr-zigzag", "wave": [172, 30, 250, 40], "head": "h2", "alteracion": None, "pentagrama": 0, "score": 0.9}],
        "dropped": [{"detector": "alteraciones", "item": "alteracion", "why": "unsure", "box": [300, 200, 320, 240], "score": 0.3}],
    }


def _in(b):  # b is inside the crop image
    return 0 <= b[0] < b[2] <= W and 0 <= b[1] < b[3] <= H


def test_every_item_and_part_is_a_box_in_crop_pixels():
    out = S.layers_for(_scene())
    assert out["size"] == [W, H]
    for key, items in out["layers"].items():
        for it in items:
            assert len(it["box"]) == 4 and it["box"][0] < it["box"][2] and it["box"][1] < it["box"][3], (key, it["id"])
            assert _in(it["box"]), (key, it["id"])
            for p in it["parts"]:
                assert _in(p["box"]), (key, it["id"], p)
            for poly in it["polys"]:
                assert all(0 <= x <= W and 0 <= y <= H for x, y in poly)
    assert all(out["counts"].values())


def test_one_layer_per_detector_with_the_expected_items():
    c = S.layers_for(_scene())["counts"]
    assert c == {"s_grupos": 2, "s_figuras": 1, "s_adornos": 1, "s_silencios": 1, "s_alteraciones": 2, "s_puntillos": 2, "s_numeros": 1, "s_claves": 1,
                 "s_armaduras": 1, "s_octavas": 1, "s_trinos": 1, "s_orphans": 1, "s_dropped": 1}
    assert set(c) == {k for k, *_ in S.LAYERS}


def test_heads_are_drawn_once_under_their_owner_and_orphans_apart():
    out = S.layers_for(_scene())["layers"]
    heads = lambda k: sorted(p["tip"].split()[1] for it in out[k] for p in it["parts"] if p["kind"] == "head")  # noqa: E731
    assert heads("s_grupos") == ["h0", "h1", "h5"] and heads("s_figuras") == ["h2"] and heads("s_adornos") == ["h3"]
    assert [it["id"] for it in out["s_orphans"]] == ["h4"]
    g0 = next(it for it in out["s_grupos"] if it["id"] == "g0")
    assert len(g0["polys"]) == 1 and sum(p["kind"] == "palo" for p in g0["parts"]) == 2


def test_every_link_ends_on_an_existing_box():
    sc = _scene()
    out = S.layers_for(sc)
    boxes = {h["id"]: h["box"] for h in sc["heads"]} | {s["id"]: s["box"] for s in sc["silencios"]}
    links = [(k, lk) for k, items in out["layers"].items() for it in items for lk in it["links"]]
    assert {k for k, _ in links} == {"s_alteraciones", "s_puntillos", "s_numeros", "s_trinos"}
    for k, lk in links:
        assert lk["to"] == S.ctr(boxes[lk["to_id"]]), (k, lk)
    # the number without "heads" in the scene covers the two members of g0 under its bracket (derived), and its links say so
    assert sorted(lk["to_id"] for k, lk in links if k == "s_numeros") == ["h0", "h1"]
    assert sorted(lk["to_id"] for k, lk in links if k == "s_puntillos") == ["h1", "s0"]
    assert out["bad_refs"] == []  # al1 has head null: no link and no bad ref


def test_a_reference_to_nothing_is_reported_not_drawn():
    sc = _scene()
    sc["alteraciones"][0]["head"] = "h99"
    sc["numeros"][0]["heads"] = ["h0", "h98"]
    sc["heads"][2]["of"] = "f9"  # owner not in the scene: drawn as an orphan and told
    out = S.layers_for(sc)
    assert len(out["bad_refs"]) == 3
    assert not any(lk["to_id"] in ("h99", "h98") for items in out["layers"].values() for it in items for lk in it["links"])
    assert "h2" in [it["id"] for it in out["layers"]["s_orphans"]]


def test_json_round_trip_and_pasajes_val_test_crops_get_no_layers():
    json.dumps(S.layers_for(copy.deepcopy(_scene())))
    assert S.ALLOWED == ("train", "dev")
    split = S.pasajes_split()
    assert {"val", "test"} <= set(split.values())


REAL = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene/crops-val")


@pytest.mark.skipif(not REAL.is_dir(), reason="no scene files on this machine")
def test_real_crop_scenes_have_no_bad_refs_and_have_their_centre_in_the_crop():
    files = sorted(REAL.glob("*.json"))[:40]
    for f in files:
        sc = json.loads(f.read_text())
        out = S.layers_for(sc)
        assert out["bad_refs"] == [], (f.stem, out["bad_refs"][:3])
        w, h = sc["image"]["size"]
        for key, items in out["layers"].items():
            for it in items:
                b = it["box"]
                if key == "s_dropped":  # what a detector left out is not cut to the crop (the page clips it)
                    continue
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2  # the scene keeps an item whose centre is in the crop (README section 5)
                assert 0 <= cx <= w and 0 <= cy <= h, (f.stem, key, it["id"], b)
