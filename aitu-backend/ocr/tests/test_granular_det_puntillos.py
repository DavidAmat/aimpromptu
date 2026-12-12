"""Puntillos y numeros detector (``lab/granular/det/puntillos``): the measure gives 100 % for the truth as prediction and catches mutations; the hard-rule checks catch what they are for."""
import copy
import numpy as np
import pytest
from lab.granular.det.puntillos import measure as M, known as K

SPLIT = "val"


def _run(mutate=None, tiles=False, thr=0.5):
    def fn(uid, cid, s):
        tr = M.truth_of(cid, s["tile_box"] if s else None, s)
        pr = M.truth_as_pred(tr)
        return mutate(uid, tr, copy.deepcopy(pr)) if mutate else pr
    errs, unk = [], []
    acc, missing = M.measure(None, SPLIT, thr, errs, unk, tiles, (), fn)
    return M.summarise(acc), errs, unk, missing


def test_refuses_test(capsys):
    assert M.main(["--baseline", "--split", "test"]) == 2


@pytest.mark.parametrize("tiles", [True, False])
def test_truth_is_perfect(tiles):
    S, errs, unk, missing = _run(tiles=tiles)
    assert missing == 0
    assert [e for e in errs if e["kind"] != "missed:silencio-dot"] == [] or all(e["kind"].startswith("missed:silencio") for e in errs)
    P = S["puntillos_all"]
    assert P["truth"] > 20 and P["recall"] == 1.0 and P["precision"] == 1.0 and P["pred_unknown"] == 0
    assert S["units"]["all"]["acc"] == 1.0
    if not tiles:
        assert S["numeros"]["truth"] >= 15 and S["numeros"]["recall"] == 1.0 and S["numeros"]["precision"] == 1.0
        assert S["units"]["dots0"]["n"] > 100   # the units with no dot count too (the truth is complete)


def test_dropping_dots_lowers_recall_and_units():
    def drop(uid, tr, pr):
        pr["puntillos"] = pr["puntillos"][1:]; return pr
    S, errs, _, _ = _run(drop, tiles=False)
    assert S["puntillos_all"]["recall"] < 1.0 and S["units"]["all"]["acc"] < 1.0
    assert any(e["kind"].startswith("missed:") for e in errs)


def test_a_dot_shifted_off_is_a_miss_and_not_right():
    def shift(uid, tr, pr):
        for p in pr["puntillos"]:
            if p["of"] == "nota": p["box"] = [p["box"][0] + 9, p["box"][1], p["box"][2] + 9, p["box"][3]]
        return pr
    S, errs, unk, _ = _run(shift, tiles=False)
    assert S["puntillos_all"]["recall"] < 0.1


def test_dot_over_a_head_is_a_picado():
    def picado(uid, tr, pr):
        h = next((h for h in tr["heads"] if not h["small"] and h["unit"] is not None and tr["units"][h["unit"]]["dots"] == 0), None)
        if h:
            cx = (h["box"][0] + h["box"][2]) / 2; pr["puntillos"].append({"box": [cx - 5, h["box"][1] - 30, cx + 5, h["box"][1] - 20], "of": "nota", "head": h["box"], "order": 1, "pentagrama": None, "score": 0.99})
        return pr
    S, errs, unk, _ = _run(picado, tiles=False)
    assert S["puntillos_all"]["errors"].get("picado", 0) >= 1 and S["puntillos_all"]["precision"] < 1.0


def test_extra_dot_on_a_head_without_dots_is_an_error_and_wrong_unit():
    state = {"done": 0}

    def extra(uid, tr, pr):
        if state["done"] > 3 or not tr["complete"]: return pr
        h = next((h for h in tr["heads"] if not h["small"] and h["unit"] is not None and tr["units"][h["unit"]]["dots"] == 0 and h["box"][0] > 40), None)
        if h:
            state["done"] += 1; cy = (h["box"][1] + h["box"][3]) / 2
            pr["puntillos"].append({"box": [h["box"][2] + 8, cy - 5, h["box"][2] + 18, cy + 5], "of": "nota", "head": h["box"], "order": 1, "pentagrama": None, "score": 0.99})
        return pr
    S, errs, unk, _ = _run(extra, tiles=False)
    assert S["puntillos_all"]["errors"].get("extra", 0) >= 1 and S["units"]["dots0"]["acc"] < 1.0


def test_wrong_head_is_reported():
    def swap(uid, tr, pr):
        for p in pr["puntillos"]:
            if p["head"] is not None: p["head"] = [p["head"][0] + 200, p["head"][1], p["head"][2] + 200, p["head"][3]]
        return pr
    S, errs, unk, _ = _run(swap, tiles=False)
    assert S["puntillos_all"]["recall"] == 1.0 and S["puntillos_all"]["wrong_head"] > 100 or S["units"]["dots1"]["acc"] < 0.2


def test_wrong_n_and_dup_and_extra_numero():
    def wrong(uid, tr, pr):
        for n in pr["numeros"]: n["n"] = n["n"] + 1
        return pr
    S, errs, _, _ = _run(wrong, tiles=False)
    assert S["numeros"]["recall"] == 0.0 and S["numeros"]["errors"].get("wrong-n", 0) >= 15 and S["numeros"]["found"] == S["numeros"]["truth"]

    def dup(uid, tr, pr):
        pr["numeros"] = pr["numeros"] + copy.deepcopy(pr["numeros"]); pr["puntillos"] = pr["puntillos"] + copy.deepcopy(pr["puntillos"]); return pr
    S, errs, _, _ = _run(dup, tiles=False)
    assert S["numeros"]["errors"].get("dup", 0) >= 15 and S["puntillos_all"]["errors"].get("dup", 0) >= 100


def test_numero_on_a_fingering_digit_is_an_error():
    def fing(uid, tr, pr):
        t = next((t for t in tr["texto"] if t["text"].strip() in ("1", "2", "3", "4", "5") and "truth" not in t["src"]
                  and not any(M.iou(t["box"], n["box"]) > 0.1 for n in tr["numeros"])), None)
        if t: pr["numeros"].append({"box": t["box"], "n": 3, "bracket": None, "grupo": None, "pentagrama": None, "score": 0.9})
        return pr
    S, errs, unk, _ = _run(fing, tiles=False)
    assert S["numeros"]["errors"].get("fingering", 0) >= 1


def test_threshold_applies():
    def low(uid, tr, pr):
        for p in pr["puntillos"] + pr["numeros"]: p["score"] = 0.2
        return pr
    S, _, _, _ = _run(low, tiles=False, thr=0.5)
    assert S["puntillos_all"]["recall"] == 0.0 and S["numeros"]["recall"] == 0.0


def test_truth_boxes_are_tight_and_small():
    sizes = []
    for cid in K.crops_of(SPLIT)[:60]:
        for d in K.known(cid)["dots"]:
            sizes.append((d["box"][2] - d["box"][0], d["box"][3] - d["box"][1]))
    a = np.array(sizes)
    assert a.shape[0] > 20 and np.median(a[:, 0]) <= 14 and np.median(a[:, 1]) <= 14 and a.min() >= 4


def test_baseline_runs_on_val_without_the_truth_circularity_crashing():
    errs, unk = [], []
    acc, missing = M.measure(None, SPLIT, 0.5, errs, unk, False, (), lambda uid, cid, s: M.ocr_preds(cid, None, True))
    S = M.summarise(acc)
    assert missing == 0 and S["puntillos_all"]["truth"] > 100
    assert S["numeros"]["recall"] == 0.0   # the OCR never reads n


# ------------------------------------------------------------------------------------------------ rules and the build of a prediction on a drawn image
import cv2
from lab.granular.det.puntillos import rules as RU, predict as PR


def _drawn():
    """a pentagrama at 24 px per space, a head in a space with a dot to its right, a stem, a digit 3 over a beam"""
    img = np.full((300, 420), 255, np.uint8)
    for k in range(5): cv2.line(img, (0, 100 + 24 * k), (419, 100 + 24 * k), 40, 3)
    cv2.ellipse(img, (100, 136), (14, 10), -20, 0, 360, 10, -1)      # a head in the second space (y 136 = between lines 124 and 148)
    cv2.line(img, (113, 136), (113, 60), 10, 3)                      # its stem
    cv2.circle(img, (128, 136), 5, 10, -1)                           # the puntillo: 10 px wide, in the space
    cv2.circle(img, (100, 188), 5, 10, -1)                           # a picado under nothing
    import random
    from lab.granular.det.puntillos.fonts import font_glyph
    gl = font_glyph("3", random.Random(5), True, (1.3, 1.4)); h, w = gl["ink"].shape
    sub = img[72 - h:72, 200:200 + w]; sub[gl["ink"]] = np.minimum(sub[gl["ink"]], gl["img"][gl["ink"]])   # a real-looking 3 (a font's) over the beam
    cv2.rectangle(img, (150, 80), (260, 86), 10, -1)                 # a beam under the 3
    return img


def _staffs(img):
    return RU.find_staffs(img)


def _pred(box, head=(86, 126, 114, 146), of="nota", order=1):
    return {"puntillos": [{"box": box, "of": of, "head": list(head) if head else None, "order": order, "pentagrama": 0, "score": 0.9}], "numeros": []}


def test_rules_accept_a_good_dot_and_catch_the_bad_ones():
    img = _drawn(); st = _staffs(img); nl = RU.nl_of(img, st)[0]
    assert len(st) == 1
    ys, xs = np.nonzero(nl[120:152, 121:140]); good = [121 + xs.min(), 120 + ys.min(), 121 + xs.max() + 1, 120 + ys.max() + 1]
    assert RU.check_pred(_pred([float(v) for v in good]), img, st, nl) == []
    rules = lambda box, **kw: {v["rule"] for v in RU.check_pred(_pred(box, **kw), img, st, nl)}
    assert "white-border" in rules([good[0] - 6.0, good[1] - 6.0, good[2] + 6.0, good[3] + 6.0])
    assert "empty" in rules([300.0, 120.0, 310.0, 130.0])
    assert "no-head" in rules([float(v) for v in good], head=None)
    assert "place-x" in rules([float(v) for v in good], head=(20, 126, 48, 146))
    assert "place-y" in rules([float(v) for v in good], head=(86, 226, 114, 246)) or "head-pentagrama" in rules([float(v) for v in good], head=(86, 226, 114, 246))
    assert "cut" in rules([110.0, 126.0, 121.0, 146.0]) or "size" in rules([110.0, 126.0, 121.0, 146.0])   # half the stem and the head
    assert "order" in rules([float(v) for v in good], order=2)


def test_rules_catch_a_number_that_holds_a_beam_or_is_too_small():
    img = _drawn(); st = _staffs(img); nl = RU.nl_of(img, st)[0]
    ys, xs = np.nonzero(nl[30:78, 196:240]); nb = [196.0 + xs.min(), 30.0 + ys.min(), 196.0 + xs.max() + 1, 30.0 + ys.max() + 1]
    num = lambda box: {"puntillos": [], "numeros": [{"box": box, "n": 3, "bracket": None, "grupo": None, "pentagrama": 0, "score": 0.9}]}
    v = {x["rule"] for x in RU.check_pred(num(nb), img, st, nl)}
    assert "empty" not in v and "white-border" not in v
    assert {x["rule"] for x in RU.check_pred(num([nb[0], nb[1], nb[2], 88.0]), img, st, nl)} & {"cut", "white-border"}   # a box over the beam under the digit: the beam is not the digit's
    assert "small" in {x["rule"] for x in RU.check_pred(num([nb[0], nb[1], nb[2], nb[1] + 12.0]), img, st, nl)}
    assert "n" in {x["rule"] for x in RU.check_pred({"puntillos": [], "numeros": [{**num(nb)["numeros"][0], "n": 99}]}, img, st, nl)}


def test_build_takes_out_what_breaks_a_rule_and_logs_it():
    img = _drawn(); st = _staffs(img); nl, ink, thr, lw = RU.nl_of(img, st)
    items = [{"box": [123.0, 131.0, 133.0, 141.0], "cls": 0, "score": 0.9, "neg": 0.0, "n": 0, "n_prob": 0},            # the puntillo
             {"box": [95.0, 183.0, 105.0, 193.0], "cls": 0, "score": 0.9, "neg": 0.0, "n": 0, "n_prob": 0}]            # a dot under a head with no head to its left
    ctx = {"cabezas": [[86.0, 126.0, 114.0, 146.0]], "silencios": [], "grupos": []}
    out = PR.build(items, img, st, ctx, 0.2, 0.05, nl, ink, lw)
    assert len(out["puntillos"]) == 1 and out["puntillos"][0]["head"] is not None and out["puntillos"][0]["order"] == 1
    assert any(d["item"] == "puntillo" and d["rule"] == "no-head" for d in out["dropped"])
    assert RU.check_pred(out, img, st, nl) == []


def test_a_row_of_dots_is_a_dotted_line():
    img = np.full((300, 420), 255, np.uint8)
    for k in range(5): cv2.line(img, (0, 100 + 24 * k), (419, 100 + 24 * k), 40, 3)
    cv2.ellipse(img, (60, 136), (14, 10), -20, 0, 360, 10, -1)
    for x in (100, 112, 124, 136, 148): cv2.circle(img, (x, 136), 4, 10, -1)
    st = _staffs(img); nl, ink, thr, lw = RU.nl_of(img, st)
    items = [{"box": [x - 5.0, 131.0, x + 5.0, 141.0], "cls": 0, "score": 0.9, "neg": 0.0, "n": 0, "n_prob": 0} for x in (100, 112, 124, 136, 148)]
    out = PR.build(items, img, st, {"cabezas": [[46.0, 126.0, 74.0, 146.0]], "silencios": [], "grupos": []}, 0.2, 0.05, nl, ink, lw)
    assert out["puntillos"] == [] and sum(1 for d in out["dropped"] if d["rule"] == "dotted-line") == 5


def test_numeros_are_found_on_the_beam_side_of_a_grupo_and_read_digit_by_digit():
    from lab.granular.det.puntillos import numeros as NU, digits as DG
    import torch
    img = _drawn(); st = _staffs(img); nl, ink, thr, lw = RU.nl_of(img, st)
    reader = (DG.load("d1", "cpu"), "cpu")
    g = {"box": [150.0, 80.0, 260.0, 200.0], "up": False, "members": 3, "tips": [[155.0, 83.0]], "polys": [[[150.0, 80.0], [260.0, 80.0], [260.0, 86.0], [150.0, 86.0]]]}
    # a grupo with the beam at the BOTTOM edge 86 and stems down: the number must be below the beam; the drawn 3 is above it -> not on the beam side, dropped
    out, dropped = NU.find(img, nl, [g], reader, st, None, lw, ink)
    assert out == [] or all(o["grupo"] is not None for o in out)
    g2 = dict(g, up=True)   # beams at the top: the 3 stands over the beam, centred
    out, dropped = NU.find(img, nl, [g2], reader, st, None, lw, ink)
    assert len(out) == 1 and out[0]["n"] == 3 and out[0]["grupo"] == g2["box"]


def test_find_bracket_wants_straight_lines_with_a_hook():
    from lab.granular.det.puntillos import numeros as NU
    nl = np.zeros((120, 300), bool); box = [130.0, 40.0, 160.0, 76.0]
    cv2.line(nl.view(np.uint8), (40, 58), (122, 58), 1, 2); cv2.line(nl.view(np.uint8), (40, 58), (40, 70), 1, 2)       # the left line with its hook, the right one too
    cv2.line(nl.view(np.uint8), (168, 58), (250, 58), 1, 2); cv2.line(nl.view(np.uint8), (250, 58), (250, 70), 1, 2)
    assert NU.find_bracket(nl, box) is not None
    assert NU.find_bracket(np.zeros((120, 300), bool), box) is None
    one = np.zeros((120, 300), bool); cv2.line(one.view(np.uint8), (40, 58), (122, 58), 1, 2)                          # a line on one side with no hook and none on the other: no bracket
    assert NU.find_bracket(one, box) is None


def test_the_two_dots_of_a_repeat_bar_are_never_puntillos_but_a_chords_dots_are():
    img = np.full((300, 420), 255, np.uint8)
    for k in range(5): cv2.line(img, (0, 100 + 24 * k), (419, 100 + 24 * k), 40, 3)
    cv2.rectangle(img, (240, 100), (246, 196), 10, -1); cv2.line(img, (256, 100), (256, 196), 10, 2)                 # a thick bar and a thin one
    for y in (136, 160): cv2.circle(img, (222, y), 4, 10, -1)                                                          # the two dots left of them: the middle spaces
    st = _staffs(img); nl, ink, thr, lw = RU.nl_of(img, st)
    items = [{"box": [217.0, y - 5.0, 227.0, y + 5.0], "cls": 0, "score": 0.9, "neg": 0.0, "n": 0, "n_prob": 0} for y in (136, 160)]
    out = PR.build(items, img, st, {"cabezas": [], "silencios": [], "grupos": []}, 0.2, 0.05, nl, ink, lw)
    assert out["puntillos"] == [] and sum(1 for d in out["dropped"] if d["rule"] == "repeat-dots") == 2
    heads = [[170.0, 126.0, 198.0, 146.0], [170.0, 150.0, 198.0, 170.0]]   # the same two dots right of a chord's two heads: puntillos
    cv2.ellipse(img, (184, 136), (14, 10), -20, 0, 360, 10, -1); cv2.ellipse(img, (184, 160), (14, 10), -20, 0, 360, 10, -1)
    nl, ink, thr, lw = RU.nl_of(img, st)
    out = PR.build(items, img, st, {"cabezas": heads, "silencios": [], "grupos": []}, 0.2, 0.05, nl, ink, lw)
    assert len(out["puntillos"]) == 2


def test_a_bracket_above_the_number_and_the_slant_of_the_digit():
    from lab.granular.det.puntillos import numeros as NU, numclf as NC
    nl = np.zeros((120, 300), bool); box = [130.0, 60.0, 160.0, 96.0]
    cv2.line(nl.view(np.uint8), (40, 40), (250, 40), 1, 2); cv2.line(nl.view(np.uint8), (40, 40), (40, 52), 1, 2); cv2.line(nl.view(np.uint8), (250, 40), (250, 52), 1, 2)   # a bracket over the number, hooks down
    assert NU.find_bracket_over(nl, box) is not None
    assert NU.find_bracket_over(np.zeros((120, 300), bool), box) is None
    up = np.zeros((60, 40), bool); up[5:55, 18:22] = True                                       # an upright stroke
    lean = np.zeros((60, 40), bool)
    for y in range(5, 55): lean[y, 28 - (y - 5) * 20 // 50:32 - (y - 5) * 20 // 50] = True       # leaning right at the top: italic
    assert abs(NC.slant(up, [0, 0, 40, 60])) < 0.05 and NC.slant(lean, [0, 0, 40, 60]) > 0.3


def test_dots_of_a_silencio_and_of_a_dotted_line_are_no_puntillos():
    from lab.granular.det.puntillos import veto as V
    line = [(100.0 + 15 * k, 200.0) for k in range(5)] + [(160.0, 186.0)]   # a dotted line that turns up at its end
    chord = [(300.0, 100.0 + 24 * k) for k in range(5)]                       # the dots of an acorde: a whole space apart
    d = V.dotted_lines(line + chord + [(400.0, 100.0), (416.0, 100.0)])
    assert sorted(d) == sorted(line)
    box = lambda x, y: [x - 5, y - 5, x + 5, y + 5]
    assert V.vetoes(box(160, 186), {}, d) == "dotted-line" and V.vetoes(box(300, 124), {}, d) is None
    ctx = {"silencios": [{"box": [500, 100, 526, 150], "score": 0.25, "kind": "corchea"}], "octavas": []}
    assert V.vetoes(box(507, 108), ctx, d) == "of-a-silencio" and V.vetoes(box(540, 108), ctx, d) is None


def test_a_number_is_given_only_when_sure():
    """the user (2026-12-11): a number that does not surely belong to a grupo is not given"""
    from lab.granular.det.puntillos import numeros as NU
    g = {"box": [0, 0, 200, 100], "members": 3}; d = {"n": 3, "box": [90, -30, 110, 0]}
    assert NU.sure(d, 0.97, None, None) and NU.sure(d, 0.85, None, g) and not NU.sure(d, 0.7, None, g)
    assert not NU.sure({**d, "n": 5}, 0.85, None, g) and not NU.sure({**d, "box": [0, -30, 20, 0]}, 0.85, None, g) and NU.sure({"n": 6, "box": [90, -30, 110, 0]}, 0.64, None, {**g, "members": 6})
