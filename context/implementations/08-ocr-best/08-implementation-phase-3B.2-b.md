# 08. Phase 3B.2, second session in parallel: implementation notes

Prompt: [`08-phase3B.2-parallel-prompt.md`](08-phase3B.2-parallel-prompt.md). Orchestrator: Opus 5.5. Started 2026-12-10 20:00 local. Only AI agents read this file. The first session's
notes: [`08-implementation-phase-3B.2.md`](08-implementation-phase-3B.2.md).

## 1. Decisions of the orchestrator
- Contracts: `lab/granular/det/README.md` sections 9 (Puntillos y números) and 10 (Figuras sueltas).
- GPU: every training through `/mnt/ssd2/aimpromptu/ocr/granular/det/gpu_b.sh` (a lock: one training at a time in this session; cores 16-31; waits while the CPU package is at 85 C or more).
- The truth writes a tuplet number only over notes joined by líneas gruesas; on loose notes it is left out by the format: those predictions are `unknown`.

## 2. Puntillos y números
- 2026-12-10 20:10: one Sonnet 5.5 subagent started.

- First version (p1): val crops puntillo 141/143, doble 5/6, unit 1748/1757, numeros 9/20 (the network memorised the 138 real numbers). Second training (p2, numbers drawn with fonts) running from 21:01.
- 23:15, p2 + rules + a search of the numbers beside the predicted grupos: val crops puntillo 144/145, doble 4/4, unit 1751/1757, precision 0.967 (4 of the 5 errors are truths that lack a real dot); numeros 17/20.
  PDFs not seen (agent's numbers): puntillo 253/257, numeros 34/45. The orchestrator ran val again (same) and drew 50 dots of the líneas (all real) and all 67 numeros: **about 10 are fingerings** (the agent said none).
  Round 4 sent: a classifier of number against fingering on the image (italic type, bracket); the repeat dots beside a silencio.
- Round 4 (2026-12-11): numeros judged by a classifier on the image (`numclf.py`), the repeat dots out. Val líneas: 43 numeros kept, all 41 at score 0.5 or more looked at by the orchestrator: real (one doubtful); but real ones dropped.
  **Granular test, read once (2026-12-11)**: puntillos 144/146 (precision 0.947, 8 extra, most real dots the truth lacks), units 1762/1776, **numeros 11/22** (4 of the 11 misses are wrong truths). Round 5 sent: numbers on the heads' side, 15 and 5 misread.
- Seen, not fixed: the ball of a broken silencio de corchea read as a puntillo (2 on the val líneas); a dot of an octava's hook.
- Review set `puntillos` (32, clean crops, `review_set.py`; `--numbers` for the numbers) given to the user 2026-12-11: G3 pending.
- 2026-12-11, **the user's review of `puntillos` and `figuras-sueltas-limpias`: "muy bien ... errores menores"** (G3 OK of Puntillos, the numbers not seen yet, and of Figuras sueltas: 0 marks on the clean page). 2 marks, both on puntillos: the ball of a
  broken silencio, the dots of an octava's dotted line; the user's idea: use the other detectors to discard those dots. Done, no training: `puntillos/veto.py` (a dot inside a silencio of score 0.2 or more, inside an octava, or in a chain of 4 dots or
  more at most 0.8 space apart). On the val líneas it takes out 5 false dots and no real one (looked at; a first version that also used octavas too short to be reported took 3 real dots out).
- For the owner of Octavas: debussy full_works p0406 l5, an 8 with a short dotted line and a hook, is dropped as `short` by the Octavas detector: a real octava lost.
- Round 5 of the numbers (2026-12-11, 15:10): reader `d2` and classifier `c2` (numbers on the heads' side, slant of the digit, upright single digit with no bracket = fingering, bracket above or below). 5 folds over the train PDFs: **99 of 138, no
  fingering, no wrong n**; PDFs not seen 40/45; val crops 14/20 (2 wrong truths). The test is not read again (it stays 11/22, read before this round). The orchestrator drew all 49 numbers of the val líneas: 48 real, 1 fingering (chopin minor_works
  p0036, a 4); what is dropped with score 0.5 or more: 7, 2 of them real 3s with a bracket over a figura suelta and silencios (`no-grupo-no-bracket`). Review set `numeros` (29) given to the user: G3 pending.

## 3. Figuras sueltas
- 2026-12-10 20:10: one Sonnet 5.5 subagent started.
- 21:15, first version (rules on the heads / palos of g234 + two small networks for ganchos and filled / hollow / small). The orchestrator ran the measure again, same numbers: val tiles 117 of 125 (OCR of today 107),
  whole val crops 483 of 500, precision 483 of 499 (OCR of today 408 of 500, precision 0.597).
- The orchestrator looked at the 17 misses and at what the rules drop on líneas: **`filled-no-palo` (46) and `palo-no-ink` (37) on the 169 val líneas are nearly all real notes** with a faint or broken palo, thrown away
  by the "unbroken run" rule; the measure on crops saw 5 of them. Contract corrected (README section 10). Other patterns: an accent taken for a línea gruesa; `same_note` not handled (3 of 5 "extra"); places off by one
  for two heads a second apart and on ledger lines; a hollow and a filled head on one palo of two voices. Round 6 sent to the same subagent.
- Round 6 (no real note dropped on líneas; `same_note`; two voices; places) and the orchestrator's `apart_grupo` (a filled figura whose palo ends in a línea gruesa goes to `en_grupo`: nearly all are grupos cut at the end of a línea):
  val tiles 121 of 125, crops 493 of 500 (precision 493 of 505), líneas 491 of 500.
- The `small` heads of líneas (124) looked at: really small print (notas de adorno, `sm` notes), nothing lost.
- **Granular test, read once (2026-12-10)**: tiles 120 of 125, whole crops **495 of 505**, precision 495 of 517. PDFs not seen: crops 247 of 257 (agent's number, not checked).
- Looked at: 16 read as 8 (2 of 4 on test), redondas a second apart split, a specked head read as hollow, faint gancho boxes cut -> round 7: three readers averaged (f4a, f4b, f4c: ganchos made closer together, real flags pasted on
  other palos; PDFs left out in 6 folds: 8 / 16 / 32 right 0.990 of 699), redondas side by side joined, the hollow needs a real hole, the gancho box on the fainter ink; then the orchestrator: gancho box trimmed tight
  (`read.trim_flag`), thick ink left of a palo's end = a línea gruesa (`bar_thick` strict). **Final val**: tiles 121/125, crops 492/500 (precision 492/504), líneas 491/500. The test number stays the one read before round 7 (495/505).
  Predictions: `det/figuras/final/` (`crops-test-read-once` = the ones measured; `crops-test` = the final run, only drawn, not measured).
- Still wrong: small pentagramas of other instruments (schumann piano_works_2 p0177: redondas missed), 32 read as 16 in a faint scan, places far on ledger lines, gancho boxes in the faint scan beethoven sonatas_32.
- 2026-12-10 23:59: review set `figuras-sueltas` (38, the first 10 = the test misses) given to the user: G3 pending. The server on 8103 does not know `order`: `figuras/order_ids.py` gives the ids whose hash order is the wanted one.
- 2026-12-11, **the user's review of `figuras-sueltas`**: "overall good", 1 mark (schumann piano_works_2 p0177: redondas missed). And a rule: **a crop of a categoría holds only that categoría, with everything in it boxed** (notes of grupos with no box
  made the images impossible to judge).
- Done: `more_heads` (the Grupos network looks at the image enlarged 1.35 x: heads of a small pentagrama; the redondas are found), `under_bar` (the first note of a grupo read as negra), a blanca with a short palo. Val unchanged: crops 492/500, líneas 491/500.
  `clean_set.py`: windows that hold only figuras sueltas (1 164 windows on the val líneas). Set `figuras-sueltas-limpias` (36) given to the user.
- The granular dataset itself is not changed (frozen); the clean windows are the model if it is built again.

## 4. Notas de adorno
- The Alteraciones detector of the first session is ready: `from lab.granular.det.alteraciones.predict import Detector; Detector("r2", "cuda").detect(img, staffs)` (it calls Claves and Armadura itself;
  first session's notes section 7). That session is now called "Phase 3B.2 - 1".
- 2026-12-11, the subagent's detector (finished detectors on the image and on it enlarged 1.35 x; one small network `tipnet` for ganchos and slash): val crops 27/33, precision 0.87; líneas 28/33, 0.76 (OCR of today 15/33, 0.25).
- The orchestrator drew the 124 adornos of the val líneas: about 25 were the small notes of an orchestra part (schumann piano_works_2 p0138, p0149, p0177), a chord read in pieces, rests or letters with no palo, 3 notes of a normal run. No training:
  `adornos/after.py` (join the pieces of a chord; no palo = dropped; `in_time` for small negras, for a note with no slash and a head over 0.75, and with a línea gruesa at the palo over 0.8). **Val**: tiles 20/22, crops 29/33 (precision 0.967),
  líneas 29/33 (0.935); train crops precision 0.79 -> 0.88.
- **Granular test, read once (2026-12-11)**: tiles 24/25, crops **27/28**, precision 27/31 (3 "extra" in debussy full_works p0188 and p0233, 1 figure). PDFs not seen (agent's number, before `after.py`): 11/12.
- Review set `notas-de-adorno` (36, val líneas, the weakest first; what is not the adorno is grey: `adornos/review_set.py`) given to the user: G3 pending.

## 5. Otros (trinos)
- 2026-12-11 13:40: contract = README section 12; one Sonnet 5.5 subagent started.
- 2026-12-11, the subagent's detector: a segmentation network of our own (letters, wave; 3 seeds averaged) trained on the train crops and on the Verovio images of `synth/set-e01-damaged` whose source crop is a granular TRAIN crop. The OCR of today
  finds no trino. Orchestrator: all 29 trinos of the val líneas drawn: real, no real one dropped (one `tr` cut by the border of its línea). Added `otros/tail.py` (rules on the ink, no training): the wavy line that the network missed or cut short.
  **Val**: crops 12/13 (11 before), 3 extra = real signs the truth lacks; líneas the same; train crops 76/90; PDFs not seen 17/20 (agent's number, before `tail.py`).
- **Granular test, read once (2026-12-11, before `tail.py`)**: tiles 10/11, crops **19/19**, no false one.
- Weak: the alteración over a trino (train 16 of 22), a tiny rotated zigzag. Review set `trinos` (29, `otros/review_set.py`) given to the user: G3 pending.

## 6. The user's review of numeros, notas-de-adorno and trinos (2026-12-11 16:10): "in general very good", no new review wanted
- Numbers, 3 wrong of 29 (an unrelated 3, two fingerings): a number is given only when it is sure (`numeros.sure`: classifier 0.95 or more; or 0.6, 0.8 for 2 to 5, and as many notes in the grupo as the number says, centred on it or in a
  bracket). Folds over the train PDFs: 88 of 138, no fingering (99 before); val líneas 46 numbers; the 3 marked ones are out; val crops 13/20.
- Notas de adorno, 1 wrong of 36 (debussy full_works p0103 l5: a grupo of 7 cut in three): `after.join_grupos` (líneas gruesas on one line with ink between them = one grupo, with the notes between). Val and train numbers unchanged
  (tiles 20/22, crops 29/33, líneas 29/33).
- Trinos: all good.
- The detectors of this session are closed. Left: the viewer layers (3B.3.1.4).
