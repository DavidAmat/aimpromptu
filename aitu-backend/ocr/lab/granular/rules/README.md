# lab/granular/rules: the runner of the rule checks (Phase 3B.4, subphase 3B.4.0)

Every hard rule of the user becomes a code check (plan `08-plan-phase-3B.md` section 7.1). A family writes its checks in `lab/granular/fix/<family>/rules.py`; this runner imports every such file that exists and runs it on a set of readings.

## 1. The contract of a `rules.py`

    RULES = {"five-lines-pentagrama": "five parallel staff lines of the línea are a pentagrama of the scene"}   # optional: the rules of this file, so that one with no violation counts 0

    def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
        ...  # one dict per violation: {"rule": "<name>", "detail": "<one line>", optional "box": [x0, y0, x1, y1], "line": <line of the .ann>, any other field}

- **`scene`** = the **crop scene** (`reader.measure.real_inputs(crop, split, root)["crop_scene"]`: the línea scene cut to the crop by `scene/crop.cut_scene`; every coordinate in the crop's pixels, the same as the
  reading's `boxes.json`) **plus the whole línea scene** under `scene["_linea"]` (línea pixels), and `scene["_box"]` (the crop's box in línea pixels), `scene["_shift"]` (`[dx, dy]`: crop pixel + shift = línea pixel),
  `scene["_crop"]` (the crop id). Decision: the crop scene because the reading, its boxes and the measure are per crop; the línea under `_linea` because several rules look beyond the crop (a pentagrama that the
  crop cuts, the five lines of a staff the segmenter missed, a grupo cut by the crop's border, which `cut_scene` drops). A check must not change either: the runner passes the same dicts to every family for that crop (no copy).
- **`reading`** = the text of the `<crop>.ann` of the reading (`aitu_ocr.annotation.parse(reading)` when a check needs the structure).
- **`boxes`** = the reading's `<crop>.boxes.json` (crop pixels) or `None` when the reader wrote none for that crop.
- The runner adds `family`, `rule` (the dict's own, else the family's name), `crop` and `set` to each violation. A check that raises is an **error of its family on that crop** (`errors.txt`, counted), not a stop.
- A truth is never given to a check: a rule is about what the code wrote against a hard rule of the user, not against the annotation.

## 2. Running it

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.rules.run --set gval|gtrain|pdev [--families a,b] [--crops a,b] [--out DIR]
    ... --readings <dir of .ann + .boxes.json> --scenes <scene root> [--split val] --out DIR     # a trial of yours
    ... --rules-module pkg.mod                                                                  # a module that is not in fix/ (repeatable)

`--set X` reads `base4/X/reader/` and `base4/X/scenes/` (the base of 3B.4.0) and writes `base4/X/rules/`: **the count of the base** each family compares with. A family with no `rules.py` is listed as "no rules.py yet"; one
whose `rules.py` does not import (half written) is listed with the import error and skipped, so a broken file of one supervisor never stops the others. Written:

- `violations.jsonl`: one violation a line (`family`, `rule`, `crop`, `set`, `detail`, ...);
- `counts.json` / `counts.md`: per family and rule the violations and the crops that hold one; per family the crops where `check` raised; the crops without a scene or a reading;
- `errors.txt`: the tracebacks.

`base4.posthoc ... --rules` runs the same on the readings of a post hoc trial and prints the counts beside the base's. In Python: `run.run_rules(crops, split, scenes_root, readings_dir, {family: module}, set_name)`.

## 3. Tested
`ocr/tests/test_granular_rules.py` (sample rules inside the test, not in `fix/`): counts equal a direct count on the scene; a rule with no violation counts 0; a crash is an error not a stop; a module with no `check` is refused;
discovery of `fix/<family>/rules.py` (present, missing, broken); the CLI on `--readings --scenes`.
