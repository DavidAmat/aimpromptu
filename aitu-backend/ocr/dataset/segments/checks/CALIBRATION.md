# Calibration of cheaper visual checkers (task 1.4 of 08-plan)

Sonnet 5.5 and Haiku 5.5 check the same pages as the Opus 5.5 checkers of `round-a-1` (batches 01 to 10), on the same version of the
segmenter (seg-1). The result says which model can do later visual checks (round-b of Phase 1, and checks of Phase 3).

Differences from `CHECK-RULES.md` (read it first, then apply it with these changes):
- The JSON of each page is the **snapshot** `/mnt/ssd2/aimpromptu/ocr/runs/segment-check-a/json/<pdf_id>/p<NNNN>.json`, not the file in
  `dataset/segments/` (that one is being changed by other agents now). The overlays are the ones of `segment-check-a/overlays/`, as in the rules.
  If you draw your own overlay, draw it from the snapshot JSON, not with `overlay.py` (it reads the changing files).
- The output goes to `checks/round-a-1-<model>/batch-NN.json` with `"checker": "<model>"`.
- Do not read the files of `checks/round-a-1/` (the Opus results): the calibration must be blind.

Compared by the orchestrator per page: línea and compás errors found by both, by one only; counts.
