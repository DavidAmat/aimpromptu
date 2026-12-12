"""Octavas detector (``lab/granular/det/octavas``): the measure gives 100 % for the truth as prediction and catches mutations (a wrong end, one octava split in two, a fingering 8 taken as an octava,
a wrong kind), and ``--split test`` is refused without ``--read-test-once``."""
import json
import copy
import pytest
from lab.granular.det.octavas import measure as M, known as K

SPLIT = "val"


def _as_pred(t, score=0.9):
    return {"kind": t["kind"], "numero": t["numero"], "linea": list(t["linea"]), "line": [[t["linea"][0], (t["linea"][1] + t["linea"][3]) / 2], [t["linea"][2], (t["linea"][1] + t["linea"][3]) / 2]], "has_start": t["has_start"], "has_end": t["has_end"],
            "hook": t["hook"], "pentagrama": 0, "side": "above" if t["kind"] in ("8va", "15ma") else "below", "score": score}


def _write(tmp, mutate=None):
    d = tmp / "crops"; d.mkdir(exist_ok=True)
    for cid in K.crops_of(SPLIT):
        kn = K.known(cid); pr = [_as_pred(t) for t in kn["octavas"]]
        if mutate: pr = mutate(cid, pr, kn)
        (d / f"{cid}.json").write_text(json.dumps({"octavas": pr}))
    return d


def _measure(tmp, mutate=None):
    acc, missing = M.measure(_write(tmp, mutate), SPLIT, 0.4, tiles=False); assert missing == 0; return acc, acc.summary()


def test_truth_is_perfect(tmp_path):
    acc, S = _measure(tmp_path)
    a = S["all"]; assert a["truth"] >= 10 and a["right"] == a["truth"] and a["recall"] == 1.0 and a["precision"] == 1.0 and a["pred_unknown"] == 0
    assert S["ends_sp"]["start_max_abs"] == 0 and S["ends_sp"]["end_max_abs"] == 0 and acc.errors == []


def test_truth_is_perfect_on_tiles(tmp_path):
    d = tmp_path / "tiles"; d.mkdir()
    for l in open(M.T.GRAN_DS / "samples.jsonl"):
        s = json.loads(l)
        if s["categoria"] != "octavas" or s["split"] != SPLIT: continue
        t, _ = M.tile_truth(s); (d / f"{s['id']}.json").write_text(json.dumps({"octavas": [_as_pred(x) for x in t]}))
    acc, missing = M.measure(d, SPLIT, 0.4, tiles=True); S = acc.summary()
    assert missing == 0 and S["all"]["truth"] >= 7 and S["all"]["recall"] == 1.0 and S["all"]["precision"] == 1.0


def _first(pr):
    return pr[0] if pr else None


def test_wrong_end_is_caught(tmp_path):
    def mut(cid, pr, kn):
        for p in pr: p["linea"][2] += 2.5 * M.SP
        return pr
    acc, S = _measure(tmp_path, mut)
    assert S["all"]["right"] == 0 and S["all"]["wrong"] == S["all"]["truth"] and acc.reasons["end"] == S["all"]["truth"]
    assert S["ends_sp"]["end_median_abs"] == pytest.approx(2.5)


def test_wrong_start_and_kind_are_caught(tmp_path):
    def mut(cid, pr, kn):
        for p in pr: p["linea"][0] -= 1.5 * M.SP
        return pr
    acc, S = _measure(tmp_path, mut); assert S["all"]["right"] == 0 and acc.reasons["start"] == S["all"]["truth"]
    def mut2(cid, pr, kn):
        for p in pr: p["kind"] = "15ma"
        return pr
    acc, S = _measure(tmp_path, mut2); assert S["all"]["right"] == 0 and acc.reasons["kind"] == S["all"]["truth"]


def test_one_octava_split_in_two_is_caught(tmp_path):
    def mut(cid, pr, kn):
        out = []
        for p in pr:
            x0, x1 = p["linea"][0], p["linea"][2]; xm = (x0 + x1) / 2; a = copy.deepcopy(p); b = copy.deepcopy(p); a["linea"][2] = xm - 20; b["linea"][0] = xm + 20; b["numero"] = None; out += [a, b]
        return out
    acc, S = _measure(tmp_path, mut)
    assert S["all"]["right"] == 0 and S["all"]["pred_wrong"] == 2 * S["all"]["truth"] and S["all"]["recall"] == 0 and S["all"]["precision"] == 0


def test_duplicate_piece_over_a_right_octava_is_wrong(tmp_path):
    def mut(cid, pr, kn):
        out = []
        for p in pr:
            b = copy.deepcopy(p); b["score"] = 0.5; b["linea"][2] = (b["linea"][0] + b["linea"][2]) / 2; out += [p, b]
        return out
    acc, S = _measure(tmp_path, mut)
    assert S["all"]["right"] == S["all"]["truth"] and acc.reasons["dup"] == S["all"]["truth"] and S["all"]["precision"] == 0.5


def test_a_fingering_eight_taken_as_octava_is_false(tmp_path):
    """a number with no line (fingering) reported as an octava on a crop with no open mark is a false positive; on an open crop it is unknown"""
    def mut(cid, pr, kn):
        return pr + [{"kind": "8va", "numero": [100, 50, 120, 80], "linea": [100, 55, 150, 60], "has_start": True, "has_end": True, "hook": False, "pentagrama": 0, "side": "above", "score": 0.9}]
    acc, S = _measure(tmp_path, mut)
    n_open = sum(1 for c in K.crops_of(SPLIT) if K.known(c)["open"]); n_all = len(K.crops_of(SPLIT)); a = S["all"]
    assert a["pred_unknown"] <= n_open and a["pred_unknown"] + a["pred_wrong"] >= n_all - 5 and a["pred_wrong"] >= n_all - n_open - 5 and a["right"] == a["truth"] and a["precision"] < 0.1


def test_missed_is_counted(tmp_path):
    acc, S = _measure(tmp_path, lambda cid, pr, kn: [])
    assert S["all"]["right"] == 0 and S["all"]["missed"] == S["all"]["truth"] and S["all"]["recall"] == 0


def test_test_split_refused_without_flag(tmp_path, capsys):
    assert M.main(["--pred", str(tmp_path), "--split", "test"]) == 2
    assert "refused" in capsys.readouterr().err


def test_decode_of_perfect_maps_finds_the_drawn_octavas():
    """the code that joins dashes (``predict.decode``) given the TRUE maps of synthetic windows finds the drawn line: the box overlaps the dash mask's box (the training data must be cached by ``prep.py``)"""
    import random
    import numpy as np
    from lab.granular.det.octavas import data as D, predict as P, rules as R
    if not list(D.CACHE.glob("*.pkl")): pytest.skip("no cache")
    G = D.Gen(D.Data(limit=60)); rng = random.Random(5); n = hit = 0
    for _ in range(40):
        win, dash, n8, n15 = G(rng); ys, xs = np.nonzero(dash)
        if len(xs) < 80 or not (n8 | n15).any(): continue
        y, _w = D.targets(dash, n8, n15); res = P.decode(y, win, R.find_staffs(win)); n += 1
        if any(min(o["linea"][2], xs.max()) - max(o["linea"][0], xs.min()) > 0.5 * (xs.max() - xs.min()) for o in res["octavas"]): hit += 1
    assert n >= 8 and hit >= 0.7 * n


def test_rule_check_flags_a_line_inside_a_pentagrama():
    import numpy as np
    from lab.granular.det.octavas import rules as R
    img = np.full((200, 400), 255, np.uint8); cols = np.stack([np.full(400, 60 + 24 * k, np.float32) for k in range(5)]); st = R.Staff(cols); img[100:103, 50:300] = 0
    o = {"kind": "8va", "numero": None, "linea": [50, 100, 300, 103], "has_start": False, "has_end": True, "hook": False, "pentagrama": 0, "side": "above", "score": 0.9}
    assert "line-inside-pentagrama" in {v["rule"] for v in R.check_pred({"octavas": [o]}, img, [st])}
    o2 = {**o, "linea": [50, 10, 300, 13], "kind": "8vb"}
    assert "kind-side" in {v["rule"] for v in R.check_pred({"octavas": [o2]}, img, [st])}


def _maps(H=200, W=1400):
    import numpy as np
    P = np.zeros((3, H // 2, W // 2), np.float32); img = np.full((H, W), 255, np.uint8); return P, img


def _dashes(P, img, x0, x1, y, step=30, ln=14):
    for x in range(x0, x1, step): P[0, y // 2:y // 2 + 2, x // 2:(x + ln) // 2] = 1; img[y:y + 3, x:x + ln] = 0


def _number(P, img, x0, y):
    P[1, y // 2:y // 2 + 14, x0 // 2:x0 // 2 + 8] = 1; img[y:y + 28, x0:x0 + 16] = 0


def test_decode_two_octavas_in_a_row_and_a_gap_that_does_not_cut():
    import numpy as np
    from lab.granular.det.octavas import predict as P_, rules as R
    P, img = _maps(); cols = np.stack([np.full(1400, 100 + 24 * k, np.float32) for k in range(5)]); st = [R.Staff(cols)]
    _number(P, img, 60, 40); _dashes(P, img, 90, 400, 50)                    # first octava
    _dashes(P, img, 440, 700, 50)                                            # after a gap of 2 spaces (a note stands there): the same octava
    _number(P, img, 900, 40); _dashes(P, img, 930, 1200, 50)                 # a second octava after a gap of 8 spaces, with its number
    res = P_.decode(P, img, st)["octavas"]
    assert len(res) == 2 and abs(res[0]["linea"][0] - 90) <= 6 and res[0]["linea"][2] > 690 and res[1]["numero"] is not None and abs(res[1]["linea"][0] - 930) <= 6


def test_decode_a_number_with_no_line_is_not_an_octava_and_a_cresc_line_is_not_either():
    import numpy as np
    from lab.granular.det.octavas import predict as P_, rules as R
    P, img = _maps(); cols = np.stack([np.full(1400, 100 + 24 * k, np.float32) for k in range(5)]); st = [R.Staff(cols)]
    _number(P, img, 60, 40)                                                  # fingering 8: no line
    _dashes(P, img, 500, 1000, 50)                                           # dashes with no number in the middle of the línea
    out = P_.decode(P, img, st); assert out["octavas"] == [] and {d["why"] for d in out["dropped"]} >= {"number-no-line", "no-number-mid-linea"}
