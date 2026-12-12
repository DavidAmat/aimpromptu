# 08. Phase 3B.3.3: the musical checks (implementation notes)

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 6.3. Code: `aitu-backend/ocr/lab/granular/checks/` (contract: its `README.md`).
Tests: `ocr/tests/test_granular_checks*.py`. Outputs: `/mnt/ssd2/aimpromptu/ocr/granular/checks/`. Only AI agents read this file.

## 1. Start (2026-12-12)

- Session: Opus 5.5 orchestrator, 3B.3.1, 3B.3.2 and 3B.3.4 running at the same time in the same tree. CPU cores 26-28, 3 threads.
- Truths: the crops of granular `train` and `val` (page group of `lab/granular/tiles.py` + `dataset/granular/splits.csv`, from the
  pasajes `train` + `dev` crops of `splits-3.1.csv` with a `.ann`): train 642 crops (714 `bar` lines), val 190 (203). About 1.1 compases
  a crop, so the checks that need several compases (a metre voted over the crop) seldom have data here; in the app a whole línea is read.
- The older duration check `lab/ocrs/layer1_check.py` (3.1.4.4: fail recall 6-21 % at 3-5 % false alarms on crops) is reused through
  its `analyse()` timeline, not copied.

## 2. Decisions (orchestrator)

- **Contract** (`checks/README.md`): `column` = 0-based index among the column lines only (as `placed_heads`); marks by `line` in
  `Annotation.lines`. A fix is a list of edits with a closed set of ops (`place`, `sign`, `figure`, `dots`, `add-head`, `remove-head`,
  `add-unit`, `add-column`, `add-mark`, `remove-mark`, `clef`), addresses on the given annotation. 3B.3.4 agreed (message 2026-12-12) to
  use the same `edits.apply` for its LLM corrections and `plant` for its planted errors (signature asked by 3B.3.4:
  `plant(ann_text, kind, rng) -> (new_text, record)`).
- **Planted kinds**: the seven of the plan plus `bar` (a lost or added bar line: critical, and 3B.3.1 has no bar line detector). An
  octava lost is not a kind: heads are written as printed, so a missing `8va` mark changes no head and no music check can see it.
- **FREQ** (the weight of each kind in a mixed set), from the critical rows of `08-implementation-subphase-3.1.3.md` section 5 (try2 +
  m3 val + Sol v6 dev, 608 rows): a head written twice (rules 1, 3 and the "same note printed twice" 16) -> `extra-note`; clef cascade,
  ctx clef and line-start clefs (72 + 28 + 24) -> `clave`; second stem lost or added and beam counts (48 + 35) -> `figure`; ledger and
  1-2 steps (36 + 20) -> `place`; sign on the wrong head, missed, kind (17 + 12 + 10) -> `alteracion`. Moved toward a detector reader
  (fewer doubled heads, more lost heads and figures, a share for puntillos and bar lines): extra-note 0.22, figure 0.20, clave 0.15,
  place 0.15, alteracion 0.12, lost-note 0.08, puntillo 0.04, bar 0.04.
- **Tuning set**: thresholds are tuned on train truths only; val truths are reported once per check version, as the held-out number.
  A fire on a truth counts as a false alarm (truths are almost right; a fire that looks like a truth error is listed, the dataset is
  frozen).
- Subagents (Sonnet 5.5): A = `data.py`, `edits.py`, `plant.py`; B = `doubts.py`; then C = `measure.py`.

## 3. The edits and the planted errors (task 3B.3.3.1; Sonnet 5.5 subagent A)

- `checks/data.py` (`crops(split)`: train 642, val 190; `test` raises), `checks/edits.py` (`apply`, `OPS` = README section 2 plus
  `again`, a head -> `=head`, added for the fold "both units on grupos" of `lab/llmview/dedupe.py`), `checks/plant.py` (`plant`,
  `plant_mixed`, `KINDS`, `FREQ`, CLI). Tests: `test_granular_checks_edits.py` 48, `test_granular_checks_plant.py` 20 (33 s).
- Contract changes during the work: figure + dots (place + sign) on one unit (head) allowed in one list (asked by 3B.3.4); `again`.
- **Property test** on every train + val truth and every kind: 6 573 planted cases, planted != truth and
  `canonical(apply(planted, fix)) == canonical(truth)` in all, no new validator problem. `apply` refuses new validator errors; `plant`
  also refuses new warnings (truths: 4 `zzend-alone`, 1 `grupo-mixed-size` warnings).
- Planted sets (seed 20261212), `/mnt/ssd2/aimpromptu/ocr/granular/checks/planted-{train,val}.jsonl` and `planted-mixed-*.jsonl`:

| kind | train (no site) | val (no site) | variants (train) |
|---|---|---|---|
| figure | 632 (10) | 183 (7) | blanca-negra 153, gancho-added 140, gancho-missed 64, linea-added 200, linea-missed 75 |
| place | 637 (5) | 190 | down-1 208, down-2 89, up-1 262, up-2 78 |
| alteracion | 637 (5) | 190 | added 342, missed 163, next-head 31, other-kind 101 |
| clave | 637 (5) | 190 | ctx 390, lost 140, mark 107 |
| puntillo | 637 (5) | 190 | added 522, missed 115 |
| lost-note | 637 (5) | 190 | column 176, head 175, unit 286 |
| extra-note | 637 (5) | 190 | chord 268, new-column 143, twice 226 |
| bar | 620 (22) | 176 (14) | added 590, lost 30 |

- Interpretations: record addresses are the truth's, except what exists only in the planted text (an added head or unit, an added bar);
  a lost clef change is planted as `remove-mark` + renamed heads and fixed by `add-mark` + `place` edits (the `clef` op needs an existing
  mark); `add-mark` / `add-column` go after the marks already in their gap, so some fixes remove and re-add the marks after them; nothing
  is planted on a part holding an `=` head. "bar lost" is rare: most bars are the last line of a crop.
- Eye check by the orchestrator: 20 val cases, one per (kind, variant), truth against planted: each changes one thing as named and its
  fix is the inverse. The writer rewrites untouched lines (tag order, comments dropped): canonical-equal, so a field `truth_written`
  is added for line diffs.
- 3B.3.4 told (2026-12-12): it uses `edits.apply` for its LLM corrections and `planted-val.jsonl` for its pilot.

## 4. The checks (task 3B.3.3.2; Sonnet 5.5 subagent B), first version

`checks/doubts.py`: `doubts(ann_text, strict=False)`, `compases(ann_text)`, `KINDS`, `KINDS_SURE`, `FIX_AUTO`; CLI `--split train`.
Tests `test_granular_checks_doubts.py` 29. Time from `layer1_check.analyse` (imported). 26 kinds; thresholds tuned on train truths
(642 crops, 712 compases; only 75 compases are not the first of their crop and 33 lie in annotations of 3 or more compases, so the
kinds that need several compases have almost no false-alarm data here):

| kind | rule | fires on train truth compases |
|---|---|---|
| annotation / annotation-warning | validator error / warning | 0 / 0.6 % |
| overlap | a note still sounding when the next of its voice or grupo starts (layer1_check) | 5.9 % (22 of 42: one hand in a printed tuplet) |
| empty-staff | ctx names X/Y with no note (layer1_check) | 0.4 % |
| hands-differ | the pentagramas of a closed compás end at different times | 34 % (a hand that rests: silencios not written) |
| hands-over | hands-differ and the longest hand longer than the mode of the compás lengths (>= 3 compases) | 0.1 % |
| hands-one-change | hands-differ and one figure x2, /2 or one puntillo of the last unit of a hand evens them | 20 % |
| compas-length | a closed compás 2x or 1/2 the mode of the others (>= 3 compases) | 0.1 % |
| grupo-grid / grupo-beat | an unnumbered grupo not a whole number of corcheas / negras | 15 % / 42 % |
| number / number-few / number-missing | t=n over more columns than n / fewer (no puntillo) / a grupo that a number would fit | 0.1 % / 1.0 % / 5.1 % |
| same-head | one letter+octave written plainly twice in one part of a column; fix = the dedupe fold | 0 % |
| far-note | a head more than 11 steps from every head of the column before and after (its pentagrama) | 1.8 % (9: 3.9, 10: 3.1, 12: 0.8) |
| clef-jump | the median pitch of a pentagrama moves by >= 11 steps (3 columns before / after) and stays | 2.7 % (12: 1.7) |
| clef-order | U below L in more than half of >= 3 columns with both | 0.7 % |
| ledger-far | >= 2 heads with >= 3 ledger lines and more than half of a pentagrama's heads in a compás | 2.2 % |
| chord-span / hand-span / chord-heads | a unit > 9 steps / a hand's column > 13 steps / > 5 heads in a hand | 0.6 / 2.0 / 0.3 % |
| bar-last / bar-empty | columns after the last bar / two bars with nothing between | 0.8 / 0.1 % |
| sign-key / sign-repeat / natural-useless | a sign that repeats the armadura / the compás / a useless becuadro | 7.6 / 7.0 / 15.7 % (courtesy signs) |

## 5. The measure (task 3B.3.3.3; Sonnet 5.5 subagent C), round 1

`checks/measure.py` (`measure(split)`, CLI; val reads the sure set from `measure-train.json`), tests `test_granular_checks_measure.py`
8. Out: `/mnt/ssd2/aimpromptu/ocr/granular/checks/measure-{train,val}.{md,json}`. Train 10.5 s, val 2.3 s; 0 crashes.
Counting: a doubt is **new** when its (kind, compás) is not among the truth's doubts (bar cases: the truth's compases renumbered); found
= a new doubt in the planted compás (bar: that one or the next); pinned = also column within 1 and same pentagrama.

- `KINDS_SURE` (train false alarms <= 2 % of compases), 15 kinds: annotation, annotation-warning, bar-empty, bar-last, chord-heads,
  chord-span, clef-order, compas-length, empty-staff, far-note, hand-span, hands-over, number, number-few, same-head. On val all at
  <= 2.5 % (chord-span 2.5 %: 5 fires in 202 compases).
- Recall, % any doubt / sure doubts (train | val): figure 51 / 0.2 | 59 / 0; place 5 / 1 | 7 / 1; alteracion 28 / 0 | 29 / 0 (missed
  2-3 / 0); clave 35 / 18 | 27 / 14 (lost 6 / 1); puntillo 62 / 1 | 62 / 1; lost-note 29 / 3 | 26 / 2 (head of a chord 1 | 4); extra-note
  48 / 38 | 45 / 34 (twice 100 / 100, chord 6 | 1); bar 33 / 0.2 | 39 / 1. FREQ-weighted: **train 36.1 / 11.4, val 36.5 / 9.8** (mixed
  set: 36.6 / 11.3, 41.0 / 10.5).
- Fixes: only `same-head` proposes one; train 225 right, 6 wrong (3 the wrong copy removed, 2 a chord head that duplicates another
  unit's, 1 a place moved onto another head), 0 breaks on truths: 97.4 %; val 60 / 3: 95.2 %. `FIX_AUTO` empty.
- Reading: almost all of "any" comes from duration kinds that fire on 15-42 % of right compases (silencios are not written, crops of
  one compás give no metre). Pitch errors inside the staff (a place one off, a head of a chord lost or added, a sign missed) are almost
  invisible to music rules: they are the LLM checker's (3B.3.4) and the detectors' to catch.

## 6. Round 2 of the checks (subagent B; tuned on train, val once)

- `same-head` fix abstains on ambiguous folds (a signed copy that sounds different, a redonda with another figure); both copies on
  grupos -> `again`. Train 208 right / 1 wrong / 0 breaks (99.5 %), val 54 / 0. The one wrong: a head added to a grupo chord whose lone
  plain unit holds the same head (looks like the common "twice"). **`FIX_AUTO = {same-head}`**.
- `overlap` now leaves out compases with a printed number, a trino or a small note (the old rule kept as `overlap-any`): train false
  alarms 5.9 -> 1.4 %, recall a little lower (figure 12.8 -> 10.6 %, puntillo 13.3 -> 11.6 %). Leaving out every `time-conflict` compás
  removes all recall (every overlap comes with a conflict).
- New: `compas-odd` (a closed compás, not the first of a línea, whose length is not in {3/2, 2, 5/2, 3, 4, 9/2, 5, 6} negras): 13.8 %,
  not sure (bar 57 %, puntillo 27 %, figure 19 % recall); its fix only when the one repairing edit is a puntillo (76 %). `compas-fix`
  (one edit evens the hands and makes the length plausible) 5.6 %, fix precision 15 %: no fix. `grupo-odd-one` (>= 3 stems, one figure
  differs, not first or last) 1.0 %, fix 50 % on train (legit odd grupos of a few mazurka crops repeat over their planted copies).
  `puntillo-odd-one` 0.42 % (puntillo 34 %, fix 89 %), `bar-in-grupo` 1.26 % (bar 56 %, fix `remove-mark` 81 %), `clef-range` (U treble
  with median below step 20, L bass above 38) 0 %, `sign-key-few` / `natural-useless-few` (at most 2 / 1 printed signs in the compás)
  1.40 / 1.26 %. Tried and dropped: an outlier against a repeated pattern for `place` (1-5 % recall), chord seconds (15.6 % false
  alarms), `time-conflict` and grid kinds (>= 9 %).
- `KINDS_SURE` (22): annotation, annotation-warning, bar-empty, bar-in-grupo, bar-last, chord-heads, chord-span, clef-order,
  clef-range, compas-length, empty-staff, far-note, grupo-odd-one, hand-span, hands-over, natural-useless-few, number, number-few,
  overlap, puntillo-odd-one, same-head, sign-key-few. Val over 2 %: chord-span and overlap 2.5 % (5 fires in 202 compases).
- **The union** (checked by the orchestrator): a right compás with at least one sure doubt: train 98 / 717 = 13.7 %, val 24 / 202 =
  11.9 %. Each kind passes the plan's 2 % rule, but a sure doubt is a strong hint, not a proof; 3B.3.4 told.
- Sure recall, FREQ-weighted: **train 11.4 -> 23.6 %, val 23.2 %** (mixed set 25.1 / 27.1 %; pinned sure val 20.0 %). Per planted kind
  (train): bar 58.7, extra-note 43.8, puntillo 41.1, figure 22.0, clave 22.1, alteracion 13.3, lost-note 4.6, place 2.0 %.
- Speed: `doubts()` 1.4 ms per crop median, 278 ms max (the compás fix search); the measure on train takes ~4 min.
- Tests: doubts 43; one assertion of `test_granular_checks_measure.py` narrowed by the orchestrator (it expected no find on a lost bar,
  and `compas-odd` now finds it). All 119 checks tests pass.
- 3B.3.4 proposed (from the real reader output of 3B.3.2 on a Liszt run in octaves: 10 sign errors in one crop, no doubt) a check on
  octave pairs: round 3.

## 7. Round 3: octave pairs (proposed by 3B.3.4), and the final set

- `octave-sign`: two heads of one column and pentagrama, same letter, 7 or 14 steps apart, whose sounding alteración differs (printed
  sign, else the last sign of that letter and octave earlier in the compás, else the armadura); no neighbour pair needed
  (`OCTAVE_NEIGHBOURS = 0`; 1 or 2 neighbours: 0.1 / 0 % false alarms, recall 1.3 / 0.7 % instead of 2.0 %). Train 0.28 % of compases,
  val 0. Finds 9.7 % of the planted sign errors (next-head 23 %, other-kind 14 %, added 9 %, missed 6 %). Its fix (give the bare head
  its pair's sign) was right 11 / wrong 56: most planted errors add a sign, so no fix.
- `octave-place`: in a run of >= 4 octave columns, two heads 6 or 8 steps apart. Train 1.83 %, but 12 % of the union of sure doubts
  for 2.5 % of the planted place errors: **kept as a doubt, not sure** (orchestrator). Its fix (the head that breaks its line's
  motion) 7 right / 128 wrong: none.
- `measure.py --sure-from-doubts` counts the chosen `KINDS_SURE` (not the 2 % proposal) as sure.

**Final (2026-12-12)**: 23 sure kinds (`doubts.KINDS_SURE`), `FIX_AUTO = {same-head}`, 0 crashes, `doubts()` 1.4 ms a crop median.

| | train | val (held out) |
|---|---|---|
| right compases with >= 1 sure doubt (the union) | 99 / 717 = 13.8 % | 24 / 202 = 11.9 % |
| planted errors found, FREQ-weighted: any kind / sure kinds / sure and pinned | 42.9 / 25.2 / 21.9 % | 44.0 / 24.7 / 21.5 % |
| mixed set, sure | 26.2 % | 27.1 % |
| `same-head` fix | 208 right, 1 wrong, 0 breaks | 54, 0, 0 |

Recall per planted kind, any / sure (train | val): figure 58 / 22.0 | 67 / 23.0; place 8 / 3.6 | 9 / 4.7; alteracion 37 / 22.8 | 41 /
27.9; clave 35 / 22.4 | 27 / 18.9; puntillo 73 / 41.1 | 74 / 37.9; lost-note 33 / 4.9 | 35 / 6.3; extra-note 52 / 44.4 | 49 / 40.0; bar
86 / 59.2 | 90 / 60.8 %.

## 8. What is left, and for whom

- **What music rules cannot see**: a head one step off inside the pentagrama (place 4-5 % sure), a head of a chord lost or added
  (lost-note/head ~1-4 %, extra-note/chord ~1-6 % any), a missed sign (6 %), a lost clef change in a crop where the jump stays in
  range (clave/lost 6 %). These go to the LLM checker (3B.3.4) and to the detectors.
- **The kinds that need several compases** (`hands-over`, `compas-length`, the metre) have almost no data on crops of ~1.1 compases;
  on whole líneas (the reader of 3B.3.2 and the app) they get the metre from the other compases. 3B.3.5 measures them on real líneas.
- **The fixes with no LLM**: only `same-head`. `bar-in-grupo` (81 %), `puntillo-odd-one` (89 %), `compas-odd` puntillo (76 %),
  `grupo-odd-one` (50 % on train, 31 / 0 on val) give their fix as a proposal in the doubt for the LLM, never applied alone.
- Not measured here: the doubts on the real readings of 3B.3.2 (3B.3.5's step "what each step gains").
- Subagents: 3 Sonnet 5.5 (A edits + plant, B doubts in 3 rounds, C measure). No Haiku, no GPT-6.2 Sol, no GPU.
