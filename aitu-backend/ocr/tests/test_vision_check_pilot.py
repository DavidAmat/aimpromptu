"""The planted errors of the vision check pilot (ocr/lab/vision_check_pilot.py): each planted text validates and
differs from its truth by the planted item only, and `plant` is repeatable."""

import importlib.util
import json
from pathlib import Path

import pytest

from aitu_ocr.annotation import parse, validate
from aitu_ocr.metrics import agree, compare

LAB = Path(__file__).resolve().parents[1] / "lab" / "vision_check_pilot.py"
spec = importlib.util.spec_from_file_location("vision_check_pilot", LAB)
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)

# Two compases, chords, negras and blancas, a puntillo, grupos of corcheas and semicorcheas, an octava line and a
# nota de adorno.
A = """ann 1
ctx U=treble L=bass key=1#
U: G4,B4,D5:4 dn L: G2:8 up b1
L: D3:8 up b1
U: A4:8 up b2 L: B2,D3:4 dn
U: B4:8 up b2
U: C5:16 up b3 L: G3:2 dn
U: D5:16 up b3
U: E5:16 up b3
U: F5:16 up b3
bar
8va U start
U: G5:2. dn L: C3,E3:4. dn
L: G3:8 up
8va U end
U: D5:8 dn gr
U: C5:4 up L: D3:4 dn
bar
"""

# A grupo in two sub-grupos, a clef change, a grupo across a column of two pentagramas.
B = """ann 1
ctx U=treble L=bass key=2b
U: F5:16 dn b1 L: B2:4 up
U: E5:16 dn b1
U: D5:16 dn b1=2/1
U: C5:16 dn b1=1/2
U: B4:16 dn b1
U: A4:16 dn b1
clef L treble
U: G4:8 up b2 L: D4,F4:8 dn b3
U: B4:8 up b2 L: C4:8 dn b3
U: D5:4. up L: B3:2 dn
U: C5:8 up
bar
"""

CROPS = [("a-crop", A), ("b-crop", B)]


def effect(truth: str, text: str) -> dict:
    c = compare(truth, text)
    wrong = [h for h in c.heads if h.state == "wrong"]
    return {
        "missing": [h for h in c.heads if h.state == "missing"],
        "extra": c.extra_heads,
        "wrong": wrong,
        "fields": {f for h in wrong for f in h.fields},
        "items": [i for i in c.items if i.state != "right"],
    }


def test_both_truths_validate():
    for _, text in CROPS:
        assert not [p for p in validate(parse(text)) if p.level == "error"]


def test_plant_gives_the_asked_count_and_valid_texts():
    cases = pilot.plant_cases(CROPS, per_crop=2)
    assert len(cases) == 4
    assert [c["id"] for c in cases] == ["a-crop__m1", "a-crop__m2", "b-crop__m1", "b-crop__m2"]
    for crop, _ in CROPS:
        kinds = [c["kind"] for c in cases if c["crop"] == crop]
        assert len(set(kinds)) == 2  # two different kinds in one crop
    # the scarce kinds go first: the octava line only in A, the clef change only in B
    assert {"octava-moved", "clef-removed"} <= {c["kind"] for c in cases}


@pytest.mark.parametrize("crop,truth", CROPS)
def test_every_kind_plants_one_error(crop, truth):
    cases = pilot.plant_cases([(crop, truth)], per_crop=len(pilot.KINDS))
    kinds = {c["kind"] for c in cases}
    assert len(kinds) == len(cases) >= 12
    for case in cases:
        text, kind = case["text"], case["kind"]
        ann = parse(text)
        assert not [p for p in validate(ann) if p.level == "error"], kind
        assert not agree(truth, text), kind
        assert case["sentence"]
        e = effect(truth, text)
        notes_only = not e["items"] or {i.kind for i in e["items"]} <= {"number"}
        if kind in ("head-step", "head-third"):
            assert len(e["missing"]) == 1 and len(e["extra"]) == 1, kind
            assert e["fields"] <= {"grupo"} and notes_only, kind
        elif kind == "chord-head-removed":
            assert (
                len(e["missing"]) == 1
                and not e["extra"]
                and e["fields"] <= {"grupo"}
                and notes_only
            )
        elif kind == "chord-head-added":
            assert (
                not e["missing"]
                and len(e["extra"]) == 1
                and e["fields"] <= {"grupo"}
                and notes_only
            )
        elif kind == "column-removed":
            assert e["missing"] and not e["extra"] and e["fields"] <= {"grupo"}
            assert len({h.truth.column for h in e["missing"]}) == 1
        elif kind in ("figure", "puntillo", "grace"):
            field = {"figure": "figure", "puntillo": "puntillos", "grace": "size"}[kind]
            assert not e["missing"] and not e["extra"] and not e["items"], kind
            assert e["fields"] == {field}, kind
            # one unit (or, for a grupo of notas de adorno, one grupo)
            assert len({h.truth.column for h in e["wrong"]}) == 1 or kind == "grace", kind
        elif kind in ("beam-counts", "grupo-cut", "stem-flip", "out-of-grupo"):
            assert not e["missing"] and not e["extra"] and not e["items"], kind
            assert e["wrong"] and e["fields"] == {"grupo"}, kind
        elif kind == "bar-removed":
            assert not e["missing"] and not e["extra"] and not e["wrong"]
            assert [(i.kind, i.state) for i in e["items"]] == [("bar", "missing")]
        elif kind == "octava-moved":
            assert not e["missing"] and not e["extra"] and not e["wrong"]
            assert [(i.kind, i.state) for i in e["items"]] == [("octava", "wrong")]
        elif kind == "clef-removed":
            assert [(i.kind, i.state) for i in e["items"]] == [("clef", "missing")]
            assert e["missing"] and len(e["missing"]) == len(e["extra"]) and not e["fields"]
        else:
            raise AssertionError(f"no check for {kind}")


def test_plant_twice_gives_the_same_plan(tmp_path):
    data = tmp_path / "data"
    (data / "ann").mkdir(parents=True)
    lines = []
    for crop, text in CROPS:
        (data / "ann" / f"{crop}.ann").write_text(text, encoding="utf-8")
        lines.append(json.dumps({"id": crop, "image": f"{crop}.png"}))
    (data / "crops.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    plans = []
    for run in ("one", "two"):
        out = tmp_path / run
        assert (
            pilot.main(["plant", "--dataset", str(data), "--out", str(out), "--per-crop", "3"]) == 0
        )
        plans.append((out / "plan.json").read_text(encoding="utf-8"))
    assert plans[0] == plans[1]
    plan = json.loads(plans[0])
    assert len(plan["cases"]) == 6 and set(plan["truths"]) == {"a-crop", "b-crop"}
