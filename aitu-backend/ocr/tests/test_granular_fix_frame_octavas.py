"""The octava rescue step (``lab.granular.fix.frame.octavas``): synthetic images, CPU only."""

import copy

import cv2
import numpy as np

from lab.granular.fix.frame import octavas as O

H, W = 320, 900
Y_LINE = 90  # the dashed line, above the staff


def _scene(box):
    staff = {"index": 0, "role": "upper", "extra": None, "small": False, "x0": 20, "x1": W - 20, "lines": [[x] + [150.0 + 24 * i for i in range(5)] for x in range(20, W, 100)]}
    return {"version": "scene-7", "staffs": [staff], "octavas": [], "numeros": [], "dropped": [{"detector": "octavas", "item": "octava", "why": "no-number-mid-linea", "box": box, "score": 0.7}], "params": {}}


def _img(label: str | None, x_first=200, n=14, dash=14, step=26) -> np.ndarray:
    img = np.full((H, W), 255, np.uint8)
    for i in range(n):
        x = x_first + i * step
        cv2.rectangle(img, (x, Y_LINE - 1), (x + dash, Y_LINE + 2), 0, -1)
    for y in (150, 174, 198, 222, 246):  # the staff
        cv2.line(img, (20, y), (W - 20, y), 0, 2)
    if label is not None:
        cv2.putText(img, label, (x_first - 70 if label == "8" else x_first - 130, Y_LINE + 18), cv2.FONT_HERSHEY_TRIPLEX, 1.6, 0, 3)
    return img


def _box():
    return [250.0, Y_LINE - 1, 560.0, Y_LINE + 3]  # the chain of the detector starts later than the first dash


def test_switch_off_returns_the_scene_unchanged():
    sc = _scene(_box())
    old = O.ON
    try:
        O.ON = False
        out, info = O.apply(sc, _img("8"))
    finally:
        O.ON = old
    assert out == _scene(_box())
    assert info == {}


def test_input_is_not_changed():
    sc = _scene(_box())
    before = copy.deepcopy(sc)
    img = _img("8")
    img0 = img.copy()
    out, info = O.apply(sc, img)
    assert sc == before and (img == img0).all()
    assert out is not sc


def test_eight_and_dashes_is_rescued():
    out, info = O.apply(_scene(_box()), _img("8"))
    assert len(info["rescued"]) == 1, info
    (o,) = out["octavas"]
    assert o["kind"] == "8va" and o["side"] == "above" and o["pentagrama"] == 0 and o["has_start"] is True and o.get("rescued") is True
    assert o["numero"] is not None and o["x0"] == o["numero"][0] and o["x0"] < 200
    assert o["linea"][0] <= 201 and o["x1"] >= 200 + 13 * 26  # the line was followed to its first and last dash
    assert o["score"] == 0.7
    assert out["dropped"] == []
    assert out["params"]["octavas_rescue"]["rescued"] == 1


def test_a_word_and_dashes_is_not_rescued():
    for word in ("cresc.", "rit.", "Ped."):
        sc = _scene(_box())
        out, info = O.apply(sc, _img(word))
        assert out == sc and not info.get("rescued"), (word, info)


def test_dashes_with_no_label_stay_dropped():
    sc = _scene(_box())
    out, info = O.apply(sc, _img(None))
    assert out == sc and not info.get("rescued")


def test_line_inside_the_staff_is_not_rescued():
    img = np.full((H, W), 255, np.uint8)
    for i in range(14):
        cv2.rectangle(img, (200 + i * 26, 200), (214 + i * 26, 203), 0, -1)
    cv2.putText(img, "8", (130, 218), cv2.FONT_HERSHEY_TRIPLEX, 1.6, 0, 3)
    sc = _scene([250.0, 199.0, 560.0, 204.0])
    out, info = O.apply(sc, img)
    assert not info.get("rescued") and out["octavas"] == []
