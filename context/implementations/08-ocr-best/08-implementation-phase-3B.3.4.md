# 08. Phase 3B.3.4: the LLM as a checker (implementation notes)

Only AI agents read this file. Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 6.4. Orchestrator: Opus 5.5, started 2026-12-12.
Code `aitu-backend/ocr/lab/granular/checker/` (contract: its `README.md`), tests `ocr/tests/test_granular_checker*.py`, runs
`/mnt/ssd2/aimpromptu/ocr/granular/checker/`.

## 1. Start (2026-12-12)

- Branch `feat/ocr-best`; 3B.3.1 (scene), 3B.3.2 (reader), 3B.3.3 (checks) started minutes before, in the same folder.
- Codex meter at the start: 5-hour 0 %, weekly 0 % (plan plus).
- Read: 3.1.2 notes (Sol on Codex: ~0.35 % of the 5-hour window per crop with three images; the 2x tile per pentagrama v3 helped), 3.1.3
  notes (D16, a list of edits over e00c's reading: DROP, 248 critical against B16's 52, "a correction of e00c keeps e00c's errors"; the images
  are the cost, the output form a small part; B16 = one clean image at 16 px per staff space is the cheap reader).
- Granular val: 190 crops, 169 líneas (`lab.granular.det.silencios.known.crops_of("val")`); train 642, test 187 (not opened).

## 2. Agreements with the other sessions

- **3B.3.2 (reader)**: writes `<crop>.boxes.json` next to every `.ann` (perfect scenes and real): every head and mark of the `.ann` with its box,
  addressed by `line` (0-based line of the text, `ann 1` = 0), `part`, `unit`, `head` (lowest first), plus `id` (scene id) and `est` (box
  estimated). Folders `/mnt/ssd2/aimpromptu/ocr/granular/reader/perfect/` and `.../real/`; first perfect files "in a few hours".
  Until then `checker/boxmap.py` makes the same file from a truth and the OCR of today's heads.
- **3B.3.3 (checks)**: its `checks/edits.py` (`apply(ann_text, edits)`, ops place, sign, figure, dots, add-head, remove-head, add-unit,
  add-column, add-mark, remove-mark, clef; addresses by column among column lines, pentagrama, unit, head) is the back end of the checker's
  corrections; its `checks/plant.py` (`plant(ann_text, kind, rng) -> (text, record) | None`, kinds figure, place, alteracion, clave,
  puntillo, lost-note, extra-note, bar; `record.fix` = the edits that give the truth back) and the ready sets `planted-val.jsonl` replace an
  own planter. Doubts: `doubts(ann_text) -> [{column, pentagrama, compas, kind, why, fix, sure}]`.

## 3. Design (orchestrator)

- The LLM names a head box (`h7`) in each correction; the closed list is place, sign, figure (with puntillos), remove, add (chord, column,
  after). Code maps the id to the address and the correction to 3B.3.3's edits.
- Inputs v1: the clean crop at 16 px per staff space (B16's scale) + one patch per compás and pentagrama at 40 px per staff space with every
  head boxed and numbered (the 2x tile of v3 helped in 3.1.2), at most 8 patches; the listing one line per head; prompt `checker/prompt_v1.md`.
- Pilot sets: `p30` = 30 val crops, one planted error each, kinds in turn; `c10` = 10 other val crops, no error. Measure per correction alone:
  fix / break / none; keep the checker only when fixes > breaks and c10 stays near 0 breaks.
- Code by three Sonnet 5.5 subagents at once: (A) `boxmap.py` + `inputs.py`, (B) `run.py` (Sol through `codex_vision` with `sol.py`'s stops;
  Sonnet through `claude -p`), (C) `corrections.py` + `score.py`.

## 4. The code (3B.3.4.1; three Sonnet 5.5 subagents, 2026-12-12)

- `boxmap.py`: OCR head `x, y` are centres (drawn and checked); parser `Column.line` is 1-based (written as `line - 1`). OCR heads clustered
  in x (gap 14 px), annotation columns aligned to the clusters by a monotonic DP (a second apart may take two clusters), then heads one to
  one (same staff, place within 2, exact first); `=` heads copy their head's box. **190 val crops, 3 214 printed heads: exact 3 158 (98.3 %),
  1 step 12, 2 steps 1, estimated 43 (1.3 %, 16 crops: one crop with no OCR head, one with 8 of 16)**; 0.3 s for all. Files
  `checker/boxes/<crop>.boxes.json`.
- `inputs.py`: `build(...)` writes `prompt.txt`, `img1.png` (crop at 16 px/space), `img2..n.png` (patches at 40 px/space), `ids.json`
  (`{"h1": {column, pentagrama, unit, head, line}}`), `images.json`. Dry run on 8 val crops: ~1 700 image tokens a crop (px/780), 2.9k-5.9k
  prompt characters. Listing extra: `, small note` for `sm`; `rest` and `zzend` not listed.
  - Orchestrator's check of the patches (chopin minor_works p0019 l1 c4 img3): in a dense chord a label stood beside another head's box (h4
    beside h3's box, h7 beside h5's): a model would name the wrong head. Sent back: labels centred on their box's y, touching it, right or
    left, else a leader line; a code check that a label's nearest box is its own; patches at most 1 400 px wide (a wide compás split at a gap
    between columns; up to 12 patches).
- `run.py`: `ask(model, ...)`; Sol by `codex_vision.call` with `sol.py`'s stops; Sonnet by `claude -p --model claude-sonnet-5-5
  --output-format json --safe-mode --tools Read --allowedTools Read --permission-mode dontAsk --strict-mcp-config --mcp-config
  '{"mcpServers":{}}' --disable-slash-commands --no-session-persistence --system-prompt <one line>` in an empty work folder (`--bare` fails
  with the subscription login). Smoke (one train crop, "how many heads"): Sol 5.2 s, 1 605 input + 9 output, right (11); Sonnet 5.7 s,
  ~4.3k input (cache), 381 output, 2 turns, $0.014, right. One repair call when the answer is not JSON or names unknown ids. 12 tests.
- `corrections.py` + `score.py`: 59 tests with the real `checks/edits.py`. A no-op correction is refused ("no change"); `place.to` is a bare
  letter and octave; greedy joint apply (each correction kept if it still applies with those kept). `edits.apply` refused two edits of one
  unit (figure + dots): worked around (dots first, in its own call); 3B.3.3 then allowed two edits of different fields on one unit.
- Later: `inputs.py` labels centred on their box's y and touching it (right, else left, else a leader line), `label_failures` check (0 on
  every crop built so far); patches at most 1 400 px (a wide compás split at its widest middle gap), up to 12. Checked zoomed by the
  orchestrator (chopin p0019 img3, mozart p0092 img2): every label beside its own box. 16 tests.

## 5. The pilot sets (3B.3.4.2; `checker/sets.py`)

- From 3B.3.3's `planted-val.jsonl` (seed 20261212): **p30** = 5 crops per kind for figure, place, alteracion, puntillo, lost-note,
  extra-note (clave and bar left out: no correction of the closed list can fix them); **c10** = 10 other val crops, truth unchanged. Box file
  of each = `boxmap` on the proposed (planted) text. Inputs `inputs/<set>/<variant>/`.
- Before any correction: p30 42 critical differences (an error on a chord counts per head), notas 0.917, accuracy 0; c10 0.

## 6. Pilot round 1: prompt v1 (2026-12-12, 14:11-)

**Sonnet 5.5** (`claude -p`, 40 calls, ~11 s a call, 3 at once; tokens per call ~4.4k cache creation + 4.8k cache read, ~1.6k output):

| set | crops fixed | corrections fix / break / none / refused | critical before -> after | notas before -> after | accuracy |
|---|---|---|---|---|---|
| p30 | **25 of 30** | 24 / 2 / 2 / 0 | 42 -> 9 | .917 -> .982 | 0 -> .833 |
| c10 | (1 crop broken) | 0 / 1 / 0 / 0 | 0 -> 1 | 1 -> .994 | 1 -> .9 |

The three breaks, looked at zoomed by the orchestrator:
- c10 debussy p0359 l1 c3: `sign h2 -> b`: the print is a becuadro (small, a nota de adorno): a model error (natural read as flat).
- p30 schumman piano_works_2 p0222 l5 c3 (lost D3 of the bass grupo): `add after h4` made a new column; the truth puts it in the column of
  U's F4 (h6). The model sees one pentagrama per patch and cannot tell the vertical line.
- p30 beethoven piano_compositions_ii p0285 l6 c4 (lost `#F4:4`): `note "F4"` while its `why` says F#4: the sign was dropped (effect none).
Fixes: (1) code (`corrections.py`): an `add after` goes into the only column between `beside` and the next head of its staff when there is
exactly one (one test); it does not fire on the Schumann case (two columns between), so (2) prompt v2: the missed note's vertical line from
image 1, `where: column` beside a head of any staff on it; `note` carries its printed sign; accidentals and places judged on the patches
(natural vs flat described).

## 7. Pilot round 2: prompt v2 (Sonnet), and Sol

| Sonnet | p30 crops fixed | p30 fix / break / none | p30 critical | p30 notas after | c10 broken | real: fix / break | real critical | real acc / intra / notas after |
|---|---|---|---|---|---|---|---|---|
| v1 | 25 | 24 / 2 / 2 | 42 -> 9 | .982 | 1 | | | |
| **v2** | **27** | 26 / 1 / 3 | 42 -> **4** | **.992** | 1 (the same becuadro) | 32 / 11 | 101 -> 77 | .832 / .983 / .980 |

- The one p30 "break" of v2 (schubert p0132) is a pair of corrections that fix the error together (after = 0); alone, one of them breaks.
- c10 debussy p0359: the orchestrator cut the sign at 4x: a becuadro (left stroke up, right stroke down); the truth is right, Sonnet wrong in
  v1 and v2.
- **GPT-6.2 Sol (low), v1**: OpenAI throttled the account at 14:3x-14:51 (`429 Too Many Requests` in a call's error; six calls hit the 420 s
  timeout; calls that did answer took 5-8 s or ~175 s) with the meter at 3 %: the run stopped itself after 22 of 30 p30 crops (34 calls,
  86k input tokens). **Compared on what it answered** (p30 22 crops + repairs, c10 4): fix / break / none 23 / 11 / 1 on p30 (Sonnet v1
  24 / 2 / 2); on the same p30 crops Sol leaves 20 critical differences of 37, Sonnet v1 6; c10 0 breaks (2 refused corrections). **Sol
  (low) is the weaker checker** (it breaks right notes ~5 times as often) and was throttled: the checker is Sonnet 5.5 from here.

## 8. The real readings of 3B.3.2 (3B.3.4.4, first pass; 2026-12-12 ~14:40)

- `reader/real/<crop>.ann + .boxes.json` (190 val crops, from 3B.3.1's real scenes), copied to `inputs/real/v2/` (`sets.py --set real`; the
  source is rewritten by later scene versions). My score of the copy = the reader's: **0.8316 / 0.9809 / 0.9733**, 32 crops with a critical
  difference, 101 critical differences (85 rows of 3B.3.2's `causes.csv`: figure 39, sign 20, missing 14, extra 12, puntillos 5, octava 7).
- **Sonnet v2** (190 calls, 2 886 call-seconds, ~16 min at 3 at once; 0.94M cache creation + 0.96M cache read input, 0.34M output tokens):
  critical 101 -> 77, notas .9733 -> .9798, intra .9809 -> .9828, **accuracy .8316 -> .8316** (8 crops fixed, 8 right crops broken).
  By op (fix / break / none): figure 16 / 3 / 0, place 4 / 0 / 1, remove 5 / 0 / 0, **sign 4 / 5 / 0**, **add chord 3 / 3 / 0**.
- The orchestrator's look at 3 broken signs (3x): beethoven piano_compositions_ii p0292 l5 c3 h2 (a becuadro read as bemol), mozart sonatas
  p0075 l5 c4 h3 (a becuadro, hard), beethoven sonatas_32 p0264 l7 c8 h1 (no sign just left of the head; the signs further left are other
  notes'): model errors, truths right.
- Misses: a few crops hold most of them. liszt rhapsodies p0007 l3 c2 (15 -> 11): a run of octaves where the scene gave the sign to one head of
  each pair only (10 sign errors); 3B.3.3's doubts have no octave-pair check: proposed to 3B.3.3. rachmaninoff concerto_3 p0008 l5 c4 (12 ->
  10: missing / extra heads), liszt rhapsodies_ii p0014 l6 c9 (9 -> 8: figures), debussy p0125 l1 c1-2 (9 -> 6).
- Remedy being built (Sonnet 5.5 subagent, `verify.py`): every `sign` and `add` correction gets one more Sonnet call on a 3x zoom around the
  head with a neutral question (which accidental is printed just left of the red head / which heads are on this stem / is there an unboxed head
  to the right); kept only when the answer agrees. Runs `sonnetver-v2`.

## 9. The verification step (`verify.py`, Sonnet 5.5 subagent; runs `sonnetver-v2`)

- Every `sign` and `add` correction of the first call gets one more Sonnet call: a 3x cut of the crop around the head (4.5 spaces left, 1.5
  right, 2.5 above and below; `add` 3 above and below, `column`/`after` 4 right), one red box, a neutral question (which accidental just
  left of the red head; which heads on this stem, as offsets; is there an unboxed head right of it). Kept only when the answer agrees. An
  `add column/after` on another staff than its `beside` head is rejected with no call. 23 tests.

| run | real: crops better / worse | fix / break / none | critical | acc / intra / notas | p30: fixed | p30 critical | c10 broken |
|---|---|---|---|---|---|---|---|
| sonnet-v2 | 19 / 8 | 32 / 11 / 1 | 101 -> 77 | .832 / .983 / .980 | 27 | 42 -> 4 | 1 |
| **sonnetver-v2** | 17 / 4 | 29 / 4 / 1 | 101 -> **74** | **.847 / .984 / .981** | 25 | 42 -> 6 | 1 |

- Verified 15 corrections on real (5 kept), 10 on p30 (6 kept), 1 on c10 (kept): 26 calls, 166 s. On real it rejected all 4 breaking signs
  and 3 of 3 breaking chord adds, and lost 2 fixing signs (chopin etudes p0057 l5 c2 h12, h13: they fix together) and 1 add (liszt
  rhapsodies p0088 l3 c4: the verifier listed -3, -1, 0 for a head at -2). On p30 the cross-staff rule cost the schumman p0222 fix.
- The breaks left: beethoven piano_compositions_ii p0292 l5 c3 h2 and c10 debussy p0359 h2: the verifier also reads a bemol. The orchestrator
  looked at the verifier's image of the first: a becuadro (left stroke up, right stroke down) on F in a key of one sostenido; the truth
  `nF1,nF2` is right. A blind spot of the model on these small, thick prints, not of the question.
- **First real gain on whole crops: accuracy .8316 -> .8474 on the 190 real readings.**

## 10. Doubts in the prompt (3B.3.4.3, first part): prompt v3

- `prompt_v3.md` = v2 + one paragraph (a doubt is a hint, about one bar in eight of a right reading gets one). The inputs list, under the
  heads, the SURE doubts of 3B.3.3 (`doubts(text)`, `sure` true; round 2 of doubts.py), each with the head ids of its column and pentagrama,
  or "bar k" for a doubt about a whole compás (`inputs.doubts_block`). Crops with at least one sure doubt: p30 7, c10 2, real 35 of 190.
- Running: Sonnet v3 on p30, c10, real (240 calls).
- **Sonnet v3** (240 calls): p30 27 fixed, critical 42 -> 5 (v2: 4); c10 1 broken; **real: critical 102 -> 85** (the copy of the reader's files
  made for v3 was a later version: 102 before, not 101), accuracy .837, intra .980, notas .977; figure fix / break **11 / 10** (v2 16 / 3):
  the doubts about a grupo's or a compás's length push the model to change right figures. **v3 DROP.**

## 11. One doubt at a time (3B.3.4.3, second part; `doubt_ask.py` + `prompt_doubt.md`, Sonnet 5.5 subagent)

- One Sonnet call per sure doubt with a column (3B.3.3's final doubts, octave-sign included): image 1 + the patches of that compás and
  pentagrama, the listing of that compás and pentagrama only (with `col N`), the doubt's `why`, its fix in words as "the rule's guess", the
  closed list, corrections only on the heads listed; "a doubt is often a false alarm". Asked: real 56 doubts in 29 crops, p30 13 in 7, c10 3
  in 1 (72 calls, 0 repairs). 10 tests.
- Doubt calls alone: real 12 fix / 1 break, **0 right crops broken** (octave-sign 11 asked: 5 fix, 0 break; sign-key-few, chord-heads,
  chord-span, number-few: no correction, rightly); p30 4 fix / 2 break; c10 0 corrections. Every `add` they made broke (4 of 4).
- Combined (`combine.py`: runs in order, first per head wins, ops dropped per run):

| run | real: crops fixed / right crops broken | fix / break | critical | acc / intra / notas | p30 fixed, critical | c10 broken |
|---|---|---|---|---|---|---|
| reader (no checker) | | | 101 | .8316 / .9809 / .9733 | 0, 42 | 0 |
| sonnet-v2 (full pass) | 8 / 8 | 32 / 11 | 77 | .8316 / .9828 / .9798 | 27, 4 | 1 |
| sonnetver-v2 (+ verify sign, add) | 7 / 4 | 29 / 4 | 74 | .8474 / .9844 / .9807 | 25, 6 | 1 |
| sonnetplus-v2 (v2 + doubt calls) | 9 / 8 | 36 / 11 | 70 | .8368 / .9837 / .9820 | 26, 5 | 1 |
| **best-v2 = sonnetver-v2 + doubt calls without add** | **9 / 4** | **35 / 4** | **65** | **.8579 / .9856 / .9835** | 25, 6 | 1 |

- Calls of best-v2 on real: 190 (full pass) + 15 (verify) + 56 (doubts) = 261 for 190 crops.

## 12. Two passes: agreement and union (`agree.py`, the run `sonnet-v2b` = a second v2 pass on the same inputs)

| run | real: fixed / right broken | fix / break | critical | acc / intra / notas | p30: fixed, critical | c10 broken |
|---|---|---|---|---|---|---|
| sonnet-v2 | 8 / 8 | 32 / 11 | 77 | .8316 / .9828 / .9798 | 27, 4 | 1 |
| sonnet-v2b (the same prompt, again) | 7 / 8 | 32 / 9 | 72 | .8263 / .9830 / .9813 | 24, 12 | 2 |
| best-v2 | 9 / 4 | 35 / 4 | 65 | .8579 / .9856 / .9835 | 25, 6 | 1 |
| bestagree-v2 (verified pass ∩ v2b, + doubts) | 7 / 3 | 33 / 3 | 66 | .8526 / .9853 / .9832 | 22, 13 | 1 |
| bestunion-v2 (best-v2 + v2b's figure, place, remove) | 10 / 4 | 37 / 4 | 61 | .8632 / .9860 / .9848 | 24, 8 | 2 |

- Run-to-run spread of one pass: on real small (77 vs 72 critical), on p30 large (4 vs 12): p30's single-run numbers are rough.
- Agreement: DROP (loses fixes, removes one break). Union: a small gain on real for 190 more calls, but 2 of 10 clean crops broken and p30
  worse: not kept. **The kept checker is best-v2** (README section 8).

## 13. End of the subphase (2026-12-12)

- Kept: Sonnet 5.5, prompt v2, full pass + `verify.py` (sign, add) + `doubt_ask.py` (sure doubts, no add), `combine.py`. Real readings of
  granular val: **.8316 / .9809 / .9733 -> .8579 / .9856 / .9835**, critical 101 -> 65, ~1.4 calls a crop.
- For 3B.3.5: the reader's real files are rewritten by later scene versions: rebuild the inputs (`sets.py --set real --variant v2`) and run the
  steps again (README section 8). Granular test and pasajes val are read only there.
- Calls of this subphase: Sonnet 829 (11 595 call-seconds, $27.97 at API prices on the subscription), GPT-6.2 Sol 42 (Codex 5-hour meter 3 %,
  weekly 0 % at the end). No Haiku, no OpenCode.
- Tests: `ocr/tests/test_granular_checker_{inputs,run,corrections,verify,doubt,combine}.py`, 125 passed (CPU, cores 29-31).
- Left open: the 4 breaks of best-v2 on real (3 figures not looked at: chopin minor_works p0019 l1 c4 h2, chopin rondeaus p0113 l2 c2 h2,
  schumman piano_works_2 p0007 l5 c3 h8; the becuadro of beethoven p0292); the patches show one pentagrama, so a missed note on the other hand's
  vertical line is hard to place; FIX_AUTO `same-head` of 3B.3.3 can run before the checker (not done here: it changes the line indices of
  the box file).
