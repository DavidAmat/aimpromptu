# lab/granular/final5: the final stage of round 2 (3B.4.11), offline

Policy "c + guard" with the subgrupos guard wired in, run on any reader folder with the STORED checker answers of `final4` (no LLM call anywhere here), and the code that chooses at most N crops for a later checker run.
Data: `/mnt/ssd2/aimpromptu/ocr/granular/final5/<set>/<input-name>/` (`<stage>/<crop>.{ann,boxes.json}`, `stages.json`, `measure.{md,json}`, `rules.md`, `rules/`, `choose-<n>.{md,json}`, `budget.{md,json}`, `budget/n<N>/`). Sets: `gval`, `pdev` only (the tuning sets).

    cd aitu-backend && export PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= OMP_NUM_THREADS=4        # CPU, cores 24-29: taskset -c 24-29
    R=/mnt/ssd2/aimpromptu/ocr/granular/scene7
    python -m lab.granular.final5.stages  --set gval --readings $R/gval/reader [--scenes DIR] [--name scene7] [--subgrupos on|off] [--run best-v2|sonnet-v2 --ops add,figure,place,remove]
    python -m lab.granular.final5.measure --set gval --set pdev --name scene7        # per crop: accuracy / intra / notas, critical rows by kind, better / worse; corrections by class
    python -m lab.granular.final5.rules   --set gval --set pdev --name scene7        # lab.granular.rules.run on the reader and the final (rules/reader/violations.jsonl feeds choose.py)
    python -m lab.granular.final5.choose  --set gval --readings $R/gval/reader --n 50 [--max-calls 50] [--rules violations.jsonl]
    python -m lab.granular.final5.budget  --set gval --set pdev --name scene7 [--n 25 --n 50 --n 75] [--max-calls 50]

`stages.py`: a stored answer (`checker/answers/f4-<set>/best-v2` on `checker/inputs/f4-<set>/v2/<crop>/`) holds only when the stored `proposed.ann` equals the new text and the head ids of the box files are equal; otherwise
the crop is stale (no checker; reader -> same-head) and listed in `stages.json`. Stages: reader, nochecker (+ same-head), checker (kinds but `sign`, minus the place guard's refusals), checker+subgrupos, final-off / final-on, final (the switch).
With the guard off and scene-6 the final is byte for byte `final4/<set>/final`. `choose.py`: need = 3 per sure doubt + 4 per critical rule violation (not `rendering-*`) + 1 (+1 under 0.5) per low detector score
(under 0.6, at most 4) + 0.25 log2(heads) only where there is some fact; never the truth. `budget.py` applies the stored answers only to the chosen crops and compares with no checker / all crops / the best N crops / random N.
Tests: `ocr/tests/test_granular_final5*.py`.
`page.py` (3B.4.11, gate G6): `python -m lab.granular.final5.page` writes `runs/g6-final/g4/` (the budget readings `scene7/budget/ncalls<=50/` of gval and pdev, original above the drawing, `CLEF_PLACE` on, the user's G5 crops first, Spanish tags by the step that changed each reading vs G5; its attribution trials, CPU, go to `<set>/scene7/attrib/`); test `ocr/tests/test_granular_final5_page.py`.
