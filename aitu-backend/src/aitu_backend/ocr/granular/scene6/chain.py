# Copied from aitu-backend/ocr/lab/granular/scene6/chain.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The chain of 3B.4.7: the post hoc steps of the families of 3B.4 in one step, ``apply(scene, img) -> (scene, info)`` (the form ``base4.posthoc --step`` calls).

    aitu_backend.ocr.granular.scene6.chain:apply        scene-5 + [pentagramas] + grupos + zoom + adornos + place parity

One switch for each step (``ON``) and the order (``ORDER``), both overridable per call (``apply(scene, img, steps=[...])``), per process (``configure``) or from the environment
(``SCENE6_STEPS=grupos,zoom,adornos,parity``: the steps that run, in that order; ``SCENE6_DEVICE=cpu|cuda`` for the zoom detector).

Order rules (``08-implementation-phase-3B.4.md`` section 5): ``grupos`` before ``adornos`` (the adorno step gives heads back only to grupos still in the scene, and ``grupos`` puts back a grupo that
the scene dropped as adorno). ``zoom`` before or after ``grupos`` is measured (``scene6/measure.md``); ``parity`` (the place of a head) last.

``pentagramas`` is a slot: 3B.4.1 corrects the staffs before the scene is built (``staffs in -> staffs out``), so there is no scene-to-scene function for it yet. It is off; asking for it without a function
(``PENTAGRAMAS``) is an error. The reader of 3B.4.1 must also skip a staff with ``extra == "footnote"`` (note of 3B.4.1 to 3B.4.7).

The input scene is never changed (each family step copies). Per-step seconds of the process go to the file ``SCENE6_TIMING`` (json, written at exit) when that variable is set.
"""
from __future__ import annotations

import atexit
import copy
import json
import os
import time

NAMES = ("pentagramas", "grupos", "zoom", "adornos", "parity")
ORDER = ["pentagramas", "grupos", "zoom", "adornos", "parity"]  # the default order
ON = {"pentagramas": False, "grupos": True, "zoom": True, "adornos": True, "parity": True}
PENTAGRAMAS = None  # a function (scene, img) -> scene or (scene, info) when 3B.4.1 gives one
DEVICE = os.environ.get("SCENE6_DEVICE", "cuda")

_DET = None
TIMING: dict = {}  # step -> [seconds, lineas]


def configure(steps=None, device: str | None = None) -> None:
    """set the steps that run (a list in order, or a comma string) for the process; ``None`` = the default switches in ``ORDER``"""
    global STEPS, DEVICE
    STEPS = _parse(steps) if steps is not None else None
    if device:
        DEVICE = device


def _parse(steps) -> list[str]:
    s = [x.strip() for x in (steps.split(",") if isinstance(steps, str) else list(steps)) if x and x.strip()]
    bad = [x for x in s if x not in NAMES]
    if bad or len(set(s)) != len(s):
        raise ValueError(f"steps must be distinct names of {NAMES}, got {s}")
    return s


STEPS = _parse(os.environ["SCENE6_STEPS"]) if os.environ.get("SCENE6_STEPS") else None


def steps_now(steps=None) -> list[str]:
    """the steps that run, in order: the argument, else ``STEPS``, else ``ORDER`` filtered by ``ON``"""
    if steps is not None:
        return _parse(steps)
    if STEPS is not None:
        return list(STEPS)
    return [n for n in ORDER if ON.get(n)]


def _grupos(scene, img):
    from ..fix.grupos import step as G

    return G.step(scene, img)


def _zoom(scene, img):
    global _DET
    from ..fix.zoom import posthoc as Z

    if _DET is None:
        _DET = Z.LazyReader(DEVICE)
    s, changes = Z.apply_to_scene(scene, img, _DET, on=True)
    return s, {"changes": len(changes), "parts": len((s.get("params") or {}).get("zoom", {}).get("parts", []))}


def _adornos(scene, img):
    from ..fix.adornos import chain as A

    return A.apply(scene, img)


def _parity(scene, img):
    from ..fix.place import parity as P

    s, moves = P.apply_to_scene(scene, img)
    return s, {"moves": len(moves)}


def _pentagramas(scene, img):
    if PENTAGRAMAS is None:
        raise NotImplementedError("the pentagramas step (3B.4.1) is a staffs-in / staffs-out step before the scene; no scene-to-scene function exists yet")
    return PENTAGRAMAS(scene, img)


FUNCS = {"pentagramas": _pentagramas, "grupos": _grupos, "zoom": _zoom, "adornos": _adornos, "parity": _parity}


def apply(scene: dict, img=None, steps=None):
    """-> (scene, info): ``info[step]`` is what the step reported (counts); the input is never changed"""
    s = scene
    info: dict = {}
    for name in steps_now(steps):
        t0 = time.perf_counter()
        r = FUNCS[name](s, img)
        s, extra = r if isinstance(r, tuple) else (r, None)
        dt = time.perf_counter() - t0
        t = TIMING.setdefault(name, [0.0, 0])
        t[0] += dt
        t[1] += 1
        info[name] = _brief(extra)
    if s is scene:
        s = copy.deepcopy(scene)
    return s, info


def _brief(x):
    """a short form of a step's report for the info of one línea: counts, not the lists"""
    if isinstance(x, dict):
        return {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in x.items()}
    if isinstance(x, list):
        return len(x)
    return x


def _dump() -> None:
    p = os.environ.get("SCENE6_TIMING")
    if p and TIMING:
        json.dump({k: {"seconds": round(v[0], 3), "lineas": v[1]} for k, v in TIMING.items()}, open(p, "w"), indent=1)


atexit.register(_dump)
