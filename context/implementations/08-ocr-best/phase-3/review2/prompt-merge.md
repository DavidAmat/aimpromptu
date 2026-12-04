# Review round 2: the group rules merged into the prompts and tools (Opus 5.5, 2026-12-04)

Only AI agents read this file. Source: the "Prompt rule" and tool sections of `adorno-tamano.md`, `armaduras.md`, `acordes.md`,
`columnas.md`, `numeros.md`, `notas-duplicadas.md`, `figuras-y-alteraciones.md`, `tres-pentagramas.md`. Nothing committed.

## Changelog

| File | What changed |
|---|---|
| `aitu-backend/ocr/lab/prompts/transcriber.md` | **3 369 → 4 715 words (+40 %)**. Input: `CTX` is checked, not copied (clefs from `LINEA`, comment `# ctx: ...`; armadura counted sign by sign in both pentagramas, order F C G D A E B / B E A D G C F, comment `# key: CTX said .., counted ..`); new input `KEY HINT`. Step 2: check the five numbers (long lines across the crop; ledger row or línea gruesa is not a line). Step 3: list digits and silencios. Step 4: chords (count heads, no seconds on one side of a stem, never invent a head; ledger lines to the crop edge), short línea gruesa is not a head (double-looking beam, ganchos across a staff line), signs told by their strokes, every `gr` head checked (silencio / alteración is not a head), digits and 8/15. Step 5 "Sizes, measured" (`extent`, 0.75 / 0.85, left-over notes, small without a small pentagrama, a normal head is never `gr`: second voice). Columns: pentagramas named `U L X` top to bottom whatever their clefs, small ones `X`/`Y` (`staff-order`); one column rule in four ordered tests (segunda, overlap > half, nota colgando to the nearer column, nota de adorno over another pentagrama's note shares its column); filled + hollow heads on two stems = one column; the same note printed twice = one note, shorter figure. Figure table row and the `=` sentence follow. Grupos across two or three piano pentagramas, small pentagrama its own grupos (`grupo-ossia`). Printed numbers: only on notes joined by líneas gruesas, fingering is never a number, count check, a 3 over one head is fingering. Marks: octava needs its dashed line; the first `key` mark equals `key=`; a change of armadura at the crop start keeps the old ctx. Never written: fingering never `t`, never octava. Check list rewritten (8 items). |
| `aitu-backend/ocr/lab/prompts/pattern_finder.md` | 1 009 → 1 277 words. Input: name the pentagramas from the image (`U L` / `U L X`, small `X`/`Y`), `KEY HINT`. The context line: count the armadura sign by sign in both pentagramas, signs right of the yellow zone count, a recount note `key: counted 3b (...), KEY HINT 4b`; a change of armadura in the middle of the línea (a proposal after it gets the new ctx; one whose first compás prints it keeps the old). |
| `context/.../08-annotation-format.md` (sections 3 to 10 only; section 12 byte-identical) | 3: three piano pentagramas `U L X`, small ossia `X`/`Y`; the ctx is checked (clefs from the línea, armadura counted); a change printed at the crop start is not in `key=`. 4: the four ordered column tests, filled + hollow on two stems, the same note printed twice, no seconds on one side of a stem. 4.1: figure row, "measure, do not guess" (0.75), clearly small, silencio/sign never a small head. 5: grupos over two or three pentagramas, short línea gruesa never a head; 5.4 last line: two heads of one note = one note. 6: only on notes joined by líneas gruesas ("or the units under the bracket" removed), fingering and the count. 7: octava needs its dashed line; first `key` mark = `key=`; change of armadura. 9: fingering. 10: check list. No new syntax. |
| `aitu-backend/ocr/lab/prompts/images.py` | `find_lines`: staff lines from the peaks of rows over 80 % dark first; else the runs over 45 %, and of the sets of five evenly spaced runs the darkest and most even win (not the first from the top); a set with a line under half as dark as its darkest is refused. `warnings` kept. Context strip of `crop --context`: +3 staff spaces (was +1.5). `key_hint()`; `linea` and `crop` print `key_hint`. `pentagrama_names`: normal-size pentagramas `U`, `L`, `X` (a fourth `Y`) top to bottom whatever their role; small ones take the free names of `X`, `Y`; `pentagramas_text` annotates only the small ones. |
| `aitu-backend/ocr/lab/prompts/check_proposals.py` | Error when the línea ctx `key=` differs from the segmenter's `key` (`KEY HINT`); a warning when the finder's `note` says `key: counted <its key>`. |
| `aitu-backend/ocr/lab/gold.py` | `check` adds `lab_warnings`: `number-no-grupo`, `number-count` (not for a grupo that goes on outside the crop, not for one unit: the validator's `number-single`), `key-start`. |
| `aitu-backend/ocr/lab/prompts/README.md` | The segmenter stores `key` (the old text said it does not); `key_hint`, the key check, the naming rule, the wider strip, `KEY HINT` in both briefs, the three warnings. |
| `aitu-backend/ocr/lab/pilot/*.workflow.js` (prompt text only) | `DECIDE` text in the judge, check-and-fix and fixer prompts (structural tests, change an agreed text only when a scale 6 to 8 zoom shows it beyond doubt, name the stroke of a sign, short línea gruesa / silencio / fingering / octava); ctx check = clefs from LINEA + armadura counted; `KEY HINT` from a `key_hint` field of `todo.txt` / `finder-batches.txt` lines (the orchestrator must add that field). |
| `aitu-backend/ocr/tests/test_prompts_review2.py` (new) | 20 tests: `find_lines` (plain, beam on the top line + ledger row below = brahms p0019, faint print with a fainter row above = polonaise p0091, warning kept), `key_hint`, the finder key check (equal, error, recount warning), the three `gold.py check` warnings, `pentagrama_names` (6 cases). |

**Tests**: `ocr/tests` 676 passed, 72 skipped (CPU, cores 16-31).

## `find_lines` proof

Reference: the segmenter's lines of the línea (`y_left`/`y_right` interpolated at the crop centre, mapped with `box_pt` and 24 px per
space), every pentagrama wholly inside a crop, 1 425 accepted crops (script `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/prompt-merge/cmp_lines.py`, old = `old.json`, new = `final.json`, table of 21 crops `proof20.md`; as `runs/phase3/staff_vs_segmenter.py`):

| top line vs segmenter | old | new |
|---|---|---|
| within 0.25 space | 2 285 | **2 540** |
| 0.25 to 0.5 | 128 | 152 |
| 0.5 to 1.5 (a line off) | 86 | **30** |
| nothing near / no pentagrama | 437 | 214 |

Crops where the tool cannot name the pentagramas of the ctx: 305 → 136. Crops with a `warnings` line: 138 → 175 (more pentagramas found,
so more ledger rows one space beyond them). The remaining "line off" cases are the same in old and new, most in Rachmaninoff concerto 3
whose crops are not at 24 px per space (the reference is off, not the tool). No crop got worse beyond 0.05 space.

`brahms__works_2__p0019__l5__c4` (upper): segmenter 142.0; old 163.5 (+0.90, one line low: every head a third high); **new 139.5
(-0.10)**, F5 = 139.5. Twenty random accepted crops (seed 20261204): the same five lines in 18; better in 2
(`chopin__archive__piano_concerto_2-pdf__p0026__l3__c2` lower and `rachmaninoff__sonatas__p0085__l5__c1` upper: a pentagrama the old
tool missed); `rachmaninoff__piano_concerto_no3__p0034__l2__c4` is off in both (reference scale).

## Left out

- `numeros`: the open question (a bracket "6" over a negra and a beamed pair): left to the user.
- `figuras-y-alteraciones`: "the check prompt should stop discounting sign differences": only when the engine draws the printed signs.
- `notas-duplicadas`: the ontology definition of `cabeza-compartida` (not a file of this brief).
- `tres-pentagramas`: the open point of an ossia printed at normal size (`,small` or a new flag): not decided.
- `lab/gold.py` keeps its own `_pentagrama_names` for the old gold-set commands `page` and `cut` (not used by the dataset workers).
