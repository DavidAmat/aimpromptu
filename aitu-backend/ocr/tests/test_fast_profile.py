"""The 09 profiler (lab/fast/timers.py, profile.py): spans, hooks, restoring, the summary of rows. Fast, no weights, CPU only."""

from __future__ import annotations

import time
import types

import torch

from lab.fast import profile as PR
from lab.fast import timers as T


def _toy():
    """a toy 'lab': a module with functions, a class with a method, a dict of steps, and a copy name"""
    import copy

    ns = types.SimpleNamespace()
    ns.copy = copy

    def leaf(x):
        time.sleep(0.002)
        return x + 1

    def mid(x):
        y = ns.leaf(x)
        z = ns.leaf(y)
        return ns.copy.deepcopy([z])[0]

    def top(x):
        return ns.mid(x) + ns.leaf(0)

    ns.leaf, ns.mid, ns.top = leaf, mid, top

    class K:
        def m(self, x):
            return ns.leaf(x) * 2

    ns.K = K
    ns.steps = {"a": lambda s, img=None: (s + 1, {"parts": [1, 2], "n": 3})}
    return ns


def test_spans_nest_and_are_restored():
    ns = _toy()
    orig = (ns.leaf, ns.mid, ns.top, ns.K.__dict__["m"], ns.steps["a"], ns.copy)
    want = ns.top(1)
    patches = [T.Patch(ns, "top", "top"), T.Patch(ns, "mid", "mid"), T.Patch(ns, "leaf", "leaf"), T.Patch(ns, "K.m", "K.m"), T.Patch(ns.steps, "a", "step.a", result="info")]
    with T.profiling("full", patches=patches, copies=[], hooks=False, cuda=False) as prof:
        assert ns.top is not orig[2]
        with prof.span("unit") as unit:
            out = ns.top(1)
            assert ns.K().m(2) == 6
            s, info = ns.steps["a"](1)
        assert out == want and s == 2
        roots = prof.pop_roots()
    assert (ns.leaf, ns.mid, ns.top, ns.K.__dict__["m"], ns.steps["a"], ns.copy) == orig  # everything put back
    assert [r.name for r in roots] == ["unit"] and roots[0] is unit
    tree = T.tree_of(unit.children)
    assert list(tree) == ["top", "K.m", "step.a"]
    top = tree["top"]
    assert top["n"] == 1 and list(top["children"]) == ["mid", "leaf"]
    mid = top["children"]["mid"]
    assert mid["children"]["leaf"]["n"] == 2  # the two leaf calls of mid are one merged node
    assert top["s"] >= mid["s"] >= mid["children"]["leaf"]["s"] >= 0.004
    assert tree["K.m"]["children"]["leaf"]["n"] == 1
    assert tree["step.a"]["metrics"] == {"info.parts": 2.0, "info.n": 3.0}


def test_light_mode_keeps_only_the_light_patches():
    ns = _toy()
    patches = [T.Patch(ns, "top", "top", light=True), T.Patch(ns, "leaf", "leaf")]
    orig_leaf = ns.leaf
    with T.profiling("light", patches=patches, cuda=False) as prof:
        assert ns.leaf is orig_leaf and ns.top is not None
        with prof.span("u"):
            ns.top(1)
        (u,) = prof.pop_roots()
    assert list(T.tree_of(u.children)) == ["top"] and not T.tree_of(u.children)["top"]["children"]


def test_paused_records_nothing_and_exceptions_pass_through():
    ns = _toy()
    with T.profiling("full", patches=[T.Patch(ns, "leaf", "leaf")], copies=[], hooks=False, cuda=False) as prof:
        with prof.paused():
            assert ns.leaf(1) == 2
        assert prof.roots == []

        def boom(x):
            raise ValueError("x")

        ns.boom = boom
        prof.patch(T.Patch(ns, "boom", "boom"))
        try:
            ns.boom(1)
        except ValueError:
            pass
        else:
            raise AssertionError("the exception must pass")
        assert [r.name for r in prof.roots] == ["boom"]


def test_deepcopy_proxy_is_a_span_and_restored():
    ns = _toy()
    real = ns.copy
    with T.profiling("full", patches=[T.Patch(ns, "mid", "mid")], copies=[], hooks=False, cuda=False) as prof:
        mod = types.ModuleType("toy_copy_owner")
        mod.copy = real
        import sys

        sys.modules["toy_copy_owner"] = mod
        prof.patch_copy("toy_copy_owner")
        assert mod.copy is not real
        with prof.span("u"):
            mod.copy.deepcopy([1, [2]])
            assert mod.copy.copy([1]) == [1]  # the rest of the module is reachable
        (u,) = prof.pop_roots()
        assert "deepcopy" in T.tree_of(u.children)
    assert mod.copy is real
    del sys.modules["toy_copy_owner"]


def test_forward_hook_records_the_outermost_module_and_leaves_the_output_unchanged():
    torch.manual_seed(0)
    net = torch.nn.Sequential(torch.nn.Conv2d(1, 4, 3, padding=1), torch.nn.ReLU(), torch.nn.Conv2d(4, 2, 3, padding=1)).eval()
    x = torch.randn(2, 1, 16, 24)
    with torch.no_grad():
        want = net(x)
    cpu_before = torch.Tensor.cpu
    with T.profiling("full", patches=[], copies=[], cuda=False) as prof:
        with prof.span("u"), torch.no_grad():
            got = net(x)
            net(x)
        (u,) = prof.pop_roots()
        assert torch.equal(got, want)  # same output, bit for bit
    assert torch.Tensor.cpu is cpu_before  # restored
    tree = T.tree_of(u.children)
    assert list(tree) == ["fwd:Sequential"]  # the layers inside are not spans of their own
    f = tree["fwd:Sequential"]
    assert f["n"] == 2 and f["metrics"]["items"] == 4.0 and f["metrics"]["gpu_s"] == 0.0
    assert f["tags"]["shapes"] == {"float32 2x1x16x24": 2}
    assert prof.forward_calls == 2
    # outside the block no hook is left
    with torch.no_grad():
        assert torch.equal(net(x), want)
    assert prof.forward_calls == 2


def test_merge_trees_adds_and_keeps_the_inputs():
    a = {"x": {"n": 1, "s": 1.0, "metrics": {"gpu_s": 0.5}, "tags": {"shapes": {"a": 1}}, "children": {"y": {"n": 1, "s": 0.4, "metrics": {}, "tags": {}, "children": {}}}}}
    b = {"x": {"n": 2, "s": 2.0, "metrics": {"gpu_s": 0.25}, "tags": {"shapes": {"a": 1, "b": 3}}, "children": {"y": {"n": 1, "s": 0.1, "metrics": {}, "tags": {}, "children": {}}}}, "z": {"n": 1, "s": 0.2, "metrics": {}, "tags": {}, "children": {}}}
    m = T.merge_trees(a, b)
    assert m["x"]["n"] == 3 and m["x"]["s"] == 3.0 and m["x"]["metrics"]["gpu_s"] == 0.75
    assert m["x"]["tags"]["shapes"] == {"a": 2, "b": 3} and m["x"]["children"]["y"]["s"] == 0.5 and "z" in m
    assert a["x"]["n"] == 1 and a["x"]["children"]["y"]["s"] == 0.4  # not changed


def _fake_rows():
    def node(s, children=None, **metrics):
        return {"n": 1, "s": s, "metrics": metrics, "tags": {}, "children": children or {}}

    def fwd(s, gpu):
        return {"n": 3, "s": s, "metrics": {"gpu_s": gpu, "items": 3.0}, "tags": {"shapes": {"float32 1x1x384x2400": 3}}, "children": {}}

    def d2h(s, mb):
        return {"n": 11, "s": s, "metrics": {"bytes": mb * 2**20, "wait_s": 0.0}, "tags": {}, "children": {}}

    lin_tree = {"chain_scene": node(8.0, {
        "scene.read_cut": node(5.0, {"scene.detect": node(4.5, {"grupos": node(3.0, {"grupos.raw": node(1.0, {"fwd:GruposNet": fwd(0.4, 0.3), "d2h": d2h(0.2, 50)}), "grupos.decode": node(2.0)})})}),
        "scene6": node(1.0), "scene7": node(1.0), "json_roundtrip": node(0.2)}), "read_linea": node(1.5), "ann_write": node(0.1)}
    lineas = [{"pdf": "a.pdf", "page": 1, "linea": i, "seconds": 9.6, "cpu_s": 20.0, "ok": True, "error": None, "info": {}, "reread": i == 1, "tree": lin_tree} for i in (1, 2)]
    pages = [{"pdf": "a.pdf", "page": 1, "seconds": 20.5, "lineas": 2, "failed": 0, "temp_c": 70.0,
              "tree": {"segment": node(0.8, {"render+measure": node(0.3)}), "cut": node(0.2)}, "lineas_s": 19.2}]
    runs = [{"loop_wall_s": 20.6, "gpu_busy_s": 1.8, "forwards": 6, "d2h_bytes": 100 * 2**20, "d2h_s": 0.4, "peak_alloc_mb": 900.0, "peak_reserved_mb": 1200.0, "nvsmi_pid_mb_max": 1500.0,
             "imports_s": 3.0, "load_weights_s": 4.0, "after": {"second_pass": {"s": 0.5, "problems": 0}}}]
    return lineas, pages, runs


def test_summary_builder_on_fake_rows():
    lineas, pages, runs = _fake_rows()
    s = PR.build_summary(lineas, pages, {"device": "cuda", "threads": 4, "cores": [20, 21, 22], "mode": "full", "cold": False, "torch": "x", "gpu": "G"}, runs)
    assert s["pages"] == 1 and s["lineas"] == 2 and s["rereads"] == 1 and s["lineas_failed"] == 0
    assert abs(s["page_time_s"] - 20.5) < 1e-9 and abs(s["s_per_linea"] - 10.25) < 1e-9
    assert abs(s["gpu"]["idle_share"] - (1 - 1.8 / 20.5)) < 1e-9 and s["gpu"]["peak_alloc_mb"] == 900.0
    by_path = {x["path"]: x for x in s["stages"]}
    assert by_path["pages"]["s"] == 20.5
    # the two lineas' trees are merged: n 2, seconds added
    gr = by_path["pages/lineas/chain_scene/scene.read_cut/scene.detect/grupos"]
    assert gr["n"] == 2 and abs(gr["s"] - 6.0) < 1e-9 and abs(gr["share"] - 6.0 / 20.5) < 1e-9
    assert abs(gr["s_per_page"] - 6.0) < 1e-9 and abs(gr["s_per_linea"] - 3.0) < 1e-9
    assert len(s["top_leaf"]) <= 15 and s["top_leaf"][0]["self_s"] >= s["top_leaf"][-1]["self_s"]
    assert s["top_leaf"][0]["path"].endswith("grupos.decode")  # the biggest self time (2 x 2.0 s)
    det = {r["name"]: r for r in s["detectors"]}
    raw = det["grupos.raw"]
    assert abs(raw["fwd_s"] - 0.8) < 1e-9 and abs(raw["gpu_s"] - 0.6) < 1e-9 and abs(raw["d2h_s"] - 0.4) < 1e-9 and abs(raw["d2h_bytes"] - 100 * 2**20) < 1
    assert abs(raw["cpu_rest_s"] - (2.0 - 0.8 - 0.4)) < 1e-9
    assert s["forwards"][0]["net"] == "GruposNet" and s["forwards"][0]["n"] == 6
    assert s["after"]["second_pass"]["s"] == 0.5
    md = PR.render_md(s, "T")
    for word in ("Stages", "Top 15 leaf spans", "idle", "grupos.decode", "GruposNet", "cores 20-22"):
        assert word in md


def test_parse_pages(tmp_path):
    pdf = tmp_path / "a" / "x.pdf"
    pdf.parent.mkdir()
    pdf.write_bytes(b"%PDF")
    jobs = PR.parse_pages(f"{pdf}:3-5,9;{pdf}:1")
    assert [j.page for j in jobs] == [3, 4, 5, 9, 1] and jobs[0].stem == "x"
    assert [[j.page for j in g] for g in PR.groups_of(jobs)] == [[3, 4, 5, 9, 1]]
    bench = tmp_path / "b.json"
    bench.write_text('{"root": "%s", "pages": [{"pdf": "a/x.pdf", "page": 2}, {"pdf": "a/x.pdf", "page": 7}]}' % tmp_path)
    jobs = PR.parse_pages(str(bench))
    assert [(j.rel, j.page) for j in jobs] == [("a/x.pdf", 2), ("a/x.pdf", 7)] and jobs[0].pdf == str(pdf)
    assert PR.ann_name(jobs[0], 3, {}) == "x__p0002__l3.ann"
