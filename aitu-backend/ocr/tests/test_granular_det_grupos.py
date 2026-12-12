"""Tests of the Grupos detector (lab/granular/det/grupos): the targets of a window, the geometry of a made-up synthetic label, the decode of made-up maps.
No GPU, no trained weights."""

import numpy as np

from lab.granular.det.grupos import data as D
from lab.granular.det.grupos import predict as P
from lab.granular.det.grupos.model import CH, NOUT, GruposNet

SP = 24.0


def _geom():
    # three palos up, joined by one beam: counts 0/1, 1/1, 1/0; plus a lone palo with a flag
    tips = [[100, 60, 100, 160, 0, 1, 0, -1, 1], [220, 40, 220, 150, 1, 1, 0, 0, 2], [340, 20, 340, 140, 1, 0, 0, 1, -1], [500, 50, 500, 150, 0, 0, 1, -1, -1]]
    poly = np.array([[100, 60], [340, 20], [340, 36], [100, 76]], np.float32)
    heads = [[90, 160, 30, 24], [210, 150, 30, 24]]
    return {"tips": np.array(tips, np.float32), "heads": np.array(heads, np.float32), "polys": [poly]}


def test_render_targets():
    T = D.render(_geom(), np.zeros((320, 640), np.uint8), 320, 640)
    assert T["beam"].shape == (160, 320)
    # the tip centre cells are 1 and carry the counts and the kind
    iy, ix = int(60 / 2), int(100 / 2)
    assert T["tip"][iy, ix] == 1
    assert tuple(T["cls"][:3, iy, ix]) == (0, 1, 0)
    iy, ix = int(40 / 2), int(220 / 2)
    assert tuple(T["cls"][:3, iy, ix]) == (1, 1, 0)
    iy, ix = int(50 / 2), int(500 / 2)
    assert tuple(T["cls"][:3, iy, ix]) == (0, 0, 1)
    # the "next" vector of the first tip goes to the second: (120, -20) px = (5, -0.83) spaces; the first has no previous
    iy, ix = int(60 / 2), int(100 / 2)
    assert np.allclose(T["link"][2:4, iy, ix], [120 / SP, -20 / SP], atol=0.06)
    assert T["link_m"][0, iy, ix] == 0 and T["link_m"][1, iy, ix] == 1
    # the base vector is the stem length
    assert abs(T["tip_reg"][3, iy, ix] - 100 / SP) < 0.06
    # the beam mask covers the polygon, not the white
    assert T["beam"][int(51 / 2), int(200 / 2)] > 0.5 and T["beam"][int(200 / 2), int(200 / 2)] == 0
    # two heads
    assert (T["head"] == 1).sum() == 2


def test_ignore_weight_keeps_positives():
    ign = np.zeros((320, 640), np.uint8)
    ign[:, :] = 1
    T = D.render(_geom(), ign, 320, 640)
    assert T["w"].sum() > 0  # the tips' cells and the heads' cells stay weighted
    assert T["w"][int(60 / 2), int(100 / 2)] == 1
    assert T["w"][5, 5] == 0


def test_synth_geom_counts_and_links():
    def stem(x, y0, y1, unit):
        return {"cls": "stem", "box": [x - 1.5, y0, x + 1.5, y1], "tip": [x, y0], "ann": {"line": 0, "part": "U", "unit": unit}}

    units = [{"line": 0, "part": "U", "unit": u} for u in range(3)]
    beams = [{"cls": "beam", "poly": [[100, 40], [300, 20], [300, 34], [100, 54]], "grupo": 1, "level": 0, "units": units},
             {"cls": "beam", "poly": [[200, 30], [300, 20], [300, 34], [200, 44]], "grupo": 1, "level": 1, "units": units[1:]}]
    lab = {"objects": [stem(100, 40, 140, 0), stem(200, 30, 130, 1), stem(300, 20, 120, 2), stem(400, 40, 140, 3), *beams]}
    g, ign = D.synth_geom(lab)
    t = g["tips"]
    assert len(t) == 4
    assert [tuple(r[4:6]) for r in t[:3]] == [(0, 1), (1, 2), (1, 1)] or [tuple(r[4:6]) for r in t[:3]] == [(0, 1), (1, 2), (2, 0)]
    assert t[3][6] == 1 and t[0][6] == 0
    assert t[0][8] == 1 and t[1][7] == 0 and t[1][8] == 2 and t[2][7] == 1 and t[2][8] == -1


def test_window_runs():
    img = np.full((400, 900), 255, np.uint8)
    rng = np.random.default_rng(0)
    x, T = D.window(img, np.zeros_like(img), _geom(), rng, 256, 384, aug=True)
    assert x.shape == (256, 384) and T["tip"].shape == (128, 192) and T["cls"].shape == (4, 128, 192)


def test_net_shapes():
    import torch

    net = GruposNet()
    y = net(torch.zeros(1, 1, 64, 96))
    assert y.shape == (1, NOUT, 32, 48)
    assert max(a + n for a, n in CH.values()) == NOUT


def _maps(h, w):
    return {"beam": np.zeros((h // 2, w // 2), np.float32), "palo": np.zeros((h // 2, w // 2), np.float32), "head": np.zeros((h // 2, w // 2), np.float32),
            "head_reg": np.zeros((4, h // 2, w // 2), np.float32), "tip": np.zeros((h // 2, w // 2), np.float32), "tip_reg": np.zeros((4, h // 2, w // 2), np.float32),
            "left": np.tile(np.eye(5, dtype=np.float32)[0][:, None, None], (1, h // 2, w // 2)), "right": np.tile(np.eye(5, dtype=np.float32)[0][:, None, None], (1, h // 2, w // 2)),
            "kind": np.tile(np.array([1.0, 0.0], np.float32)[:, None, None], (1, h // 2, w // 2)), "link": np.zeros((4, h // 2, w // 2), np.float32), "shape": (h, w)}


def test_decode_chain_and_lone():
    h, w = 240, 640
    m = _maps(h, w)
    tips = [(100, 40, 0, 1), (220, 30, 1, 1), (340, 20, 1, 0)]  # x, y, left, right
    for k, (x, y, l, r) in enumerate(tips):
        iy, ix = y // 2, x // 2
        m["tip"][iy, ix] = 0.9
        m["tip_reg"][:, iy, ix] = (0.04, 0.04, 0, 3.0)  # the tip is 1 px right of the cell centre; the palo goes 72 px down
        for cls, v in (("left", l), ("right", r)):
            m[cls][:, iy, ix] = np.eye(5, dtype=np.float32)[v] * 0.97 + 0.0075
        if k > 0:
            px, py = tips[k - 1][:2]
            m["link"][0:2, iy, ix] = ((px - x) / SP, (py - y) / SP)
        if k < 2:
            nx, ny = tips[k + 1][:2]
            m["link"][2:4, iy, ix] = ((nx - x) / SP, (ny - y) / SP)
    m["beam"][8:35, 45:175] = 0.95  # the beam mask along the three tips
    # a lone palo
    iy, ix = 100 // 2, 500 // 2
    m["tip"][iy, ix] = 0.8
    m["tip_reg"][:, iy, ix] = (0, 0, 0, 3.0)
    m["kind"][:, iy, ix] = (0.05, 0.95)
    img = np.full((h, w), 255, np.uint8)
    out = P.decode(m, img, find=False)
    assert len(out["palos"]) == 4
    assert len(out["grupos"]) == 1
    g = out["grupos"][0]
    assert [(q["left"], q["right"]) for q in g["members"]] == [(0, 1), (1, 1), (1, 0)]
    assert [q["figure"] for q in g["members"]] == [8, 8, 8]
    assert g["score"] > 0.4
    xs = [q["palo"][0] for q in g["members"]]
    assert xs == sorted(xs)


def test_decode_no_link_without_counts():
    # two tips that point to each other but whose counts are 0: no grupo
    h, w = 200, 400
    m = _maps(h, w)
    for x, y, d in ((100, 40, 1), (220, 40, -1)):
        iy, ix = y // 2, x // 2
        m["tip"][iy, ix] = 0.9
        m["tip_reg"][:, iy, ix] = (0, 0, 0, 3.0)
        m["link"][2 if d > 0 else 0:4 if d > 0 else 2, iy, ix] = (120 / SP * d, 0)
    out = P.decode(m, np.full((h, w), 255, np.uint8), find=False)
    assert out["grupos"] == []


def test_count_hypotheses_order_and_links():
    lp = np.array([0.9, 0.05, 0.03, 0.01, 0.01])
    rp = np.array([0.01, 0.2, 0.7, 0.05, 0.04])
    T = [{"lp": lp, "rp": rp}, {"lp": rp, "rp": lp}]
    g = {"idx": [0, 1]}
    hyps = list(P.count_hypotheses(g, T, 5))
    # most probable first; log probabilities do not increase
    assert [h[1] for h in hyps] == sorted([h[1] for h in hyps], reverse=True)
    first = hyps[0][0]
    # the first member's left is 0 (nothing before it), its right is linked so at least 1: the most probable is 2; the second member's left is linked: 2, right 0
    assert first == [(0, 2), (2, 0)]
    # a linked side never has count 0, in any hypothesis
    assert all(x[0][0][1] >= 1 and x[0][1][0] >= 1 for x in hyps)


def test_decode_palo_cut_by_the_border():
    h, w = 200, 300
    m = _maps(h, w)
    m["palo"][0:40, 60:62] = 0.9  # a thin vertical piece from the top border, no tip
    out = P.decode(m, np.full((h, w), 255, np.uint8), find=False)
    assert len(out["palos"]) == 1 and out["palos"][0].get("cut") is True
    assert out["palos"][0]["box"][1] == 0


# ---------------------------------------------------------------------------------------------------------------- round 2


def test_pdf_of():
    assert D.pdf_of("liszt__rhapsodies_ii__p0058__l4__c3") == "liszt__rhapsodies_ii"
    assert D.pdf_of("chopin__archive__etudes__p0129__l2__c6") == "chopin__archive__etudes"


def test_fix_direction_hanging_beam():
    # the regressed base points up (the wrong side), the palo mask runs 3 spaces below the tip: the base is flipped below it
    h, w = 240, 200
    m = _maps(h, w)
    m["palo"][60:110, 49:51] = 1.0  # x 98..101, y 120..220
    ty = 120.0
    assert P.fix_direction(m, 100.0, ty, ty - 87.0) > ty + 60  # flipped
    assert P.fix_direction(m, 100.0, ty, ty + 87.0) == ty + 87.0  # already right: unchanged
    # a tip with no mask on either side keeps its base
    assert P.fix_direction(m, 20.0, ty, ty - 50.0) == ty - 50.0


def test_same_stem_and_weak_tip_dedupe():
    a = {"tip": np.array([100.0, 40.0]), "base": np.array([100.0, 160.0])}
    b = {"tip": np.array([101.0, 70.0]), "base": np.array([101.0, 163.0])}  # a second tip on the same stem, 30 px lower
    c = {"tip": np.array([101.0, 170.0]), "base": np.array([101.0, 100.0])}  # the other direction: another voice
    assert P.same_stem(a, b) and not P.same_stem(a, c)
    h, w = 260, 400
    m = _maps(h, w)
    for x, y, v in ((100, 40, 0.9), (101, 70, 0.8)):
        iy, ix = y // 2, x // 2
        m["tip"][iy, ix] = v
        m["tip_reg"][:, iy, ix] = (0, 0, 0, 4.5 if y == 40 else 3.9)
    out = P.decode(m, np.full((h, w), 255, np.uint8), find=False)
    assert len(out["palos"]) == 1  # two tips on one stem are one palo: the one on the outer end (the longer palo) stays
    assert out["palos"][0]["box"][1] < 50


def test_weak_tip_only_inside_a_chain():
    # three tips on a beam, the middle one weak (0.18): the chain has three members; a weak tip at the end is not a member
    h, w = 240, 700
    m = _maps(h, w)
    tips = [(100, 40, 0.9, 0, 1), (220, 30, 0.18, 1, 1), (340, 20, 0.9, 1, 1), (460, 10, 0.15, 1, 0)]  # x, y, score, left, right
    for k, (x, y, sc, l, r) in enumerate(tips):
        iy, ix = y // 2, x // 2
        m["tip"][iy, ix] = sc
        m["tip_reg"][:, iy, ix] = (0, 0, 0, 3.0)
        for cls, v in (("left", l), ("right", r)):
            m[cls][:, iy, ix] = np.eye(5, dtype=np.float32)[v] * 0.97 + 0.0075
        if k > 0:
            px, py = tips[k - 1][:2]
            m["link"][0:2, iy, ix] = ((px - x) / SP, (py - y) / SP)
        if k < 3:
            nx, ny = tips[k + 1][:2]
            m["link"][2:4, iy, ix] = ((nx - x) / SP, (ny - y) / SP)
    m["beam"][4:25, 45:235] = 0.95
    out = P.decode(m, np.full((h, w), 255, np.uint8), find=False)
    assert len(out["grupos"]) == 1
    xs = sorted(round(q["tip"][0]) for q in out["grupos"][0]["members"])
    assert xs == [101, 221, 341]  # (x of the cell centre) the weak middle tip joins, the weak last one does not
    assert len(out["palos"]) == 3  # a weak tip outside a chain is no palo


def test_stem_col_and_ink_run():
    img = np.full((200, 100), 255, np.uint8)
    img[40:150, 54] = 0  # a stem at x = 54, the regressed x is 57
    img[100:104, 54] = 255  # a break in the print
    assert P.stem_col(img, 57.0, 80.0, False) == 54.0
    assert P.ink_run(img, 54.0, 40, 150) > 0.9
    assert P.ink_run(img, 80.0, 40, 150) == 0.0


def test_heads_of_a_palo_far_end_by_the_ink():
    # an up palo (tip on the beam, heads below it) of 60 px with its head 40 px beyond the palo's end, joined by the ink of the stem: the head is the member's
    h, w = 300, 400
    m = _maps(h, w)
    for x, y, nxt, prv in ((100, 40, (120, 0), None), (220, 40, None, (-120, 0))):
        iy, ix = y // 2, x // 2
        m["tip"][iy, ix] = 0.9
        m["tip_reg"][:, iy, ix] = (0, 0, 0, 2.5)  # base 60 px below
        if nxt:
            m["link"][2:4, iy, ix] = (nxt[0] / SP, nxt[1] / SP)
            m["right"][:, iy, ix] = np.eye(5, dtype=np.float32)[1] * 0.97 + 0.0075
        if prv:
            m["link"][0:2, iy, ix] = (prv[0] / SP, prv[1] / SP)
            m["left"][:, iy, ix] = np.eye(5, dtype=np.float32)[1] * 0.97 + 0.0075
    m["beam"][8:35, 45:115] = 0.95
    m["palo"][20:50, 99:101] = 1.0  # the palo mask runs only 60 px
    m["palo"][20:50, 219:221] = 1.0
    for x in (100, 220):  # a head 40 px below the palo's end at x - 14 (the palo is on its right)
        iy, ix = 140 // 2, (x - 14) // 2
        m["head"][iy, ix] = 0.9
        m["head_reg"][:, iy, ix] = (0, 0, 28 / SP, 22 / SP)
    img = np.full((h, w), 255, np.uint8)
    for x in (100, 220):
        img[40:140, x] = 0  # the stem is inked down to the head
    out = P.decode(m, img, find=False)
    g = out["grupos"][0]
    assert [len(q["heads"]) for q in g["members"]] == [1, 1]
    img2 = np.full((h, w), 255, np.uint8)  # no ink between the palo's end and the head: the headless member still takes the one free head within 3 spaces of its end
    for x in (100, 220):
        img2[40:100, x] = 0
    out2 = P.decode(m, img2, find=False)
    assert [len(q["heads"]) for q in out2["grupos"][0]["members"]] == [1, 1]
    m["head"][:] = 0  # the heads 100 px past the end of the palo (more than 3 spaces): not the member's, ink or not
    for x in (100, 220):
        iy, ix = 200 // 2, (x - 14) // 2
        m["head"][iy, ix] = 0.9
        m["head_reg"][:, iy, ix] = (0, 0, 28 / SP, 22 / SP)
    img3 = np.full((h, w), 255, np.uint8)
    for x in (100, 220):
        img3[40:200, x] = 0
    assert [len(q["heads"]) for q in P.decode(m, img3, find=False)["grupos"][0]["members"]] == [0, 0]


def test_measure_crops_palos_ignores_heads():
    from lab.granular.det.grupos import measure_crops_palos as MP

    truth = {"grupos": [{"gid": 1, "subgrupo": "3-corcheas", "members": [{"x": 100.0, "figure": 8}, {"x": 160.0, "figure": 8}, {"x": 220.0, "figure": 16}]}]}

    def grupo(xs, figs, heads=0, score=0.9):
        return {"score": score, "members": [{"palo": [x - 2, 10, x + 2, 90], "figure": f, "heads": [[0, 0, 5, 5]] * heads} for x, f in zip(xs, figs)]}

    ok = {"grupos": [grupo([112, 172, 232], [8, 8, 16])]}  # palos 12 px right of the heads' x, no heads at all
    r = MP.one_crop("c", truth, ok)[0]
    assert r["palos"] and r["palos_figures"]
    wrong_fig = {"grupos": [grupo([112, 172, 232], [8, 8, 8])]}
    r = MP.one_crop("c", truth, wrong_fig)[0]
    assert r["palos"] and not r["palos_figures"]
    missing = {"grupos": [grupo([112, 172], [8, 8])]}
    assert not MP.one_crop("c", truth, missing)[0]["palos"]
    assert not MP.one_crop("c", truth, ok, thr=0.95)[0]["palos"]  # below the score threshold
