# lab/granular/final4: the final run of Phase 3B.4.7 (gval and pdev)

scene-6 readings -> the LLM checker (best-v2, Sonnet 5.5) -> the place guard -> the same-head fix, measured stage by stage; every rule check on the final readings; the G5 pages. Data: `/mnt/ssd2/aimpromptu/ocr/granular/final4/`
(`<set>/{reader,checker,checker+guard,final}/<crop>.ann` + `.boxes.json`, `<set>/stages.json`, `<set>/measure.{md,json}`, `<set>/rules/`, `measure.md`, `rules.md`, `logs/`). Sets: `gval` (190 crops), `pdev` (133).

    cd aitu-backend && export PYTHONPATH=ocr:src OMP_NUM_THREADS=4 CUDA_VISIBLE_DEVICES=     # CPU, cores 20-27: taskset -c 20-27
    python -m lab.granular.final4.inputs --set gval --readings --inputs      # scene6/<set>/reader -> final4/<set>/reader; the checker's inputs checker/inputs/f4-<set>/v2/ (OCR of gval: granular/ocr; of pdev: base4/pdev/ocr)
    # the checker: checker.run --set f4-<set> --model sonnet --variant v2 --jobs 3; checker.verify --set f4-<set> --run sonnet-v2; checker.doubt_ask --set f4-<set>;
    #              checker.combine --set f4-<set> --runs sonnetver-v2 sonnetdoubt-v2:-add --out best-v2     (a call with an answer file is never asked again)
    python -m lab.granular.final4.stages --set gval                           # checker, checker+guard, final (same-head last); stages.json: each correction's effect alone (fix / break / none), the guard's refusals
    python -m lab.granular.final4.measure                                     # final4/<set>/measure.{md,json}, final4/measure.md (stages, bench of pdev, corrections, calls)
    python -m lab.granular.final4.rules                                       # final4/<set>/rules/, final4/rules.md (every family's rules.py on the final readings, scene-6 scenes)
    python -m lab.granular.final4.page --final --crops                        # runs/g5-final/g4/ and runs/g5-crops/g4/ (port 8104)

`stages.py`: a crop whose text changed gets a new `boxes.json` from `checker.boxmap` on the OCR of its set (the rule checks and the drawing need it); an unchanged crop keeps the reader's. `tags.py`: the chips and filters of G5
(`full/g4.py --tags`). Tests: `ocr/tests/test_granular_final4*.py`.
