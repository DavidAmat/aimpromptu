"""Timers of the 09 profiler (Phase 1, task 1.2): spans, forwards, device-to-host copies, from OUTSIDE the lab code.

    with profiling("full") as prof:                  # patches go in, ``Profiler`` comes out; everything is put back on exit
        with prof.span("linea", linea=3):
            ...                                     # the patched functions of the lab record themselves as nested spans
        node = prof.pop_roots()[0]                  # a ``Node``; ``tree_of(node.children)`` is the merged dict form

What is patched is a list of ``Patch`` (``PATCHES``: the scene-9 chain of ``lab.granular``). A patched function calls the original
and returns exactly what it returned; nothing in the lab is edited, and the patches are removed when the block ends.

Two modes:

    ``full``   spans of every stage and detector; every outermost ``nn.Module`` call is a forward span (wall + CUDA-event GPU time, with
               a ``torch.cuda.synchronize`` at its end so the wall of what comes next is not the forward's wait); every ``Tensor.cpu()``
               of a CUDA tensor is a ``d2h`` span (the bytes, the seconds of the copy, the seconds waited for the GPU before it).
    ``light``  spans of the stages only (``Patch.light``), no hooks, no synchronize: the profiler's own cost is the wrapper calls.

The merged tree (``tree_of``) is ``{name: {"n", "s", "metrics": {k: float}, "tags": {k: {v: n}}, "children": {...}}}``; ``s`` is wall seconds,
the metrics are summed (``gpu_s``, ``bytes``, ``wait_s``, ``info.<k>`` counts of what a fix reported), the tags are counted (forward shapes).
"""

from __future__ import annotations

import contextlib
import copy as _copy
import functools
import importlib
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

__all__ = ["Node", "Patch", "Profiler", "profiling", "tree_of", "merge_trees", "PATCHES", "brief"]

clk = time.perf_counter


# ------------------------------------------------------------------------------------------------------------------------------ spans


class Node:
    """One call: its name, seconds, the numbers it carries (``metrics``), tags to count, and the spans opened inside it."""

    __slots__ = ("name", "t0", "s", "metrics", "tags", "children")

    def __init__(self, name: str, t0: float = 0.0):
        self.name, self.t0, self.s = name, t0, 0.0
        self.metrics: dict[str, float] = {}
        self.tags: dict[str, dict[str, int]] = {}
        self.children: list[Node] = []

    def add(self, **metrics: float) -> None:
        for k, v in metrics.items():
            self.metrics[k] = self.metrics.get(k, 0.0) + float(v)

    def tag(self, key: str, value: str) -> None:
        d = self.tags.setdefault(key, {})
        d[value] = d.get(value, 0) + 1


def _node_dict(nd: Node) -> dict:
    return {"n": 1, "s": nd.s, "metrics": dict(nd.metrics), "tags": {k: dict(v) for k, v in nd.tags.items()}, "children": tree_of(nd.children)}


def tree_of(nodes: list[Node]) -> dict:
    """Spans of one level -> the merged dict (same names are added: ``n`` counts them, the children are merged below)."""
    out: dict = {}
    for nd in nodes:
        out = merge_trees(out, {nd.name: _node_dict(nd)})
    return out


def merge_trees(a: dict, b: dict) -> dict:
    """Two merged trees -> one (a new dict; neither is changed)."""
    out = {k: _copy.deepcopy(v) for k, v in a.items()}
    for k, v in b.items():
        if k not in out:
            out[k] = _copy.deepcopy(v)
            continue
        o = out[k]
        o["n"] += v["n"]
        o["s"] += v["s"]
        for m, x in v.get("metrics", {}).items():
            o.setdefault("metrics", {})
            o["metrics"][m] = o["metrics"].get(m, 0.0) + x
        for t, d in v.get("tags", {}).items():
            od = o.setdefault("tags", {}).setdefault(t, {})
            for val, c in d.items():
                od[val] = od.get(val, 0) + c
        o["children"] = merge_trees(o.get("children", {}), v.get("children", {}))
    return out


def brief(x: Any) -> dict:
    """what a fix reported -> numbers only (counts of lists and dicts, numbers, booleans): ``info.<key>`` metrics"""
    out: dict = {}
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, bool):
                out[str(k)] = float(v)
            elif isinstance(v, (int, float)):
                out[str(k)] = float(v)
            elif isinstance(v, (list, tuple, dict, set)):
                out[str(k)] = float(len(v))
    elif isinstance(x, (list, tuple, set)):
        out["n"] = float(len(x))
    elif isinstance(x, (int, float)):
        out["n"] = float(x)
    return out


# ------------------------------------------------------------------------------------------------------------------------------ patches


@dataclass
class Patch:
    """``owner``: a module path (``"lab.granular.scene.scene"``, then ``attr`` may be ``"Scene.read"``) or an object; ``attr``: the name of
    the function (or ``"Class.method"``, or the key of a dict when ``owner`` is a dict); ``span``: the span name; ``light``: kept in ``--light``;
    ``result``: how a span reads the return value into its metrics (``"info"``: ``(x, info)`` -> ``info.*``; ``"timing"``: ``x["timing"]``)."""

    owner: Any
    attr: str
    span: str
    light: bool = False
    result: str | None = None
    optional: bool = False


def _result_metrics(kind: str | None, r: Any) -> dict:
    if kind == "info" and isinstance(r, tuple) and len(r) >= 2:
        return {f"info.{k}": v for k, v in brief(r[1]).items()}
    if kind == "rep" and isinstance(r, tuple) and len(r) >= 3 and isinstance(r[2], dict):
        return {f"info.{k}": v for k, v in brief(r[2]).items()}
    if kind == "timing" and isinstance(r, dict):
        return {f"timing.{k}": float(v) for k, v in (r.get("timing") or {}).items() if isinstance(v, (int, float))}
    return {}


class _CopyProxy:
    """a stand-in for the ``copy`` module of a lab module: ``deepcopy`` is a span, the rest is the real module"""

    def __init__(self, prof: "Profiler"):
        self._prof = prof

    def deepcopy(self, *a, **k):
        if not self._prof.enabled:
            return _copy.deepcopy(*a, **k)
        nd = self._prof._open("deepcopy")
        try:
            return _copy.deepcopy(*a, **k)
        finally:
            self._prof._close(nd)

    def __getattr__(self, name):
        return getattr(_copy, name)


# ------------------------------------------------------------------------------------------------------------------------------ the profiler


class Profiler:
    def __init__(self, mode: str = "full", cuda: bool | None = None):
        import torch

        if mode not in ("full", "light"):
            raise ValueError("mode is 'full' or 'light'")
        self.mode = mode
        self.torch = torch
        self.cuda = bool(torch.cuda.is_available()) if cuda is None else bool(cuda)
        self.enabled = True
        self._tl = threading.local()
        self.roots: list[Node] = []
        self.gpu_busy_s = 0.0  # sum of the forwards' CUDA-event seconds since ``reset``
        self.forward_calls = 0
        self.d2h_bytes = 0
        self.d2h_s = 0.0
        self._restore: list[Callable[[], None]] = []
        self.wrapped: list[str] = []
        self.skipped: list[str] = []

    # -- the span stack (per thread)
    def _stack(self) -> list[Node]:
        st = getattr(self._tl, "stack", None)
        if st is None:
            st = self._tl.stack = []
        return st

    def _open(self, name: str) -> Node:
        nd = Node(name, clk())
        self._stack().append(nd)
        return nd

    def _close(self, nd: Node, metrics: dict | None = None) -> None:
        nd.s = clk() - nd.t0
        if metrics:
            nd.add(**metrics)
        st = self._stack()
        while st and st[-1] is not nd:  # a span left open by an exception below
            st.pop()
        if st:
            st.pop()
        (st[-1].children if st else self.roots).append(nd)

    @contextlib.contextmanager
    def span(self, name: str, **tags):
        """a span of the caller's own (the page loop); ``tags`` become tag counts of the node"""
        if not self.enabled:
            yield None
            return
        nd = self._open(name)
        for k, v in tags.items():
            nd.tag(k, str(v))
        try:
            yield nd
        finally:
            self._close(nd)

    @contextlib.contextmanager
    def paused(self):
        """nothing is recorded inside (the warm-up page)"""
        was, self.enabled = self.enabled, False
        try:
            yield
        finally:
            self.enabled = was

    def pop_roots(self) -> list[Node]:
        r, self.roots = self.roots, []
        return r

    def reset(self) -> None:
        self.roots, self.gpu_busy_s, self.forward_calls, self.d2h_bytes, self.d2h_s = [], 0.0, 0, 0, 0.0
        self._tl.stack = []
        self._tl.depth = 0

    # -- wrapping
    def wrap(self, fn: Callable, name: str, result: str | None = None) -> Callable:
        prof = self

        @functools.wraps(fn)
        def wrapper(*a, **k):
            if not prof.enabled:
                return fn(*a, **k)
            nd = prof._open(name)
            try:
                r = fn(*a, **k)
            except BaseException:
                prof._close(nd)
                raise
            prof._close(nd, _result_metrics(result, r) if result else None)
            return r

        wrapper.__wrapped_by_profiler__ = True  # type: ignore[attr-defined]
        return wrapper

    def _resolve(self, p: Patch):
        """-> (container, key, kind) where the original lives: a dict (``kind == "item"``) or an object / class (``"attr"``)"""
        if isinstance(p.owner, str):
            modname, _, inner = p.owner.partition(":")  # "module:Name.in.module" reaches an object inside the module
            owner = importlib.import_module(modname)
            for q in filter(None, inner.split(".")):
                owner = getattr(owner, q)
        else:
            owner = p.owner
        attr = p.attr
        if isinstance(owner, dict):
            return owner, attr, "item"
        *path, last = attr.split(".")
        for q in path:
            owner = getattr(owner, q)
        return owner, last, "attr"

    def patch(self, p: Patch) -> bool:
        label = f"{p.owner if isinstance(p.owner, str) else getattr(p.owner, '__name__', type(p.owner).__name__)}:{p.attr}"
        try:
            box, key, kind = self._resolve(p)
            if kind == "item":
                orig = box[key]
            else:
                present = key in vars(box) if hasattr(box, "__dict__") else False
                raw = vars(box)[key] if present else getattr(box, key)
                if isinstance(raw, (staticmethod, classmethod)):
                    raise TypeError("static/class method")
                orig = raw
        except Exception as e:  # noqa: BLE001 - a patch that does not fit this checkout is reported, not fatal
            if not p.optional:
                self.skipped.append(f"{label} ({type(e).__name__}: {e})")
            return False
        w = self.wrap(orig, p.span, p.result)
        if kind == "item":
            box[key] = w
            self._restore.append(lambda b=box, k=key, o=orig: b.__setitem__(k, o))
        else:
            setattr(box, key, w)
            if present:
                self._restore.append(lambda b=box, k=key, o=orig: setattr(b, k, o))
            else:
                self._restore.append(lambda b=box, k=key: delattr(b, k))
        self.wrapped.append(label)
        return True

    def patch_copy(self, owner: str) -> None:
        """the ``copy`` name of a lab module -> a proxy whose ``deepcopy`` is a span"""
        try:
            mod = importlib.import_module(owner)
            if getattr(mod, "copy", None) is not _copy:
                return
        except Exception:  # noqa: BLE001
            return
        mod.copy = _CopyProxy(self)
        self._restore.append(lambda m=mod: setattr(m, "copy", _copy))
        self.wrapped.append(f"{owner}:copy.deepcopy")

    # -- forwards and copies
    def install_torch_hooks(self) -> None:
        torch = self.torch
        from torch.nn.modules import module as M

        tl = self._tl

        def first_tensor(x):
            if isinstance(x, torch.Tensor):
                return x
            if isinstance(x, (tuple, list)):
                for y in x:
                    t = first_tensor(y)
                    if t is not None:
                        return t
            return None

        def pre(module, args):
            if not self.enabled:
                return None
            d = getattr(tl, "depth", 0)
            tl.depth = d + 1
            if d:
                return None
            t = first_tensor(args)
            rec = {"t0": clk(), "t": t, "ev0": None, "name": type(module).__name__}
            if t is not None and t.is_cuda:
                rec["ev0"] = torch.cuda.Event(enable_timing=True)
                rec["ev0"].record()
            tl.rec = rec
            return None

        def post(module, args, output):
            if not self.enabled:
                return None
            d = getattr(tl, "depth", 0) - 1
            tl.depth = max(d, 0)
            if d:
                return None
            rec = getattr(tl, "rec", None)
            if rec is None:
                return None
            tl.rec = None
            ev1 = None
            gpu_s = 0.0
            if rec["ev0"] is not None:
                ev1 = torch.cuda.Event(enable_timing=True)
                ev1.record()
                torch.cuda.synchronize()  # only in the profiler: the wall of what follows is not this forward's wait
                gpu_s = rec["ev0"].elapsed_time(ev1) / 1000.0
            nd = Node("fwd:" + rec["name"], rec["t0"])
            nd.s = clk() - rec["t0"]
            t = rec["t"]
            nd.add(gpu_s=gpu_s, items=(t.shape[0] if t is not None and t.dim() else 1))
            if t is not None:
                nd.tag("shapes", f"{str(t.dtype).replace('torch.', '')} {'x'.join(str(v) for v in t.shape)}" + (" autocast" if torch.is_autocast_enabled(t.device.type) else ""))
            self.gpu_busy_s += gpu_s
            self.forward_calls += 1
            st = self._stack()
            (st[-1].children if st else self.roots).append(nd)
            return None

        h1 = M.register_module_forward_pre_hook(pre)
        h2 = M.register_module_forward_hook(post)
        self._restore += [h1.remove, h2.remove]

        orig_cpu = torch.Tensor.cpu

        def cpu(tensor, *a, **k):
            if not self.enabled or not tensor.is_cuda:
                return orig_cpu(tensor, *a, **k)
            t0 = clk()
            torch.cuda.synchronize()  # the GPU work before the copy is waited for apart: ``wait_s``
            t1 = clk()
            out = orig_cpu(tensor, *a, **k)
            t2 = clk()
            nd = Node("d2h", t1)
            nd.s = t2 - t1
            nd.add(bytes=tensor.numel() * tensor.element_size(), wait_s=t1 - t0)
            self.d2h_bytes += tensor.numel() * tensor.element_size()
            self.d2h_s += nd.s
            st = self._stack()
            (st[-1].children if st else self.roots).append(nd)
            return out

        had = "cpu" in vars(torch.Tensor)
        torch.Tensor.cpu = cpu
        self._restore.append((lambda: setattr(torch.Tensor, "cpu", orig_cpu)) if had else (lambda: delattr(torch.Tensor, "cpu")))

    def uninstall(self) -> None:
        while self._restore:
            self._restore.pop()()


@contextlib.contextmanager
def profiling(mode: str = "full", patches: list[Patch] | None = None, copies: list[str] | None = None, hooks: bool | None = None, cuda: bool | None = None):
    """Install the patches (``PATCHES`` by default), the torch hooks (full mode), yield the ``Profiler``; everything is restored on exit."""
    prof = Profiler(mode, cuda)
    try:
        for p in (PATCHES if patches is None else patches):
            if mode == "full" or p.light:
                prof.patch(p)
        if mode == "full":
            for owner in (COPY_OWNERS if copies is None else copies):
                prof.patch_copy(owner)
            if hooks is None or hooks:
                prof.install_torch_hooks()
        yield prof
    finally:
        prof.uninstall()


# ------------------------------------------------------------------------------------------------------------------------------ the scene-9 chain

G = "lab.granular"
SEG = "aitu_ocr.segment"
_DET = f"{G}.det"


def _fix_patches() -> list[Patch]:
    out = [Patch(f"{G}.scene6.chain", "apply", "scene6", True, "info"), Patch(f"{G}.scene7.chain", "apply", "scene7", True, "info"),
           Patch(f"{G}.scene8.chain", "apply", "scene8", True, "info"), Patch(f"{G}.fix.small.chain", "step", "scene9", True, "info")]
    for k in ("grupos", "zoom", "adornos", "parity"):
        out.append(Patch(f"{G}.scene6.chain:FUNCS", k, f"scene6.{k}", False, "info"))
    for k in ("subgrupos", "adornozoom", "heads", "ornament"):
        out.append(Patch(f"{G}.scene7.chain:FUNCS", k, f"scene7.{k}", False, "info"))
    for k in ("frame", "figuras", "signs"):
        out.append(Patch(f"{G}.fix.{k}.chain", "apply", f"scene8.{k}", False, "info"))
    for k in ("size", "chords", "place", "signs", "heads"):
        out.append(Patch(f"{G}.fix.small.{k}", "apply", f"scene9.{k}", False, "info"))
    return out


PATCHES: list[Patch] = [
    # the page (aitu_ocr)
    Patch(f"{SEG}.page", "page_image", "render+measure", True),
    Patch(f"{SEG}.render", "render", "render", True),
    Patch(f"{SEG}.page", "segment_image", "segment_image", True),
    # one línea: the base read
    Patch(f"{G}.scene.scene", "Scene.read_cut", "scene.read_cut", True),
    Patch(f"{G}.scene.scene", "Scene.read", "scene.read", True, "timing"),
    Patch(f"{G}.scene.scene", "Scene.detect", "scene.detect"),
    Patch(f"{G}.scene.scene", "Scene._grupos", "grupos"),
    Patch(f"{G}.scene.scene", "Scene._enlarged", "grupos_enlarged"),
    Patch(f"{G}.scene.scene", "Scene._adornos", "adornos"),
    Patch(f"{G}.scene.assemble", "build_scene", "assemble"),
    Patch(f"{_DET}.grupos.predict", "Detector.raw", "grupos.raw"),
    Patch(f"{_DET}.grupos.predict", "decode", "grupos.decode"),
    Patch(f"{_DET}.silencios.predict", "predict_image", "silencios"),
    Patch(f"{_DET}.claves.predict", "Detector.detect", "claves"),
    Patch(f"{_DET}.octavas.predict", "Detector.detect", "octavas"),
    Patch(f"{_DET}.alteraciones.predict", "Detector.detect", "alteraciones"),
    Patch(f"{_DET}.figuras.predict", "Detector.more_heads", "figuras.more_heads"),
    Patch(f"{_DET}.figuras.predict", "build", "figuras.build"),
    Patch(f"{_DET}.puntillos.predict", "Detector.detect", "puntillos"),
    Patch(f"{_DET}.adornos.predict", "build", "adornos.build"),
    Patch(f"{_DET}.otros.predict", "Detector.detect", "otros"),
    # staffs completion
    Patch(f"{G}.fix.pentagramas.detect", "find_all", "pentagramas.find_all", True),
    Patch(f"{G}.fix.pentagramas.staffs", "complete", "pentagramas.complete", True, "rep"),
    # JSON round trip between stages
    Patch(f"{G}.scene9.linea", "_j", "json_roundtrip"),
    # the fixes
    *_fix_patches(),
    # the text reader
    Patch(f"{G}.reader.read", "read", "reader.read", True),
]
#: modules of the chain whose ``copy.deepcopy`` is a span (the copies between the stages)
COPY_OWNERS = [f"{G}.scene9.linea", f"{G}.scene.scene", f"{G}.scene6.chain", f"{G}.scene7.chain", f"{G}.fix.small.chain"]
