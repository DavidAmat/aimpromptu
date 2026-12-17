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
- [x] 3.1 The truth: 15-20 books and the one-work Chopin files
  - 16 books (1 553 pages), 349 works, 432 parts, 48 mid-page starts; 10 dev, 6 heldout; readers agreed on every work start (349/349); 217 one-work Chopin files
- [x] 3.2 The signals from the segmenter
  - `src/aitu_backend/skeleton/signals.py`: ~0.02 s a page beyond the segmentation; the segmentation (~0.5 s a page) is the cost of a 400-page book (needs ~8 processes or the reading's shared segmentation)
- [x] 3.3 The text OCR compared (PP-OCRv5, Tesseract, docTR; a small vision model for ambiguous crops)
  - Tesseract on one strip a línea (0.05 s with 4 processes; title 97 %, opus 94 %); Paddle more accurate but 6x slower; docTR bad on strips; no vision model needed so far. App change (apt tesseract + `tesserocr`) left to Phase 5
- [x] 3.4 The splitter
  - the decoder (layout + OCR + numbering) gives the fast skeleton; the LLM reader of 3.11 refines it
- [x] 3.5 The skeleton file per PDF
  - `skel-1` JSON, `python -m aitu_backend.skeleton PDF --out F.json`; every printed field has its evidence; 435 pages in 91 s, 463 pages in 46 s (the goal of a minute is met only in part)
- [x] 3.6 Measured on held-out books; Astra's review
  - target missed: held-out works P 0.793 / R 0.742 (4 books perfect; Beethoven Op. 120 side labels, Schubert numbered titles taken as movements); dev 1.000 was overfit; Astra: side labels, a whole-book decoder, the contents page, a fresh blind test -> 3.7, 3.8
- [x] 3.7 Second round: side labels, a whole-book decoder, the contents page, field fixes
  - decoder: 16-book LOBO works P/R 0.988/0.977 (old logic 0.962/0.934); contents module built but off (small gain, page numbers cost ~25 s a 400-page book)
- [x] 3.8 A fresh blind test of 5 books
  - target not met: works P/R 0.953/0.757 pooled, 0.918/0.901 average; 66 of 72 misses are Schubert's Roman-numeral dances (rule 13); with sets as one work R 0.984; the user decided a set is one work -> 3.9
- [x] 3.9 Sets as one work (rule 16), the decoder retrained, the fixes of 3.8; measured on dev and on the 5 seen books
  - dev LOBO works 0.967/0.973; the 5 seen books 0.892/0.914 (schubert dances 24/24); the decoder plateaus -> 3.10
- [x] 3.10 Trial: one LLM call per book as the structure reader
  - DeepSeek works P/R 0.995/0.998 on 21 books and 0.988/0.988 on the 5 seen books (decoder 0.952/0.962 and 0.892/0.914); 9 books repeated because the first run had used tools; 69 calls
- [x] 3.11 The LLM structure reader in `src/`, with the decoder as the fallback
  - live on 192 pages: 39.5 s the fast skeleton, 427 s DeepSeek, 104/104 works; start and title right 361/416; 28 works flagged for review, only 1 of the 3 wrong starts caught

## Phase 4: Cheaper networks (Opus 5.5)
Skipped by the user (2026-12-14): everything runs on this machine with its GPU, where Phase 2 meets the goal with no loss.
- [ ] 4.1 The fixes measured one by one; expensive re-reads only where needed
- [ ] 4.2 Ensembles: single member or a distilled student; the second grupos scale only where needed
- [ ] 4.3 FP16 and INT8
- [ ] 4.4 ONNX Runtime (TensorRT only if it matches CUDA 13)
- [ ] 4.5 Lower resolution (last)
- [ ] 4.6 The kept trials together; new weights `ocr09`; copied to the app

## Phase 5: The ingestion pipeline (Opus 5.5)
- [x] 5.1 The ingest job: PDF -> skeleton -> one piece per work
  - `src/aitu_backend/pdf_ingest/`; the reading runs beside the skeleton; kill -9 and resume on a real run: same líneas, no duplicate piece
- [x] 5.2 The load test and the default settings
  - at most 8 readers, fewer by the free room: the WHOLE machine stays at 80 % or less (the user's rule of 2026-12-16); not measured with the transcription model loaded -> 7.0
- [x] 5.3 The 150-page test end to end in 5 minutes or less; one 400-page book
  - **target NOT met under the 80 % rule:** 7.1 and 8.1 min with the LLM, about 5.7 min without it (estimate); 435 pages in 27.1 min; the user closed the phase with it
- [x] 5.4 Tests
  - the two works of the drawn book are split with a fake LLM: the splitter by code misses the drawn mid-page start
- [x] 5.5 Tesseract and `tesserocr` in the app image (from Phase 3)
  - the same OCR as on the host (40/40 real strips); the skeleton text tests run in the image (none skipped)
- [x] 5.6 The LLM structure reader in the app: `opencode` in the image, its login, the skeleton refined in the background (from Phase 3)
  - one request per book is enough (18 runs: no invented start, some missed, all flagged for review); it works on the host; in the container it waits for the user's login -> 7.0

## Phase 6: The classical music section in the app (Opus 5.5)
- [x] 6.1 Study of the Public Library
  - it has no composer, opus, key, movements or source PDF, and no route creates public songs: works get their own table (`classical_works`, revision 0011), each on a normal project
- [x] 6.2 The catalog: composer -> genre -> works
  - tried on the 706 works of the Phase 3 skeletons: 9 composers; 70 works (10 %) marked "Check"; a rename of a whole composer or genre added
- [x] 6.3 The page
- [x] 6.4 Tried on trial items; build, lint and browser check pass
  - on separate apps with temporary databases: `check:classical` 58 of 58; the whole backend suite 2011 passed, 19 skipped; the migration on a copy of the real database is clean

## Phase 6b: The section, second round (Opus 5.5)
- [x] 6b.1 One standard for the titles of a folder (code, then the agent)
  - widened by the user to an ontology: each work once, whatever its books (`library/ontology.py`); 744 pieces -> 638 works
- [x] 6b.2 The opening of each work: drawn and played
- [x] 6b.3 The tree further to the left, less indentation
- [x] 6b.4 Trial works with real music in the trial app
  - Chopin's 27 études and 19 nocturnes read; the user reviewed the section and closed the phase (2026-12-16)

## Phase 7: The readings that exist go into the app, documentation and merge (Opus 5.5)
- [x] 7.1 The three books already read, resumed on a copy of the real database (no reading, no GPU)
  - 77 works, the same notes as Phase 5; every piece opens, plays and has its opening
- [x] 7.2 The ontology on the copy; `faults` empty; the Beethoven sonatas counted
  - 38 of 38 sonatas shown; two faults of the ontology and one of the resume route corrected; 7 names by eye
- [x] 7.3 The same on the real library, after a backup
  - 77 new projects (76 works shown); the 82 projects and every file of the user unchanged
- [x] 7.4 HUMAN INTERVENTION: the user looks at the section
  - accepted 2026-12-17, with all of Chopin (207 works)
- [x] 7.5 Documentation; links check
- [x] 7.6 Merge at the user's word
  - merged into `master` 2026-12-17

Pending for later (plan section 10b): all of Chopin (about 2 hours), then the other composers.
