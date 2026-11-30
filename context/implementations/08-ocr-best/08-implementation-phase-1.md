# 08. Phase 1: Pages, lines and compases (implementation notes)

Only AI agents read this file. Plan: [`08-plan.md`](08-plan.md), section 4. Orchestrator: Opus 5.5, started 2026-11-29.

## 1. Setup (task 1.1)

- Branch `feat/ocr-best`. 271 PDFs, 8 164 pages, 9 composer folders in `/mnt/ssd2/aimpromptu/ocr/partituras/` (Chopin 234 PDFs).
- Created: `aitu-backend/ocr/` (`aitu_ocr/` with `pdfs.py` and `segment/`, `lab/`, `tests/`, `dataset/inventory/`, `dataset/segments/`),
  `/mnt/ssd2/aimpromptu/ocr/{pages,crops,renders,models,runs}`, `context/implementations/08-ocr-best/gallery/` and the link `08` in the folder of
  port 8099 (`http://192.168.0.112:8099/08/` answers).
- `aitu_ocr/pdfs.py`: the data paths and the **PDF id** rule (path below `partituras/`, lowercased, no `.pdf`, `/` -> `__`, other characters -> `-`;
  271 ids, all different). Every dataset file names a PDF by this id.
- `.gitignore` in `aitu-backend/ocr/` and in the 08 gallery: no PNG, JPG, WEBP, GIF or PDF goes into git (scans must not, the repo has a GitHub remote).
  Phase 2 must keep its real crops out of git too.
- The host venv of the backend had no `pymupdf` and `opencv` (they are the `omr` extra). Installed with
  `uv pip install opencv-python-headless==5.0.0.93 pymupdf==1.28.2` (the pins of the extra). `uv run` does an inexact sync, so they stay.
  The container uses its own venv (`/opt/venv`), so the backend is not touched.

## 2. Tasks and subagents

| Task | Subagent | Status |
|---|---|---|
| 1.1 | orchestrator (a few commands) | done |
| 1.2 inventory | Sonnet 5.5, writes `lab/inventory.py`, `dataset/inventory/` | done |
| 1.3 segmenter | Opus 5.5, writes `aitu_ocr/segment/`, `lab/segment.py`, `lab/overlay.py`, `tests/test_segment*.py`, `dataset/segments/` | done (version seg-1) |
| 1.4 visual check round-a-1 | 20 Opus 5.5 checkers, 10 pages each, rules in `dataset/segments/checks/CHECK-RULES.md`, output `checks/round-a-1/batch-NN.json`, sum by `lab/check_summary.py` | done |
| 1.4 fix round 1 (seg-2) | Opus 5.5 (the segmenter agent): bars, open ends, courtesy compás, boxes, kinds, footnote staves; Opus 5.5 (new): `segment/context.py` only | done |
| 1.4 fix round 2 (seg-3) | segmenter agent: `page.py` passes the key prior, JSON gets `key`, `clefs`, `time_sig`, speed of slow pages; context agent: dev-page regressions (faint prints, false or missed time signatures), the key value | done; the orchestrator passed `light_t` to `context.analyse` in `page.py` (one line) and fixed the test spy; all `ocr/tests` pass |
| 1.4 visual check round-b-1 (seg-3, 200 fresh pages) | 20 Opus 5.5 checkers, same rules with the rulings | done (fix round 3 started at 18 batches; the last 2 sent to the fixers after) |
| 1.4 fix round 3 (seg-4) | segmenter agent (title-page hatching, warped scans, cut scans, index pages, courtesy compás, thin bars); context agent (zones, key with the page-before prior) | done |
| 1.4 visual check round-c-1 (seg-4, 200 fresh pages) | 20 Opus 5.5 checkers, rules with both rulings sections | done: **passed** |
| clef and key fix (round 4 of the context agent) -> seg-5 | Opus 5.5, `context.py` only, tuned on round-a, round-b, dev | done; the orchestrator bumped VERSION to seg-5 |
| 1.5 segmenter on all 8 164 pages (seg-5) | the orchestrator, 6 processes on cores 16-31 | done |
| 1.6 tests and gallery | tests by the two fixers; gallery by the orchestrator (`lab/segment_gallery.py`) | done |
| check of the context fields on round-c (seg-5) | 20 Sonnet 5.5 on crops of the start of each línea (`lab/context_crops.py`, `checks/CONTEXT-CHECK.md`), 4 Opus 5.5 as audit on the same crops; `lab/context_compare.py` | done |
| 1.4 calibration | Sonnet 5.5 and Haiku 5.5 checkers on batches 01-10 of round-a-1, blind, on the seg-1 snapshot (`checks/CALIBRATION.md`, `checks/round-a-1-{sonnet,haiku}/`) | done (10 batches each) |

### Segmenter seg-1 (task 1.3 report, checked by the orchestrator)
- Method: the 07 pentagrama finder copied into `segment/staffs.py` (about 2x faster), with a second staff space tried when dense beams hide the
  real one (Op. 2 p. 10); vertical strokes that cross a whole pentagrama, followed up and down, with heads or beams at their ends (stems);
  grouping by system line, brace, bars through the gap, dotted or aligned bars; two braced pairs = two líneas of one system; bar kinds from
  stroke widths and repeat dots; context zone from clef, armadura and time signature glyphs matched in both hands.
- JSON spec: `aitu_ocr/segment/README.md`. API `segment_page`, `load_page`, `crop`, `crop_box`.
- Dev set (60 pages, 56 music, 313 líneas, 1 283 compases): its own judgement about 6 wrong compases of about 950 checked; known fails: dotted
  bar lines in a cadenza, a bar broken in the gap and touched by text, repeat dots touched by notes, the context zone short on long armaduras.
- 11 tests on made-up pages pass (1.1 s, the orchestrator ran them). The orchestrator looked at the Op. 2 p. 10 strip: right.
- Time (one core): median 0.42 s, p95 0.65 s. On the 200 check pages with 6 processes: median 0.47 s, p95 0.81 s, 38 s wall; 193 ok, 7 no-staff.
- Not checked yet: the `other-instrument` role (no real page with a voice was in the dev set); ossia on one real page only.
- Gallery links `gallery/runs` and `gallery/crops` point to `/mnt/ssd2/aimpromptu/ocr/runs` and `crops` (symlinks, no images in git).

Brief choices for 1.3 (the orchestrator): coordinates of the segment JSON in PDF points (any render maps with one factor); one compact JSON
per page in `dataset/segments/<pdf_id>/p<NNNN>.json`; the segmenter develops on at most 60 dev pages listed in `dataset/segments/dev-pages.csv`,
and task 1.4 checks other pages only.

## 3. Decisions

- **Check pages (task 1.4)** picked by `lab/pick_check_pages.py` (seed 8) into `dataset/segments/check-pages.csv`: `round-a` 200 pages
  (44 prints, 58 PDFs; each print at least 3, Op. 2 8, concerto prints 6, 8 no-staff or unsure pages) and `round-b` 200 fresh pages (42 prints; grown from 100 on 2026-11-30 after the user asked for more checking, before any use),
  only unique pages, never a dev page of the segmenter or a copy of one. Round-a is checked at most twice; round-b is the check on pages the
  fixes did not see.
- A page with the same image in a piece PDF and in an archive book counts once (unique pages only).
- **Three fresh check sets** (round-a, round-b, round-c, 200 pages each, disjoint) instead of one set checked twice: each fix round tuned on
  the sets already seen, and the next fresh set measured it. Task 1.4 passed on round-c, which no fix had seen.
- **Checkers**: counting checks on whole pages stay on Opus 5.5 (Sonnet found 70 % and Haiku 52 % of the compás errors Opus found). Narrow
  checks with one crop per question go to Sonnet 5.5 with an Opus audit (agreement 96 to 99 %).
- **Rulings of the checks** written in `dataset/segments/checks/CHECK-RULES.md` (extra compás, footnote staves, box ends, start bars,
  repeat-start after the clefs, cut scans, index pages, title pages, key and clef counted apart).
- **Context fields in the JSON** (`key`, `clefs`, `time_sig`): not asked by the plan, added because the transcribers of Phase 3 need the
  línea context; measured on round-c.
- **Footnote staves** are left out of every línea; **suspect pages** (title frames, photos, autographs, an orchestral score) are listed for
  Phase 3, not removed from the JSON.
- **All page JSONs are committed** (63 MB, about 13 MB packed), as the plan says; rerun and commit only on a new segmenter version.

## 4. Numbers

### Inventory (task 1.2, checked by the orchestrator: 271 rows, 8 164 pages)
- 7 872 music pages, 192 no-staff, 100 unsure (contents pages and forewords taken as music by the quick staff finder). 263 scans, 8 vector or mixed.
- 0 identical PDFs. 44 prints: Paderewski (15 volumes, family `paderewski`), UE concertos, Peters (Brahms, Schumann, Schubert songs), Musicians
  Library and Augener (Beethoven), Kalmus and Schirmer (Liszt), Scriptorium (Rachmaninoff), and `unknown-01..20` (not merged when unsure).
- **231 PDFs are in the 07 books**: the 17 Paderewski/UE books in `Chopin/archive/` and 213 single pieces whose pages are the same images (thumbnail
  correlation above 0.97). So 215 piece PDFs (1 301 pages) repeat pages of the archive books (1 432 pages). Phase 3 must count a page once and keep
  both copies in the same split. Not in 07: Op. 2 and preludes op28 no7 and no20.
- Staff space (native px): from 8.0 (`beethoven__sonatas_32`, Augener, 435 pages) to 102 (Chopin nocturnes). Under 19 px: swan_songs 14.3,
  liszt rhapsodies II 16.1, rachmaninoff concerto 3 16.7, liszt rhapsodies 17.6, mozart sonatas 18.5, rachmaninoff concerto 2 18.6, Op. 2 18.9.
- Page level (`pages.csv`: `same_as`, `same_as_score`, `unique_page`): 1 297 piece pages match an archive page (all at score 1.000; no page
  between 0.90 and 0.97, so the threshold is not sensitive). **6 867 unique pages**, 6 575 of them music. Unmatched piece pages: preludes op28
  no7, no8, no20, no21 (page 1 each, cut differently).
- Chopin volumes hold some handwritten autograph facsimile pages (no flag yet).

### Visual check round-a-1 (seg-1, 200 pages, 20 Opus checkers)
- **Líneas 98.62 %** (1073/1088, target 99.5 %), **compases 98.08 %** (4659/4750, target 98 %); bar kinds wrong 23; **context zones wrong
  126 (11.6 % of líneas)**. Summary: `checks/round-a-1/summary.json`.
- Compás errors: missed bar 69 (thin, faint, crossed by a slur, near a clef or time change; 23 on two Liszt pages), open end where a bar line
  is printed 13, extra compás from a courtesy armadura after the last bar 5 (more were noted and not counted), false bar 2, missed línea 2.
- Línea errors: box short 11 (faint line ends; about 1 to 2 staff spaces), merged systems 1 (Schumann exercise page), text taken as
  pentagrama 1, footnote staves attached 1.
- Worst prints: `unknown-04` (Liszt rhapsodies, hair-thin bars: 68 % compases), Debussy, Schumann Peters, Op. 2 (96 %).
- Checker disagreements on the rules, decided by the orchestrator for the next rounds: an extra compás after the last bar (courtesy signs only)
  is wrong (+1 to the total); a footnote staff attached to a línea is a wrong línea; a box that misses only empty line ends still counts wrong
  (the fix is cheap).

### Calibration of cheaper visual checkers (seg-1 snapshot, batches 01-10 of round-a, Opus as reference; `lab/check_compare.py`)
- An error matches when both checkers flag the same (pdf, page, línea) in the same group.

| Checker | línea errors found | compás errors found | bar kinds found | context zones found | extra (not in Opus) |
|---|---|---|---|---|---|
| Sonnet 5.5 (10 batches) | 2 of 6 | 16 of 23 (70 %) | 10 of 14 | 22 of 61 (36 %) | 1 línea, 6 compás, 3 context |
| Haiku 5.5 (10 batches) | 1 of 6 | 12 of 23 (52 %) | 6 of 14 | 19 of 61 (31 %) | 3 compás, 3 kind, 4 context |

- Both cheaper checkers took 1 to 2 minutes per batch (Opus 6 to 8) and said they judged most pages from the whole-page overlay, opening few
  strips: they miss thin bar lines and short context zones. Some of the gap is the rulings added after round-a-1 (the cheaper checkers saw
  them), but it goes the other way (Opus finds more).
- **Decision:** the counting checks of Phase 1 (round-a-2, round-b) stay on Opus 5.5. Sonnet is not enough as the only checker of a
  whole page with this brief. For Phase 3: a cheaper checker needs a smaller task (one strip or one compás per question, with a forced answer
  per bar line), not a whole page.

### Fix round 1 (seg-2), the fixers' own zoomed checks (tuned on round-a: not a measure)
- Bars and líneas: 66 of 76 listed expectations pass (missed bars 31/35, open ends 13/13, courtesy compás 5/6, false bars 2/2, box short 9/11,
  bar kinds 19/23, every listed línea). Footnote staves are left out of every línea. No regression seen on the dev pages. 16 tests.
  Time on one core (50 pages): median 0.466 s, p95 0.698 s.
- Context zone (rewritten `context.py`: glyphs per hand, clef, armadura matched to the staff places of 1 to 7 signs, both hands and the línea
  before, time signature): 121/126 of the wrong zones of round-a fixed, 82/84 other líneas right; **dev pages: 45 líneas better, 24 worse**
  (faint old lithographs, missed or false time signatures). 43 tests. +15 ms per page.

### Fix round 2 (seg-3)
- JSON per línea: `key` (sharps > 0, flats < 0), `clefs` per pentagrama, `time_sig`. The línea before passes its key as prior (`page.py`).
- Context: round-a 122/126 of the error líneas, 84/84 others; dev: 14 of the 24 regressions fixed (8 need the light ink, now passed), about
  10 left (faint lithographs); key right on 38/40 líneas checked (was 23/40).
- Speed (one core, 50 pages): median 0.41-0.42 s, p95 0.58-0.60 s (Schumann renders 0.36 -> 0.15-0.21 s; JBIG2 fax scans stay 0.2-0.33 s
  of render). On the 200 round-b pages with 6 processes: median 0.49 s, p95 0.72 s, 40 s wall; 193 ok, 7 no-staff, 0 errors.

### Visual check round-b-1 (seg-3, 200 fresh pages, 20 batches)
- **Líneas 97.04 %** (1081/1114), **compases 97.96 %** (4708/4806), bar kinds 20, **context zones 64 wrong (5.7 %, was 11.6 %)**.
- The errors sit on few pages: a decorated title page (9 false líneas), a warped Peters Schumann scan (9 líneas, 33 compases), Scriptorium
  Rachmaninoff concerto 3 scans cut at the edges (8 líneas, 12 compases), a Liszt thematic index in two columns; then courtesy signs made into
  a compás (about 8), missed thin bars (31 compases). 9 of 18 batches had 0 or 1 compás error.
- Not passed. Round-b becomes a tuning set; **round-c** (200 more fresh pages, 41 prints, 53 PDFs, `check-pages.csv`) measures seg-4.

### Fix round 3 (seg-4), the fixers' own zoomed checks (tuned on round-a and round-b)
- Bars and líneas: 28 of 33 wrong round-b líneas fixed; title-page hatching rejected; page skew above 1.4 degrees followed (the warped Peters
  Schumann page now 6 líneas, 41 compases as printed); cut scan edges give `none` and boxes to the line start; index pages ordered by column
  with no continuation; courtesy stretch up to 18 staff spaces with no note is no compás (all 8 listed cases); 4 more thin bars found.
  Left: sonatas_32 p384 (dense beams), 3 missed bars, a split incipit, 7 of 17 bar kinds; 3 new false bars on stems (mozart concerto 3 p11 L4,
  rachmaninoff concerto 2 p11 L5, swan songs p29 L6, last one unconfirmed). 25 tests. One core: median 0.474 s, p95 0.646 s (other load).
- Context: 27 of the 64 round-b wrong zones fixed; key right on 58/65 líneas (was 43/65); 6 regressions (liszt p5 L14, sonatas_32 p300 L6/L9,
  op2 p5 L1/L2, sonatas_32 p384 L4). Context step 57 ms per page (seg-1: 34 ms). 44 tests.
- On round-c with 6 processes: median 0.554 s, p95 0.773 s, 47 s wall for 200 pages; 192 ok, 8 no-staff, 0 errors.

### Visual check round-c-1 (seg-4, 200 pages never tuned on): PASSED
- **Líneas 99.54 %** (1092/1097, target 99.5 %), **compases 99.33 %** (5174/5209, target 98 %). Bar kinds wrong 18, **context zones wrong 34
  (3.1 % of líneas)**, **key or clef wrong 181** (mostly a printed bass clef returned `null` or `alto`; keys 0 or one sign off on faint
  prints; one Liszt print reads sharps as flats).
- Línea errors (5): box short 2, a missed pentagrama under dense beams 2, a small ossia over one compás left out 1. Compás errors (35): missed
  thin bars 15, open end where a bar is printed 8, extra compás from courtesy signs 8, false bars (aligned stems, arpeggio) 4.
- Weakest prints by compases: Liszt rhapsodies old print (`unknown-04`) 96.1 %, Paderewski scherzos 97.1 %.
- History on fresh pages: seg-1 98.62 / 98.08 (round-a), seg-3 97.04 / 97.96 (round-b, harder pages), seg-4 99.54 / 99.33 (round-c).
- The threshold for líneas passes by 0.04 points (5 wrong of 1097; 6 would fail). Honest reading: about 99.5 % of líneas and 99.3 % of
  compases are right on the library.

### Clef and key fix (seg-5)
- Causes: a bar number or note above the bass clef merged into it (too tall for both tests: `null`); the alto test was too loose (`alto`);
  signs added to the zone were not added to the key; the kind of an unread armadura came from the línea before (sharps read as flats).
- On the 460 round-a, round-b and dev pages: `null` clefs 350 -> 92 (most left are hands with no clef printed: cut scans, ossias), `alto`
  8 -> 0; clefs right 60/60 on a zoomed sample; keys right 58/65 on the known líneas and about 27/30 on a random sample.
- JSON diff against seg-4 on those pages: **no línea, bar or compás changed**; 60 zone ends, 42 keys, 267 clef lists, 3 time_sig flags.

### Task 1.5: all pages (seg-5)
- 8 164 pages in 766 s wall with 6 processes: 7 889 with líneas, 275 no-staff, **0 errors**; median 0.50 s, p95 0.70 s per page (6 processes;
  on one core the median is 0.47 s on the 50-page timing set). 44 747 líneas and 202 507 compases; on unique pages 37 906 líneas and
  173 188 compases. Per print: `dataset/segments/counts-by-print.csv` (with time per page).
- Against the inventory: 16 "music" pages came out no-staff (13 title or text pages, 1 handwritten autograph turned 90 degrees, 2 title pages
  of concertos: right); 33 "no-staff" or "unsure" pages came out with líneas: the thematic indexes and real music pages are right, but **19
  pages give false líneas** (decorated title frames, photographs, a drawing, an autograph, an orchestral score in Liszt, commentary pages
  with one example): listed in `dataset/segments/suspect-pages.csv` for Phase 3 to leave out.
- The JSON of all pages: 63 MB in `dataset/segments/` (about 7.7 KB per page), committed as the plan says (git compresses it to about a
  fifth). Rerun and commit them only when the segmenter version changes.

### Task 1.6
- Tests on made-up pages: 25 in `tests/test_segment.py` (three líneas, every bar kind, bars in each pentagrama alone, stems that are not bars,
  open ends, third pentagrama, small ossia, two pianos, title page, JSON round trip, slanted and skewed pages, hatching, cut edge, index
  page, courtesy armadura, faint bar, footnote staff) and 44 in `tests/test_segment_context.py` (armaduras of 0 to 7 signs in both clefs,
  time signatures, the línea before, cut clefs). All `ocr/tests` pass except one test of another phase (`test_synth_noise.py`, not ours).
- Gallery: 30 pages of round-c, one or two per print, at http://192.168.0.112:8099/08/segmenter/index.html (`lab/segment_gallery.py`).

### Context fields on round-c (seg-5), measured on crops of the start of each línea
- 1 097 crops (every línea of the 200 round-c pages) answered blind by 20 Sonnet 5.5 checkers; 4 batches (220 crops) also by Opus 5.5.

| Field | seg-5 right vs Opus (220 líneas) | seg-5 right vs Sonnet (1 097 líneas) |
|---|---|---|
| clefs (per pentagrama with a printed clef) | 432/439 (98.4 %) | 2159/2206 (97.9 %) |
| key | 208/220 (94.5 %) | 1000/1097 (91.2 %) |
| time signature present | 219/220 (99.5 %) | 1086/1097 (99.0 %) |
| zone end right | 210/220 (95.5 %) | 1059/1097 (96.5 %) |

- **Sonnet agrees with Opus** on 211/220 keys, 217/220 clefs, 215/220 zones, 219/220 time signatures: on a small task with one crop and a
  forced answer per item, **Sonnet is good enough** (unlike the whole-page check). Part of the gap between the two columns is Sonnet's own
  error (about 4 % on keys).
- The key is the weakest field: faint Augener Beethoven prints, blotted sharps, long armaduras. Phase 3 should give the transcribers the
  línea crop with the context zone and treat `key` as a hint, not as truth.

## 5. Open points

- **Weak prints**: the old Liszt rhapsodies print (`unknown-04`, hair-thin bar lines) has about 96 % compases right; Augener Beethoven
  (`beethoven__sonatas_32`, 8 px staff space, faint) has the most wrong keys. Phase 3 may weight these prints less or check their crops more.
- **Not flagged**: handwritten Chopin autograph facsimile pages inside the Paderewski volumes (some give líneas); suspect pages are listed by
  hand in `dataset/segments/suspect-pages.csv` (19), not detected by code. Also an illustration in an oval frame on beethoven__variations
  p28 is taken as línea 4 (found by the context audit).
- **Known misses on fresh pages**: missed thin bar lines (about 0.3 % of compases), open ends where a faint end bar is printed, a few courtesy
  signs after a double bar made into a compás, false bars from aligned stems or arpeggios; a small ossia over one compás is left out.
- **Time**: median 0.47 s per page on one core (0.50 s with 6 processes in parallel), p95 0.70 s: the 0.5 s target holds for the median only.
  The slow pages are JBIG2 fax scans (MuPDF decoding) and dense pages.
- **Running numbers** (`number`, `before`) are right only after `segment.py pdf` or `all` (done for every PDF in task 1.5).
- `tests/test_synth_noise.py::test_breaks_do_break_thin_lines` (another phase) failed during this phase; not ours.
