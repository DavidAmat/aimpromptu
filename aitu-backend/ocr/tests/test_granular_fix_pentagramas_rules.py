"""3B.4.1: the two rules of ``fix/pentagramas/rules.py`` on synthetic línea scenes."""

from __future__ import annotations

import numpy as np

from lab.granular.fix.pentagramas import rules as R

from test_granular_fix_pentagramas import _hands, _short, blank, given, staff


def _scene(img, staffs, box):
    sts = []
    for i, s in enumerate(staffs):
        lines = [[x] + [float(s.cols[k, x]) for k in range(5)] for x in range(s.x0, s.x1 + 1, 32)]
        sts.append({"index": i, "role": s.name, "extra": None, "small": False, "x0": s.x0, "x1": s.x1, "lines": lines})
    return {"_linea": {"image": {"id": "synthetic", "size": [img.shape[1], img.shape[0]]}, "staffs": sts}, "_box": box}


def _check(monkeypatch, img, staffs, box):
    R._CACHE.clear()
    from lab.granular.fix.pentagramas import detect as D

    R._CACHE["synthetic"] = D.find_all(img, with_cut=False)[0]
    return R.check(_scene(img, staffs, box), "", None)


def test_a_missing_staff_and_a_short_staff_are_two_violations(monkeypatch):
    img = blank()
    _hands(img)
    staff(img, 600, 16, x0=200, x1=700)  # a small staff that the scene does not have
    v = _check(monkeypatch, img, [given(100), _short(given(330), 800)], [0, 0, 1600, 760])
    assert sorted(x["rule"] for x in v) == ["five-lines-pentagrama", "staff-cut-short"]


def test_a_complete_scene_has_no_violation_and_the_crop_range_counts(monkeypatch):
    img = blank()
    _hands(img)
    assert _check(monkeypatch, img, [given(100), given(330)], [0, 0, 1600, 760]) == []
    staff(img, 600, 16, x0=200, x1=700)
    assert _check(monkeypatch, img, [given(100), given(330)], [900, 0, 1500, 760]) == []  # the extra staff lies outside the crop
    assert len(_check(monkeypatch, img, [given(100), given(330)], [0, 0, 1000, 760])) == 1
