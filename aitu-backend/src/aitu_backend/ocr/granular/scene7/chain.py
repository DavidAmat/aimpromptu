# Copied from aitu-backend/ocr/lab/granular/scene7/chain.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The chain of 3B.4.11 (scene-7): the three accepted steps of round 2 after the scene-6 chain, in one step, ``apply(scene, img) -> (scene, info)`` (the form ``base4.posthoc --step`` calls).

    aitu_backend.ocr.granular.scene7.chain:apply     scene-6 + subgrupos + adorno zoom + heads + ornament

    subgrupos    ``fix.subgrupos.step`` (3B.4.8): the own beams of a grupo member (ink count of a side)
    adornozoom   ``fix.adornos.zoom`` (3B.4.9): the small notes read again on enlarged tiles (GPU, ``SCENE7_DEVICE=cpu|cuda``)
    heads        ``fix.heads.step`` (3B.4.10): the two heads of a second in a chord
    ornament     ``fix.ornament.step`` (3B.4.10): the alteración of an ornament sign leaves the next note

One switch for each step (``ON``) and the order (``ORDER``), both overridable per call (``apply(scene, img, steps=[...])``), per process (``configure``) or from the environment
(``SCENE7_STEPS=subgrupos,adornozoom,heads,ornament``: the steps that run, in that order; empty = none). Each step keeps its own module switches too (``ON`` of the module, ``SAME_PLACE`` ...).
With no step the output is a deep copy of the input (scene-6's scene, byte for byte). The input is never changed. Per-step seconds of the process go to the file ``SCENE7_TIMING`` (json, at exit).
"""
from __future__ import annotations

import atexit
import copy
import json
import os
import time

NAMES = ("subgrupos", "adornozoom", "heads", "ornament")
ORDER = ["subgrupos", "adornozoom", "heads", "ornament"]  # the default order
ON = {n: True for n in NAMES}
DEVICE = os.environ.get("SCENE7_DEVICE", "cuda")

_DET = None
TIMING: dict = {}  # step -> [seconds, lineas]


def _parse(steps) -> list[str]:
    s = [x.strip() for x in (steps.split(",") if isinstance(steps, str) else list(steps)) if x and x.strip()]
    bad = [x for x in s if x not in NAMES]
    if bad or len(set(s)) != len(s):
        raise ValueError(f"steps must be distinct names of {NAMES}, got {s}")
    return s


STEPS = _parse(os.environ["SCENE7_STEPS"]) if "SCENE7_STEPS" in os.environ else None


def configure(steps=None, device: str | None = None) -> None:
    """set the steps that run (a list in order, or a comma string) for the process; ``None`` = the default switches in ``ORDER``"""
    global STEPS, DEVICE
    STEPS = _parse(steps) if steps is not None else None
    if device:
        DEVICE = device


def steps_now(steps=None) -> list[str]:
    """the steps that run, in order: the argument, else ``STEPS``, else ``ORDER`` filtered by ``ON``"""
    if steps is not None:
        return _parse(steps)
    if STEPS is not None:
        return list(STEPS)
    return [n for n in ORDER if ON.get(n)]


def _subgrupos(scene, img):
    from ..fix.subgrupos import step as S

    return S.apply(scene, img)


def _adornozoom(scene, img):
    global _DET
    from ..fix.adornos import zoom as Z

    if _DET is None:
        _DET = Z.load_detector(DEVICE)
    s, info = Z.apply_to_scene(scene, img, _DET)
    return s, {"parts": len(info["parts"]), "changes": len(info["changes"]), "skipped": len(info["skipped"]), "new_heads": info["new_heads"]}


def _heads(scene, img):
    from ..fix.heads import step as H

    return H.apply(scene, img)


def _ornament(scene, img):
    from ..fix.ornament import step as O

    return O.apply(scene, img)


FUNCS = {"subgrupos": _subgrupos, "adornozoom": _adornozoom, "heads": _heads, "ornament": _ornament}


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
        b = _brief(extra)
        if b:
            info[name] = b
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
    p = os.environ.get("SCENE7_TIMING")
    if p and TIMING:
        json.dump({k: {"seconds": round(v[0], 3), "lineas": v[1]} for k, v in TIMING.items()}, open(p, "w"), indent=1)


atexit.register(_dump)
