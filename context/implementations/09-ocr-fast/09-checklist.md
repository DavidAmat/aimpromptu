# 09. OCR fast: checklist

The status lookup of [`09-plan.md`](09-plan.md). One box per task; a line under a box when the result changed the plan.

## Phase 1: Measure: the speed bench and the accuracy gate (Opus 5.5)
- [x] 1.1 The speed bench and the 150-page test PDF
  - 40 pages (218 líneas, 30 PDFs, 9 composers); the 150-page test is Schubert `Klavierstucke_i.pdf` (153 pages); "Op. 2" is Chopin's Op. 2 variations
- [x] 1.2 The profiler (per stage, GPU and CPU, warm and cold)
- [x] 1.3 The accuracy gate, proved on today's chain
  - gval 20, gtrain 140, pdev 22 and every crop byte-equal; found: the 4 GB GPU cap of the reader crashes two big Debussy líneas (the gate retries at 3x)
- [x] 1.4 The baseline (speed bench on GPU and CPU, the 150-page test)
  - GPU 20.25 s a page warm, 21.2 cold, the 150-page test 49.3 min; CPU 167 s a page; GPU idle 95 %, `grupos.decode` 37 % of a GPU page; noise floor of the reading measured (182 -> 195 critical from a 0.1 % scale change)
- [x] 1.5 Astra's review of the profile; Phases 2 and 4 ranked
  - Phase 2 reordered (workers + compiled grupos decoder first, the 4 GB GPU cap fixed); Phase 4 starts with selective zoom; `09-astra-consultation-2.md`

## Phase 2: Free speed: the same readings, faster (Opus 5.5)
- [x] 2.1 A long-lived reader worker, pages in flight, CPU decoding helpers
  - a pool of full chains, not CPU helpers (CPU-bound): 8 workers x 1 thread 3.90 s a page, byte-equal; the Grupos lock and empty cache needed for 8 workers
- [x] 2.2 Ensembles averaged on the GPU; batches across líneas
  - the mean on the GPU is byte-equal (D2H 3x less); batches across líneas not done (GPU ~90 % idle)
- [x] 2.3 No repeated work (staff re-read, JSON round trips)
  - small: ~3 % (one staff re-read in 218 líneas; scene7 native read once per tile); JSON round trips left (0.2 %)
- [x] 2.4 Faster CPU decoders
  - `grupos.decode` 2.76x (numba, byte-equal; 70 % of it was `grupos.find_grupo`, now a compiled copy in `det/grupos/fast.py`); ledgers, peaks, `_sets_in`, `line_thickness` compiled; Op. 2 p9-11 82.6 -> 40.6 s
- [x] 2.5 channels_last, torch.compile, CUDA graphs (only with the same reading)
  - measured, not done: the CPU is the limit (2 GPU slots changed nothing); one width per línea; at most ~0.2 s a page
- [x] 2.6 Several workers for a whole book, within the heat limit
  - 8 workers x 1 thread on cores 16-31: the 150-page test in 4.98 min (1.95 s a page), 865/865 equal; N > 8 blocked by the 95 C guard
- [x] 2.7 Copied to the app; copy tests and backend suite pass
  - the pool moved to `src/aitu_backend/pdf_piece/pool.py`; the app reads Op. 2 p9-11 in 20 s (was 92 s), 12/12 equal; suite 1762 passed

## Phase 3: The work skeleton (Opus 5.5)
- [ ] 3.1 The truth: 15-20 books and the one-work Chopin files
- [ ] 3.2 The signals from the segmenter
- [ ] 3.3 The text OCR compared (PP-OCRv5, Tesseract, docTR; a small vision model for ambiguous crops)
- [ ] 3.4 The splitter
- [ ] 3.5 The skeleton file per PDF
- [ ] 3.6 Measured on held-out books; Astra's review

## Phase 4: Cheaper networks (Opus 5.5)
Skipped by the user (2026-12-14): everything runs on this machine with its GPU, where Phase 2 meets the goal with no loss.
- [ ] 4.1 The fixes measured one by one; expensive re-reads only where needed
- [ ] 4.2 Ensembles: single member or a distilled student; the second grupos scale only where needed
- [ ] 4.3 FP16 and INT8
- [ ] 4.4 ONNX Runtime (TensorRT only if it matches CUDA 13)
- [ ] 4.5 Lower resolution (last)
- [ ] 4.6 The kept trials together; new weights `ocr09`; copied to the app

## Phase 5: The ingestion pipeline (Opus 5.5)
- [ ] 5.1 The ingest job: PDF -> skeleton -> one piece per work
- [ ] 5.2 The load test and the default settings
- [ ] 5.3 The 150-page test end to end in 5 minutes or less; one 400-page book
- [ ] 5.4 Tests

## Phase 6: The classical music section in the app (Opus 5.5)
- [ ] 6.1 Study of the Public Library
- [ ] 6.2 The catalog: composer -> genre -> works
- [ ] 6.3 The page
- [ ] 6.4 Tried on trial items; build, lint and browser check pass

## Phase 7: The first ingestion, documentation and merge (Opus 5.5)
- [ ] 7.1 The first set of PDFs (the user chooses)
- [ ] 7.2 The ingestion runs
- [ ] 7.3 A gallery checked zoomed
- [ ] 7.4 HUMAN INTERVENTION: the user looks at the section
- [ ] 7.5 Documentation; links check
- [ ] 7.6 Merge at the user's word
