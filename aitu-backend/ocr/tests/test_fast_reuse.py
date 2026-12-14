"""09 Phase 2, task 2.3: the reuse of repeated work (lab/granular/scene/reuse.py): the Grupos maps of the staff re-read and the native-scale read of the adorno zoom tiles.
CPU only, fake detectors, no GPU."""

import threading

import numpy as np
import pytest

from lab.granular.fix.adornos import zoom as Z
from lab.granular.scene import reuse as RE


@pytest.fixture(autouse=True)
def _switches():
    old = (RE.ENABLED, RE.VERIFY)
    RE.ENABLED, RE.VERIFY = True, False
    yield
    RE.ENABLED, RE.VERIFY = old


def img(seed=0, shape=(40, 60)):
    return np.random.default_rng(seed).integers(0, 255, shape, dtype=np.uint8)


class Net:
    """a fake ``gdet.raw``: counts its passes; the maps are arrays of the image's content"""

    def __init__(self):
        self.calls = 0

    def raw(self, im):
        self.calls += 1
        return {"head": im.astype(np.float32) / 255, "shape": im.shape}


def test_hit_miss_and_content_key():
    net, memo = Net(), RE.MapsMemo()
    raw = memo.wrap(net.raw)
    a = img(1)
    memo.set_active(True)
    r1 = raw(a)
    r2 = raw(a.copy())  # another array, same content: a hit (the enlarged image is made again by every read)
    assert net.calls == 1 and r2 is r1 and (memo.hits, memo.misses) == (1, 1)
    raw(img(2))  # other content: a miss
    raw(img(1, (40, 61)))  # same bytes count? no: another shape is another image
    assert net.calls == 3 and memo.misses == 3


def test_inactive_and_cleared():
    net, memo = Net(), RE.MapsMemo()
    raw = memo.wrap(net.raw)
    a = img(3)
    raw(a)
    raw(a)
    assert net.calls == 2 and not memo.items  # off by default: nothing kept
    memo.set_active(True)
    raw(a)
    raw(a)
    assert net.calls == 3 and len(memo.items) == 1
    memo.set_active(False)  # the end of the línea: dropped
    assert not memo.items
    memo.set_active(True)
    raw(a)
    assert net.calls == 4  # never shared across líneas


def test_switch_off():
    net, memo = Net(), RE.MapsMemo()
    raw = memo.wrap(net.raw)
    memo.set_active(True)
    RE.ENABLED = False
    a = img(4)
    raw(a)
    raw(a)
    assert net.calls == 2 and not memo.items


def test_bounded():
    net, memo = Net(), RE.MapsMemo(max_items=2)
    raw = memo.wrap(net.raw)
    memo.set_active(True)
    for i in range(5):
        raw(img(10 + i))
    assert len(memo.items) == 2


def test_verify_catches_a_write_in_a_stored_map():
    RE.VERIFY = True
    net, memo = Net(), RE.MapsMemo()
    raw = memo.wrap(net.raw)
    memo.set_active(True)
    a = img(5)
    m = raw(a)
    m["head"][0, 0] += 1.0  # a decode that wrote in its input
    with pytest.raises(AssertionError):
        raw(a)


def test_composes_with_the_lock():
    """the memo wraps the guarded raw: a hit takes neither the lock nor the card"""
    net, lock = Net(), threading.Lock()
    taken = []

    def guarded(im):
        with lock:
            taken.append(1)
            return net.raw(im)

    memo = RE.MapsMemo()
    raw = memo.wrap(guarded)
    memo.set_active(True)
    a = img(6)
    raw(a)
    with lock:  # held by another worker: a hit does not wait for it
        assert raw(a) is not None
    assert len(taken) == 1 and net.calls == 1


# ------------------------------------------------------------------------------------------------------------------------------ the adorno zoom: G0 once per tile


class FakeDet:
    """the adornos detector as ``zoom.read_part`` uses it: ``fd.grupos`` (native read) and ``detect(..., G0=None)``, which reads it itself when it is not given"""

    def __init__(self):
        self.scale = 1.35
        self.fd = self
        self.g0_reads = 0
        self.seen = []

    def grupos(self, im, staffs, gstaffs=None):
        self.g0_reads += 1
        return {"cabezas": [{"box": [0.0, 0.0, 1.0, 1.0], "score": 0.9}], "n": self.g0_reads}

    def detect(self, im, staffs=None, G0=None, F0=None, force_small=None):
        if G0 is None:
            G0 = self.grupos(im, staffs)
        self.seen.append((self.scale, G0["n"], id(G0)))
        G0["cabezas"].append("written by build")  # build may write in G0: every scale must get its own copy
        return {"adornos": []}


def _part():
    return {"x0": 0, "x1": 60, "seeds": []}


def _read(det, scales=(1.35, 1.7, 2.0)):
    return Z.read_part(img(7, (40, 60)), [], _part(), det, list(scales), [], dict(Z.CFG))


def test_zoom_reads_the_tile_once_for_all_scales():
    new, old = FakeDet(), FakeDet()
    _read(new)
    RE.ENABLED = False
    _read(old)
    assert new.g0_reads == 1 and old.g0_reads == 3
    assert [s for s, _, _ in new.seen] == [1.35, 1.7, 2.0] and len({i for _, _, i in new.seen}) == 3  # one copy per scale, never the same object
    assert new.scale == 1.35 and old.scale == 1.35  # det.scale put back


def test_zoom_inputs_of_every_scale_equal_the_fresh_read():
    """what ``detect`` gets at the 3 scales has the content of a fresh read (``build`` writing in one copy cannot reach the next)"""
    seen = []

    class D(FakeDet):
        def detect(self, im, staffs=None, G0=None, F0=None, force_small=None):
            if G0 is None:
                G0 = self.grupos(im, staffs)
            seen.append([c for c in G0["cabezas"]])
            G0["cabezas"].append("written")
            return {"adornos": []}

    _read(D())
    assert all(len(s) == 1 and s[0]["score"] == 0.9 for s in seen)


def test_zoom_double_without_a_figuras_detector_is_untouched():
    class Plain:
        scale = 1.35

        def __init__(self):
            self.kw = []

        def detect(self, im, staffs=None, F0=None, force_small=None):  # no G0 parameter
            self.kw.append(sorted(locals()))
            return {"adornos": []}

    d = Plain()
    _read(d)
    assert len(d.kw) == 3


def test_zoom_one_scale_reads_nothing_extra():
    d = FakeDet()
    _read(d, scales=(1.35,))
    assert d.g0_reads == 1 and len(d.seen) == 1  # detect's own read (no reuse to make)


# ------------------------------------------------------------------------------------------------------------------------------ the chain: the memo lives from the first read to the end of the staff stage


class FakeScene:
    def __init__(self, fail_at=None):
        self.held, self.reads, self.fail_at = [], [], fail_at

    def hold_maps(self, on):
        self.held.append(on)

    def read_cut(self, ln, seg):
        self.reads.append("cut")
        return {"bars": [], "compases": [], "image": {}}


class Ln:
    img = np.zeros((4, 4), np.uint8)


def test_chain_drops_the_maps_when_the_staff_stage_fails(monkeypatch):
    from lab.granular.fix.pentagramas import staffs as PS
    from lab.granular.scene9 import linea as L

    def boom(s):
        raise RuntimeError("boom")

    monkeypatch.setattr(PS, "staffs_from_scene", boom)
    ch = object.__new__(L.Chain)
    ch.sc, ch.timing = FakeScene(), {}
    with pytest.raises(RuntimeError):
        ch.scene(Ln(), None)
    assert ch.sc.held == [True, False]  # on before the first read, off in every case
