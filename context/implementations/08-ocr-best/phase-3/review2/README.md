# 08 Phase 3, review round 2: the user's second review of the dataset (2026-12-04)

Only AI agents read this file. Orchestrator: Opus 5.5 (session `aimpromptu-27`). Plan: `context/implementations/08-ocr-best/08-plan.md`
(sections 2.3 to 2.8). User's prompt for this round: `context/implementations/08-ocr-best/08-phase3-prompt.md`.

## 1. What happened

- The dataset (1 533 crops, 3 807 samples) was built with **Sonnet 5.5** transcribers and checkers. The user reviewed about 244 crops on
  `http://192.168.0.112:8100/compases` and marked 59 "mal" (8 of them already fixed in round 1). Verdicts: `aitu-backend/ocr/dataset/reviews.jsonl`.
- Every crop of this round, its group and the user's note (Spanish) are in **`aitu-backend/ocr/dataset/review2.csv`** (columns `crop, group,
  time, note`). Group `ronda-1` = fixed in round 1 (shown again, not to work on). Group `quitar` = the user wants the crop removed.
- Each group (casuística) gets one Opus 5.5 subagent. Truth groups fix the `.ann`; render groups fix the drawing engine.

## 2. The user's general notes of this round (verbatim, Spanish)

> En general la geometria deberia intentar ser parecida a la original. Tu dejas mucho espacio en el renderizado de grupos y no es fidedigno con
> el espacio del grupo de la partitura original. (ejemplo: schumman__piano_works_4__p0131__l1__c1, grupos de 4 los haces demasiado grandes)
>
> **Notas de adorno.** En general deben estar mas cerca de las notas en si a la cual en la partitura original estan más pegadas. ahora mismo
> pones demasiado espacio en blanco entre la nota de adorno y la nota siguiente cuando en las partituras originales las notas de adorno estan
> casi pegadas a la nota principal que afectan. En casos en los que dentro del adorno haya alteraciones (becuadros, sostenidos, bemoles) o la
> nota principal que afecten tenga alteraciones, tendrás que hacer la alteracion mas pequeña y el adorno mas pegado, de forma que se vean bien,
> primero va el adorno y luego las alteraciones de la nota principal y luego la nota principal.
>
> Asegúrate siempre de ver las muestras que están mal, comentarios como "notas pequeñas" significa que hay muchas veces que tú las renderizas
> como notas normales y deberían ser pequeñas porque en la original no son igual de grandes que las notas grandes que aparecen en ese compás. Es
> muy fácil comparar el tamaño de las notas y es lo que deberías hacer para dictaminar si son grandes o pequeñas. (ejemplos:
> schumman__piano_works_2__p0128__l1__c5, beethoven__sonatas_32__p0361__l1__c1)
>
> **Vigila los palos que cortan otras notas.** chopin__archive__ballades__p0010__l1__c3: hay un palo vertical de la primera nota de un grupo de
> corcheas que corta la elipse de la siguiente nota del grupo de corcheas.
>
> **3 lineas de pentagramas.** Lo vamos a permitir y vamos a permitir intersecciones cruzadas, es decir, grupos que pertenezcan a las dos. Ahora
> mismo hay muchas veces que están bien las notas. Simplemente falta que aceptes esta funcionalidad.
>
> **Armaduras.** Siguen habiendo problemas en determinar la armadura correcta de esa línea y cambios de armadura en medio de línea.

Rules the user gave inside the notes of single crops (they apply to every crop):

- **Two heads of the same note side by side** (often a blanca or redonda next to a negra or a semicorchea, not in one grupo of their own): one
  note, not two. Keep the figure of **lower value** (the user corrected "mayor" to "menor" in a later note: negra over redonda, semicorchea over
  redonda). Two close heads that belong to a grupo of corcheas or semicorcheas are not merged.
- **Fingering is never a number of a grupo or an octava**: a "3" of fingering is not a tresillo, "1 5" is not 15ma. A tresillo number is
  written only for notes joined by líneas gruesas (a bracket "3" over notes with no línea gruesa gets no `t` tag). 8va/15ma needs its dashed line.
- **Silencios must be recognised** (then ignored), so that a silencio is never read as a nota de adorno. In doubt, a nota de adorno that is not
  clearly a small head is not written.
- **A nota colgando** (a head of a chord with its own stem, inside a grupo) goes to the column it is nearest to in the print, not half way.
- **Segundas**: the two heads of a second are drawn on the same diagonal as the print (up-right when the print has it up-right).
- **Accidentals that collide**: smaller signs and a little more space; every drawn element has a box, overlaps are detected and solved.

## 3. Where things are

| What | Where |
|---|---|
| Crop images (24 px per staff space) | `/mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop>.png`, `.linea.png` (whole línea, crop framed in green), `.ctx.png` (start of línea) |
| Truth (accepted `.ann`) | `aitu-backend/ocr/dataset/samples/ann/<crop>.ann` |
| Crop and sample rows | `aitu-backend/ocr/dataset/samples/crops.jsonl`, `samples.jsonl` |
| Format | `context/implementations/08-ocr-best/08-annotation-format.md` (sections 1 to 11) |
| Transcriber prompt (used by Sonnet) | `aitu-backend/ocr/lab/prompts/transcriber.md`; image tools `lab/prompts/images.py` (see `lab/prompts/README.md`: `crop`, `zoom`, `grid`, `lines`, `extent`, `size`) |
| Validator | `PYTHONPATH=ocr:src .venv/bin/python -m lab.gold check <file.ann>` (prints `ok`) |
| Drawing | `PYTHONPATH=ocr:src .venv/bin/python -m aitu_ocr.drawing <a.ann> --pair <crop.png> <out.png>` (crop above, drawing below) |
| Accept a fixed truth | `PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept <crop> <ann> --gt "user review 2 + opus fix"` (`--fix-ctx` when the ctx line changed) |
| Reject a sample or a crop | `... -m lab.samples reject <crop or crop#subsection> --why "<reason>"` |
| Your work files (images, before copies) | `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/<group>/` (`before/` = a copy of each `.ann` before your change) |
| Your report | `context/implementations/08-ocr-best/phase-3/review2/<group>.md` |
| Drawing engine | `aitu-backend/src/aitu_backend/sheet/engrave/layout.py` (spacing, accidentals, graces, stems), `engrave/frames.py`, `sheet/frames.py`; the second pass `aitu-backend/ocr/aitu_ocr/second_pass/`; `aitu_ocr/drawing.py` |
| Review page (the user looks here) | `http://192.168.0.112:8100/errores` (being built); it redraws by itself when the engine code or an `.ann` changes |

Run every command from `aitu-backend` with `PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python ...` (CPU cores
16-31 only; the machine overheats on the others). No image goes into git.

## 4. Rules for every subagent of this round

- Work in the branch `feat/ocr-best` in the main checkout. **Do not commit, push or create branches.** The orchestrator commits.
- Edit only the files your brief gives you. Never edit `transcriber.md` or `08-annotation-format.md`: propose text in your report; the
  orchestrator merges the proposals of all groups.
- Read a crop at zoom (`images.py zoom`, `lines`, `extent`, `size`) before you decide; compare head sizes inside the same crop and línea.
- Look at the drawing of every crop you touch zoomed in, and compare it with the crop, before you report.
- A failing command is yours to solve. A refused permission is a stop: write the exact command in the report.
- Engine edits (`aitu-backend/src/`) reload the app's backend container (`aimpromptu-backend-1`): before the first edit, run
  `docker logs --since 10m aimpromptu-backend-1 | tail -20` and stop if an AI sheet job or a transcription is running. Only render subagents edit
  the engine, one at a time.
- Engine tests run on the CPU in the container:
  `docker exec -e CUDA_VISIBLE_DEVICES= -e NVIDIA_VISIBLE_DEVICES=void -w /work/aimpromptu/aitu-backend aimpromptu-backend-1 python -m pytest -q -x tests/<files>`.
  OCR tests: `PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m pytest -q ocr/tests`.

## 5. The report of a group (`phase-3/review2/<group>.md`)

1. Per crop: what was wrong (truth or drawing), what you changed, the state now (fixed / drawing fault left for the render group / removed).
2. **Cause**: why Sonnet (two readings + a Sonnet check) got it wrong.
3. **Prompt rule**: the exact sentences to add to `transcriber.md` (short, imperative, in English, with the Spanish music words), and where.
4. **Format or engine change** needed (if any), for the orchestrator.
5. **Detector**: a cheap way to find other crops of the dataset at the same risk (a script over the `.ann` files, over `crops.jsonl`, or over
   the images), its count over the crops **not yet reviewed by the user** (a crop is reviewed when any of its samples has a line in
   `reviews.jsonl`), and the script path (put scripts in `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/<group>/`).
