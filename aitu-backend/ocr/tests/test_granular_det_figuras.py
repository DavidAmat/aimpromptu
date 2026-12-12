"""Figuras sueltas detector (``lab/granular/det/figuras``): the measure gives 100 % for the truth as prediction and catches mutations; the baseline and the rules."""
import copy
import json
import numpy as np
import pytest
from lab.granular.det.figuras import measure as M, known as K

SPLIT = "val"


def _write_tiles(d, mutate=None):
    d.mkdir(exist_ok=True)
    for s in K.tile_samples(SPLIT):
        p = K.truth_pred_tile(s)
        if mutate: p = mutate(s["id"], p)
        (d / f"{s['id']}.json").write_text(json.dumps(p))
    return d


def _write_crops(d, mutate=None):
    d.mkdir(exist_ok=True)
    for cid in K.crops_of(SPLIT):
        p = K.truth_pred_crop(cid)
        if mutate: p = mutate(cid, p)
        (d / f"{cid}.json").write_text(json.dumps(p))
    return d


def _tiles(tmp, mutate=None):
    d = _write_tiles(tmp / "t", mutate); r = M.measure_tiles(d, SPLIT, 0.0); return M.summarise_tiles(r), r


def _crops(tmp, mutate=None):
    d = _write_crops(tmp / "c", mutate); r = M.measure_crops(d, K.crops_of(SPLIT), 0.0); return M.summarise_crops(r), r


def test_truth_is_perfect_on_tiles(tmp_path):
    S, r = _tiles(tmp_path)
    assert r["missing"] == 0 and r["errors"] == []
    assert S["all"]["right"] == S["all"]["truth"] == 125 and S["all"]["precision"] == 1.0 and S["all"]["pred_unknown"] == 0
    for k in M.SUBS:
        if S[k]["truth"]: assert S[k]["recall"] == 1.0


def test_truth_is_perfect_on_crops(tmp_path):
    S, r = _crops(tmp_path)
    assert r["missing"] == 0
    # the truth units that have no box (a head the OCR did not find) are not in the prediction: they are the only misses
    bad = [x for x in r["truth"] if x["kind"] != "right"]
    sc_missing = sum(1 for cid in K.crops_of(SPLIT) for u in K.scene(cid)["units"] if u["kind"] == "figura" and any(h["box"] is None for h in u["heads"]))
    assert len(bad) == sc_missing and all(x["kind"] == "not-found" for x in bad)
    assert S["all"]["precision"] == 1.0 and not r["pred"] == [] and all(x["kind"] == "right" for x in r["pred"])


def _first_with(p, pred):
    return next(i for i, f in enumerate(p["figuras"]) if pred(f))


def test_tile_mutations(tmp_path):
    seen = {}

    def mutate(sid, p):
        if sid in seen: return p
        p = copy.deepcopy(p); f = p["figuras"][0]
        k = len(seen) % 5; seen[sid] = k
        if k == 0: f["figure"] = 4 if f["figure"] != 4 else 8                                  # wrong figure
        elif k == 1: f["palo"] = None if f["palo"] else [10, 10, 14, 80]                        # palo wrong
        elif k == 2: f["heads"][0]["place"] += 1                                               # wrong place
        elif k == 3: p["figuras"] = p["figuras"][1:]                                           # not found
        else: p["figuras"].append({**f, "heads": [{**h, "box": [h["box"][0] + 200, h["box"][1], h["box"][2] + 200, h["box"][3]]} for h in f["heads"]], "palo": None})   # an extra (unknown or error)
        return p
    S, r = _tiles(tmp_path, mutate)
    n = len(seen); assert n == 125
    assert S["all"]["right"] == 25          # only the fifth mutation (an extra figura) leaves the main right
    assert S["all"]["pred_unknown"] + S["all"]["pred_error"] >= 25 and S["all"]["precision"] < 1.0
    kinds = {e["kind"] for e in r["errors"]}
    assert "not-found" in kinds and any(k.startswith("wrong:") for k in kinds)


def test_crop_mutations(tmp_path):
    def mutate(cid, p):
        p = copy.deepcopy(p)
        if not p["figuras"]: return p
        f = p["figuras"][0]
        f["figure"] = 8 if f["figure"] != 8 else 4                                           # wrong figure on the first one of each crop
        if len(p["figuras"]) > 1: p["figuras"] = p["figuras"][:1] + p["figuras"][2:]      # the second one is not found
        if len(p["figuras"]) > 2: p["figuras"].append(copy.deepcopy(p["figuras"][2]))        # the third is predicted twice
        return p
    S, r = _crops(tmp_path, mutate)
    tk = {x["kind"] for x in r["truth"]}; pk = {x["kind"] for x in r["pred"]}
    assert {"figure", "not-found"} <= tk and "duplicate" in pk


def test_crop_heads_kinds():
    h = lambda st, pl, x: {"staff": st, "place": pl, "x": x, "y": 0, "box": None, "name": "x", "ocr": 0, "again": False}
    u = {"key": "k", "kind": "figura", "sub": "acorde", "figure": 4, "heads": [h("U", 1, 100), h("U", 3, 100)], "x": 100, "box": None, "fail": None}
    g = {"key": "g", "kind": "grupo", "sub": None, "figure": 8, "heads": [h("U", 5, 300)], "x": 300, "box": None, "fail": None}
    mk = lambda hs, fig: {"heads": hs, "palo": None, "gancho": None, "figure": fig, "sub": "acorde", "score": 1.0, "box": [0, 0, 1, 1]}
    ph = lambda pl, x: ("U", pl, x, 0)
    r = M.classify_crop([u, g], [mk([ph(1, 101)], 4)]); assert r["truth"][0]["kind"] == "heads-missing"
    r = M.classify_crop([u, g], [mk([ph(1, 101), ph(3, 99), ph(5, 100)], 4)]); assert r["truth"][0]["kind"] == "heads-extra"
    r = M.classify_crop([u, g], [mk([ph(1, 101), ph(3, 99)], 8)]); assert r["truth"][0]["kind"] == "figure" and r["truth"][0]["detail"] == {"expected": 4, "got": 8}
    r = M.classify_crop([u, g], [mk([ph(5, 300)], 4)]); assert r["pred"][0]["kind"] == "grupo-note" and r["truth"][0]["kind"] == "not-found"
    r = M.classify_crop([u, g], [mk([ph(7, 500)], 4)]); assert r["pred"][0]["kind"] == "extra"
    r = M.classify_crop([u, g], [mk([ph(1, 101), ph(3, 99)], 4), mk([ph(1, 101), ph(3, 99)], 4)]); assert [x["kind"] for x in r["pred"]] == ["right", "duplicate"]
    r = M.classify_crop([u, g], [mk([ph(1, 140), ph(3, 99)], 4)]); assert r["truth"][0]["kind"] in ("heads-missing", "heads-wrong")   # 40 px away: one head is not that one


def test_refuses_test_split(tmp_path, capsys):
    assert M.main(["--pred", str(tmp_path), "--mode", "tiles", "--split", "test"]) == 2


# ------------------------------------------------------------------------------------------------ the rules, the places, the readers' windows, the refusals
def _staff(W=400, top=60, sp=24.0, name="U"):
    from lab.granular.det.claves import rules as CR
    cols = np.stack([np.full(W, top + k * sp, np.float32) for k in range(5)])
    return CR.Staff(cols, "treble", name)


def _score(heads, palo=None, up=True, pent=0):
    hs = [{"box": b, "place": 0, "hollow": False} for b in heads]
    box = [min(b[0] for b in heads), min(b[1] for b in heads), max(b[2] for b in heads), max(b[3] for b in heads)]
    if palo: box = [min(box[0], palo[0]), min(box[1], palo[1]), max(box[2], palo[2]), max(box[3], palo[3])]
    return {"box": box, "heads": hs, "palo": palo, "up": up, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": "negra", "same_note": False, "pentagrama": pent, "score": 0.9}


def _image(staffs, notes, stem=None, gap=None):
    """a white page with the staff lines, filled heads (ellipses) at the centres in ``notes`` and one stem x in [x0, x1], y in [y0, y1] with an optional white gap (y0, y1)"""
    import cv2
    img = np.full((420, 400), 255, np.uint8)
    for s in staffs:
        for k in range(5): img[int(s.cols[k, 0]) - 1:int(s.cols[k, 0]) + 2, :] = 0
    for cx, cy in notes: cv2.ellipse(img, (cx, cy), (14, 11), -20, 0, 360, 0, -1)
    if stem:
        img[stem[1]:stem[3], stem[0]:stem[2]] = 0
        if gap: img[gap[0]:gap[1], stem[0]:stem[2]] = 255
    return img


def test_rules_catch_what_they_are_for():
    from lab.granular.det.figuras import rules as RU, ink as I
    st = [_staff(top=60), _staff(top=260, name="L")]
    head = [86, 140, 114, 164]; cy = 152
    img = _image(st, [(100, cy)], stem=(111, 70, 115, 150))   # a stem up from the head (right edge), tip at y = 70
    ic = I.Ink(img, st)
    good = _score([head], [110.0, 70.0, 116.0, 152.0])
    assert RU.check(good, ic) == []
    assert "palo-broken" in RU.check(_score([head], [110.0, 70.0, 116.0, 152.0]), I.Ink(_image(st, [(100, cy)], stem=(111, 70, 115, 150), gap=(100, 112)), st))   # the stem has a white gap of 12 px
    assert "palo-off-centre" in RU.check(_score([head], [118.0, 70.0, 124.0, 152.0]), ic) or "palo-no-ink" in RU.check(_score([head], [118.0, 70.0, 124.0, 152.0]), ic)
    assert "empty" in RU.check(_score([[300, 300, 330, 324]]), ic)                              # a head box on white paper
    far = _score([[86, 250, 114, 274]], pent=0)                                                  # a head in the lines of the other pentagrama (index 1)
    assert "head-in-other-pentagrama" in RU.check(far, I.Ink(_image(st, [(100, 262)]), st))
    assert set(RU.check(_score([[60, 120, 140, 190]]), ic)) & {"empty", "white-border"}           # a box much larger than its ink
    assert "white-border" in RU.check(_score([[78, 128, 122, 178]]), ic)                         # a head box with a white border of 6 to 14 px


def test_refine_puts_the_palo_on_its_ink_and_trims_a_break():
    from lab.granular.det.figuras import rules as RU, ink as I
    st = [_staff(top=60)]; head = [86, 140, 114, 164]
    ic = I.Ink(_image(st, [(100, 152)], stem=(111, 70, 115, 150)), st)
    pr, trimmed, reach = RU.refine_palo(ic, [108.0, 66.0, 112.0, 152.0], True, [head])   # a box 3 px off and a tip 4 px short of the ink
    assert pr is not None and abs(0.5 * (pr[0] + pr[2]) - 113) <= 2 and abs(pr[1] - 70) <= 2 and not trimmed and reach == [0]
    ic2 = I.Ink(_image(st, [(100, 152)], stem=(111, 70, 115, 150), gap=(100, 112)), st)
    pr2, trimmed2, _ = RU.refine_palo(ic2, [108.0, 66.0, 112.0, 152.0], True, [head])
    assert trimmed2 and pr2[3] - pr2[1] <= 42                                                      # cut where the ink breaks, far from the head


def test_ledger_places_on_the_ink_match_the_ocr():
    from lab.granular.det.figuras import ink as I
    from lab.granular.det.claves import rules as CR
    import cv2
    bad = n = 0
    for cid in K.crops_of(SPLIT)[:25]:
        sc = K.scene(cid); img = cv2.imread(str(K.T.CROPS / K.T._crop_rows()[cid]["image"]), 0); ic = I.Ink(img, CR.staffs_from_ocr(sc["ocr"], img.shape[1])); names = [s["name"] for s in sc["ocr"]["staffs"]]
        for u in sc["units"]:
            for h in u["heads"]:
                if h["ocr"] is None or h["y"] is None: continue
                pi, pl = ic.place(h["x"], h["y"]); n += 1; bad += not (pl == h["place"] and names[pi] == h["staff"])
    assert n > 300 and bad <= 0.01 * n


def test_tip_and_head_windows():
    from lab.granular.det.figuras import prep as PR
    img = np.arange(200 * 300, dtype=np.uint32).reshape(200, 300).astype(np.uint8)
    up = PR.tip_patch(img, 100.0, 50.0, True); dn = PR.tip_patch(img, 100.0, 150.0, False)
    assert up.shape == dn.shape == (PR.TH, PR.TW)
    assert (up[PR.TY, PR.TX] == img[50, 100]).all()                    # the tip at (row TY, column TX), a down palo mirrored so that the heads are below
    assert (dn[PR.TY, PR.TX] == img[150, 100]).all()
    assert PR.pad_cut(img, -5, -5, 10, 10, 255)[0, 0] == 255 and PR.pad_cut(img, 0, 0, 10, 10)[0, 0] == img[0, 0]


def test_synthetic_gancho_adds_one_flag_lower():
    import torch
    from lab.granular.det.figuras import train as TR
    p = torch.zeros(1, 1, 136, 80); fl = torch.zeros(1, 1, 136, 80)
    p[0, 0, 14:100, 28:32] = 1; p[0, 0, 14:40, 33:50] = 1; fl[0, 0, 14:40, 33:50] = 1     # a stem and a flag
    out = TR.synth_gancho(p, fl, torch.tensor([3]), d_range=(0.5, 0.5))
    assert out[0, 0, 14 + 12:40 + 12, 33:50].min() == 1 and out[0, 0, 14 + 24:40 + 24, 33:50].min() == 1   # three flags, 12 px apart
    assert out[0, 0, 80, 40] == 0 and out[0, 0, 14:100, 28:32].min() == 1


def test_refusals_of_the_test_split(tmp_path):
    from lab.granular.det.figuras import predict as P, baseline as B, measure_lineas as ML
    assert P.main(["--tiles", "test"]) == 2 and P.main(["--crops-of", "test"]) == 2
    assert B.main(["--split", "test"]) == 2 and ML.main(["--run", "x", "--split", "test"]) == 2


def test_rule_reader_and_assembly_on_the_cached_grupos_output():
    """a real crop: no figura of the output is a head of a grupo, every figura obeys the rules, no head is small"""
    import cv2
    from pathlib import Path
    from lab.granular.det.figuras import predict as P, readnet as RN, assemble as A, rules as RU, ink as I
    from lab.granular.det.claves import rules as CR
    gc = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/grupos/fix-polys/val-crops-final/pred")
    done = 0
    for cid in K.crops_of(SPLIT)[:12]:
        if not (gc / f"{cid}.json").is_file(): continue
        sc = K.scene(cid); img = cv2.imread(str(K.T.CROPS / K.T._crop_rows()[cid]["image"]), 0); st = CR.staffs_from_ocr(sc["ocr"], img.shape[1]); G = json.loads((gc / f"{cid}.json").read_text())
        d = P.build(img, st, G, RN.RuleRead()); ic = I.Ink(img, st); mh, _ = A.member_sets(G)
        for f in d["figuras"]:
            assert set(RU.check(f, ic, G)) == set(f.get("flags", [])) and not set(RU.check(f, ic, G)) & RU.DROP and not any(A.key(h["box"]) in mh for h in f["heads"]) and f["figure"] in (1, 2, 4, 8, 16, 32, 64)
            assert (f["palo"] is None) == (f["figure"] == 1) and (f["figure"] != 1 or all(h["hollow"] for h in f["heads"]))
        done += 1
    assert done >= 5


# ------------------------------------------------------------------------------------------------ round 6: no note lost, same_note, coverage
def _G(heads, palos=(), grupos=()):
    return {"cabezas": [{"box": b, "score": 0.9} for b in heads], "palos": [{"box": p, "score": 0.9, "up": u} for p, u in palos], "grupos": list(grupos)}


def test_a_broken_or_missing_palo_keeps_the_figura():
    from lab.granular.det.figuras import predict as P, readnet as RN, ink as I
    st = [_staff(top=60)]; head = [86.0, 140.0, 114.0, 164.0]
    # a stem with a 12 px white gap: kept, flagged, the palo bridged from the head to the Grupos detector's tip
    img = _image(st, [(100, 152)], stem=(111, 70, 115, 150), gap=(100, 112))
    d = P.build(img, st, _G([head], [([109.0, 70.0, 117.0, 152.0], True)]), RN.RuleRead())
    assert len(d["figuras"]) == 1 and d["figuras"][0]["palo_broken"] and d["figuras"][0]["palo"] is not None and d["figuras"][0]["palo"][1] <= 72 and d["figuras"][0]["figure"] == 4
    assert d["coverage"]["lost"] == [] and d["coverage"]["figura"] == 1
    # a plain filled head and no palo at all: a negra with palo_broken, never dropped
    d = P.build(_image(st, [(100, 152)]), st, _G([head]), RN.RuleRead())
    assert len(d["figuras"]) == 1 and d["figuras"][0]["palo"] is None and d["figuras"][0]["palo_broken"] and d["figuras"][0]["figure"] == 4
    # an unbroken stem is not flagged
    d = P.build(_image(st, [(100, 152)], stem=(111, 70, 115, 150)), st, _G([head], [([109.0, 70.0, 117.0, 152.0], True)]), RN.RuleRead())
    assert len(d["figuras"]) == 1 and not d["figuras"][0]["palo_broken"]


def test_a_palo_that_looks_like_a_grupo_is_flagged_not_dropped():
    from lab.granular.det.figuras import predict as P
    class R:   # a reader that says "the end of a grupo's palo" with confidence
        def read(self, ic, cands):
            g = np.zeros(6); g[5] = 0.95; return [{"hollow": [0.0] * len(c["heads"]), "small": [0.0] * len(c["heads"]), "g": g if c["palo"] else None} for c in cands]
    st = [_staff(top=60)]; head = [86.0, 140.0, 114.0, 164.0]
    d = P.build(_image(st, [(100, 152)], stem=(111, 70, 115, 150)), st, _G([head], [([109.0, 70.0, 117.0, 152.0], True)]), R())
    assert len(d["figuras"]) == 1 and d["figuras"][0]["beam"] > 0.9


def test_same_note_counts_neither_right_nor_wrong():
    h = lambda x: {"staff": "U", "place": 3, "x": x, "y": 0, "box": None, "name": "x", "ocr": 0, "again": False}
    u = {"key": "k", "kind": "figura", "sub": "negra", "figure": 4, "heads": [h(100)], "x": 100, "box": None, "fail": None}
    mk = lambda x, sn: {"same_note": sn, "heads": [("U", 3, x, 0)], "palo": None, "gancho": None, "figure": 4, "sub": "negra", "score": 1.0, "box": [0, 0, 1, 1]}
    r = M.classify_crop([u], [mk(100, True), mk(128, True)]); assert [x["kind"] for x in r["pred"]] == ["right", "same-note"] and r["truth"][0]["kind"] == "right"
    r = M.classify_crop([u], [mk(100, False), mk(128, False)]); assert [x["kind"] for x in r["pred"]] == ["right", "extra"]
    r = M.classify_crop([u], [mk(130, True)]); assert r["truth"][0]["kind"] == "right"   # the truth's x is the OCR's pick between two heads of one place: either may be the written one
    S = M.summarise_crops({"truth": [], "pred": [{"kind": "right", "sub": "negra"}, {"kind": "same-note", "sub": "negra"}], "missing": 0, "no_scene": []})
    assert S["negra"]["pred"] == 1 and S["negra"]["same_note_ignored"] == 1 and S["negra"]["precision"] == 1.0


def test_twin_heads_on_both_sides_of_a_palo_are_two_figuras_with_same_note():
    from lab.granular.det.figuras import predict as P, readnet as RN
    st = [_staff(top=60)]; a = [72.0, 140.0, 100.0, 164.0]; b = [100.0, 140.0, 128.0, 164.0]
    img = _image(st, [(86, 152), (114, 152)], stem=(98, 70, 102, 150))
    d = P.build(img, st, _G([a, b], [([97.0, 70.0, 103.0, 152.0], True)]), RN.RuleRead())
    assert len(d["figuras"]) == 2 and all(f["same_note"] for f in d["figuras"]) and d["figuras"][0]["heads"][0]["place"] == d["figuras"][1]["heads"][0]["place"]


# ------------------------------------------------------------------------------------------------ round 7: acorde of redondas, hollow only when clear, the whole gancho
def test_redondas_side_by_side_a_second_apart_are_one_unit():
    from lab.granular.det.figuras import assemble as A
    a = [100.0, 100.0, 130.0, 124.0]
    assert A.linked(a, [101.0, 148.0, 131.0, 172.0])        # the same column, two places further down
    assert A.linked(a, [128.0, 112.0, 158.0, 136.0])        # side by side, touching, a second apart
    assert not A.linked(a, [180.0, 100.0, 210.0, 124.0])    # the next chord of the bar
    assert not A.linked(a, [128.0, 160.0, 158.0, 184.0])    # side by side but two spaces lower: another voice


def test_hole_area_tells_a_hollow_head_from_specks():
    import cv2
    from lab.granular.det.figuras import read as RD, ink as I
    st = [_staff(top=60)]
    img = np.full((420, 400), 255, np.uint8); cv2.ellipse(img, (100, 152), (14, 11), -20, 0, 360, 0, -1); filled = img.copy()
    img2 = img.copy(); cv2.ellipse(img2, (100, 152), (8, 3), -20, 0, 360, 255, -1)              # a hollow head: the hole of a blanca
    for dx in (-5, 0, 6): filled[152 + (dx % 3) - 1, 100 + dx] = 255                            # specks in a filled one
    box = [86.0, 140.0, 114.0, 164.0]
    assert RD.hole_area(I.Ink(img2, st), box) >= 40 and RD.hole_area(I.Ink(filled, st), box) < 20


def test_gancho_cut_sees_ink_that_goes_on_outside_the_box():
    from lab.granular.det.figuras import rules as RU, ink as I
    st = [_staff(top=60)]; img = _image(st, [(100, 152)], stem=(111, 70, 115, 150))
    for k in range(40): img[72 + k, 116 + k // 2:119 + k // 2] = 0          # a flag: a slanted stroke of 40 rows to the right of the stem's top
    ic = I.Ink(img, st); palo = [111.0, 70.0, 115.0, 152.0]; heads = [[86.0, 140.0, 114.0, 164.0]]
    assert RU.gancho_cut(ic, [115.0, 71.0, 140.0, 90.0], palo, heads)                                      # a box that ends half way: ink goes on
    assert not RU.gancho_cut(ic, [115.0, 71.0, 140.0, 118.0], palo, heads)                                 # the whole stroke is in
