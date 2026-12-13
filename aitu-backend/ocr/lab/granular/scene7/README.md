# lab/granular/scene7: the chain of round 2 (Phase 3B.4.11)

`chain.apply(scene, img, steps=None) -> (scene, info)`: scene-6 scene -> subgrupos (`fix.subgrupos.step`, 3B.4.8) -> adorno zoom (`fix.adornos.zoom`, 3B.4.9, GPU) -> heads (`fix.heads.step`, 3B.4.10) -> ornament (`fix.ornament.step`, 3B.4.10),
a switch each (`chain.ON`, `chain.configure`, `SCENE7_STEPS=subgrupos,adornozoom,heads,ornament`; `SCENE7_STEPS=` = none, `SCENE7_DEVICE=cpu|cuda` for the adorno detector). With no step the output is scene-6's scene byte for byte.
Input: scene-6's scenes (`/mnt/ssd2/aimpromptu/ocr/granular/scene6/<set>/scenes`, made with `scene6.run --input pent`); base of the measure: scene-6's readings. Reader only, no LLM checker.
Output `/mnt/ssd2/aimpromptu/ocr/granular/scene7/`: `<set>/` (the trial `final`: `scenes/`, `reader/` = `.ann` + `.boxes.json`, `rules/`, `measure.md|json`, `timing.json`), `trials/<set>/<name>/` (any other trial),
`scene6-rules/<set>/` (the same rule checks on scene-6 itself, for the table), `measure.md` (the summary).

    cd aitu-backend && export PYTHONPATH=ocr OMP_NUM_THREADS=4          # cores 18-23; the adorno zoom on the GPU (a few GB) or --device cpu with CUDA_VISIBLE_DEVICES=
    taskset -c 18-21 .venv/bin/python -m lab.granular.scene7.run --set gval --rules --scene6-rules --runs final=subgrupos,adornozoom,heads,ornament
    taskset -c 18-21 .venv/bin/python -m lab.granular.scene7.run --set gval --runs identity= --identity identity --device cpu    # all off = scene-6, byte for byte (scenes, .ann, .boxes.json)
    taskset -c 18-21 .venv/bin/python -m lab.granular.scene7.run --set gval --runs heads-first=heads,ornament,subgrupos,adornozoom       # any subset, in the order written
    .venv/bin/python -m lab.granular.scene7.summary                      # scene7/measure.md

The rule checks run with `aitu_ocr.drawing.CLEF_PLACE` on (the spacing rendering rules). The measure of each trial is `fix.heads.run6.run` (scene-6 against the new readings). Tests: `ocr/tests/test_granular_scene7.py` (CPU).
