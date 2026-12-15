# 09 Phase 3: review of the work-skeleton errors (prompt for GPT-6.2 Astra, high)

You are reviewing, read-only, the "work skeleton" of implementation 09 in this repository (branch `feat/ocr-fast`). Do not edit any
file. Answer in at most about 1 200 words, in plain English, with a ranked list.

## The system
A scanned piano PDF (often a collected volume of 50-460 pages, almost never with a text layer) must be split into its works (first and
last (page, línea), where a línea is one system of staves found by our segmenter), with their parts (movements, variations) and the printed
heading of each work. Each work becomes one piece in the app, filed by composer and genre. Target: work-start precision and recall 0.95
or more on held-out books (exact (page, línea)); a 400-page book in under a minute on CPU (8 processes).

Pipeline (code in `aitu-backend/src/aitu_backend/skeleton/`):
- `signals.py`: per línea layout signals from the segmenter: the kind of the last bar of the línea before (final, double, repeat),
  indent, gap above, time signature, key change, number of staves, text boxes found by classical CV above/beside the línea.
- `split.py`: a shortlist of líneas by a layout logistic regression (keeps 99 % of starts on dev), one Tesseract strip per shortlisted
  línea (from the staff of the línea before to the top staff line of this one), side boxes beside the staff; a second logistic regression
  (text words + 30 context features from `context.py`: the open form multi-part/collection, opus, number sequences, Roman sequences,
  variation numbers); a hand-set guard (a multi-part work open + a "quiet" heading -> work logit -8).
- `assemble.py`, `fields.py`, `heading.py`: printed fields (title, opus, number, key...) and group from the OCR lines, with evidence.
- Notes with all numbers: `context/implementations/09-ocr-fast/09-implementation-phase-3.md` (sections 2, 3 = the truth rules, 5 = the
  log). The truth: `aitu-backend/ocr/dataset/skeleton/truth/` (16 books labeled by two independent readers; they agreed on all 349 work
  starts), 10 dev and 6 held-out (`aitu-backend/ocr/dataset/skeleton/books.json`).

## The results
- Dev, leave-one-book-out, real OCR: work P/R 1.000/1.000 (no context: 0.930/0.988). Tuned on dev.
- **Held-out, frozen code: work P 0.793, R 0.742** (93 true works, 18 false splits, 24 missed). Four books perfect (Chopin impromptus,
  Chopin fantasia-berceuse-barcarolle, Mozart concerto 7, Rachmaninoff preludes). Two fail:
  - Beethoven variations (202 pages): 15 false splits, all in Op. 120 (Var. N printed at the LEFT of the first staff, not above it; the
    strip OCR sees only a tempo word; layout says work: first on page or after a final bar, indent, time signature). 2 missed: title
    pages of other variation sets inside the volume, OCR garbled ("ariationen"), "TEMA" at the left, killed by the -8 guard.
  - Schubert Klavierstücke I (153 pages): 22 missed: 11 clean titles "N. Title in Key / D nnn / date" read well by the OCR but taken as
    movements of the work before (movement words Fuge, Andante, Adagio, Fantasie, Marsch + numbered sequences unseen on dev); 11
    Roman-numeral pieces of a set under one numbered item (the truth makes each a work, rule 13, mostly marked uncertain). 3 false splits:
    "Trio" headings after a final bar with a key change.
- One-work Chopin files: 216/217 exactly one work. Fields at found works: title 0.65, opus 0.93, number 0.42 (Tesseract reads "Op." as
  "0p." and "№" as "Nri"/"Ne").
- The full report: `/mnt/ssd2/aimpromptu/ocr/skeleton/runs/heldout/report.md` (every error with page, OCR text and cause); the error
  images in `/mnt/ssd2/aimpromptu/ocr/skeleton/runs/heldout/errors/`.

## Questions
1. Rank the fixes by expected gain on books like these, with the reason: for example reading the label at the left of the staff (side
   box) as first-class evidence; a sequence/structured model over the whole book (HMM or CRF over líneas, or a small grammar: work ->
   parts, with numbering continuity) instead of two independent regressions plus a hand guard; using the printed table of contents
   (many volumes have one: work titles with page numbers) and the printed page numbers as a cross-check; a better OCR for the shortlisted
   strips only (PP-OCRv5 mobile was more accurate in our test, 6x slower); a vision model on the ~5 % most uncertain starts.
2. We overfit: dev went to 1.000 by hand rules. How should the next round be measured honestly? (The 6 held-out books are now seen.
   Labeling 4-6 new books with two readers costs about 1-2 hours of model time.)
3. Is rule 13 of the truth (each Roman-numeral piece of a numbered set is a work) the right target for an app that files one piece per
   work by composer and genre, or should such sets be one work with parts? Same question for movements: the app gets one piece per work,
   and parts only as markers inside it.
4. Anything in the code or the approach that looks wrong to you.
