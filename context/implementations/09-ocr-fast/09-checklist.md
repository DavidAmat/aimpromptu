# 09. OCR fast: checklist

The status lookup of [`09-plan.md`](09-plan.md). One box per task; a line under a box when the result changed the plan.

## Phase 1: Measure: the speed bench and the accuracy gate (Opus 5.5)
- [ ] 1.1 The speed bench and the 150-page test PDF
- [ ] 1.2 The profiler (per stage, GPU and CPU, warm and cold)
- [ ] 1.3 The accuracy gate, proved on today's chain
- [ ] 1.4 The baseline (speed bench on GPU and CPU, the 150-page test)
- [ ] 1.5 Astra's review of the profile; Phases 2 and 4 ranked

## Phase 2: Free speed: the same readings, faster (Opus 5.5)
- [ ] 2.1 A long-lived reader worker, pages in flight, CPU decoding helpers
- [ ] 2.2 Ensembles averaged on the GPU; batches across líneas
- [ ] 2.3 No repeated work (staff re-read, JSON round trips)
- [ ] 2.4 Faster CPU decoders
- [ ] 2.5 channels_last, torch.compile, CUDA graphs (only with the same reading)
- [ ] 2.6 Several workers for a whole book, within the heat limit
- [ ] 2.7 Copied to the app; copy tests and backend suite pass

## Phase 3: The work skeleton (Opus 5.5)
- [ ] 3.1 The truth: 15-20 books and the one-work Chopin files
- [ ] 3.2 The signals from the segmenter
- [ ] 3.3 The text OCR compared (PP-OCRv5, Tesseract, docTR; a small vision model for ambiguous crops)
- [ ] 3.4 The splitter
- [ ] 3.5 The skeleton file per PDF
- [ ] 3.6 Measured on held-out books; Astra's review

## Phase 4: Cheaper networks (Opus 5.5)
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
