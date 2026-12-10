# Phase 3B.1, after gate G2: the boxes of the alteraciones

One job for one session (Opus 5.5): **every box of an alteración holds exactly its sign: whole, centred, tight, and nothing else.**
The user reviewed granular at G2 on 2026-12-10 and likes it ("está todo muy bien", the beams drawn as shapes above all). The alteraciones
are the only thing to redo. When they are right and the user agrees, granular 1 is frozen.

## 1. The user's words (2026-12-10, verbatim, the part about this job)

> en general, está todo muy bien y te quiero dar las felicitaciones porque, en el tema, por ejemplo, de los grupos con el tema de la segmentación, lo has hecho súper bien. Me encanta y creo que es un muy buen avance. Esto está bien: que cojas este tipo de ideas que yo te hago y también que tú, en algún punto, seas proactivo en buscar en internet otras alternativas cuando veas que algo no funciona bien (en vez de estar intentando iterar una solución que no funciona). [...] con el tema de las bounding boxes, no funcionábamos de todo bien. Te propuse hacer una visión un poquito más holística de lo que estábamos haciendo, que era un problema de computer vision: ver qué otras alternativas dentro del mundo de computer vision hay. Había unas alternativas nuevas que han evolucionado bastante, que son temas de image segmentation, e intentar buscar a ver si alguna de ellas te daba algún buen resultado. Esto es investigar.
>
> [...] el tema de las alteraciones. Ahora mismo he anotado muchísimos casos en los que las bounding boxes no están bien centradas: te cortas a la mitad o, en una parte, cortas el símbolo de la alteración. Los becuadros: no tienes en cuenta que hay una línea hacia arriba y una línea hacia abajo, y a veces las cortas también. No centras y no haces las bounding boxes totalmente encapsulando la figura de la alteración. Muchas veces la haces demasiado grande e incorporas también parte de la de la nota o parte de otra alteración que está al lado. Hay que hacerlo mucho mejor. Entonces, crea un nuevo prompt para una nueva sesión con Opus 5.5, y vamos a hacer mucho foco en esto y mejorarlo para que quede mucho mejor que ahora

The user's marks: `aitu-backend/ocr/dataset/granular/reviews.jsonl`, set `main`, dated 2026-12-10: **27 alteraciones**, each with a comment, plus 1 silencio
(`mozart__piano_concerto_no3__p0004__l2__c3#silencios-1`, "no es un silencio": reject it). Read the file again at the start: the user may
have added marks.

## 2. What is wrong today, measured

The box is made by `aitu-backend/ocr/lab/granular/tiles.py::_sign`: it takes a **fixed window** of 1.8 x 3.0 staff spaces (43 x 72 px) around the
OCR's centre of the sign, removes the staff lines, and takes the ink that touches the centre. Consequences, seen by eye on the 27 marks and
on 42 other tiles (sheets in `/mnt/ssd2/aimpromptu/ocr/granular/sheets/alteraciones-before/`: `marks.png`, `sat.png`, `unsat.png`):

1. **The box is often the window, not the sign.** 270 of 884 boxes (31 %) are as wide or as tall as the window (becuadro 124 of 260, sostenido
   81 of 260, bemol 46 of 260, doble sostenido 9 of 85, doble bemol 10 of 19). A sign that touches a head, a palo, a slur or another sign gives
   one blob that fills the window. The test of `_sign` for "too big" (`h > 3.6 sp`) can never fire, because the window is 3.0 sp tall.
2. **A neighbour joins.** A head, a palo, a slur or the sign beside it comes in. Of 24 other tiles taken at random among the boxes that are
   *not* window-sized, about 8 were also wrong, mostly by this.
3. **The sign is cut.** The staff line removal breaks it (half a becuadro, half a doble sostenido, the top half of a sostenido), or the window
   ends before the sign does (the upper stroke of a becuadro, the foot of a bemol). Only one of the two flats of a doble bemol is boxed.
4. **The OCR's centre is not reliable** (it can sit on the second flat, or 0.7 sp beside an x). The **heads are reliable**: the sign stands at
   the height of its own head (the opening of the becuadro and the sostenido, the bowl of the bemol, the crossing of the x), to its left.

So this is not a threshold to tune. **Do not patch `_sign` again**: replace the method.

## 3. What right means (the rules)

1. The box holds the whole sign: for a **becuadro, the stroke that goes up (left) and the stroke that goes down (right)**; for a **sostenido**,
   both vertical strokes and both bars, to their tips; for a **bemol**, the stem and the whole bowl; for an **x**, the four arms; for a
   **doble bemol**, both flats.
2. It is tight: each of its four sides touches the sign's own ink (1 or 2 px of margin, no more), so it is centred by construction.
3. Nothing else counts as the sign: not the head, the palo, a slur, a staff line, a bar line, a parenthesis, or another sign. A
   sign that touches one of those is separated from it, not merged with it.
4. Two signs in a diagonal (a chord) may have rectangles that overlap a little, because the signs themselves interlock. It is right when each
   box is tight on its own sign. The user calls this case hard "pero quiero que lo haga bien". Judge it on the ink of each sign.
5. A sign in parentheses: the box holds the sign only (the rasgo `entre-parentesis` says the rest).
6. A sign that cannot be boxed well is **rejected**, never left approximate. There is plenty to replace it: the pool has 1 418 becuadros, 1 249
   sostenidos and 765 bemoles for 260 places each. Only doble sostenido (85) and doble bemol (19) have no spare: win those back one by one.

The same function boxes the signs of the notas de adorno (67 main, 25 other) and the secondary signs of a tile (227): same rules. The
armadura's 1 536 `signo-armadura` boxes come from other code (`marks.py`): run the same checks on them and fix them only if they fail.

## 4. How to work

- **Research first, on the web, before any code** (the user asks for this explicitly): how computer vision today separates and outlines a small
  known shape that touches others. Then try **at least three different families** on the same cases and keep the best; say in the notes
  what each one gave. When a family fails twice, change family instead of tuning it. Starting ideas, not a list to obey:
  - **The shape is known and repeats.** One PDF is engraved with one set of glyphs: the isolated, clean signs of a page or a PDF are
    templates (a median sign per kind and size) to fit on the raw ink of the hard ones, staff lines left in and ignored in the score. The fit gives place and
    scale; the box is the template's ink. Generalised Hough or chamfer matching are the same family. Fonts (SMuFL) when a PDF has no clean sign.
  - **Segmentation.** A small network (own weights) that marks each pixel as sign, head, palo, staff line or other, trained on the
    synthetic crops of `aitu_ocr/synth/`, which give the exact box of every `accid_*` with scan damage added; a modern promptable model
    (the Segment Anything family: check what is current) given the head and the rough place, as a labelling tool only.
  - **The shape's own structure.** A becuadro is two vertical strokes and two slanted bars, and so on: find the strokes on the raw ink, as was done
    with success for the palos (`lab/granular/palos.py`) and the beams (`lab/granular/grupos.py`).
  - What you know already: the kind of the sign (the truth), the height (its head), the side (left of the head), the other heads, palos
    and signs (take them out of the ink first), the size (the other signs of the same kind in the same línea, page or PDF).
- **Two measures that do not depend on your own code:** (a) synthetic crops with touching signs, where the true box is known: report the box
  overlap and the error of each side in px; (b) your eyes on real tiles.
- You (Opus 5.5) own the method and look at the tiles. Sonnet 5.5 workers (at most 3 at a time) write trials and the checks. The agent that writes
  the checks is not the one that writes the method. No Haiku, no OpenCode, no wide fan-out. Opus never labels the dataset.
- New file `lab/granular/alteraciones.py` with tests; `_sign` becomes a call to it. Notes: section 6 of `08-implementation-phase-3B.1.md`.

## 5. Proof before the user looks again

- New checks in `lab/granular/audit.py`, over **every** sign box, reported before and after, target 0 (or each remaining one looked at):
  ink of the sign just outside the box; a side of the box with no ink of the sign (white margin over 2 px); ink of a head, palo, slur or another
  sign counted as the sign; a size more than 15 % away from the same sign of the same PDF; a centre more than 0.3 sp away from the
  head's height; a becuadro without its upper or its lower stroke; a box equal to a search window.
- **Trust the checks only after they catch the 27 marks**: run them on today's set first.
- Your eyes: every one of the 27 marks before and after; all doble sostenido and doble bemol; 50 random of each other kind, zoomed. If one in 50 is
  wrong, it is a pattern: fix it and look at 50 new ones.
- The boxes of the other categorías do not move (compare with today's `samples.jsonl`).
- Rebuild, validator with 0 errors, `ocr/tests/test_granular*` pass.
- Clear each of the user's marks only after looking at it. Then **gate G2 again, only for alteraciones**: one link
  (`http://192.168.0.112:8103/?categoria=alteraciones`), one line on what to look at, and wait.

After the user's OK: reject what is still `to-review`, freeze granular 1, close 3B.1 (checklist, plan section 0 and 7, notes), commit only the
files of Phase 3B (nothing of 3B.1 is committed yet) and hand off 3B.2.

## 6. Practical

- Build: `cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.match --split dev` (and `train`; only when `match.py`
  changed), then `-m lab.granular.tiles --draw`, then `-m lab.granular.schema ocr/dataset/granular/samples.jsonl`, then
  `-m lab.granular.audit --name NAME`.
- Contact sheets: `/mnt/ssd2/aimpromptu/ocr/granular/sheets/sheet.py` (run it with `aitu-backend/.venv/bin/python`).
- Back up `dataset/granular/` and `lab/granular/` first, to `/mnt/ssd2/aimpromptu/ocr/granular/backup-before-alteraciones/`.
- The review server is running on port 8103: do not stop it. CPU only, cores 16-31, 4 to 6 threads; the GPU only through kb-compute.
- Do not touch `aitu-backend/src`, nor open pasajes val or test crops. Work in `feat/ocr-best`; push or merge only when the user asks.
- Messages to the user: Spanish, very short, plain words, links for the Mac; ask only what needs eyes on an image.
