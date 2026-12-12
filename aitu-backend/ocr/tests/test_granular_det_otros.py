"""Trinos detector (``lab/granular/det/otros``): the measure gives 100 % for the truth as prediction (crops of val and of train, tiles of val and of train) and catches mutations (a wrong kind, a note one
column off, a duplicate, an extra sign, a box off the sign on tiles, a wave end past the next column), and ``--split test`` is refused without ``--read-test-once``."""
import json
import pytest
from lab.granular.det.otros import measure as M, known as K, baseline as B


def _crops(split):
    return [c for c in K.crops_of(split) if (K.scene(c) or {}).get("trinos")]


def _write_crops(tmp, split, mutate=None):
    d = tmp / f"crops-{split}"; d.mkdir(exist_ok=True)
    for cid in _crops(split):
        pr = K.truth_pred(K.scene(cid))["trinos"]
        if mutate: pr = mutate(cid, pr)
        (d / f"{cid}.json").write_text(json.dumps({"trinos": pr}))
    return d


def _crops_measure(tmp, split="val", mutate=None):
    d = _write_crops(tmp, split, mutate); r = M.measure_crops(d, _crops(split), 0.5); assert r["missing"] == 0 and not r["no_scene"]
    return r, M.summarise(r["truth"], r["pred"])


def _tiles_measure(tmp, split, mutate=None):
    d = tmp / f"tiles-{split}"; d.mkdir(exist_ok=True)
    for s in K.tile_samples(split):
        pr = K.truth_pred_tile(s)["trinos"]
        if mutate: pr = mutate(s, pr)
        (d / f"{s['id']}.json").write_text(json.dumps({"trinos": pr}))
    r = M.measure_tiles(d, split, 0.5); assert r["missing"] == 0
    return r, M.summarise(r["truth"], r["pred"])


@pytest.mark.parametrize("split", ["val", "train"])
def test_truth_is_perfect_on_crops(tmp_path, split):
    r, S = _crops_measure(tmp_path, split); a = S["all"]
    assert a["truth"] >= 10 and a["right"] == a["truth"] and a["recall"] == 1.0 and a["precision"] == 1.0 and a["pred_errors"] == 0
    assert all(r_["kind"] == "right" for r_ in r["truth"])
    for k in ("note", "sign", "zzend"):
        n, d = a["parts"][k]; assert n == d, k
    for k in K.KINDS: assert S[k]["truth"] > 0 and S[k]["recall"] == 1.0, k


@pytest.mark.parametrize("split", ["val", "train"])
def test_truth_is_perfect_on_tiles(tmp_path, split):
    r, S = _tiles_measure(tmp_path, split); a = S["all"]
    assert a["truth"] >= 7 and a["right"] == a["truth"] and a["precision"] == 1.0 and a["pred_errors"] == 0


def test_tiles_have_their_main_trino():
    for split in ("train", "val"):
        for s in K.tile_samples(split):
            sc = K.scene(s["crop"]); assert any(t["sample"] == s["id"] for t in sc["trinos"]), s["id"]


def test_wrong_kind_is_caught(tmp_path):
    swap = {"tr": "zigzag", "zigzag": "tr-zigzag", "tr-zigzag": "tr"}
    def mut(cid, pr):
        for p in pr: p["kind"] = swap[p["kind"]]
        return pr
    r, S = _crops_measure(tmp_path, "val", mut); a = S["all"]
    assert a["right"] == 0 and a["truth_errors"] == {"kind": a["truth"]} and a["pred_error_kinds"] == {"related": a["truth"]}


def test_note_one_column_off_is_caught(tmp_path):
    def mut(cid, pr):
        for p in pr: p["note"] = {"box": None, "x": p["note"]["x"] + 1.6 * M.SP}
        return pr
    r, S = _crops_measure(tmp_path, "val", mut); a = S["all"]
    assert a["right"] < a["truth"] and a["pred_errors"] > 0
    def mut2(cid, pr):
        for p in pr: p["note"] = {"box": None, "x": p["note"]["x"] + 0.5 * M.SP}
        return pr
    assert _crops_measure(tmp_path, "val", mut2)[1]["all"]["right"] == _crops_measure(tmp_path, "val")[1]["all"]["right"]


def test_wrong_pentagrama_is_caught(tmp_path):
    def mut(cid, pr):
        for p in pr: p["note"] = {"box": None, "x": p["note"]["x"]}; p["pentagrama"] = 1 - (p["pentagrama"] or 0) if len(K.scene(cid)["staffs"]) > 1 else 5
        return pr
    r, S = _crops_measure(tmp_path, "val", mut); assert S["all"]["right"] == 0


def test_duplicate_and_extra_are_caught(tmp_path):
    def mut(cid, pr):
        out = list(pr) + [dict(p) for p in pr]
        out.append({"box": [5, 5, 60, 40], "kind": "tr", "wave": None, "note": {"box": None, "x": 5.0}, "alteracion": None, "pentagrama": 0, "score": 0.9})
        return out
    r, S = _crops_measure(tmp_path, "val", mut); a = S["all"]
    assert a["recall"] == 1.0 and a["pred_error_kinds"].get("duplicate") == a["truth"] and a["pred_error_kinds"].get("extra", 0) >= 1 and a["precision"] < 1.0


def test_a_missing_trino_and_the_threshold(tmp_path):
    def mut(cid, pr):
        for p in pr: p["score"] = 0.3
        return pr
    r, S = _crops_measure(tmp_path, "val", mut)
    assert S["all"]["right"] == 0 and S["all"]["pred"] == 0 and S["all"]["truth_errors"] == {"not-found": S["all"]["truth"]}


def test_box_off_the_sign_is_caught_on_tiles(tmp_path):
    def mut(s, pr):
        for p in pr: p["box"] = [p["box"][0] + 2 * M.SP, p["box"][1], p["box"][2] + 2 * M.SP, p["box"][3]]; p["wave"] = None
        return pr
    r, S = _tiles_measure(tmp_path, "train", mut); a = S["all"]
    assert a["right"] < a["truth"] and a["truth_errors"].get("box", 0) > 0


def test_letters_or_letters_plus_wave_are_both_accepted(tmp_path):
    """a truth box may hold the letters only or letters + wave: the prediction's ``box`` or its union with ``wave`` is compared"""
    def mut(s, pr):
        for p in pr:
            if p["kind"] == "tr-zigzag":
                b = p["box"]; p["wave"] = list(b); p["box"] = [b[0], b[1], b[0] + 0.3 * (b[2] - b[0]), b[3]]   # letters only; the union with the wave is the old box
        return pr
    r, S = _tiles_measure(tmp_path, "train", mut); assert S["all"]["right"] == S["all"]["truth"]


def test_a_wave_past_the_next_column_is_caught(tmp_path):
    def mut(cid, pr):
        for p in pr:
            if p["wave"] is not None: p["wave"][2] += 4 * M.SP
        return pr
    r, S = _crops_measure(tmp_path, "train", mut); n, d = S["all"]["parts"]["zzend"]
    assert d >= 10 and n == 0 and S["all"]["right"] == S["all"]["truth"]   # the end is reported apart: the trino is found at its note


def test_zzend_truth_is_read():
    n = sum(t["zzend_ci"] is not None for c in _crops("train") for t in K.scene(c)["trinos"]); assert n >= 10


def test_the_baseline_of_the_ocr_of_today_is_empty(tmp_path):
    assert B.ocr_trinos(K.scene(_crops("val")[0])["ocr"]) == []


def test_test_split_refused(capsys):
    assert M.main(["--pred", "/nonexistent", "--mode", "crops", "--split", "test"]) == 2
    assert "refused" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------ the decode (code after the network) on drawn maps
def _scene_image():
    import numpy as np, cv2
    img = np.full((300, 700), 255, np.uint8)
    for k in range(5): cv2.line(img, (0, 200 + 24 * k), (699, 200 + 24 * k), 0, 2)
    cv2.ellipse(img, (120, 224), (15, 11), -20, 0, 360, 0, -1)          # a head
    return img


def _maps(boxes):
    import numpy as np
    P = np.zeros((2, 150, 350), np.float32)
    for ch, (x0, y0, x1, y1) in boxes: P[ch, y0 // 2:y1 // 2, x0 // 2:x1 // 2] = 0.95
    return P


def _draw(img, letters, wave):
    import cv2
    x0, y0, x1, y1 = letters; cv2.putText(img, "tr", (x0, y1), cv2.FONT_HERSHEY_COMPLEX, 1.4, 0, 3)
    if wave:
        a, b, c, d = wave; n = int((c - a) / 8)
        for i in range(n): cv2.line(img, (a + 8 * i, b if i % 2 else d), (a + 8 * (i + 1), d if i % 2 else b), 0, 2)


def test_decode_joins_letters_and_wave_and_gives_the_note():
    from lab.granular.det.otros import predict as P, rules as RU
    import numpy as np
    img = _scene_image(); _draw(img, (100, 90, 150, 140), (152, 110, 330, 134)); st = [RU.Staff(np.vstack([np.full(700, 200 + 24 * k, np.float32) for k in range(5)]), "treble", "U")]
    heads = [[105, 213, 135, 235]]
    d = P.decode(_maps([(0, (96, 80, 156, 150)), (1, (150, 104, 334, 140))]), img, st, heads)
    assert len(d["trinos"]) == 1 and d["trinos"][0]["kind"] == "tr-zigzag" and d["trinos"][0]["wave"] is not None and d["trinos"][0]["pentagrama"] == 0 and d["trinos"][0]["note"]["box"] == heads[0]
    d = P.decode(_maps([(0, (96, 80, 156, 150))]), img, st, heads); assert [t["kind"] for t in d["trinos"]] == ["tr"]


def test_decode_drops_a_sign_with_no_note_and_a_vertical_wave():
    from lab.granular.det.otros import predict as P, rules as RU
    import numpy as np, cv2
    img = _scene_image(); _draw(img, (100, 90, 150, 140), None); st = [RU.Staff(np.vstack([np.full(700, 200 + 24 * k, np.float32) for k in range(5)]), "treble", "U")]
    d = P.decode(_maps([(0, (96, 80, 156, 150))]), img, st, [[400, 213, 430, 235]]); assert d["trinos"] == [] and d["dropped"][0]["why"] == "no-note"
    img2 = _scene_image(); cv2.line(img2, (300, 20), (300, 120), 0, 3)
    d = P.decode(_maps([(1, (296, 20, 306, 120))]), img2, st, [[105, 213, 135, 235]]); assert d["trinos"] == [] and d["dropped"][0]["why"] == "wave-vertical"


def test_other_entry_points_refuse_test():
    from lab.granular.det.otros import predict as P, measure_lineas as ML, view as V, baseline as B
    assert P.main(["--run", "x", "--crops-of", "test"]) == 2 and ML.main(["--run", "x", "--split", "test"]) == 2 and V.main(["--crops-of", "test"]) == 2 and B.main(["--split", "test"]) == 2


def test_the_note_is_the_column_under_the_sign():
    from lab.granular.det.otros import rules as RU
    import numpy as np
    st = [RU.Staff(np.vstack([np.full(700, 200 + 24 * k, np.float32) for k in range(5)]), "treble", "U")]
    hb, p = RU.note_of([100, 90, 150, 140], "tr", [[300, 213, 330, 235], [110, 250, 140, 272], [112, 213, 142, 235]], st); assert hb == [112, 213, 142, 235] and p == 0


def test_pieces_of_one_wave_cut_by_a_stem_are_one_line():
    from lab.granular.det.otros import predict as P
    mk = lambda x0, x1, n: {"box": [x0, 100.0, x1, 118.0], "score": 0.9, "cstd": 2.0, "peak": 0.9, "n": n}
    out = P.merge_waves([mk(100, 160, 50), mk(190, 300, 90), mk(900, 960, 50)]); assert len(out) == 2 and out[0]["box"][0] == 100 and out[0]["box"][2] == 300
    far = {"box": [190.0, 160.0, 300.0, 178.0], "score": 0.9, "cstd": 2.0, "peak": 0.9, "n": 90}
    assert len(P.merge_waves([mk(100, 160, 50), far])) == 2   # another height: another line


def test_alt_blobs_close_the_gap_a_staff_line_leaves():
    import numpy as np, cv2
    from lab.granular.det.otros import alt as AL
    img = np.full((200, 300), 255, np.uint8); cv2.line(img, (0, 100), (299, 100), 0, 2); cv2.line(img, (150, 70), (150, 130), 0, 3)   # a vertical stroke crossed by a staff line
    b = AL.blobs(img, [140, 60, 160, 140]); assert any(q[0][1] <= 72 and q[0][3] >= 128 for q in b)
    assert AL.norm(b[0][1]).shape == (1, 28, 20)


def test_wavy_line_after_the_letters():
    """a wavy line right of the letters is found to its end; a ligadura and a line of dashes are not"""
    import numpy as np
    from lab.granular.det.otros import tail as TL
    wavy = np.full((120, 500), 255, np.uint8); slur = wavy.copy(); dash = wavy.copy()
    for x in range(70, 300):
        y = int(round(60 + 4 * np.sin(x / 4.0))); wavy[y - 2:y + 3, x] = 0
        y = int(round(60 - 10 * np.sin((x - 70) / 73.0))); slur[y - 2:y + 2, x] = 0
        if x % 20 < 12: dash[58:62, x] = 0
    b = TL.wave_after(wavy, [30, 40, 62, 72]); assert b is not None and abs(b[2] - 300) <= 2
    assert TL.wave_after(slur, [30, 40, 62, 72]) is None and TL.wave_after(dash, [30, 40, 62, 72]) is None
    assert abs(TL.extend(wavy, [70, 54, 120, 67])[2] - 300) <= 2
