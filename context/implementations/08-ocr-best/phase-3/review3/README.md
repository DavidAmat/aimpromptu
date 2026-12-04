# 08 Phase 3, review round 3: the user's third review (2026-12-04)

Only AI agents read this file. Orchestrator: Opus 5.5. It adds to the shared brief of round 2,
`context/implementations/08-ocr-best/phase-3/review2/README.md`: read that file first (sections 2 to 5 still apply), then this one.

## 1. What happened

- Round 2 is committed (`cfdc826d`). The user reviewed `http://192.168.0.112:8100/errores` again: 205 crops judged, 24 "mal"
  (verdicts in `aitu-backend/ocr/dataset/reviews.jsonl`, `time` >= `2026-12-04T18:25`, latest line per sample wins).
- The 24 crops, their round-3 group (`r3-<slug>`) and the user's note are the rows of `aitu-backend/ocr/dataset/review2.csv` whose
  group starts with `r3-`. The user sees each group on `http://192.168.0.112:8100/errores?g=<group>`. The page redraws by itself when
  the engine code or an accepted `.ann` changes.
- Removed by the user: `debussy__full_works__p0416__l3__c2`, `beethoven__piano_compositions_ii__p0311__l4__c7` (group `r3-quitar`).

## 2. Rules the user gave in round 3 (they apply to every crop)

- **Notes close but not aligned** keep the print's small offset: a note a little left or right of a chord's column is drawn a little
  left or right of it, never half way to the next column and never as a lone column. Notes aligned in the print stay aligned in the
  drawing: shorten a stem (as the print does) instead of moving a head sideways.
- **Silencios in both hands** at a point of time mean "play nothing": the drawing leaves more blank space there between the two
  columns of notes. Silencios are still never drawn.
- **A number over figures that are not all the same** (a "3", "4", ... X over two corcheas, a blanca con puntillo and a corchea) is
  not a grupo: no number, no bracket, no `t` tag; the notes are written as independent notes.
- **Notas de adorno drawing**: a grupo of notas de adorno takes about the same width as in the print (about half of today's), its
  accidentals are small, its ledger lines are short (in proportion to the small head), and a low nota de adorno with a flag has a
  stem long enough to pass its ledger lines and end in the flag.
- **Small notes are notas de adorno**: every head clearly smaller than the normal heads of the compás is drawn small (`gr`/`sm`).
- **A grupo of notas de adorno that starts in the mano izquierda and goes on in the mano derecha** is drawn in that order (left hand
  first, then right hand, then the main notes), never with the left-hand notes moved to another grupo.
- **Líneas gruesas never cross a head**: each head and each línea gruesa is a box; move the líneas gruesas (or make them thinner and
  closer only when there is no room) so no box overlaps.
- **Every pentagrama of the print is drawn**, also a fourth one (a second extra pentagrama).

## 3. Where things are (changes from round 2)

| What | Where |
|---|---|
| Your work files | `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/<group>/` (`before/<crop>.ann` = a copy of the accepted `.ann` before your change; the fixed `.ann` at `<group>/<crop>.ann`) |
| Your report | `context/implementations/08-ocr-best/phase-3/review3/<group>.md` (format: section 5 of the round-2 README) |
| Round-2 reports | `context/implementations/08-ocr-best/phase-3/review2/<group>.md` (your brief names the ones of your casuística) |
| Audio-sheet check (engine edits) | `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/engine/audio.py` (SVG sha256 of the 222 stored audio sheets; before and after must be identical); how it was used: `review2/tres-pentagramas.md`, section "Proof" |
| Overlap check | `PYTHONPATH=ocr:src ... -m aitu_ocr.drawing <a.ann> --overlaps` (see `review2/render-colisiones.md`); the 150 crops of `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/render-espaciado/crops.txt` are the regression set |

## 4. Rules for every subagent of round 3

- All rules of section 4 of the round-2 README hold. Do not commit, push or create branches.
- **Never run `lab.samples accept` or `reject`.** Write the fixed `.ann` to your work dir (with the copy in `before/`) and list in the
  report, per crop: accept (with `--fix-ctx` or not), or reject (`<crop>` or `<crop>#<subsection>`, with the reason). The orchestrator
  merges and accepts serially.
- Every fixed `.ann` passes `lab.gold check` (prints `ok`, or only warnings you explain).
- **Render subagents** (engine: `aitu-backend/src/aitu_backend/sheet/`, `ocr/aitu_ocr/drawing.py`, `ocr/aitu_ocr/second_pass/`): only one
  runs at a time (the orchestrator starts them in turn). Before the first edit run `docker logs --since 10m aimpromptu-backend-1 | tail -20`
  and stop if an AI sheet job or a transcription is running. Keep the stored audio sheets byte-identical (audio check before and after).
  Keep `--overlaps` at no new strict overlap on the regression set plus your crops. Run the engine tests and the OCR tests (round-2
  README, section 4) and give the counts.
- Look at the drawing of every crop you touch zoomed in (`--pair`, then zoom), compare it with the print, and say in the report what
  you saw.
- Give the **prompt rule** (short sentences for `lab/prompts/transcriber.md`, which is already long: 4 715 words; add as few words as
  you can, and say which old sentence your rule replaces, if any) and a **detector** with its count over the crops not reviewed by the
  user (a crop is reviewed when any of its samples has a line in `reviews.jsonl`).
