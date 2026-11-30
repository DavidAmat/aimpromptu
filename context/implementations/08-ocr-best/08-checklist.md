# 08. The best OCR of piano sheets: checklist

Plan: [`08-plan.md`](08-plan.md). One box per task; a box is ticked only when the task is verified.

## Before Phase 1
- [x] 0.1 The PDFs of the Mac's `~/Desktop/partituras/` copied to `/mnt/ssd2/aimpromptu/ocr/partituras/` (the user; 271 PDFs, 980 MB, 9 composers, 2026-11-29)

## Phase 1: Pages, lines and compases (Opus 5.5)
- [x] 1.1 PDFs checked; `aitu-backend/ocr/`, data folders and the gallery link `08` created
- [x] 1.2 Inventory of PDFs and pages; prints grouped
  - 44 prints; 1 297 pages of single Chopin pieces repeat pages of the `Chopin/archive/` books (`pages.csv` column `same_as`): 6 867 unique pages
- [ ] 1.3 The segmenter: líneas, pentagramas extra, compases, boxes, línea context zone, order; `crop()`
- [ ] 1.4 Visual check on 200 pages: 99.5 % líneas and 98 % compases right
- [ ] 1.5 Segmenter run on every page; time per page; counts by print
- [ ] 1.6 Tests on made-up pages; overlay gallery

## Phase 2: Annotation, drawing and metrics (Fable 5.2)
- [x] 2.1 Study of F1, `frames.check`, the engine and the printed sheet against sections 2.3 and 2.4
- [x] 2.2 `08-annotation-format.md`, parser, writer, validator, 20 examples; the test of an agent with no memory
  - 23 examples, each read twice (the second time blind, from sections 1 to 11 alone) and judged; the blind test added 15 sentences to the document; the pitch sign goes before the letter (`#F5`), unlike F1
- [x] 2.3 The second pass: sounding notes, grupos across bar lines, `notes.pmn`, F1 printed sheet
  - The notes of a pentagrama extra are in the sheet and not in `notes.pmn`; time where every pentagrama rests is lost (silencios are not annotated)
- [x] 2.4 F1 and the engine: bar lines, puntillo, tresillo número, sub-grupos, a note in two grupos, cross-pentagrama grupos, hollow heads filled, pentagramas extra, printed names and sign rules, new octava line, diff colors
  - Done in five steps (A, E1 to E4); every addition is for `printed=1` sheets, except the new octava line and the place of heads under it (every piece: 375 heads moved in 12 stored sheets, they were drawn an octave low); hollow heads on a grupo need no engine change (the second pass writes the figure of the grupo)
- [x] 2.5 The three metrics and the diff drawing; proof on itself and on 30 mutations
  - Only the two reds of the brief are drawn (a head at a wrong place, the stems and líneas gruesas of a wrong grupo) plus the missing heads; wrong signs, figures and marks are listed in words on the runner's page
- [x] 2.6 The benchmark runner and its HTML page
- [x] 2.7 The baseline adapter (the reader of 07 to annotations)
  - The 07 reader can never give: the kind of a bar line, the `~`, the pentagrama extra, the notas de adorno that close a trino (notes, section 2d)
- [x] 2.8 Backend suite, golden files explained, gallery of the octava line and of 20 annotated crops
  - Suite in the container: 2573 passed, 1 skipped; no golden file changed. Octava page: 154 runs checked, all right after step E4. Examples: 23 instead of 20, each checked by Opus 5.5 against its final drawing (no difference left)

## Phase 3: The dataset (Opus 5.5)
- [ ] 3.1 Prompts of the pattern finder and of the transcriber
- [x] 3.2 DeepSeek V4.1 Flash and Grok 4.7 tried on images through `cursor-agent`
  - Not used: through `cursor-agent` they get a text description of the image, not the pixels; pitches and bar lines wrong in every answer (`lab/pilot/cursor-vision.md`)
- [ ] 3.3 The pilot: models × sections, effort levels, transcriber and pattern finder chosen per section
- [ ] 3.4 About 3 000 líneas selected over every print
- [ ] 3.5 Pattern finders run; subsections filled
- [ ] 3.6 Transcribers run; every sample through agreement, decision, render and compare, audits
- [ ] 3.7 Splits frozen; baseline of 07 measured on val
- [ ] 3.8 Review page for the user; every mark fixed with its cause (HUMAN INTERVENTION)

## Phase 4: The OCR and the feedback loop (Fable 5.2)
- [ ] 4.1 Error map of the baseline on val
- [ ] 4.2 State of the art report
- [ ] 4.3 Design of the new OCR
- [ ] 4.4 Training data: synthetic pages, pseudo-labels, public sets
- [ ] 4.5 The loop, with its log
- [ ] 4.6 The dataset grows where the OCR fails (train and val only)
- [ ] 4.7 Speed: a page in 2 s on the GPU; CPU time measured
- [ ] 4.8 The stop; test read once; report and diff drawings for the user

## Phase 5: The new OCR in the app (Opus 5.5)
- [ ] 5.1 Study of the PDF job, printed sheet, note toolbox, cursor
- [ ] 5.2 The new OCR in the backend; the old reader and its tie logic removed
- [ ] 5.3 Bar line and grupo space with the cursor; name suggestions on click; choice of the main pentagrama
- [ ] 5.4 The PDF choice visible
- [ ] 5.5 Op. 2 and two other PDFs in the app; gallery (HUMAN INTERVENTION)
- [ ] 5.6 Documentation; links check; merge at the user's word
