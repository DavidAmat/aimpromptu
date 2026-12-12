# 08. Phase 3B.3.2: the reader (scene -> annotation): implementation notes

For AI agents. Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 6.2. Code: `aitu-backend/ocr/lab/granular/reader/` (its `README.md`
holds the rules: the scene it reads, the perfect scenes, the reader, `boxes.json`). Orchestrator: Opus 5.5; workers: Sonnet 5.5.

## 1. Start (2026-12-12)

- Sessions at the same time: 3B.3.1 (scene), 3B.3.3 (checks), 3B.3.4 (LLM checker). The scene contract is `lab/granular/scene/README.md`
  (3B.3.1, written in its first hour); the reader adopts it as it is.
- The reader reads the **línea** scene and cuts the crop's compases itself: `crop_scene` drops a grupo cut by the crop's border with its heads,
  and the truth writes the units of such a grupo inside the crop's compases (told to 3B.3.1).
- 3B.3.4 asked for a head -> box link: `<crop>.boxes.json` beside every `.ann` the reader writes (README section 5), perfect scenes included.
- Match coverage (`granular/match/`, counted by head name and pentagrama against the truth `.ann`): val 134 of 190 crops have every truth head in
  a full match record, 2 719 of 3 214 heads (85 %); train 425 of 642 crops, 12 500 of 14 638 heads. 672 of the 743 failure records still carry
  their heads. So a perfect scene is built from the truth, with the match boxes where they exist and estimated boxes (`est`) elsewhere;
  every number is given on all crops and on complete crops (no estimated box).
- Ties (`~`) have no detector: never in a scene, a minor difference, listed apart.

## 2. Perfect scenes

`perfect.py` (Sonnet 5.5 worker), `scene.py` (`check_scene`, `load`, `staff_y`, `place_y`), `measure.py`; tests `test_granular_reader_perfect.py`,
`test_granular_reader_measure.py` (14 passed). Files `/mnt/ssd2/aimpromptu/ocr/granular/reader/perfect/<crop>.scene.json` (832: val 190, train
642; `_stats-<split>.json`). `check_scene`: 0 faults on all 832. Outside the `perfect` block no b-id, column or truth line (checked by the
orchestrator on one scene and by a test on all).

| | val | train |
|---|---|---|
| complete crops (no estimated box) | 123 of 190 | 379 of 642 |
| estimated heads | 40 of 3 214 (1.2 %) | 83 of 14 638 (0.6 %) |
| estimated boxes, the largest kinds | palo 122, head 40, trino 12, alteración 9 | palo 452, head 83, trino 76, alteración 47 |

- Head boxes on val: 1 889 from grupo records, 829 from unit records, 456 from failure records, 40 estimated. Of 17 721 head boxes from records,
  0 are more than 20 px off the y of their place on the refit lines (38 more than 10 px).
- Match keys: `c<col>` = index in `ann.columns` (marks not counted), `u<unit>` = unit in its pentagrama's part, `h<head>` = head in the unit
  (lowest first), `b<id>` / `t<id>` = the `.ann` ids (`UL:b3` a grupo of two pentagramas), `m<N>` = 1-based `.ann` line of a mark.
- Decisions of the worker: a left-edge bar at `xr[0]` (kind normal) is added (the OCR's bars never hold it); every OCR bar no truth bar claims is
  kept (7); every real dot of the records is kept, each to its nearest head (so a chord may have one dot per head); a `trzz` wave is cut or
  stretched to the truth's `zzend` (17); an armadura found on one pentagrama only is estimated on the other (val 6); `parens` is always false
  (no record has it); `same_note` is always false (the truth keeps one head).
- Proof of the tool: `measure.py --identity` on val: all six numbers 1.0 on all and on complete crops, 0 rows in `diffs.csv` (0.2 s).

## 3. The reader on perfect scenes

`read.py` (Sonnet 5.5 worker; rules in its docstring and `reader/README.md` section 4), 73 tests in `test_granular_reader_read.py` (88 with the
perfect and measure tests, all passed). Tuned on train perfect scenes only.

| Run (`runs/`) | Set | accuracy / intra-muestra / notas, all crops | complete crops | critical rows |
|---|---|---|---|---|
| worker's train run | train perfect, 642 | 0.9875 / 0.9990 / 0.9991 | 1.0 / 1.0 / 1.0 (379) | 17, all in incomplete crops |
| `perfect-val-r1` | val perfect, 190 (never tuned on) | 0.9842 / 0.9975 / 0.9975 | 0.9919 / 0.9995 / 1.0 (123) | 9 |
| worker's train run after the fixes below | train perfect, 642 | 0.9907 / 0.9991 / 0.9991 | 1.0 / 1.0 / 1.0 | 15 |
| `perfect-val-r2` | val perfect, after the trino fix and the Debussy octava fixed in the perfect scene | 0.9947 / 0.9983 / 0.9981 | 1.0 / 1.0 / 1.0 | 6, all in the Chopin crop of estimated heads |

Fixes after r1: an adorno-only column beside a normal head of its pentagrama that it overlaps is ordered by the heads' left edges (the small
notes that close a trino come after the note; ordering every column by left edges instead cost 10 critical rows on train); a number's `heads`
(new contract field) decide its units, then its `members`, then the bracket or window guess; adorno members' `left` / `right` give the counts
of a sub-grupo of adornos. 77 reader tests.

- The 9 critical rows of val, checked by the orchestrator: 6 in `chopin__archive__minor_works__p0036__l3__c3` (all 14 heads estimated: a
  perfect-scene fault), 1 in `debussy__full_works__p0375__l3__c5` (the perfect scene's octava number box is at x 255, the image shows the "8"
  under the first note: a perfect-scene fault, the truth is right), 2 in `mozart__piano_concerto_21__p0009__l5__c2` (the reader's: the small
  notes that close a trino written before the semicorchea they overlap; format 4 rule 4 says after). One reader fault in 190 crops.
- Minor rows: `tie` 52 (no detector), `grupo` 29 and `column` 8 (follow the column differences above), `octava` 2.
- Worker's decisions beyond README section 4 (constants at the top of `read.py`): seconds that touch need opposite stems (or none) and a gap of
  at most 0.25 space; two units of one pentagrama share a column only when linked directly or through one unit of another pentagrama; two
  adornos that overlap more than half share a column; octava `start` before the first column of its pentagrama whose head centre is at or
  after the number's x0 (0.25 space slack; a number up to 2 spaces left of `lo` still starts in the crop), `end` after the last column whose
  heads end at most 0.25 space past x1; a clave or armadura left of every bar belongs to the first compás; armaduras of all pentagramas within
  4 spaces are one `key`, the larger count wins, a key after the last column is a courtesy one and dropped; a number covers its grupo, or the
  stems under its `bracket`, or a window of `n` stems centred on it when the grupo has more than `n`; `sm` decided per unit; dots on a head
  shared by two units go to both.
- Asked of 3B.3.1 (contract): `left` / `right` on adorno members (a sub-grupo of adornos is lost without them) and the covered `heads` of a
  number.
- The metrics do not count an extra `rest` line of a reading (truths omit some rests between hands).

## 4. The reader on the real scenes of granular val

`measure.py --scenes real`: the línea scene of 3B.3.1 (`scene-1`, `lineas-val/`), the crop's box from `index-val.json`, `lo, hi =
read.crop_bounds(...)`, outputs `/mnt/ssd2/aimpromptu/ocr/granular/reader/real/<crop>.ann` + `.boxes.json`. `causes.py`: `scene_diff(real,
perfect)` labels every difference `detector`, `segmenter` (bars), `reader`, `perfect-est`, `no-detector` (ties) or `unknown`; proof:
`scene_diff(perfect, perfect)` is empty on all 832. `draw.py`: one PNG per crop (green right heads, red heads of a critical difference, blue
other items, the differing truth and read lines under it). Tests: 100 passed (read 79, perfect, measure, causes).

| Run (`runs/`) | accuracy / intra-muestra / notas, all 190 | complete crops (123) | critical rows: scene / reader / perfect-est |
|---|---|---|---|
| `real-val-r1` | 0.1684 / 0.8211 / 0.9631 | 0.1870 / 0.8281 / 0.9794 | 105 / 467 / 16 |
| `real-val-r2` (línea-start clefs and key only in a crop that starts the línea) | 0.7737 / 0.9683 / 0.9631 | | |
| `real-val-r4`, `real-val-r5` (signs by height, below) | 0.8316 / 0.9809 / 0.9733 | 0.9024 / 0.9915 / 0.9879 | 78 / 7 / 15 |
| `real-val-r6`, `real-val-r7` (3B.3.1's `scene-2`: adorno `left` / `right`, number `heads`; `causes.py` fixed: an extra head the scene puton another place is the scene's) | 0.8316 / 0.9807 / 0.9730 | 0.9024 / 0.9915 / 0.9879 | 84 / 2 / 15 |
| `perfect-val-r3` (same code) | 0.9947 / 0.9983 / 0.9981 | 1.0 / 1.0 / 1.0 | 0 / 3 / 3 |
| train perfect (worker's run, same code) | 0.9875 / 0.9990 / 0.9988 | 1.0 / 1.0 / 1.0 | |

- r1: 455 of the 467 reader rows were `clef:extra` (327) and `key:extra` (128): the rule "a clave or armadura left of every bar belongs to the
  first compás" wrote the línea's start marks into every crop of a línea. Now a mark left of `lo` is written only when `lo` is the scene's first
  bar (within 2 spaces).
- Signs: on real scenes the alteración's `head` is often the neighbour in a staggered chord and its `place` wrong (e.g.
  `beethoven__sonatas_32__p0264__l7__c6`). Now a one-to-one cheapest assignment on the height in pixels (scipy `linear_sum_assignment`; a flat
  0.55 space above its head; the scene's `head` a bonus of 0.35 space). A bonus of 0.15 gave real val 0.8421 / 0.9824 / 0.9746 but train
  perfect 0.9844: 0.35 kept. Train perfect went from 0.9907 (after the trino fix) to 0.9875 with this change.
- Not to compare with pasajes val (0.896 / 0.988 / 0.983 of GPT-6.2 Sol v3 + post): another set of crops; 3B.3.5 measures there.
- The orchestrator looked at the drawing of `liszt__rhapsodies__p0007__l3__c2` (12 scene rows): small becuadros and sostenidos in a run of
  small notes in octaves missed or given to the other note of the octave: the labels `detector` are right.

## 5. What the reader still fails, and why

Scene-caused critical rows (r5, sent to 3B.3.1 with `causes.csv`): head figure 34, head sign 18, head missing 10, head extra 7, puntillos 5,
octava 2 + 1 extra, key missing 1; minor: grupo membership 109, size 39, stems 6, number missing 5.

Reader-caused rows in `real-val-r7` (critical 2, minor 57), none a general rule left. The 2 critical: a sign in
`rachmaninoff__piano_concerto_no3__p0008__l5__c4` (the real sign matches the perfect one) and an extra octava in
`liszt__rhapsodies__p0035__l1__c3-4`, both incomplete crops. In `real-val-r5` (before the `causes.py` fix) the reader had 7:
- `head:extra` 5, `octava:extra` 1: in incomplete crops (`rachmaninoff__piano_concerto_no3__p0008__l5__c4`, `liszt__rhapsodies__p0007__l3__c2`,
  `liszt__rhapsodies__p0035__l1__c3-4`) or after a head the scene put at a wrong place (`debussy__full_works__p0119__l6__c3`).
- `head:grupo` 33 (minor): 19 in the two crops above; consequences of wrong heads, signs or places, not of the grupo logic.
- `head:adorno` 13 (minor), 11 in `debussy__full_works__p0103__l5__c2`: the scene made 15 small notes `in_time` (the truth: `gr`); the format
  says a run of more than 8 is `sm`: the adorno detector's decision, not the reader's.
- `head:column` 7 (minor): the truth puts a nota de adorno in its own column although it overlaps a head of the other hand by more than half
  (`mozart__sonatas__p0075__l5__c1`; "adornos never join" is worse on train, 92 against 74 column rows); a middle voice at 43 % overlap that the
  truth joins (`rachmaninoff__sonatas__p0039__l1__c2`; no format rule).
- Never written: ties `~` (no detector; 52 minor rows on val).
- Open: the real scenes do not carry the new contract fields yet (adorno `left` / `right`, number `heads`); the reader uses them when present
  (tested on hand-built scenes only).
