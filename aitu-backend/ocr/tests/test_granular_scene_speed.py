"""Speed of the scene (task 3B.3.1.3): the enlarged Grupos read shared with Figuras' ``more_heads``, the guard of the big GPU passes, the comparison of two folders of scenes. No GPU, no weights."""
import threading
import types

import numpy as np

from lab.granular.det.figuras import predict as FP
from lab.granular.scene import speed_compare as SC
from lab.granular.scene.scene import Scene


# ------------------------------------------------------------------------------------------------------------------------------ more_heads with the enlarged heads given
def _detector():
    d = FP.Detector.__new__(FP.Detector)  # no networks: ``more_heads`` must not touch ``gr`` when the enlarged heads are given

    class NoNet:
        def raw(self, *_):
            raise AssertionError("the Grupos network was run again")

    d.gr = NoNet()
    return d


def test_more_heads_takes_the_enlarged_heads_and_runs_no_network():
    img = np.full((200, 400), 255, np.uint8)
    G = {"cabezas": [{"box": [100.0, 50.0, 130.0, 76.0], "score": 0.9}], "grupos": []}
    big = [{"box": [135.0, 67.5, 175.5, 102.6], "score": 0.92},   # 1.35 x [100, 50, 130, 76]: the head G has: nothing added
           {"box": [270.0, 135.0, 310.5, 170.1], "score": 0.85},   # a new sure head: added (box / 1.35)
           {"box": [540.0, 135.0, 580.5, 170.1], "score": 0.5}]   # not sure (< 0.7): ignored
    out = _detector().more_heads(img, G, enlarged_heads=big)
    assert out["heads_big"] == 1
    new = [c for c in out["cabezas"] if c.get("big")]
    assert len(new) == 1 and new[0]["score"] == 0.85
    assert np.allclose(new[0]["box"], [200.0, 100.0, 230.0, 126.0], atol=0.1)
    assert len(out["cabezas"]) == 2
    assert G["cabezas"][0].get("big") is None  # the input is not changed


def test_more_heads_replaces_a_weak_head_it_covers():
    img = np.full((200, 400), 255, np.uint8)
    G = {"cabezas": [{"box": [100.0, 50.0, 130.0, 76.0], "score": 0.35}], "grupos": []}
    out = _detector().more_heads(img, G, enlarged_heads=[{"box": [135.0, 67.5, 175.5, 102.6], "score": 0.9}])
    assert out["heads_big"] == 1 and [c["score"] for c in out["cabezas"]] == [0.9]


# ------------------------------------------------------------------------------------------------------------------------------ the guard of the big passes
def test_big_passes_one_at_a_time_and_memory_given_back():
    log = []
    lock = threading.Lock()

    class FakeCuda:
        def synchronize(self):
            log.append(("sync", lock.locked()))

        def empty_cache(self):
            log.append(("empty", lock.locked()))

    sc = Scene.__new__(Scene)
    sc.torch = types.SimpleNamespace(cuda=FakeCuda())
    sc.big_lock = lock
    sc.stats = {"gpu_s": 0.0, "lock_wait_s": 0.0}
    sc.gdet = types.SimpleNamespace(raw=lambda img: log.append(("raw", lock.locked())) or {"shape": img.shape})
    sc._guard_big_raw()
    out = sc.gdet.raw(np.zeros((3, 4), np.uint8))
    assert out == {"shape": (3, 4)} and not lock.locked()
    assert log == [("raw", True), ("sync", True), ("empty", True)]
    assert sc.stats["gpu_s"] >= 0.0


def test_big_pass_gives_the_memory_back_when_it_fails():
    lock = threading.Lock()
    caps = []
    sc = Scene.__new__(Scene)
    sc.torch = types.SimpleNamespace(cuda=types.SimpleNamespace(synchronize=lambda: None, empty_cache=lambda: caps.append("empty")))
    sc.big_lock = lock
    sc.stats = {"gpu_s": 0.0, "lock_wait_s": 0.0}

    def boom(img):
        raise RuntimeError("out of memory")

    sc.gdet = types.SimpleNamespace(raw=boom)
    sc._guard_big_raw()
    try:
        sc.gdet.raw(np.zeros((2, 2), np.uint8))
    except RuntimeError:
        pass
    assert caps == ["empty"] and not lock.locked()


# ------------------------------------------------------------------------------------------------------------------------------ the comparison of two folders of scenes
def _scene():
    return {"version": "x", "timing": {"total": 1.0}, "params": {"device": "cuda"},
            "heads": [{"id": 0, "box": [10.0, 20.0, 40.0, 50.0], "score": 0.9, "owner": "figura"}],
            "figuras": [{"id": 0, "box": [10.0, 20.0, 40.0, 60.0], "score": 0.8, "heads": [0]}]}


def test_compare_equal_and_moved_inside_the_tolerance():
    a, b = _scene(), _scene()
    b["timing"] = {"total": 9.0}  # not compared
    b["heads"][0]["box"][0] += 0.3
    b["figuras"][0]["score"] -= 0.004
    r = SC.compare(a, b)
    assert r["over"] == [] and r["struct"] == [] and r["moved"] == 2
    assert abs(r["max_box"] - 0.3) < 1e-9 and abs(r["max_score"] - 0.004) < 1e-9


def test_compare_over_the_tolerance_and_structural():
    a, b = _scene(), _scene()
    b["heads"][0]["box"][2] += 0.7
    b["figuras"][0]["score"] += 0.02
    r = SC.compare(a, b)
    assert sorted(p for p, *_ in r["over"]) == ["/figuras/0/score", "/heads/0/box/2"] and r["struct"] == []
    c = _scene()
    c["heads"].append({"id": 1, "box": [0.0, 0.0, 1.0, 1.0], "score": 0.5, "owner": "orphan"})
    c["figuras"][0]["heads"] = [1]
    r = SC.compare(a, c)
    assert sorted(p for p, _ in r["struct"]) == ["/figuras/0/heads/0", "/heads"] and r["over"] == []


def test_compare_a_missing_key_and_a_changed_text():
    a, b = _scene(), _scene()
    del b["heads"][0]["owner"]
    b["figuras"][0]["id"] = 3
    r = SC.compare(a, b)
    assert len(r["struct"]) == 2 and SC.section(r["struct"][0][0]) in ("heads", "figuras")


# ------------------------------------------------------------------------------------------------------------------------------ the Grupos pass and its decode apart
def _scene_with(decoder):
    sc = Scene.__new__(Scene)
    calls = []
    sc.gdet = types.SimpleNamespace(raw=lambda img: calls.append("raw") or {"maps": img.shape}, use_find=True)
    sc.GP = types.SimpleNamespace(decode=lambda m, img, find, staffs: calls.append(("decode", find, staffs)) or {"decoded": m})
    sc.decoder = decoder
    return sc, calls


def test_grupos_decodes_here_without_a_decoder():
    sc, calls = _scene_with(None)
    get = sc._grupos(np.zeros((4, 5), np.uint8), "staffs")
    assert calls == ["raw", ("decode", True, "staffs")] and get() == {"decoded": {"maps": (4, 5)}}


def test_grupos_hands_the_decode_to_the_decoder():
    got = []

    class Dec:
        def submit(self, m, img, gst, find):
            got.append((m, img.shape, gst, find))
            return types.SimpleNamespace(result=lambda: {"decoded elsewhere": m})

    sc, calls = _scene_with(Dec())
    get = sc._grupos(np.zeros((4, 5), np.uint8), "staffs")
    assert calls == ["raw"] and got == [({"maps": (4, 5)}, (4, 5), "staffs", True)] and get() == {"decoded elsewhere": {"maps": (4, 5)}}
