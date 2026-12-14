# Copied from aitu-backend/ocr/lab/granular/scene/reuse.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Work that the reader does twice on the same image (09 Phase 2, task 2.3): reused with exactly the same reading.

Two places, one switch (``ENABLED``; ``AITU_REUSE=0`` in the environment starts a process with it off, to compare old and new):

1. The staff re-read of ``scene9.linea.Chain.scene``: a línea whose staffs ``fix.pentagramas.staffs.complete`` adds or extends is read by ``Scene.read``
   a second time on the same image. ``MapsMemo`` (on ``Scene.gdet.raw``) keeps the maps of the Grupos network of the first read (the image and the image
   enlarged by 1.35: 2 of the 3 network passes of a read are the whole línea) and hands them to the second; only what depends on the staffs (the decode, the
   crops by staff) runs again. The memo is on only while ``Scene.hold_maps(True)`` (``Chain.scene``: from the first read to the end of the staff stage), then
   it is emptied: bounded memory, never shared between líneas.
2. The scene7 adorno zoom (``fix.adornos.zoom.read_part``): one tile is read at every scale (1.35, 1.7, 2.0) and each read decodes the Grupos of the tile at its
   own pixels (``G0``) again, the same image and staffs every time. ``zoom.read_part`` reads it once per tile (``tile_G0``) and gives a copy to each scale.

The key of a map is the CONTENT of the image (shape, dtype, blake2b of its bytes: some ms for a línea against 0.3-1 s of the network), not its identity: the
enlarged image is made again by every read, and a reused buffer cannot give a stale hit. A hit returns the very same arrays, so the decode must not write in
them: ``VERIFY = True`` checks it (a fingerprint of the maps when stored, compared at every hit; an error names the map).
"""

from __future__ import annotations

import copy
import hashlib
import os

import numpy as np

ENABLED = os.environ.get("AITU_REUSE", "1") != "0"
VERIFY = False  # check that nobody wrote in a stored map (tests, the quick proof); costs one hash of the maps per store and per hit


def image_key(img: np.ndarray) -> tuple:
    """the content key of a grey image"""
    a = np.ascontiguousarray(img)
    return (a.shape, a.dtype.str, hashlib.blake2b(memoryview(a).cast("B"), digest_size=16).digest())


def _fingerprint(m) -> bytes:
    h = hashlib.blake2b(digest_size=16)
    for k in sorted(m, key=str):
        v = m[k]
        h.update(str(k).encode())
        h.update(memoryview(np.ascontiguousarray(v)).cast("B") if isinstance(v, np.ndarray) else repr(v).encode())
    return h.digest()


class MapsMemo:
    """``wrap(fn)``: ``fn(img)`` -> the same, but while ``active`` an image already read (same content) gives the stored result; ``clear()`` empties it"""

    def __init__(self, max_items: int = 4):
        self.items: dict = {}
        self.active = False
        self.max_items = max_items
        self.hits = 0
        self.misses = 0

    def set_active(self, on: bool) -> None:
        self.active = bool(on)
        if not on:
            self.clear()

    def clear(self) -> None:
        self.items.clear()

    def wrap(self, fn):
        def call(img):
            if not (ENABLED and self.active):
                return fn(img)
            k = image_key(img)
            e = self.items.get(k)
            if e is not None:
                self.hits += 1
                if VERIFY and _fingerprint(e[0]) != e[1]:
                    raise AssertionError("a stored Grupos map was written to after it was stored")
                return e[0]
            self.misses += 1
            r = fn(img)
            if len(self.items) < self.max_items:
                self.items[k] = (r, _fingerprint(r) if VERIFY else None)
            return r

        call.memo = self
        return call


def tile_G0(det, tile, staffs):
    """the native-scale Grupos read of a zoom tile: ``det.fd.grupos(tile, staffs)``, the call ``det.detect(tile, staffs)`` makes when it is not given ``G0``;
    None when the switch is off or ``det`` has no Figuras detector (a test double): the caller then leaves ``G0`` to ``detect``"""
    fd = getattr(det, "fd", None)
    if not ENABLED or fd is None or not hasattr(fd, "grupos"):
        return None
    return fd.grupos(tile, staffs)


def copy_of(G):
    """a copy of a Grupos read for one use (``adornos.predict.build`` may write in it)"""
    return None if G is None else copy.deepcopy(G)
