# Review round 3: the group rules merged into the prompts and the format (Opus 5.5, 2026-12-04)

Only AI agents read this file. Source: section 2 of `review3/README.md` (the user's rules) and the "Prompt rule" and "Format"
sections of the 8 round-3 reports. Nothing committed, no `.ann` and no engine file touched. Backups of the files before the
merge: `/tmp/claude-1000/s/644000635258/scratchpad/*.before.*` (session scratchpad; `git diff` shows the same).

## Changelog

| File | Words before → after | What changed |
|---|---|---|
| `aitu-backend/ocr/lab/prompts/transcriber.md` | **4 715 → 5 063 (+348)** | Step 3: only a column of silencios is written (`rest`). Step 4: hollow head in a blurred scan (two white pieces = one head; any white makes it hollow); a staff line meeting a stem under a línea gruesa is not a short línea gruesa; look left of every head for its own sign (ligadura, staff line; 𝄪 = small thick `x`); a sign on a note the armadura already alters is most often a becuadro (replaces the courtesy-sign parenthesis, which the Sign bullet already says). Step 5: every clearly small head is `gr`/`gr/`/`sm`, also in a run beamed like normal notes. Columns: name every pentagrama, also a fourth one cut by the edge; a pentagrama whose dotted line goes to the next línea is that línea's; `lines` measures a small one; "silencios are never written" → a silencio on a head's vertical line is not written, a vertical line of silencios with no head is a `rest` line. Test 2 "(but see test 3)"; test 3 = nota colgando **or a voice that touches or stands just beside the other voice** → the nearer column, never a column of its own between two. Ignored stem: its puntillo is never given to the grupo's note, nor paid for by an invented short línea gruesa. Inside a grupo: small notes' grupo may go from one pentagrama to the other, each unit in its pentagrama, print order. Printed numbers: the old "negras, blancas or corcheas with a gancho" sentence replaced by "figures not all the same / notes not one grupo → no `t` tag, independent notes; differing figures inside one grupo are still a grupo"; "three notes in the time of two with no number" cut (the first sentence already says "under a printed number"). Marks: new `rest 8` row. Never written: "Silencios (except … `rest`)"; "fingering (never a `t` tag, never an octava)" → "fingering" (Printed numbers and the octava row say both). Check list 2, 6, 7 extended (touching voice, every clearly small head, `rest`, no number over mixed notes). |
| `context/implementations/08-ocr-best/08-annotation-format.md` | 11 139 → 11 367 | The `r3-silencios` section-4 text, where it says: section 4 first bullet; section 7 table row `rest 8` and the bullet "Columns of silencios" with its example (written unquoted so the doc-example tests parse it); section 9 "Silencios (except …)"; section 10 item 7; section 11 Items. Section 12.11 "What to see": "silencios are never written" → "a silencio beside a head of the other hand is not written" (the only section-12 edit; the example block is unchanged). |
| `aitu-backend/ocr/lab/prompts/pattern_finder.md` | 1 277 → 1 284 | "Name every pentagrama, also a fourth one." |
| `aitu-backend/ocr/lab/pilot/produce.workflow.js`, `finish.workflow.js` (prompt text only) | 1 697 → 1 744, 1 751 → 1 798 | `DECIDE`: a number over notes that are not one grupo gets no t tag. Check prompt: silencios not drawn, but a "rest" line is blank space: report a missing one. Fixer prompt: a "rest" line is only blank space. (Written `"rest"`, not in backticks: the prompts are JS template literals.) |
| `aitu-backend/ocr/lab/pilot/sonnet.workflow.js` (prompt text only) | 1 363 → 1 403 | `DECIDE` as above; check prompt: the same "rest" sentence. |
| `aitu-backend/ocr/tests/test_second_pass_crops.py` | +15 words | `test_every_example_of_the_format_document_runs_with_no_error`: the F1 round trip compares `replace(r.sheet, rests=[])`: `Sheet.rests` is not in F1 by design (`sheet/sheet/data.py`), so the new `rest` example failed the old equality. |

**Tests**: `ocr/tests` (CPU, cores 16-31): exit code 0, about 705 passed, 67 skipped. The new format example passes `lab.gold check`
(`ok`), `test_annotation_parse`, `test_metrics_compare` and `test_second_pass_crops` (the three tests that read every ```text block of
the format file). The three workflows fail `node --check` with the same "Illegal return statement" as before (top-level `return` of
the workflow runner), no new error.

## Per group: which rule went where

| Group | Rule | Where | Left out |
|---|---|---|---|
| `r3-lectura` | 1 staff line under a línea gruesa | step 4, grupo bullet, end (the "thick and slanted" half cut: the short-línea sentence above already says it) | |
| | 2 puntillo of a held note | "An ignored stem drops only the stem and its puntillo (…)" | |
| | 3 hollow heads in a poor scan | step 4, chord bullet | |
| | 4 sign touching a ligadura, 𝄪 | step 4, sign bullet ("often touching the ligadura" cut) | |
| | format / engine | | none for the prompts (engine items went to the render groups) |
| `r3-numeros` | number over notes not one grupo | Printed numbers (replaces the old sentence), with the user's wording "figures that are not all the same" and the validator's non-case (8. 16 8) ; check list 7; `DECIDE` of the workflows | format section 6, `ontology.yaml`, `ontology-compact.txt`, `prompts/README.md` (proposed in the report, outside this brief) |
| `r3-alineacion` | two voices printed close | merged into column test 3 (+ "but see test 3" in test 2, since test 2 alone gave two columns for touching heads: the cause of the error); check list 2 | |
| `r3-adorno-dibujo` | none (engine only) | | |
| `r3-adorno-dos-manos` | 1 grupo of small notes across pentagramas | "Inside a grupo" parenthesis ("every unit `gr`" cut: the sentence already says `gr`) | the optional format sentence for section 5 (outside this brief) |
| | 2 a sign on an altered note is most often a becuadro | step 4, sign bullet, merged with the courtesy-sign parenthesis it replaces | |
| `r3-silencios` | `rest` line, 4 edits | step 3, Columns paragraph, Marks row (+ "no `t` tag"), Never written; check list 7 | |
| | format text (section 4 of the report) | format sections 4, 7, 9, 10, 11 as written | |
| `r3-lineas-gruesas` | none (engine only) | | |
| `r3-pentagrama-extra` | every pentagrama, also a fourth; ossia of the next línea | Columns paragraph (replaces the small-pentagrama sentence); `pattern_finder.md` | format: none needed (section 3 names `Y`); the fifth pentagrama stays open |
| User rule "small notes are notas de adorno" | every clearly small head is `gr`/`sm` | step 5 and check list 6 | |
