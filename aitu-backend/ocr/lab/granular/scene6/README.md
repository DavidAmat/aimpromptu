# lab/granular/scene6: the chain of the post hoc steps (Phase 3B.4.7, first part)

`chain.apply(scene, img, steps=None) -> (scene, info)`: grupos (`fix.grupos.step`) -> zoom (`fix.zoom.posthoc`, v2) -> adornos (`fix.adornos.chain`) -> place parity (`fix.place.parity`), a switch each (`chain.ON`, `chain.configure`,
`SCENE6_STEPS=grupos,zoom,adornos,parity`, `SCENE6_DEVICE=cpu|cuda` for the zoom detector). The pentagramas step of 3B.4.1 is not a scene-to-scene step: its scene roots (`fix/pentagramas/<set>/scenes`) are the input
(`run --input pent`); the slot in `chain.py` (`PENTAGRAMAS`) stays off. Data and numbers: `/mnt/ssd2/aimpromptu/ocr/granular/scene6/` (`measure.md`; `<set>/` = scene-6 scenes, readings, rules; `<set>-base4-input/` = the chain on base4's scenes; `trials/<set>/<name>/`).

    cd aitu-backend && export PYTHONPATH=ocr OMP_NUM_THREADS=4          # cores 20-27; zoom on the GPU (4 GB) or SCENE6_DEVICE=cpu with CUDA_VISIBLE_DEVICES=
    taskset -c 20-27 .venv/bin/python -m lab.granular.scene6.run --set gval --rules --runs chain-gz=grupos,zoom,adornos,parity chain-zg=zoom,grupos,adornos,parity
    taskset -c 20-27 .venv/bin/python -m lab.granular.scene6.run --set gval --runs alone-zoom=zoom without-zoom=grupos,adornos,parity      # any subset, in the order written
    taskset -c 20-27 .venv/bin/python -m lab.granular.scene6.run --set gval --input pent --rules --runs only= chain-gz=grupos,zoom,adornos,parity     # trials named pent-<name>
    .venv/bin/python -m lab.granular.scene6.summary [--order gz|zg]     # scene6/measure.md and the <set>/ folders (hard links)
    # one trial = base4.posthoc: `python -m lab.granular.base4.posthoc --set gval --step lab.granular.scene6.chain:apply --name x --out DIR` (steps from SCENE6_STEPS or the defaults)

Order: grupos before adornos (a rule of the families); grupos -> zoom and zoom -> grupos give the same numbers on gval, gtrain and pdev, so `gz` is kept. Tests: `ocr/tests/test_granular_scene6.py` (CPU).
