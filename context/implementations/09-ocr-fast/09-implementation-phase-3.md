# 09 Phase 3: notes (the work skeleton)

Only AI agents read this file. Orchestrator: Opus 5.5, started 2026-12-14. Plan section 6.

## 1. State at the start (2026-12-14)

- Branch `feat/ocr-fast`, HEAD 4d77a903. Phase 1 done (the page set), Phase 2 done; Phase 4 skipped.
- The aimpromptu app is not running (the running `backend-dev` / `frontend-dev` containers belong to another project, `glasic-dev`).
  Look again before any edit in `aitu-backend/src/`.
- GPU: 435 MiB used (ComfyUI of another project, idle). No text OCR installed; `tesseract` is not on the machine and there is no sudo.
- CPU package 43 C at rest.

## 2. The skeleton file (the shape, written once; Phase 5 and 6 read it)

One JSON per PDF. Coordinates in PDF points of the page as displayed (origin top left), as the segmenter; pages from 1; `linea` is the
segmenter's `Linea.index` (from 1, top to bottom) of `segment_page(pdf, page)`.

```json
{
  "version": "skel-1",
  "pdf": "Chopin/archive/chopin_op2_variations.pdf",
  "pdf_id": "chopin__archive__chopin_op2_variations",
  "sha1": "…",
  "pages": 24,
  "page_kinds": {"1": "title", "2": "music"},
  "works": [
    {
      "index": 1,
      "start": {"page": 3, "linea": 1},
      "end": {"page": 9, "linea": 6},
      "printed": {"title": "NOCTURNE", "subtitle": null, "opus": "Op. 9", "number": "No. 2", "key": null,
                  "composer": "F. CHOPIN", "other": []},
      "group": null,
      "evidence": [{"field": "opus", "page": 3, "box": [x0, y0, x1, y1], "text": "Op. 9 No. 2", "source": "ocr", "conf": 0.97}],
      "signals": ["heading_above", "final_bar_before", "gap_above"],
      "confidence": 0.93,
      "review": false,
      "parts": [{"index": 1, "start": {"page": 5, "linea": 3}, "kind": "movement", "heading": "II. Adagio",
                 "evidence": [...]}],
      "derived": {"composer": "Chopin", "composer_source": "folder", "genre": "Nocturnes", "genre_source": "title"}
    }
  ],
  "file_hint": {"stem": "nocturne_op9_no2", "genre": "nocturne", "opus": "9", "number": "2"},
  "timing_s": {"segment": 0.0, "signals": 0.0, "ocr": 0.0, "split": 0.0, "total": 0.0}
}
```

- `printed`: only text that is printed in the PDF (verbatim, case kept, line breaks as " / "); a field not printed is null.
  `group`: the printed heading of the collection the work belongs to (for example "Kinderszenen Op. 15"), or null.
- `evidence`: one entry per printed field saved: page, box, text, source (`ocr`, `text-layer`) and confidence. A field without evidence is
  not saved.
- `derived`: never printed; each value with its source (`filename`, `folder`, `title`). The file name hint lives in `file_hint` and in
  `derived`, never in `printed`.
- `page_kinds`: `music`, `title` (cover or title page), `text` (preface, notes), `contents`, `blank`. Pages that are not `music` belong to
  no work's span.
- `review`: true when the splitter is unsure (confidence under its threshold) or a printed field disagrees with the file name.

## 3. The truth (3.1): rules every labeler applies

**A work** is a piece that is played on its own and is printed with its own heading: a standalone titled piece, a numbered piece of an
opus ("Op. 6 No. 1", "No. 3"), a sonata, a concerto, a set of variations, a fantasy. A numbered or titled piece inside a collection or a
cycle (Mazurkas Op. 6, Kinderszenen, Préludes Op. 28, Moments musicaux) is a **work**, with `group` = the collection heading printed at
the start of the collection.

**A part** (a child of its work) is a movement of a sonata, concerto, sonatina, suite or partita, or a variation of a set, or the theme
and the finale of a set of variations: a section headed only by a tempo word, a Roman numeral, "Var. N", "Thema", "Finale", or a movement
title inside a multi-movement work.

**A work's start** is the first línea of its music, `(page, linea)`. Its **heading** is all the text printed in the space above that
línea that belongs to the work (title, subtitle, opus, number, key, dedication, composer name), transcribed verbatim (case and accents
kept, lines joined with " / "). Not heading: the tempo word and the metronome mark at the first staff, running heads, page numbers,
publisher lines, plate numbers, fingering. Write the tempo word apart (`tempo`), it helps the splitter.

**A work's end** is the last línea before the next work starts or before the last music page ends.

**Page kinds**: every page gets one of `music`, `title`, `text`, `contents`, `blank`.

**Added after the pilot (2026-12-14), decided by the orchestrator:**
1. A piece number printed at the left of the first staff (not above it) is heading: its last line, and `printed.number`. For a start
   in the middle of a page, look with `crop --above L --with-line`.
2. `group` is the collection heading printed at the start of the collection, lines joined with " / " in reading order (for example
   "PRÉLUDES / Op. 28"). Every work of that collection carries the same `group` string, also the works with no group text above them.
   A standalone work between collections has `group` null.
3. Poem verses printed above a piece are not heading; the poem title and its author go to `printed.other`. Two columns: left, then right.
4. Page kinds: a facsimile, a portrait or a picture is `text`; a page of incipits (short staffs that list the works) is `contents`
   (its líneas belong to no work); a series or volume title page is `title` (its text is no work's heading).
5. Dedication and editor lines ("A son ami …", "Edited and fingered by …") go to `printed.other` and into `heading`.
6. The composer name and the tempo word can sit between the top of the red line and the staff: read the crop, not the sheet.
7. `printed.opus` is only the opus ("Op. 23"); `printed.number` is the number that goes with it ("№ 1"). A running number of the
   volume printed beside the staff goes to `printed.other` when the heading has its own number, else to `printed.number`.
8. Parts are only movements, variations, the theme and the finale of variations. A Trio, a Coda, an Introduction or a tempo change
   inside a piece is NOT a part (not labeled).
9. `group` is the collection title, subtitle and opus lines (for example "Vier Impromptus / Komponiert 1827 / Opus 90 · D 899"); a
   "Heft 1" line is heading, not group. A title printed only on the cover or in the contents is not a group (null).
10. A cover that also lists the works is `title`.
11. The closing fugue of a set of variations is kind `finale`. A part's heading keeps its tempo word ("Var. I / L'istesso tempo").
    Footnote marks are kept as printed.
12. A section headed only by a tempo word is not a part (fantasies, rondos), with one exception: the last section of a set of
    variations that comes after the last numbered variation is its `finale`. A printed "Fuge"/"Fuga" inside a work is a part.
13. A section title above the first piece of a collection ("A. DIE ERSTEN STÜCKE") is the `group` of every work of that section.
    Numbered pieces that the print numbers apart (Trois Écossaises Op. 72 No. 3, 4, 5) are separate works with a shared group.
    The same for a numbered item of a volume made of Roman-numeral pieces (Drei Klavierstücke D 459 A I-III): each piece is a work,
    `group` = "Drei Klavierstücke / D 459 A". A second version printed with its own heading ("II. / Zweite Fassung") is its own work.
14. Everything printed above the first staff that is not the tempo word or the metronome mark is heading, dates included
    ("September 1815"), in `printed.other` when no other field fits.
15. A catalogue number (D, K./KV/Köchel-Verz., BWV, WoO, Hob., S., B.) goes to `printed.opus` when the heading has no opus; with both,
    `opus` holds the opus and the catalogue number goes to `printed.other`.
16. **(The user, 2026-12-15; replaces the Roman-numeral part of rules 2 and 13.)** A set of pieces that the print numbers ONLY with
    Roman numerals under one set heading (Schubert "Sechsunddreißig Walzer / D 365" I-XXXVI, "Drei Klavierstücke / D 459 A" I-III,
    Beethoven "Eleven New Bagatelles Op. 119" I-XI, Liszt "Consolations" I-VI, "Liebesträume" Notturno I-III) is ONE work, starting at
    its first piece; each piece is a part of kind `piece` (heading: its numeral and title). Section words inside the set ("Walzer",
    "Ländler") are part headings. A piece with its own Arabic number or its own No./opus/catalogue number (Préludes Op. 28 No. 4,
    Moments musicaux 1-6, Impromptus Op. 90 No. 1-4, Rachmaninoff Op. 23 № 1, Papillons 1-12, Écossaises Op. 72 No. 3) stays a work with
    its `group`. A sonata "SONATA XIV." is not a set piece (no set heading).
    A piece of a set stays in the set also when it prints its own catalogue number (Schubert "Zwei Ländler" D 366/6, D 146/2); the
    number stays in its part heading.

**Truth file** `aitu-backend/ocr/dataset/skeleton/truth/<pdf_id>.json` (in git, small):

```json
{"pdf": "Schubert/Klavierstucke_i.pdf", "pdf_id": "schubert__klavierstucke_i", "pages": 153, "split": "dev|heldout",
 "page_kinds": {"1": "title", "2": "contents"},
 "works": [{"start": {"page": 3, "linea": 1}, "end": {"page": 9, "linea": 6}, "heading": "…", "tempo": "Allegro",
            "printed": {"title": null, "subtitle": null, "opus": null, "number": null, "key": null, "composer": null, "other": []},
            "group": null, "parts": [{"start": {"page": 5, "linea": 3}, "kind": "movement", "heading": "II. Adagio"}],
            "uncertain": false, "note": ""}],
 "labelers": ["readerA", "readerB", "judge"]}
```

Labeling: two independent readers (Sonnet 5.5) per book from contact sheets (pages with the línea numbers drawn) and high-resolution
crops of the space above a línea; a code diff of the two; a judge (Sonnet 5.5) on each disagreement with the crops. Then the truth checker
(code): spans do not overlap, every music línea of the book is in exactly one work, starts are in order, every `(page, linea)` exists in
the segmentation, and `printed` fields are substrings of `heading`.

**Split**: whole books are `dev` (to build the splitter) or `heldout` (only for 3.6). The splitter never reads a held-out book before 3.6.

**The one-work Chopin files** (a file name that names one work, for example `nocturne_op9_no2.pdf`): free truth for "no false split"
(the whole file is one work) and for the title match on page 1.

## 4. Layout

| What | Where |
|---|---|
| Lab code of this phase (truth tools, OCR comparison, evaluation) | `aitu-backend/ocr/lab/skeleton/` |
| Run-time code (signals, text reader, splitter, skeleton file) | `aitu-backend/src/aitu_backend/skeleton/` |
| Lab tests | `aitu-backend/ocr/tests/test_skeleton_<name>.py`; run-time tests `aitu-backend/tests/test_skeleton_<name>.py` |
| Truth (in git) | `aitu-backend/ocr/dataset/skeleton/truth/<pdf_id>.json`, the book list `aitu-backend/ocr/dataset/skeleton/books.json` |
| Data and outputs (not in git) | `/mnt/ssd2/aimpromptu/ocr/skeleton/<task>/` (segments, sheets, labels, ocr, runs) |
| Text OCR environments (not the app's venv) | `/mnt/ssd2/aimpromptu/ocr/skeleton/envs/<name>/` |
| How to run Python | `cd aitu-backend && OMP_NUM_THREADS=4 PYTHONPATH=ocr:src taskset -c <cores> .venv/bin/python -m lab.skeleton.<module>` |

Cores: 16-31 only; stop a run above 95 C (`sensors`).

## 5. Tasks

- 2026-12-14: wave 1 started in parallel: 3.1 tools and book choice (Sonnet, cores 16-23), 3.2 signals (Sonnet, cores 28-31), 3.3 text OCR
  environments and harness (Sonnet, cores 24-27, CPU only).

### 3.1 The truth (tools by Sonnet; checked by the orchestrator: `truth.py check --all` 0 errors on both pilots, 234 PDFs cached)
- `lab/skeleton/books.py` (`choose|show|segment|stats`), `sheets.py` (`sheet|crop`), `truth.py` (`check|diff|merge`); tests
  `test_skeleton_truth.py`, `test_skeleton_books.py`: 39 passed.
- **16 books, 1 553 pages** (dev 964, heldout 589; `books.json`): Beethoven variations (heldout), Brahms works_1, Chopin archive preludes /
  minor_works / variations (dev) and impromptus / fantasia-berceuse-barcarolle (heldout), Liszt consolations_liebestraum / dances_for_piano_i,
  Mozart klavierstucke (dev) and piano_concerto_no7 (heldout), Rachmaninoff preludes (heldout) and piano_concerto_no2 (dev), Schubert
  Klavierstucke_i (heldout) and impromptus_moments_musicals (dev), Schumman piano_works_1 (dev). Debussy full_works (463 pages) is the
  timing-only book (over the 350-page cap). `chopin_onework.json`: 217 one-work files, 1 328 pages.
- Segmentation cache: 3 344 pages (3 259 ok, 85 no staffs), median 0.52 s a page in one process, 220 s wall with 8 processes, 91 C max.
  **For the 400-page target:** segmentation alone is ~210 s in one process; it needs ~8 processes (or it is the reading's segmentation,
  shared with Phase 5).
- Sheets: 3x2 pages, 1568x1396 px (big titles readable, fine print needs crops); 264 sheets for the 16 books.
- Pilots (reader "pilot", now counted as reader A): Liszt consolations_liebestraum (9 works, no mid-page start), Chopin preludes (26 works,
  mid-page at (16,4), (45,4)); ~7-11 s of model time a sheet. Rule cases found -> section 3 "Added after the pilot".
- Labeling: `/mnt/ssd2/aimpromptu/ocr/skeleton/labels/{A,B}/<pdf_id>.json`, brief `labels/READER-BRIEF.md`. Bundles (A and B the same):
  1 beethoven variations + chopin impromptus + fantasia; 2 brahms + mozart concerto 7 + rachmaninoff concerto 2; 3 mozart klavierstucke +
  chopin minor_works + variations; 4 rachmaninoff preludes + schubert impromptus + liszt dances; 5 schubert Klavierstucke_i (B also the two
  pilot books); 6 schumann piano_works_1. A1-A4 started.
- Reader A done: bundle 4 (rachmaninoff preludes 24 works; schubert impromptus 14 works 11 parts, 3 mid-page starts; liszt dances 5
  works), bundle 1 (beethoven variations 21 works 268 parts, mid-línea variation starts at a double bar; chopin impromptus 4; fantasia 3).
  Their rule cases -> section 3 rules 7-10. A5 (Schubert Klavierstucke_i), B1 and B4 started.

### 3.2 The signals (Sonnet; checked by the orchestrator: 5 tests pass)
- `src/aitu_backend/skeleton/signals.py`: `page_signals(pdf, page, seg=None, …)`, `book_signals(pdf, pages, workers, seg_dir)`; dataclasses
  `TextBox`, `LineaSignal`, `PageSignals`, `BookSignals`; CLI with `--debug` overlays (`/mnt/ssd2/aimpromptu/ocr/skeleton/signals/debug*/`).
- Per línea: `prev_bar` (segmenter kind), `prev_open`, `prev_width_ratio`/`prev_short`, `gap_ss`, `gap_rel` (against the book's typical
  gap), `indent_ss`/`indent_book_ss`, `n_staffs`/`staffs_changed`, `key`/`key_changed`, `time_sig`, `pages_between`, `text` boxes with
  `region` (gap, ink, side, below, page), `h_ss`, `align`, `base`, `near_ss`, `recurring`.
- Cost 0.016-0.020 s a page beyond the segmentation (~8 s for 400 pages); segmentation 0.33-0.60 s a page is the limit (4-8 workers).
- Seen at work starts: Schubert prev_bar final, indent ~+9 ss, time signature, key change; Rachmaninoff prev_bar final, indent ~6;
  `gap_rel` 1.3-2 (not clear on Beethoven's dense pages). `time_sig` missing at some real starts (Rachmaninoff p10).
- Known faults: junk boxes on ornate title pages; tempo/dynamics as ink-region boxes; text <0.35 ss from the staff dropped; 5 real
  ~2 ss top-margin boxes on Beethoven sonatas marked recurring (p30, 35, 40, 66, 75); detection image only ~11 px a staff space (the OCR
  re-renders each box). Thresholds set by eye; the cached-segment path (`seg_dir`) not tested on the real cache yet.
- Reader A bundle 2: brahms works_1 12 works 83 parts (Op. 21 No. 2 uncertain: unlabeled theme), mozart concerto 7 1 work 3 parts,
  rachmaninoff concerto 2 1 work 3 parts. Rule 11 added. B2 started.
- Reader A bundle 3: mozart klavierstucke 66 works 30 parts 23 mid-page starts (groups = the 4 section titles); chopin minor_works 14
  works, 2 mid-page; chopin variations 5 works 12 parts. Rules 12-13 added (tempo-only sections, section titles, Écossaises). B3 started.
- Reader A bundle 5: schubert Klavierstucke_i 40 works (11 in the Anhang), 29 parts, mid-page work starts (128,3), (129,4); 10 works
  uncertain (sets of Roman-numeral pieces under one numbered item). Rules 13-15 added. A6 (Schumann) started.
- Reader B bundle 4 done. `truth diff` A vs B: rachmaninoff preludes 0 disagreements; schubert impromptus 5 and liszt dances 2, all
  parts that only A labeled (Trio, Coda, Introduction, Galopp), excluded by rule 8 -> B. Work starts agree 43/43. B5 started.
- Reader B bundle 1 done. Diff: work starts agree 28/28; beethoven variations 4 parts only in A (Op. 35 p12 "Introduzione col Basso del
  Tema", "A due", "A tre", "A quattro"): orchestrator decision A (they are the bass variations: theme + variations). B6 started.
- Reader B bundle 2 done. Diff: work starts agree 14/14; 9 + 1 + 1 heading-text differences (Nº vs N°, tempo words in part headings,
  "I." in the concerto heading) -> one judge at the end; the merge should treat º and ° alike.

### 3.4 The splitter (started 2026-12-14, Sonnet, layout first)
- Built on the dev books with reader A labels (work starts agree A vs B 99/99 so far); a stand-in text reader from the labels gives the
  "layout + perfect text" ceiling; the OCR engine of 3.3 plugs in after.
- Reader A bundle 6: schumann piano_works_1 104 works (8 collections), 2 parts, 15 mid-page starts. Found: at tight mid-page starts the
  title sits inside the previous línea's ink box, so `crop --above` and the signals' gap scan miss it ((45,3), (66,6), (67,4), (69,3),
  (50,5), (88,4)); sent to 3.4. Blumenstück's recurring Roman-numeral sections are not parts (rondo sections).
- Reader B bundle 5 done. Diff: work starts agree 75/75 (schubert Klavierstucke_i 40, preludes 26, consolations 9); schubert 44
  differences, nearly all dates and part tempo words that B kept (rules 11, 14 were written after A's run) -> B; Presto (38,1) finale
  only in B -> B by rule 12. Totals so far: work starts A vs B 174/174.
- Reader B bundle 6 done. Diff: work starts agree 104/104; Vorspiel (53,1) part only in A -> A (a prelude and fugue are two
  movements); one heading difference (Blumenstück) -> judge. Totals: work starts A vs B 278/278. Waiting for B3.
- Reader B bundle 3 done. **All 16 books: work starts A vs B agree 349/349 (363 was a miscount).** 98 disagreements left (parts and heading text;
  diffs in `labels/diff/`). Orchestrator decisions: Op. 35 introduction + A due/tre/quattro -> A; Vorspiel -> A; Trio/Coda/Introduction/
  Galopp and Op. 12 tempo-only sections -> B; Schubert Presto finale -> B. The rest to one Sonnet judge on the crops; the judge merges
  into `aitu-backend/ocr/dataset/skeleton/truth/`.
- Tool fault seen by 3 readers: `crop --above L` clips a title that sits right under the línea before (Mozart p40 l2, p152 l5, p154 l4;
  Schumann p45 l3 and others); they read those from whole-page crops.
- Judge done (Sonnet): 98 disagreements -> 29 A, 62 B, 2 written values (print has "Nº", so A in Brahms; dates and tempo words -> B).
  **The truth: 16 books, 349 works, 432 parts, 48 mid-page work starts; 10 dev, 6 heldout** (heldout: beethoven variations, chopin
  fantasia-berceuse-barcarolle, chopin impromptus, mozart concerto 7, rachmaninoff preludes, schubert Klavierstucke_i). `check --all` 0
  errors (14 warnings: tempo words inside titles). `truth.py merge` takes a `value` with `printed` and a whole part dict (21 tests pass).
- 3.4 first part done (Sonnet; 58 skeleton tests pass, checked by the orchestrator). `split.py`: page kinds by rules; two numpy logistic
  regressions on 39 layout features (work, part), thresholds from an inner leave-one-book-out; a text stage (second regression on word
  features: Var., Roman numeral, tempo-only, Op./No., title-like) as an offset, run only on líneas whose layout score keeps 99 % of
  starts; file-name prior -4 logit for one-work names. Weights `skeleton/splitter-weights.json`. `model.py` (skel-1), `build_skeleton`,
  CLI `python -m aitu_backend.skeleton`; `lab/skeleton/evaluate.py` (`signals`, `lobo --split dev [--text]`, `train`; refuses heldout
  unless asked).
- **Dev LOBO (256 works): layout only P 0.950 / R 0.973** (13 false splits, 7 missed); with perfect text (stand-in from the truth, leaks
  the answer: an upper bound) P 0.980 / R 0.973; parts P/R 0.425/0.733 layout, 0.912/0.897 perfect text; page kinds 0.993; one-work Chopin
  files exactly one work 0.981 layout (0.991 with the name prior).
- Errors: movements after a final bar look like works (Brahms (79,1), (87,1), Rachmaninoff concerto (30,1)); Roman-numeral pieces are
  parts in Mozart's Acht Menuette but works in Liszt's Consolations (the word alone cannot decide: needs the heading of the work before,
  e.g. Sonata/Variations/Menuette mit Trios -> parts); opus-only headings (Brahms Op. 10 Nº 2) score low; tempo-only titled works
  (Chopin LARGO, CANTABILE) are lowered by text.
- Timing: Debussy full_works 463 pages, 8 workers: 14.9 s with the segment cache, 36.4 s with segmentation. **Under a minute.**
- `signals.py` edit: a text box inside the previous línea's ink box farther than 3.5 ss (`INK_NEAR_SS`) from the staff is `gap` (the
  tight mid-page titles); with perfect text all six Schumann cases found.

### 3.3 The text OCR, first part (Sonnet)
- Envs in `/mnt/ssd2/aimpromptu/ocr/skeleton/envs/` (rebuild: `lab/skeleton/ocrcmp/README.md`): paddle (paddlepaddle 3.3.1 CPU,
  paddleocr 3.8, PP-OCRv5 mobile det + latin rec; oneDNN off: it crashes), doctr (1.2.0, CPU torch), tesseract 5.5 (micromamba
  conda-forge, all tessdata, `tesserocr`). Harness `ocrcmp/{make_crops,run_<engine>,score,heading,runio}.py`; `parse_heading` 56 tests.
- First comparison, 30 one-work Chopin page-1 heading crops (clean uniform print; file-name truth checked on all 30 crops: names right; 4
  prelude pages print no opus): opus+number 25-26/26 for every engine except docTR mobile; seconds a crop (CPU 4 threads): Tesseract psm 11
  0.08 (eng) - 0.27 (5 languages), docTR mobile 0.73, Paddle 1.1, docTR full 2.2; heading CER Paddle 3-4 %, docTR 4-7 %, Tesseract 7-10 %.
  Tesseract psm 6 worse (staff noise); 150-200 dpi enough. Too easy to rank accuracy: the real headings decide (next).

### 3.5 The fields (Sonnet; checked by the orchestrator: fields 72 + heading 56 tests pass)
- `src/aitu_backend/skeleton/heading.py` (`parse_heading`, `scan_heading`; lab `ocrcmp/heading.py` re-exports it), `fields.py`:
  `analyze_heading(lines)`, `printed_fields(lines) -> (printed, evidence)`, `group_of(analyses)` (whole book), `derived_fields(work,
  file_hint, folder) -> (derived, review)`, `genre_of`, `GENRE_FOLDERS` (Nocturnes, Waltzes, Mazurkas, Polonaises, Études, Préludes,
  Impromptus, Ballades, Scherzos, Sonatas, Concertos, Variations, Fantasies, Rondos, Minuets, German Dances, other). Lab scorers
  `lab/skeleton/fieldseval.py` (truth stand-in), `fieldsocr.py` (Chopin OCR crops).
- Dev, 256 works, stand-in text (the logic, not the OCR), normalized match: title 0.988, subtitle 0.969, opus 1.000, number 0.980, key
  1.000, composer 1.000, other 0.957, group 0.980. Misses: Liebesträume (collection + piece title), Brahms Op. 21 No. 1/2 read as a
  collection, truth inconsistent on "17" vs "1." and "Op. 72, No 5".
- Genre (no truth): 145 of 256 dev works `other` (95 Schumann character pieces: "Melodie."). **For Phase 6:** when the genre is
  `other`, file the work under its printed `group` (Album für die Jugend, Kinderscenen) rather than a flat "other".
- Not plugged into split/build_skeleton yet (calls written in the report; done with the real OCR in 3.4 part 2).

### 3.3 The text OCR on the real headings (Sonnet)
- Dev test set: 256 work starts, 116 part starts, 149 negatives; box crops (from signals) and one strip a línea (staff of the línea
  before, or page top, to the top staff line, trimmed 0.5 ss). `ocrcmp/{testset,subset,score_real,shortlist,endtoend}.py`; runs in
  `/mnt/ssd2/aimpromptu/ocr/skeleton/ocr/real/`.
- Strips beat boxes (boxes miss lines: title 69-89 % against 97-100 %). Tesseract strip 150 dpi psm 11, 5 languages: opus 94 %, number
  85 %, title 97 %, part label 73 %, 0.20 s a strip on one core (0.052 s with 4 processes; threads inside one process do not help).
  Paddle strip (subset of 190): opus/number/title 100 %, part label 82 %, 1.25 s a strip. docTR bad on strips and on small boxes.
- **Inside the splitter (dev LOBO, real OCR text): Tesseract work P/R 0.926/0.980 (20 false, 5 missed), parts 0.719/0.750; Paddle
  0.955/0.996 (12 false, 1 missed), parts 0.775/0.802.** Text lifts parts and work recall; work precision stays at layout's 0.95: the
  false splits are context errors (movements after a final bar, Roman numerals).
- Shortlist (layout keeps 99 % of starts): 1 209 of 5 106 dev líneas read (24 %; Mozart 65 %), ~500 strips a 400-page book ~26 s with
  Tesseract x4 processes; Paddle ~80 s with 8.
- Decision (orchestrator): Tesseract is the engine; the precision gap goes to context rules in the splitter (3.4 part 2); a Paddle
  cascade on uncertain líneas only if the context rules do not reach 0.95.
- `src/aitu_backend/skeleton/text.py`: `TesseractReader(langs, threads=N processes, dpi=150, psm=11, …)`, `read_boxes -> OcrResult`,
  `strip_ref(PageSignals, LineaSignal)`, `TextEngineMissing`; lab env vars `AITU_TESSEROCR_PATH=/mnt/ssd2/aimpromptu/ocr/skeleton/envs/
  tesserocr_wheel`, `AITU_TESSDATA=/mnt/ssd2/aimpromptu/ocr/skeleton/envs/tesseract/share/tessdata`. 7 tests with the engine.
- **The app change (not made; for Phase 5):** Dockerfile apt `tesseract-ocr tesseract-ocr-{eng,deu,fra,ita,pol}`; pyproject
  `"tesserocr>=2.13"` (manylinux wheel bundles Tesseract 5.5.4) + `uv lock`; text.py also falls back to the `tesseract` binary.

### 3.4 part 2 + 3.5 (Sonnet): context, real OCR, the full skeleton file
- `split.py` reads one Tesseract strip per shortlisted línea (+ side boxes at 300 dpi psm 7 for numbers beside the staff); OCR cache
  `text.CachedReader` (`/mnt/ssd2/aimpromptu/ocr/skeleton/runs/ocr_cache/`). New `context.py` (a `State` through the book: form multi/
  coll/other/none, opus, catalogue, last number, Roman, variation; 30 context features), `words.py`, `assemble.py` (`build_works`,
  `clean_lines`, `soft_groups`). Hand-set guard: a multi-part work open + a quiet heading -> work logit -8 (`MULTI_QUIET_PRIOR`).
  Weights retrained on all dev books + 217 one-work files with the real OCR.
- **Dev LOBO, real OCR: works P/R 1.000/1.000 (256/256)**; ablations: no context 0.930/0.988, context without the guard 0.977/0.996.
  Parts 0.907/0.845; one-work Chopin files 0.991; page kinds 0.995. Tuned on dev: optimistic.
- Fields at found works (normalized): title 0.81, subtitle 0.79, opus 0.93, number 0.74, key 1.00, composer 0.99, other 0.70, group 0.34
  (0.63 near); evidence 585/585; review 2 %. Misses: OCR slips ("fiir"), side numbers, Mozart section prefixes, "Opus 90 · D 899" split.
- Debussy 463 pages, 8 workers, OCR included: **22.2 s with the segment cache, 43.5 s without** (signals 34.2, OCR 9.3, split 0.07).
- 201 skeleton tests pass. Frozen for 3.6: sha1 of `src/aitu_backend/skeleton/*.{py,json}` listing = 915255563254b36d6fb4aa5512cd6f843e27166b.

### 3.6 The held-out measure (Sonnet; frozen code, sha1 equal before and after)
- `lab/skeleton/evaluate.py score --split heldout --skel-dir DIR`; report `/mnt/ssd2/aimpromptu/ocr/skeleton/runs/heldout/report.md`,
  error images `runs/heldout/errors/`.
- **Held-out works P 0.793, R 0.742 (93 true, 18 false, 24 missed): target NOT met.** Perfect: chopin impromptus, fantasia-berceuse-
  barcarolle, mozart concerto 7, rachmaninoff preludes (24/24). Beethoven variations P 0.559 R 0.905 (15 false, all Op. 120: "Var. N" at
  the left of the staff, strip OCR sees only a tempo word; 2 missed: variation-set title pages killed by the -8 guard, OCR "ariationen").
  Schubert Klavierstücke I P 0.857 R 0.450 (22 missed: 11 clean "N. Title in Key / D nnn" titles taken as movements; 11 Roman-numeral
  pieces of a numbered set, truth rule 13, mostly uncertain; 3 false: "Trio" after a final bar).
- Parts P/R 0.876/0.716; page kinds 0.992; evidence 283/283; title 0.65, opus 0.93, number 0.42 (Tesseract "0p.", "Nri"); review 11.5 %.
- One-work Chopin files: 216/217 one work (false split chopin_op2_variations (7,1), "Var. I." at the left); opus vs file name 0.83
  (with "0p." read as Op.), number 0.86. Speed: 0.107 s a page without the segment cache (~43 s for 400 pages).
- Possible bug for Phase 5: one `TesseractReader` reused across two PDFs in one process gave different starts for the second book.
- Lesson: dev 1.000 was overfit by hand rules (guard -8, context features). GPT-6.2 Astra review started
  (`09-astra-consultation-3-prompt.md`).
- Astra's review (`09-astra-consultation-3.md`): rank 1 the label beside the staff into the split decision; 2 a whole-book decoder with
  numbering at each level instead of the -8 guard; 3 the contents page as optional evidence; 4 better OCR only where needed, field
  fixes; 5 vision last. Measure on a fresh blind test (all 16 books dev now). Keep rule 13 for collections; sonatas/variation sets one
  work with markers. Recount: Schubert misses = 16 numbered catalogue headings + 6 rule-13 pieces. End-to-end (start and title right):
  45/93. Plan: tasks 3.7 and 3.8 added.

## 6. Second round (3.7, 3.8), started 2026-12-15
- All 16 labeled books are dev (the 6 former held-out keep `was_heldout: true` in books.json). 5 new books, split `blind`, chosen by code
  before any prediction; no agent that builds the splitter opens their truth, labels or skeletons until 3.8 runs the frozen code.
- Parallel: book choice for 3.8 (Sonnet), 3.7 decoder + side labels + field fixes (Sonnet), 3.7 contents page (Sonnet).
- 3.8 books (Sonnet, checked: books + truth tests pass): **5 blind books, 928 pages**: beethoven__piano-compositions-ii (196, Ditson,
  mixed: 32 Variations, Rondo, 4 sonatas, Bagatelles), mozart__sonatas (313, Schirmer, 19 sonatas), schumman__piano_works_4 (246, Peters
  Band III: Études symphoniques, Abegg, Impromptus Op. 5, Papillons, ...), schubert__dances_for_piano (137, Bärenreiter NSA, tiny dances),
  rachmaninoff__piano_concerto_no3 (36). Accepted deviations: two are sister volumes (Schumann Peters, Schubert NSA: the strict rule left
  no sonata volume and ~350 pages), Mozart 313 pages, total 928. Segmented (65 s, 89 C), 156 sheets. books.json: 21 books; the 6 former
  held-out books `dev` + `was_heldout`. Orchestrator: `truth.py` accepts `blind`; the 6 truth files' split set to `dev`.
- Blind readers A1-A4 started (bundles: mozart sonatas; schumann works_4; beethoven pc-ii + rachmaninoff concerto 3; schubert dances),
  `labels/{A,B}/`; the B readers follow as slots free.
- Blind reader A, schubert dances: 229 works (each Roman-numeral dance of an item a work, rule 13; group = the item title), 127
  mid-page, 0 parts (Trios, Coda not parts). This book dominates a pooled score: 3.8 reports per book and the average across books.
  B4 started.
- Blind reader A, beethoven pc-ii: 17 works (32 Variations, Rondo Op. 51/2, sonatas Op. 53, 57, 90, 111, Bagatelles Op. 119 I-XI), 43
  parts, 3 mid-page work starts; rachmaninoff concerto 3: 1 work, 3 parts (Finale mid-page (21,6)). B3 started.
- Blind reader A, schumann works_4: 29 works, 46 parts, 0 mid-page work starts (Papillons and Intermezzi pieces as works with group; the
  Etudes Op. 13 Anhang and the Impromptus Anhang separate works; Fantasie Op. 17 tempo-only movements not parts by rule 12). B2 started.
- Blind reader A, mozart sonatas: 20 works (Sonatas I-XVII, XIX; K. 457, K. 570 from another edition), 81 parts (variation movements
  flat under the sonata), 0 mid-page work starts; pages 236=237 and 242=243 are duplicated scans. All A readers done; B1 started.
- All blind B readers done. **Blind work starts A vs B agree 296/296** (beethoven pc-ii 17, rachmaninoff concerto 3 1, schubert dances
  229, schumann works_4 29, mozart sonatas 20); 14 disagreements (parts, headings) -> one judge. Orchestrator decisions: an explanatory
  legend (Mozart "Abbreviations…") and source credit lines are not heading; a footnote mark printed apart above a label is not heading.
- 3.8 will report per book, pooled and the average across books (Schubert dances = 229 of 296 works), and a sensitivity variant where
  the works that share a `group` collapse into one (rule 13 the other way), as Astra advised.
- Blind judge done (Sonnet): 14 decisions; **blind truth: 5 books, 296 works, 172 parts, 137 mid-page work starts** (schubert dances 229
  works / 127 mid-page; beethoven pc-ii 17/43 parts; schumann works_4 29/45; mozart sonatas 20/81; rachmaninoff concerto 3 1/3).
  `check --all` 0 errors on 21 books. Waiting for 3.7 (decoder, contents) before the frozen blind run.

### 3.7 The decoder (Sonnet)
- New `skeleton/labels.py` (the label at the left of the staff: kind, value, dot, position; Var./Roman/TEMA/bare number) and
  `skeleton/decoder.py` (beam 12 over the shortlisted candidates: none/work/part, state = form, item number, Roman, Var., catalogue,
  opus, typography and form of the last work/part headings; soft weights of a multinomial softmax fitted on the gold paths, L2 1.0 by a
  LOBO grid; no hand guard; confidence = probability capped by the beam margin; optional `contents=` hook). Old logic kept as
  `lab/skeleton/oldsplit.py`; LOBO runner `lab/skeleton/lobo2.py` (results `runs/lobo37/`). Weights retrained on 16 books + 217 files.
- **16-book LOBO, real OCR: works P/R 0.962/0.934 (old) -> 0.988/0.977 (decoder); former held-out 6: 0.936/0.785 -> 0.978/0.946**;
  average over books 0.958/0.987; with a truth stand-in for the contents 0.991/0.986. Side labels alone did not help the old logic (they
  fixed Beethoven but hurt Schubert); the decoder gives the gain. Parts 0.986/0.910 (with the right parent 0.983/0.908); shortlist recall
  works 349/349; end-to-end works (start + title) 281/349 = 0.805; one-work Chopin 0.991; review 13/345 (3 of 4 false splits flagged).
- Left: Brahms tempo-only sonata movements (2 false), Mozart concerto "II. Adagio / Tutti" (1 false, flagged), Schubert Klavierstücke I
  5 Roman-numeral pieces (OCR reads `II.` as `1.`) + a Trio, Schumann 2 bare numbers.
- Fields: leading item number apart, catalogue to opus with its letter, period dates to other, "0p."/"Ne" normalized before a digit only.
- Reuse "bug": no OCR fault found; real causes fixed: the reader keyed open documents by pdf_id only (now path+size+mtime), and live
  signals differed from cached ones (rendered at another scale; now the same `TEXT_SPACE_PX` and rounding: live = cached on 20 pages,
  Debussy identical both ways). Tests for each.
- Debussy 463 pages, 8 workers: 46.3 s live segmentation, 23.9 s with the cache; 72 works both ways.

### 3.7 The contents page (Sonnet)
- `skeleton/contents.py`: `read_contents(pdf, book_signals, reader) -> [ContentsEntry(title, opus, number, printed_page, pdf_page, level,
  conf, evidence)]`, `page_numbers(...)`, `read_contents_full`, `fit_offsets` (Viterbi, piecewise offsets); lab `contents_eval.py`;
  32 tests; results `/mnt/ssd2/aimpromptu/ocr/skeleton/runs/contents/`.
- Contents pages found in every book that has them (+2 extra cover pages). Clean tables nominate most work pages (Brahms 12/12, Schubert
  Klavierstücke I 33/39, Rachmaninoff preludes 23/24, Chopin minor_works 13/14); incipit and multi-column tables poorly (Chopin preludes
  5/24, Mozart 9/57); Schumann lists collections (2/98). The shortlist misses no work start, so nothing to rescue there; of 38 layout-only
  misses 16 are nominated (12 in Schubert). Printed page numbers: 0.2 s a page a thread (~25 s for 400 pages with 4 threads).
- **Decision (orchestrator): not in the frozen blind run.** The truth stand-in gained +0.003 pooled; the page-number cost breaks the
  one-minute budget; real entries are noisy. It stays in src, optional and off (`contents=None`). Revisit if the blind test shows misses
  a contents table would fix.
- Note: the agent had one refused read of the 6 former held-out truth files while books.json still said `heldout`; it went on only after
  they became `dev`.
- Frozen for 3.8 (2026-12-15): sha1 of the `src/aitu_backend/skeleton/*.{py,json}` listing = 36bfc057bcdc6809888f0ce5f6c1cd26612c877c.

### 3.8 The blind test (Sonnet; frozen code, sha1 equal before and after; contents off)
- Outputs `/mnt/ssd2/aimpromptu/ocr/skeleton/runs/blind/` (skeletons, `score.txt`, `scores.json`, `diag_*.json`, `errors/` 44 images;
  the agent's Write of report.md was refused by the harness, the report is summarized here). Cached and live runs give the same skeletons.
- **Blind works P/R pooled 0.953/0.757, average over books 0.918/0.901: target NOT met.** Per book: beethoven pc-ii 0.895/1.000 (2 false),
  mozart sonatas 0.952/1.000 (1 false), schumann works_4 0.742/0.793 (8 false, 6 missed), schubert dances 1.000/0.712 (66 missed),
  rachmaninoff concerto 3 1/1. Parts 0.963/0.738 (right parent 0.880/0.674); fields at found works: title 0.795, opus 0.978, number 0.750,
  key 0.973, composer 0.987, group 0.205; end-to-end (start + title) 178/296 = 0.601; evidence 587/587; review flags catch few errors
  (2 of 11 false, 3 of 46 wrong titles).
- **Sensitivity (rule 13 the other way):** with the skeleton collapsed by the true group runs P 0.851 / R 0.984; Schubert dances 24/24
  sets. By each side's own group text P 0.753 / R 0.859 (the skeleton's group text is poor: 1/163 right in Schubert).
- Errors: 66 of 72 misses are Schubert Roman-numeral dances of a set (all shortlisted, numeral readable in 43; decoder says part/none:
  the rule-13 convention, as Klavierstücke I in dev). False splits: Beethoven Op. 57 and Op. 111 second movements after a final bar (part
  p 0.998 but the decoder chose work); Mozart cover border read as a staff; Schumann Faschingsschwank numbered movements and Impromptus
  numbered variations look like Papillons' numbered pieces (truth: parts vs works: the print is ambiguous); Fantasie section. Titles: a
  fields bug picks the tempo line under the composer line (9), the numeral kept in "SONATA XIV." (17), a credit URL as title (2).
- Speed: 928 pages in 124 s live (0.134 s a page, ~54 s for 400; slowest book 0.155 s a page = 62 s), 71 s with the segment cache.
- Decision for the user (asked 2026-12-15): what is a work for a set of short Roman-numeral pieces inside one numbered item (Schubert's
  dance sets): one piece per dance (rule 13 today) or one piece per set with the dances as markers.

### 3.9 Rule 16 in the truth (Sonnet; `truth.py check --all` 0 errors on 21 books, 22 truth tests pass)
- `lab/skeleton/rule16.py` (`candidates`, `apply`); list `/mnt/ssd2/aimpromptu/ocr/skeleton/labels/rule16-candidates.txt`, backups
  `labels/pre-rule16/`; changed files carry `"rule16": true`; part kind `piece` allowed.
- Merged: Beethoven Bagatelles Op. 119 (11 pieces), Liszt Consolations (6) and Liebesträume (3), Schubert Klavierstücke I D 459 A (3),
  D 593 (2), D 37 A (5), Schubert dances 12 sets (2-38 pieces) + "Zwei Ländler" and "Drei Ecossaisen" (orchestrator: sets too).
  Arabic-numbered pieces stay works (Préludes, Papillons, Moments musicaux, Romanzen, Album für die Jugend ...).
- **Totals with rule 16: dev 335 works, 451 parts; the 5 seen books 81 works, 402 parts** (schubert dances 24/219). Op. + own No. still
  a work (Chopin Écossaises Op. 72 No 3-5, Brahms Balladen Op. 10 Nº 1-4). The decoder retraining started (Sonnet).
- 3.9 decoder (Sonnet; 269 tests pass, checked): rule 16 as an "open set" state, per-form layout weights, page-kind cover rule, title/
  number/credit fixes, group text. Baseline (3.7 code, new truth) dev LOBO works 0.967/0.967 -> 0.967/0.973; parts with parent 0.951/0.869
  -> 0.903/0.830; group field 0.30 -> 0.67; title 0.83 (unchanged). Frozen sha1 f452ee01e8958dd57f638665a077c56bb203b74b.
- **The 5 seen books (live, shipped weights): works P/R pooled 0.892/0.914, average 0.903/0.952**; schubert dances 24/24; beethoven
  Op. 57/111 second movements still works (tempo-word title; local part p only 0.11/0.06); schumann works_4 6 false 7 missed (Papillons
  mid-page numbers, Faschingsschwank movements); titles 0.716, e2e 53/81; evidence 287/287; 121 s live for 928 pages.
- Orchestrator: the rule/regression family has plateaued (the errors need context reading). Next: trial of one LLM call per book over the
  heading candidates (text + layout), fields as references to OCR lines (no invention), on all 21 books with a fixed prompt.
- 3.10 first run (59 calls: 28 Haiku, 28 DeepSeek, 3 checks): reported DeepSeek works P/R 0.998/0.998, Haiku 0.975/0.938, decoder 0.952/0.962
  on the 21 books. **The DeepSeek number is NOT valid.** The orchestrator read the event logs: `opencode run` is an agent with tools, and in
  9 runs it used them (PDF pages, web pages, and in 3 runs Haiku's answers or skeletons on disk): beethoven variations w2, brahms works_1,
  chopin minor_works, chopin variations, schubert impromptus, schubert klavierstücke i, schumann works_1, schumann works_4, mazurka B.16.
  Liszt dances has no log (treated as invalid too). No read of the truth files was found. Haiku ran with its tools off (valid).
- Rerun of the 8 books + Liszt dances with all tools off, outside the data folders, and a code check that rejects a run with any tool call.
  Cap raised by the orchestrator from ~60 to 72 calls (DeepSeek only, no more Claude calls).
- **3.10 clean result** (69 calls in total; every DeepSeek answer used has a log with 0 tool events, checked by the orchestrator too):

  | Works P/R pooled | DeepSeek | Haiku | Decoder |
  |---|---|---|---|
  | All 21 books | 0.995 / 0.998 | 0.975 / 0.938 | 0.952 / 0.962 |
  | 5 seen books | 0.988 / 0.988 | 0.969 / 0.778 | 0.892 / 0.914 |
  | Parts, all 21 | 0.987 / 0.976 | 0.961 / 0.820 | 0.964 / 0.816 |
  | Start and title right, all 21 | 356/416 | 330/416 | 322/416 |

  Decoder: leave-one-book-out on the 16 dev books, shipped weights on the 5 seen. DeepSeek reads opus (0.82) and key (0.89) worse than
  the decoder's parsers (0.96, 0.98). The 3 wrong starts: Liszt dances p28 (OCR junk as a title), Mozart sonatas (1,1) (cover border read
  as a staff), Schumann works_4 (239,1) "Anhang." (not in the shortlist). Time: about 3-7 min a book of 100-300 pages, one request.
- **Limits of this number:** the 5 books are not a blind test (the decoder work had seen them, and 2 examples in the prompt's rules name
  works of two of them); the model may know these public editions; the shortlist's layout model was trained on the 16 dev books.
- Decision: DeepSeek is the structure reader; the decoder gives the immediate skeleton and is the fallback; task 3.11 moves it to `src/`.
- **3.11 (Sonnet; 188 app tests + 142 lab tests, run again by the orchestrator: pass).** New in `src/aitu_backend/skeleton/`:
  `structure.py` (candidates, frozen prompt, windows, checks, merge), `structure_reader.py` (`OpenCodeReader`: no tools, fresh temporary
  folder, the event log checked, one retry), `structure_fields.py` (fields, evidence, review flags). `decoder_stage()` gives the fast
  skeleton, `refine_skeleton(stage, reader)` refines it later with no second segmentation or OCR; `build_skeleton(..., structure=None)`
  is unchanged (equal JSON on 3 books, timing aside). Any failure keeps the decoder's skeleton with the reason in the file
  (`splitter`, `structure`). CLI: `--structure opencode`, `--decoder-out`.
- Field sources, chosen on the 16 dev books and frozen: opus and group parser then LLM; key and composer parser; title and subtitle LLM
  with the parser; number and other LLM.

  | Fields | title | subtitle | opus | number | key | composer | other | group | start + title |
  |---|---|---|---|---|---|---|---|---|---|
  | Dev 16, LLM only | .866 | .710 | .803 | .800 | .913 | .976 | .633 | .528 | 290/335 |
  | Dev 16, shipped mix | .887 | .788 | .964 | .800 | .997 | .985 | .633 | .624 | 297/335 |
  | Seen 5, LLM only | .825 | .938 | .887 | .700 | .812 | .963 | .613 | .575 | 66/81 |
  | Seen 5, shipped mix | .800 | .613 | .938 | .700 | .925 | .963 | .613 | .575 | 64/81 |

  On the 5 seen books the mix helps opus and key and hurts the subtitle and a little the title. Kept as chosen on dev: changing it after
  looking at the 5 books would be tuning on them. `refine_skeleton(field_source=...)` can change it.
- Review flags (LLM and decoder disagree on a start): 28 of 417 works; they catch 1 of the 3 wrong starts of the LLM. The flags do not
  protect from an error that both make.
- Live run through the CLI (Schumann works_1, 192 pages, 6 processes): decoder 39.5 s, DeepSeek 427 s, 0 tool events, works 104/104.
  70 LLM calls in the phase.
- **Speed of the fast skeleton (measured again by the orchestrator): Beethoven 32 sonatas, 435 pages, 8 processes, no cache: 91.5 s**
  (signals with segmentation 36.7, OCR 53.9; CPU 91 C). Debussy, 463 pages, took 46.3 s in 3.7. So the goal "a 400-page book under a
  minute" holds for some books only. 12 processes reached 99 C and the run was stopped: 8 is the maximum on cores 16-31.

## 7. Result against the plan

| Goal | Result |
|---|---|
| Works P and R 0.95 or more on held-out books | The LLM reader: 0.988 / 0.988 on the 5 books not used for training, but not a blind test. The decoder alone does not reach it (0.892 / 0.914) |
| Every saved printed field has its evidence | Yes (dev 1289/1289, seen 287/287) |
| Skeleton of a 400-page book in under a minute | Partly: 46 s (Debussy, 463 pages), 91 s (Beethoven, 435 pages); the LLM then takes 3-7 min more in the background |

For Phase 5: show the decoder's skeleton, refine it with the LLM before the pieces are created; a new blind book is the first real check of
the LLM reader. For Phase 6: the genre `other` is filed under the printed `group`; about 1 title in 5-7 needs a correction, so the title
must be easy to edit.
