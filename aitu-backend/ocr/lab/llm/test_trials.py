"""Tests of the trials (no network, no model call): the v5 split, the grey box, the tiles, the prompt, the crop list, the cost log."""

import json
import time
from pathlib import Path

import pytest
from PIL import Image

from lab.llm import trials as T
from lab.llm import trials_score as S

IDS = ["a__p1__l1__c1", "b__p2__l3__c2-3", "c__p3__l1__c4", "d__p4__l2__c1"]
ANN = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3:4\nbar\n"


def test_split_blocks_four_crops():
    text = "".join(f"=== {i}\n{ANN}" for i in IDS)
    out = T.split_blocks(text, IDS)
    assert list(out) == IDS and all(v == ANN for v in out.values())


def test_split_blocks_tolerates_fences_stars_preamble_and_missing_block():
    text = f"Here you are\n=== {IDS[0]}\n```\n{ANN}```\n**=== {IDS[1]}**\n{ANN}\n=== {IDS[3]}\n{ANN}"
    out = T.split_blocks(text, IDS)
    assert set(out) == {IDS[0], IDS[1], IDS[3]}  # IDS[2] has no block: it is left out (then it gets its own repair call)
    assert out[IDS[0]] == ANN and out[IDS[1]] == ANN and "```" not in out[IDS[0]]


def test_split_blocks_empty_block_and_unknown_header():
    out = T.split_blocks(f"=== {IDS[0]}\n\n=== nothing like an id\nann 1\n=== {IDS[1]}\n{ANN}", IDS)
    assert set(out) == {IDS[1]}  # an empty block is not an answer; the text under an unknown header is dropped


def test_clean_answer_strips_fences():
    assert T.clean_answer("```text\nann 1\nx\n```\n") == "ann 1\nx\n"
    assert T.clean_answer("   ") == ""


def test_grey_outside_only_outside_and_print_still_visible():
    img = Image.new("L", (100, 80), 255)
    img.paste(0, (30, 30, 40, 40))  # a black "note" inside the kept box
    img.paste(0, (2, 2, 8, 8))  # black print outside
    out = T.grey_outside(img, (20, 20, 80, 60))
    assert out.mode == "RGB"
    assert out.getpixel((35, 35)) == (0, 0, 0)  # inside: untouched, also black ink
    assert out.getpixel((50, 25)) == (255, 255, 255)
    assert out.getpixel((60, 70)) < (255, 255, 255) and out.getpixel((60, 70)) == out.getpixel((95, 5))  # white outside -> grey
    assert 0 < out.getpixel((5, 5))[0] < out.getpixel((60, 70))[0] < 255  # outside print is darker than outside paper and not black
    assert out.getpixel((20, 20)) == (255, 255, 255) and out.getpixel((19, 20)) != (255, 255, 255)  # the edge is exact
    assert out.getpixel((79, 59)) == (255, 255, 255) and out.getpixel((80, 59)) != (255, 255, 255)


def test_grey_outside_scale():
    img = Image.new("RGB", (200, 160), (255, 255, 255))
    out = T.grey_outside(img, (20, 20, 80, 60), scale=2)
    assert out.getpixel((40, 40)) == (255, 255, 255) and out.getpixel((39, 40)) != (255, 255, 255)
    assert out.getpixel((159, 119)) == (255, 255, 255) and out.getpixel((160, 119)) != (255, 255, 255)


def test_tile_bounds_two_and_three_staves():
    g = T.Geometry((500, 700), (20, 24, 480, 676), [(100.0, 220.0), (420.0, 540.0)], 24.0)
    (a0, a1), (b0, b1) = T.tile_bounds(g)
    assert a0 == 0 and b1 == 700
    assert abs(a1 - 320) <= 1 and a1 - 220 >= 2 * 24 and 420 - b0 >= 2 * 24
    near = T.Geometry((500, 700), (20, 24, 480, 676), [(100.0, 200.0), (230.0, 330.0), (360.0, 460.0)], 24.0)  # staves only 1.25 spaces apart
    t = T.tile_bounds(near)
    assert t[0][0] == 0 and t[-1][1] == 700
    assert t[0][1] >= 200 + 48 and t[1][0] <= 230 - 48 and t[1][1] >= 330 + 48 and t[2][0] <= 360 - 48  # at least 2 spaces beyond the lines: tiles overlap


def test_tiles_are_2x_slices():
    img = Image.new("L", (50, 100), 255)
    g = T.Geometry((50, 100), (5, 5, 45, 95), [(20.0, 30.0), (60.0, 70.0)], 5.0)
    ts = T.tiles(img, g)
    assert [t.size for t in ts] == [(100, 2 * (b - a)) for a, b in T.tile_bounds(g)] and all(t.mode == "RGB" for t in ts)


def test_prompt_has_no_tools_or_files_and_nothing_else_changed():
    new = T.base_prompt()
    old = T.PROMPT_MD.read_text()
    for w in ("image read tool", "file write tool", "output file"):
        assert w not in new
    assert "Do not run shell or Python" in new  # the rest of the sentence stays
    a, b = old.splitlines(), new.splitlines()
    changed = [l for l in b if l not in a]
    assert len(changed) == 3  # two lines of the intro and the line of the output sentence; every other line is today's prompt


def test_repair_prompt_has_errors_and_previous_answer():
    p = T.repair_prompt("BASE", ["line 2: error parse: x"], "ann 1\nbroken")
    assert p.startswith("BASE") and "line 2: error parse: x" in p and "ann 1\nbroken" in p and "answer with the corrected FULL" in p
    assert "no annotation was returned" in T.repair_prompt("B", ["e"], "")


def test_crop_list_is_the_rule_and_in_dev():
    listed = T.read_crops()
    assert len(listed) == len(set(listed)) == 20 and listed == T.pick_crops()
    assert set(listed) <= set(T.dev_crops_with_truth())


def test_meter_stop_and_result_stop():
    assert not T.result_stop(None) and not T.result_stop({"quota": False, "rate_limits": {"primary": {"used_percent": 79}, "secondary": {"used_percent": 10}}})
    assert T.result_stop({"quota": True})
    assert T.result_stop({"rate_limits": {"primary": {"used_percent": 10}, "secondary": {"used_percent": 80}}})
    assert not T.result_stop({"rate_limits": {"error": "x"}})


def test_call_stats_splits_v5_calls_and_counts_repairs(tmp_path):
    log = tmp_path / "calls.jsonl"
    u = lambda i, c, o, r: {"input_tokens": i, "cached_input_tokens": c, "output_tokens": o, "reasoning_output_tokens": r}  # noqa: E731
    lines = [
        {"tag": "v5:" + "+".join(IDS), "seconds": 40.0, "ok": True, "usage": u(4000, 400, 800, 400)},
        {"tag": f"v5:{IDS[1]}:repair", "seconds": 10.0, "ok": True, "usage": u(1000, 0, 200, 100)},
        {"tag": "v5:other", "seconds": 5.0, "ok": False, "usage": {}},
    ]
    log.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    st = S.call_stats(log, IDS)
    assert st["per_crop"][IDS[0]]["input_tokens"] == 1000 and st["per_crop"][IDS[0]]["calls"] == 0.25 and st["per_crop"][IDS[0]]["seconds"] == 10.0
    assert st["per_crop"][IDS[1]]["calls"] == 1.25 and st["per_crop"][IDS[1]]["input_tokens"] == 2000
    assert st["total"]["input_tokens"] == 5000 and st["total"]["seconds"] == 50.0
    assert abs(st["mean"]["calls"] - (4 * 0.25 + 1) / 4) < 1e-9 and st["failed_calls"] == 1


@pytest.mark.skipif(not (T.IMAGES.is_dir() and T.E00C_DEV.is_dir()), reason="the crop images or the e00c answers are not on this machine")
def test_geometry_keeps_every_e00c_head_of_the_20_crops():
    from lab.mixed import hints as H

    for cid in T.read_crops():
        row = T.crop_row(cid)
        g = T.geometry(row)
        record, region, units = H.findings(row)
        assert region is not None
        x0, y0, x1, y1 = g.keep
        for u in units:
            for h in u["heads"]:
                x, y = h["x"] / region["f"] - row["box"][0], h["y"] / region["f"] - row["box"][1]
                assert x0 <= x <= x1 and y0 <= y <= y1, (cid, x, y, g.keep)
        assert len(g.staves) in (2, 3) and all(b > a for a, b in T.tile_bounds(g))


@pytest.mark.skipif(not T.IMAGES.is_dir(), reason="the crop images are not on this machine")
def test_inputs_are_rgb_pngs_and_v5_groups_of_four(tmp_path):
    cids = T.read_crops()[:4]
    jobs, descs = T.make_jobs("v5", cids, tmp_path, tmp_path / "_inputs")
    assert len(jobs) == 1 and len(jobs[0]["images"]) == 12 and jobs[0]["tag"] == "v5:" + "+".join(cids)
    for p in jobs[0]["images"]:
        assert Image.open(p).mode == "RGB"
    assert all(f"=== {c}" in jobs[0]["prompt"] for c in cids)


def _truth(cid):
    return (T.DATASET / "ann" / f"{cid}.ann").read_text()


@pytest.mark.skipif(not T.IMAGES.is_dir(), reason="the crop images are not on this machine")
def test_run_variant_v1_repairs_once_with_the_errors(tmp_path, monkeypatch):
    from lab.llm import codex_vision as cv

    cids = T.read_crops()[:3]
    seen = []

    def fake(prompt, images=None, *, model, effort, log, tag, **kw):
        seen.append((tag, model, len(images), "## Repair" in prompt))
        text = "this is not an annotation" if tag == f"v1:{cids[1]}" else _truth(tag.split(":")[1])
        if tag.endswith(":repair"):
            text = _truth(cids[1])
        return {"text": text, "ok": True, "quota": False, "rate_limits": None}

    monkeypatch.setattr(cv, "call", fake)
    s = T.run_variant("v1", cids, tmp_path, budget=5)
    assert s["calls"] == 4 and s["repair_calls"] == 1 and s["still_invalid"] == [] and s["stopped"] is None
    assert [t for t, *_ in seen].count(f"v1:{cids[1]}:repair") == 1 and all(m == "gpt-6.2-sol" for _, m, *_ in seen)
    assert all(n == 3 for _, _, n, _ in seen) and seen[-1][3]
    assert (tmp_path / "_first" / f"{cids[1]}.ann").read_text().startswith("this is not")
    assert (tmp_path / f"{cids[1]}.ann").read_text() == _truth(cids[1])
    # a rerun does nothing: every crop has its answer
    seen.clear()
    assert T.run_variant("v1", cids, tmp_path, budget=5)["calls"] == 0 and not seen


@pytest.mark.skipif(not T.IMAGES.is_dir(), reason="the crop images are not on this machine")
def test_run_variant_v5_missing_block_gets_a_single_repair_and_budget_is_kept(tmp_path, monkeypatch):
    from lab.llm import codex_vision as cv

    cids = T.read_crops()[:4]
    seen = []

    def fake(prompt, images=None, *, model, effort, log, tag, **kw):
        seen.append((tag, len(images)))
        if tag.endswith(":repair"):
            return {"text": _truth(tag.split(":")[1]), "ok": True, "quota": False}
        return {"text": "".join(f"=== {c}\n{_truth(c)}" for c in cids if c != cids[2]), "ok": True, "quota": False}

    monkeypatch.setattr(cv, "call", fake)
    s = T.run_variant("v5", cids, tmp_path, budget=22)
    assert s["calls"] == 2 and s["repair_calls"] == 1 and s["still_invalid"] == []
    assert seen[0] == ("v5:" + "+".join(cids), 12) and seen[1] == (f"v5:{cids[2]}:repair", 3)
    assert all((tmp_path / f"{c}.ann").read_text() == _truth(c) for c in cids)


@pytest.mark.skipif(not T.IMAGES.is_dir(), reason="the crop images are not on this machine")
def test_run_variant_stops_on_quota_and_makes_no_repair(tmp_path, monkeypatch):
    from lab.llm import codex_vision as cv

    cids = T.read_crops()[:3]
    n = []
    monkeypatch.setattr(cv, "call", lambda *a, **k: n.append(1) or {"text": "", "ok": False, "quota": True})
    s = T.run_variant("v1", cids, tmp_path, budget=22)
    assert s["stopped"] and sum(n) <= 3 and s["repair_calls"] == 0
    assert not list(tmp_path.glob("*.ann"))  # nothing marked as done: a rerun does these crops


def test_main_stops_before_any_call_when_the_meter_is_high(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(T, "meter_stop", lambda limit=80: "5-hour window at 100 % (limit 80)")
    monkeypatch.setattr(T, "run_variant", lambda *a, **k: pytest.fail("a variant ran"))
    assert T.main(["--variant", "v1", "--out", str(tmp_path / "v1")]) == 3
    assert "STOP" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------ the opencode backend


@pytest.fixture
def opencode_backend(monkeypatch):
    monkeypatch.setattr(T, "BACKEND", "opencode")
    monkeypatch.setattr(T, "MODEL_OVERRIDE", None)


def test_codex_stays_the_default_backend_and_models():
    assert T.BACKEND == "codex" and T.MODEL_OVERRIDE is None
    assert T.job_model("v1") == ("gpt-6.2-sol", "low") and T.job_model("v4") == ("gpt-6.1-terra", "low")
    assert T.backend_module().__name__.endswith("codex_vision")


def test_opencode_backend_model_and_effort(opencode_backend, monkeypatch):
    assert T.job_model("v1") == ("opencode-go/qwen3.8-flash", "") and T.job_model("v5")[0] == "opencode-go/qwen3.8-flash"
    monkeypatch.setattr(T, "MODEL_OVERRIDE", "opencode-go/glm-5.3-flash")
    assert T.job_model("v2")[0] == "opencode-go/glm-5.3-flash"
    with pytest.raises(ValueError):
        T.job_model("v4")
    assert T.backend_module().__name__.endswith("opencode_vision")


def test_opencode_jobs_carry_the_go_model(opencode_backend, tmp_path):
    cids = T.read_crops()[:2]
    jobs, _ = T.make_jobs("v1", cids, tmp_path, tmp_path / "_inputs")
    assert {j["model"] for j in jobs} == {"opencode-go/qwen3.8-flash"} and {j["effort"] for j in jobs} == {""}


def test_opencode_meter_stop_without_key_or_with_error(opencode_backend, monkeypatch):
    from lab.llm import opencode_vision as ov

    monkeypatch.setattr(ov, "usage_meter", lambda: None)
    assert T.meter_stop() is None  # no Go key: the cost guard (go_cost) is the meter; it has no limit for this model
    monkeypatch.setattr(ov, "usage_meter", lambda: {"error": "HTTP 401"})
    assert "HTTP 401" in T.meter_stop()
    monkeypatch.setattr(ov, "usage_meter", lambda: {"primary": {"used_percent": 79}, "secondary": {"used_percent": 80}})
    assert "weekly" in T.meter_stop()
    monkeypatch.setattr(ov, "usage_meter", lambda: {"primary": {"used_percent": 10}, "secondary": {"used_percent": 20}})
    assert T.meter_stop() is None


def test_main_opencode_backend_runs_the_variant_with_that_backend(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "BACKEND", "codex")
    monkeypatch.setattr(T, "MODEL_OVERRIDE", None)
    seen = {}
    monkeypatch.setattr(T, "meter_stop", lambda limit=80: None)
    monkeypatch.setattr(T, "run_variant", lambda v, c, o, b, l: seen.update(backend=T.BACKEND, model=T.MODEL_OVERRIDE) or {"stopped": None})
    assert T.main(["--variant", "v1", "--out", str(tmp_path / "v1"), "--backend", "opencode", "--model", "opencode-go/qwen3.8-flash"]) == 0
    assert seen == {"backend": "opencode", "model": "opencode-go/qwen3.8-flash"}
    T.main(["--variant", "v1", "--out", str(tmp_path / "v1"), "--budget", "1"])  # default again
    assert T.BACKEND == "codex" and T.MODEL_OVERRIDE is None


# ------------------------------------------------------------------------------------------------ v6 / v7 and the cost guard


def test_v6_v7_inputs_and_prompts(tmp_path):
    cid = T.read_crops()[0]
    c6 = T.build_crop(cid, "v6", tmp_path)
    c7 = T.build_crop(cid, "v7", tmp_path)
    assert c6["names"] == ["clean", "hint", "linea"] and c7["names"] == ["clean", "linea"] and len(c7["images"]) == 2
    p6, p7 = T.single_prompt(c6, "v6"), T.single_prompt(c7, "v7")
    assert "GEOMETRY of the crop" in p6 and "GEOMETRY of the crop" in p7 and "Geometry (text, from the OCR)" in p7
    assert "Image 2: the HINT IMAGE" in p6 and "HINT IMAGE" not in p7.split("### Hints (text)")[0].split("## This crop")[1]
    assert "There is no hint image" in p7 and "Colors:" not in p7 and "Colors:" in p6
    assert "GEOMETRY of the crop" not in T.single_prompt(T.build_crop(cid, "v1", tmp_path), "v1")  # v1 unchanged


def test_v8_is_v3_plus_the_geometry_with_the_tile_mapping(tmp_path):
    cid = T.read_crops()[0]
    c3, c8 = T.build_crop(cid, "v3", tmp_path / "v3"), T.build_crop(cid, "v8", tmp_path / "v8")
    assert c8["names"] == c3["names"] and c8["names"][0] == "tile1" and "tile_rows" not in c3
    p3, p8 = T.single_prompt(c3, "v3"), T.single_prompt(c8, "v8")
    assert p8.startswith(p3) and "GEOMETRY of the crop" in p8 and "GEOMETRY of the crop" not in p3
    assert T.GEOM_CLEAN not in p8 and "tile 1: crop rows 0-" in p8


def test_go_cost_prices_and_window(tmp_path):
    from lab.llm import go_cost as G

    raw = {"input": 1468, "output": 18, "reasoning": 317, "cache_read": 0, "cache_write": 0}
    assert G.cost_usd("opencode-go/gemini-4-argon", raw) == pytest.approx(0.012572)  # what OpenCode itself reported for this call
    assert G.cost_usd("opencode-go/gpt-6-luna", {"input": 1_000_000, "output": 1_000_000, "reasoning": 1_000_000, "cache_read": 1_000_000}) == pytest.approx(0.1 + 1.0 + 0.01)
    assert G.cost_usd("opencode-go/other", raw) == 0.0 and G.stop_at("opencode-go/gpt-6-luna") == pytest.approx(2.4)
    now = 1_800_000_000.0
    stamp = lambda age: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - age))  # noqa: E731
    log = tmp_path / "a" / "calls.jsonl"
    log.parent.mkdir()
    big = {"input": 300_000, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}  # $1.20 of Argon
    rows = [{"model": "opencode-go/gemini-4-argon", "ts": stamp(60), "raw_tokens": big}, {"model": "opencode-go/gemini-4-argon", "ts": stamp(3600), "raw_tokens": big},
            {"model": "opencode-go/gemini-4-argon", "ts": stamp(6 * 3600), "raw_tokens": big}, {"model": "opencode-go/gpt-6-luna", "ts": stamp(60), "raw_tokens": big}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert G.window_cost("opencode-go/gemini-4-argon", tmp_path, now=now) == pytest.approx(2.4)  # the call 6 hours ago is outside the window
    assert "gemini-4-argon" in G.window_stop("opencode-go/gemini-4-argon", tmp_path, now=now)
    assert G.window_stop("opencode-go/gpt-6-luna", tmp_path, now=now) is None  # $0.03 of Luna
    assert G.total_cost(log, "opencode-go/gpt-6-luna") == pytest.approx(0.03)


def test_go_cost_error_stop():
    from lab.llm import go_cost as G

    assert G.error_stop({"quota": True}) and G.error_stop({"errors": ["HTTP 429 Too Many Requests"]}) and G.error_stop({"error": "rate limit reached"})
    assert G.error_stop({"errors": ["bad image"]}) is None and G.error_stop(None) is None and G.error_stop({"ok": True, "text": "x"}) is None


def test_opencode_result_stop_on_cost_or_rate_limit(opencode_backend, monkeypatch):
    from lab.llm import go_cost as G

    monkeypatch.setattr(G, "window_stop", lambda m, *a, **k: None)
    assert not T.result_stop({"model": "opencode-go/gpt-6-luna", "ok": True})
    assert T.result_stop({"model": "opencode-go/gpt-6-luna", "errors": ["429 too many requests"]})
    monkeypatch.setattr(G, "window_stop", lambda m, *a, **k: "over")
    assert T.result_stop({"model": "opencode-go/gpt-6-luna", "ok": True})
