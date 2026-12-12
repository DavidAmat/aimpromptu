# lab/granular/base4: the shared base of Phase 3B.4 (subphase 3B.4.0)

The base every family of 3B.4.1 to 3B.4.6 measures its change against: the scenes (`scene-5`: scene-4 + the ledger rule of 3B.3.5), the readings (the reader of 3B.3.2 only, **no LLM checker**) and the measures of three tuning sets. Code: this
folder; data: `/mnt/ssd2/aimpromptu/ocr/granular/base4/` (written once by 3B.4.0; do not write into it, put your trials in `/mnt/ssd2/aimpromptu/ocr/granular/fix/<family>/`).

## 1. The sets and the paths (`B` = `/mnt/ssd2/aimpromptu/ocr/granular/base4`)

| set | crops | what | scenes (a scene root: `index-<split>.json`, `lineas-<split>/<línea>.json` + `.png`, `crops-<split>/`) | readings |
|---|---|---|---|---|
| `gval` | 190 (169 líneas) | granular val (the detectors never saw it; the tuning set of 3B.3) | `B/gval/scenes` (split `val`) | `B/gval/reader/<crop>.ann` + `.boxes.json` |
| `gtrain` | 642 (473 líneas) | granular train (the detectors saw it: examples, and a number marked "train") | `B/gtrain/scenes` (split `train`) | `B/gtrain/reader/` |
| `pdev` | 133 (112 líneas) | pasajes dev (`dataset/samples/splits-3.1.csv`: 154, 150 have a truth, minus the 17 that are granular test crops); what the bench measures on `dev` | `B/pdev/scenes` (split `pdev`) | `B/pdev/reader/` |

Also: `B/pdev/seen-pages.csv` (crop, `seen` yes / no, granular split of its page group, pdf, page, whether the crop has tiles), `B/pdev/gtest-crops.txt` (the 17 left out; ids only), `B/pdev/ocr/<crop>.json` (the OCR of today on pdev, for the checker's patches later), `B/measure.md` and
`measure.json` (the base's numbers), `B/<set>/measure.{md,json}`, `B/<set>/rules/` (the rule counts of the base), `B/logs/`.
Sets in code: `lab.granular.base4` (`crops_of`, `scenes_dir`, `reader_dir`, `SETS`, `SCENE_SPLIT`) over `full/sets.py` (`crops_of("gtrain"|"pdev")`, `TUNING_SETS`). `SETS` of `full/sets.py` (gval, gtest, pval) are unchanged.
**pdev seen / unseen:** a pdev crop is `seen` when its page group is in granular train (108 crops); `unseen` otherwise (25, all on pages of granular val). The 17 pasajes dev crops that are granular test crops are **not in pdev**:
`full.sets.crops_of("pdev")` leaves them out (`full.sets.gtest_in_pdev()` / `base4.seen.gtest_crops()` list them), and their scenes, readings and OCR were deleted from `B/pdev/`. Do not rebuild them.

## 2. The base's numbers (reader only; `B/measure.md`)
See `B/measure.md`; gval = 0.8684 / 0.9900 / 0.9848, 58 critical (the 3B.3.5 `scene-5` number: equal); gtrain 0.7617 / 0.9769 / 0.9643, 573 critical; pdev per crop (133) 0.7594 / 0.9757 / 0.9521, 176 critical
(seen 0.7407 / 0.9744 / 0.9472, unseen 0.8400 / 0.9816 / 0.9760); pdev bench (one row a sample, 554 samples) 0.6733 / 0.9673 / 0.9428. The measure is `aitu_ocr.metrics.aggregate` over one row a crop (accuracy / accuracy intra-muestra /
accuracy notas, critical differences only); on pdev also the bench's (`lab.bench --split dev --splits splits-3.1.csv`, one row a sample): `base4.measure.bench_numbers` gives the same sums without the drawings (checked equal to the real
`lab.bench` on the first 150-crop version; the real `lab.bench` on `dev` would count the 17 left-out crops as empty readings, so use `bench_numbers`).

## 3. Commands (from `aitu-backend`; `export PYTHONPATH=ocr OMP_NUM_THREADS=3`; `taskset -c <your cores>`; tests and CPU jobs with `CUDA_VISIBLE_DEVICES=`)

    python -m lab.granular.base4.measure --set pdev                       # measure the base readings again (prints the table); --readings DIR for another folder, --out DIR to write measure.{md,json}
    python -m lab.granular.base4.read --set gval --scenes <scene root> --out <dir>      # the reader on any scene root of that set (15 ms a crop)
    python -m lab.granular.rules.run --set pdev                            # the rule checks of every fix/<family>/rules.py on the base (rules/README.md)
    python -m lab.granular.base4.seen                                      # rewrite seen-pages.csv
    python -m lab.granular.base4.scene_pdev [--resume]                     # (done) the pdev scenes: GPU, 269 s, scene-5; same flags as scene/run.py; it takes `crops_of("pdev")`, the 133
    python -m lab.granular.base4.ocr_pdev                                  # (done) the OCR of today on pdev -> B/pdev/ocr/ (CPU, 25 s; refuses to run again: `run_ocr --split dev` would bring the 17 left-out crops back)
    python -m lab.granular.base4.measure --base                            # (done) rewrite B/measure.{md,json} and B/<set>/measure.*

## 4. Measuring a post hoc step in one command
A post hoc step is `scene JSON in -> scene JSON out`: `step(scene: dict, img: numpy.ndarray) -> scene` (or `(scene, info)`), `img` = the línea's grey image (24 px per staff space), as `scene/ledger_posthoc.apply_to_scene`.

    python -m lab.granular.base4.posthoc --set gval --step lab.granular.fix.<family>.<module>:<function> --name <label> --out /mnt/ssd2/aimpromptu/ocr/granular/fix/<family>/<label> [--lineas a,b] [--rules]

It applies the step to every línea scene of `B/<set>/scenes`, writes the scene root of the result to `<out>/scenes/` (línea JSON + the same PNG, crop scenes cut again), reads it with the reader (`<out>/reader/`), measures it, and prints/writes
`<out>/measure.md|json`: the base and the new numbers, the delta, the crops better / worse (by critical differences), the critical by group, for pdev the seen / unseen / bench numbers, and with `--rules` the rule violations before and after.
A step that only changes some líneas: `--lineas` (the others are copied). A scene root you wrote yourself (a step before the scene: `staffs in -> staffs out`, or a scene built from tiles): `--scenes <root>` instead of `--step`; the root needs
`index-<split>.json` and `lineas-<split>/` (`split` = val / train / pdev). Python: `base4.posthoc.run(set_name, name, out, step=fn)`. It refuses an `--out` inside the base, the shared scene root or `full/`. About 15 s on pdev, 15 to 40 s on gval,
a few minutes on gtrain (the step itself is the cost).
`posthoc` with the identity step gives the base's readings byte for byte (tested), so a difference is the step's.

## 5. Things to know
- The base is the reader without the LLM checker: the checker's gain (+0.02 to +0.05) is not in it. The number to beat on pasajes val (0.8964 / 0.9878 / 0.9828) is not comparable with pdev (other crops; per sample and per crop numbers differ).
- Writes: only `lab/granular/base4/`, `rules/`, `scene/crop.py` (`EXTRA_SPLITS` has `pdev`), `full/sets.py` (`TUNING_SETS`, `crops_of("gtrain"|"pdev")`) and `ocr/tests/test_granular_{rules,base4}*.py`.
- `scene/run.py` sends the extra splits through the write-once guard, which has no `pdev`: `scene_pdev.py` registers `pdev` as a free set in the guard's table before calling it (no edit of `scene/` or `full/once.py`). A supervisor who runs
  `scene.run --split pdev` himself must do the same, or use `scene_pdev`.
