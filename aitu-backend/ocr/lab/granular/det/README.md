# lab/granular/det: the detectors of Phase 3B.2 (rules of the orchestrator; change them only through the orchestrator)

Plan: `context/implementations/08-ocr-best/08-plan-phase-3B.md` section 5. Dataset rules: `dataset/granular/README.md`.

## 1. Rules for every detector
- Own code, own weights, **no pretrained weights** (D3L included: it was trained on the truth of crops that are now granular val and test).
- Train only on crops whose page group is `train` in `dataset/granular/splits.csv` (the group of a crop: the function of `tiles.py`; a crop
  whose group is not in the file is not used to train). `val` chooses thresholds and rounds. **`test` is read once, by the orchestrator.**
  Pasajes `val` and `test` (`dataset/samples/splits-3.1.csv`) are never opened. `set-e01-damaged` and other synthetic sets may be used.
- The detector reads only the image. It never reads the truth, the records of `match/`, or the OCR of today.
- Every detection has a score. An object whose label is not known (a failed match, an OCR stem that no record explains, a nota de adorno)
  is ignored (loss weight 0 in training, not counted in the measure), never learned or counted as background.
- Weights `/mnt/ssd2/aimpromptu/ocr/models/det/<name>/`, outputs `/mnt/ssd2/aimpromptu/ocr/granular/det/<name>/`, scratch in there too.
- CPU jobs: `taskset -c 16-31`, 4 to 6 threads in all (data workers included). GPU: the orchestrator holds the kb-compute claim.

## 2. Grupos: what is predicted
One JSON per image (a granular tile or a pasajes crop), `pred/<sample id or crop>.json`, coordinates in pixels of that image, 24 px per staff space:

    {"grupos": [{"score": 0.97, "box": [x0,y0,x1,y1],
                 "members": [{"palo": [x0,y0,x1,y1], "tip": [x,y], "up": true, "heads": [[x0,y0,x1,y1], ...],
                              "left": 0, "right": 1, "figure": 8, "score": 0.99}, ...],       # left to right
                 "polys": [{"level": 1, "stub": false, "points": [[x,y] * 4]}]}],
     "cabezas": [{"box": [...], "score": 0.98}], "palos": [{"box": [...], "score": 0.97}]}

`left` / `right`: the líneas gruesas of the palo on each side (0 to 4). `figure` = 8, 16, 32 or 64 by max(left, right) = 1, 2, 3, 4.
A grupo has at least two members. `cabezas` and `palos` hold every one in the image, of a grupo or not.

### 2.1 Which líneas gruesas belong to a grupo (the user, 2026-12-10: "esto es inaceptable"; a hard rule, checked by code on EVERY predicted grupo)
- A línea gruesa is in a grupo only when a palo of that grupo comes out of it (the palo's ink touches it). Any other one, above or below, never.
- A grupo belongs to one pentagrama. It is shared by two (or three) pentagramas only when palos of notes of both come out of the SAME líneas gruesas; the usual
  sign is palos up and palos down from them. Seeing several líneas gruesas in the same x range is never a sign of a shared grupo.
  (In the dataset 117 of 138 shared grupos have palos up and down; in the other 21 a long palo of the other pentagrama reaches the same líneas gruesas, all in one
  direction: allowed only with the palo's ink unbroken from its head to the línea gruesa.)
- The pentagramas (the staff lines the OCR already finds) are an allowed input of the detector, beside the image: `staffs` of `granular/ocr/<crop>.json`, or the
  segmenter's for a línea. They are used to know in which pentagrama each head, palo and línea gruesa is.
- The líneas gruesas of a grupo are one pack: no white of more than 14 px between two neighbours (the user's older hard rule on white space in a red box).

## 3. Grupos: what is measured (per subgrupo, on the main grupo of each tile)
- **members right**: some predicted grupo has exactly the palos of the truth (one to one: x within 6 px, vertical overlap >= 60 % of the shorter).
- **figures right**: members right and every member's figure equals the truth's (`fields.figures`; puntillos do not change the figure).
- **grupo right** = figures right. Recall = grupo right / main grupos. Precision = grupo right / predicted grupos that share at least one palo
  with a known element of the tile (main, a whole known grupo, a known figura suelta). A predicted grupo that shares no palo with anything known
  is `unknown`: counted apart. A known grupo cut by the tile's border, or a nota de adorno, is ignored. Whole known grupos of the tile that are
  not main count in the precision only.
- `linea-gruesa`: IoU of the union of the polys >= 0.6. `palo`: x within 5 px, each end within 0.75 staff space. `cabeza`: centre within 0.5.
  Precision and recall of each, and the median IoU of the boxes.
- Time per image (CPU 4 threads and GPU).

## 4. Silencios: what is predicted and measured
Same folders and rules as section 1. One JSON per image: `{"silencios": [{"box": [x0,y0,x1,y1], "kind": "negra", "score": 0.98, "puntillo": null or [x0,y0,x1,y1]}]}`;
`kind` = a subgrupo of the categoría. A slur piece (`ligadura`), a head, a dynamic letter or a digit is never a silencio.
- **right**: box IoU >= 0.6 with the truth's silencio box and the same kind. **found**: IoU >= 0.6, any kind. Recall and precision per subgrupo, median IoU.
- The labels are NOT complete: the candidates behind them hold about 75-85 % of the real silencios. So a prediction on a place that no label
  explains is `unknown`, never an error by itself; a place labelled `ligadura` or `otro` in `match/silencio-labels.jsonl`, or a known head, palo,
  alteración, clave, armadura sign, puntillo or text, is a real error. The unknowns of val are then labelled (Sol) so that the precision is real.
- Training: an ink blob that could be a silencio and has no label is ignored (weight 0), never background.

## 5. Full líneas (the user, 2026-12-10)
In use a page is cut into líneas (both hands together; the Phase 1 segmenter) and every detector runs on all the líneas at once. So every detector is
also measured on full líneas: run on the whole línea at 24 px per staff space, keep what lies inside the box of a pasajes crop, measure as a crop.

## 6. Claves and Armadura: what is predicted and measured
One JSON per image: `{"claves": [{"box": [...], "kind": "clave-de-sol", "small": false, "pentagrama": 0, "score": 0.99}], "armaduras": [{"box": [...],
"kind": "sostenidos", "count": 3, "signs": [{"box": [...], "kind": "sostenido", "score": 0.98}], "pentagrama": 0, "score": 0.97}]}`; `kind` = a subgrupo of the
categoría; `pentagrama` = its index from the top of the image (the staff lines are an allowed input), or null.
- clave **right**: box IoU >= 0.6 and the same kind. armadura **right**: the same kind AND the same count of signs, box IoU >= 0.6; each sign: IoU >= 0.6.
- An alteración before a note is never an armadura, and an armadura's sign is never an alteración of a note: the error that matters most.
- The user's hard rules hold here too: a box never leaves its own pentagrama, holds its whole symbol, tight, and nothing else. They are checked by code on EVERY
  prediction, fallbacks included, before anything is shown.
- Labels of a crop may be missing (failed matches, the línea's start cut): a prediction that no label explains is `unknown`, not an error by itself.
- Added by the orchestrator (2026-12-10): a clave has a fixed place and size (`rules.check_clave_place`); the fa box holds its two dots; an armadura in the middle of a línea stands in
  both pentagramas; becuadros cancel any consecutive part of the old armadura, before or after the new signs. Use the predictions of `det/claves/final`.

## 7. Octavas: what is predicted and measured
An octava = the number (8, 8va, 8vb, 15, 15ma, 8a bassa) **with its dashed or dotted line**. A number with no line is fingering, never an octava; a dashed line of "cresc. - - -", "rit. - - -", a pedal
or a dotted slur is never an octava; "tr" + zigzag neither. One JSON per image: `{"octavas": [{"kind": "8va", "numero": [box] or null, "linea": [box], "line": [[x, y], ...],
"has_start": true, "has_end": true, "hook": false, "pentagrama": 0, "side": "above"|"below", "score": 0.97}]}`.
- `linea` runs from the first dash to the last one, thin (the dashes and nothing else, as the truth's boxes); the hook has its own `hook_box` (or null); `has_start` / `has_end` = false where the image cuts it or the línea ends with the octava open (an octava may go on in the next línea).
- **right**: the same kind; both ends of the line within 1 staff space of the truth's; the number's box IoU >= 0.6 when the truth has one. The ends matter most: they say which notes sound an octava away.
- `pentagrama` = the one it belongs to (the nearest one: `above` for 8va and 15ma, `below` for 8vb and 15mb). Two octavas never share a dash; one octava is never reported as two pieces (a gap
  where a note, a slur or a bar crosses the dashes does not cut it).
- The user's hard rules hold: boxes whole, tight, nothing else; checked by code on EVERY prediction.
- Full línea first: the lines are long, so the línea is the unit that counts; crops and tiles come after.

## 8. Alteraciones: what is predicted and measured
An alteración = the sostenido, bemol, becuadro, doble sostenido or doble bemol **of a note** (also inside a grupo, in an acorde, small, or between paréntesis). One JSON per image: `{"alteraciones":
[{"box": [x0, y0, x1, y1], "kind": "sostenido"|"bemol"|"becuadro"|"doble-sostenido"|"doble-bemol", "small": false, "parens": false, "pentagrama": 0, "place": 6, "score": 0.98}]}`.
- `place` = the note height the sign stands at, as the samples have it (`place` of the box: half spaces; see `lab/granular/` for its zero). It says which note the sign belongs to, so it matters most.
- **right**: box IoU >= 0.6, the same kind, and the same `place` (reported apart too). The box holds the whole sign, centred, tight and nothing else (the user's strict rule, 2026-12-10); parentheses are outside the box.
- **Never an alteración**: a sign of an armadura (section 6; the detector of Claves and Armadura is the judge: `det/claves`), a sharp or natural of an ornament over a trino or a mordente (kept apart as `unknown`),
  a "#" or "b" of text, a head, a cross of a fingering. A doble bemol is one item, never two bemoles; two bemoles side by side of two notes of an acorde are two items.
- Dense acordes are the hard case: signs staggered, touching one another, the heads, the palos or a slur. Every sign counts.
- The truth of a crop lists every alteración of its notes when the matcher read the whole crop: know what is complete before counting a detection as wrong; otherwise it is `unknown`.
- The user's hard rules are checked by code on EVERY prediction.
- 3B.3.1 (second pass): the network is run again on the image enlarged 1.35 x (`predict.second_pass`); the candidates there that are SMALL (height under 0.8 of the typical one of their kind) replace the small ones of the first pass
  that they stand on and are added where the first pass saw nothing; a normal-sized candidate of the first pass always has the say. A sign of small print (a cadenza) is seen at 0.5 to 0.96 there, at 0.2 to 0.6 on the normal image.
  A small sign whose ink box is a few px under the shortest sign of its kind is grown back by at most 2.9 px a side inside the network's own box (the faint tips of its strokes are not ink). Output items of this pass carry `"enl": true`.

## 9. Puntillos y números: what is predicted and measured (second session)
One JSON per image: `{"puntillos": [{"box": [x0, y0, x1, y1], "of": "nota"|"silencio", "head": [box] or null, "order": 1|2, "pentagrama": 0, "score": 0.98}],
"numeros": [{"box": [...], "n": 3, "bracket": [box] or null, "grupo": [box] or null, "pentagrama": 0, "score": 0.97}]}`.
- A puntillo = the dot to the RIGHT of a head or of a silencio, that makes it longer. `head` = the box of the head it belongs to (a silencio: its box): it matters most. `order` = 2 for the second dot of a doble
  puntillo. In an acorde each dot goes to one head. Allowed inputs beside the image: the staff lines and the predictions of the finished detectors (`grupos` for heads and palos, `silencios`, `claves`).
- **Never a puntillo**: a picado (above or below a head), the dots of a clave de fa, of a repeat bar or of a fermata, the dot of a text or of an "i", of a dotted line (octava, slur), a speck of dirt.
- A numero = the printed number of a tresillo or of any grupo with a number (2 to 48, two digits are ONE box), with or without a bracket. `n` = the number read. **Never a numero**: a fingering digit, an 8 or 15
  of an octava, a bar number, a page number, a time signature, a volta ("1.", "2."), a digit of a text. Doubt = no numero: a fingering taken for a tresillo is the worst error.
- puntillo **right**: centre within 5 px of the truth's and box IoU >= 0.4. **unit right** (counts most): the dots given to the heads of a truth unit (one stem) say the same `dots` (0, 1 or 2); units with 0 dots
  count too, because the truth is complete on them (exceptions of the format, section 4 of `08-annotation-format.md`: a dot of an ignored stem or of a merged head is not written; a dot of a silencio is not written).
- numero **right**: box IoU >= 0.5 and the same `n`. The truth writes a number ONLY over notes joined by líneas gruesas, and never over several grupos with a silencio: any other number predicted is `unknown`, not an error by itself.
- The user's hard rules are checked by code on EVERY prediction: a box whole, tight, nothing else in it; nothing of another pentagrama.

## 10. Figuras sueltas: what is predicted and measured (second session)
A figura suelta = one unit (the heads of one palo, or the redondas of one acorde) **in no grupo** and of normal size. One JSON per image: `{"figuras": [{"box": [all of it], "heads": [{"box": [...], "place": 6, "hollow": false}],
"palo": [box] or null, "up": true|false|null, "ganchos": 1, "gancho": [box] or null, "figure": 8, "subgrupo": "corchea", "same_note": false, "pentagrama": 0, "score": 0.98}]}`.
- `figure`: 1 redonda (hollow, no palo), 2 blanca (hollow, palo), 4 negra, 8 / 16 / 32 / 64 = 1 / 2 / 3 / 4 ganchos. `subgrupo` as in `dataset/granular/README.md` section 3 (`acorde` = 2 heads or more; the figure is
  given always). `place` = half spaces from the bottom line, as the samples have it. `same_note` = the same note on both sides of a palo, or with two palos (`misma-nota-dos-lados`; the truth writes it once: no sample).
- **right**: the same heads (one to one, centre within 0.5 space, same `place`), the palo (x within 5 px, each end within 0.75 space; null when the truth has none) and the same `figure`. Reported apart: heads, palo, figure, `gancho` (IoU >= 0.6).
- **Never a figura suelta**: a note of a grupo (a palo that a línea gruesa touches; the detector of Grupos is the judge), a nota de adorno (small head: reported apart as `"small"`, never counted as an error), a silencio,
  a head of a text or of a "°". Two voices on one column are two figuras; an acorde crossed by a palo of the other pentagrama stays whole.
- A redonda has no palo; a clean head with a palo broken by the print has one. The truth of a crop is complete (every unit is in its `.ann`), so on whole crops a figura that no truth unit explains is an error, except
  where the matcher failed (then `unknown`).
- The user's hard rules are checked by code on EVERY prediction: a box whole, tight, nothing else in it; nothing of another pentagrama; a palo is one run of ink from its head, its box centred on it.
- 3B.3.1: a palo of a chord of HOLLOW heads as wide as a redonda's (38 px: a whole note is 1.5 spaces wide, a blanca 1.25) whose ink across is under 0.55 of a staff line's (`assemble.hairline`) is a hairline, the barline a print draws
  against the last chord of a line, not a palo: the heads are redondas (`dropped`: `hairline-barline`; the heads of that line go together as one chord by their column). A palo is moved from 2 to 3 ganchos by `readnet.NetReader.recount`
  when the ink says three strokes on at least 4 of the 5 columns probed beside the palo's free end (`read.stroke_count`) and the flag spans 2.7 spaces or more.
- **A printed note is never lost** (the orchestrator, 2026-12-10, after 83 real notes were dropped on the 169 val líneas): a palo that the print left faint or broken keeps its figura, with `"palo_broken": true` and the palo box
  from the head to its far end over the collinear pieces. A rule may flag or correct a figura; it drops one only when the thing is not a note. Every head the network is sure of ends in a grupo, a figura, `small` or `dropped` with its reason.
- `same_note`: two heads at the same `place`, side by side and touching, each with its palo (or one palo between them): two figuras, both with `same_note` true (also when one of the two heads is of a grupo). The truth writes only the
  shorter one, so in the measure the other one is neither right nor an error.

## 11. Notas de adorno: what is predicted and measured (second session)
A nota de adorno = a unit, or a grupo of units, printed SMALL and squeezed before (or after) a normal note, that takes no time of the compás (`gr`, `gr/` of `08-annotation-format.md`). One JSON per image: `{"adornos": [{"box": [all of it],
"kind": "figura"|"grupo", "slash": true|false|null, "members": [{"heads": [{"box": [...], "place": 6}], "palo": [box] or null, "up": true|false|null, "ganchos": 1, "figure": 8}], "polys": [as in section 2],
"alteraciones": [{"box": [...], "kind": "sostenido", "place": 6}], "pentagrama": 0, "in_time": false, "score": 0.97}]}`; members left to right.
- **right**: the same heads of every member (one to one, centre within 0.5 space, same `place`), the same `figure` of every member, the same `kind`. Reported apart: found (the heads alone), `slash`, the alteraciones, `palo` and `linea-gruesa`.
- `in_time` = small notes that keep the time of the compás (`sm`: an orchestra's notes, a small pentagrama, a long run of more than 8): found, but never counted as an adorno, nor as an error.
- **Never a nota de adorno**: a note of normal size (25 to 34 px wide; a small head is 0.75 of the normal ones of the línea or less, 0.85 or more is normal), a silencio, an alteración, a text. A normal note taken for an adorno is the worst
  error: the reader would lose it. The other way round, a nota de adorno is never in the Grupos or Figuras sueltas of the reader: say which predicted grupos of `det/grupos` are adornos.
- The user's hard rules of sections 2.1, 8 and 10 hold, checked by code on EVERY prediction. A printed note is never lost.

## 12. Otros: the trinos (second session)
One JSON per image: `{"trinos": [{"box": [x0, y0, x1, y1], "kind": "tr"|"zigzag"|"tr-zigzag", "wave": [box of the wavy line] or null, "note": {"head": [box], "x": 512.0} or null, "alteracion": {"box": [...], "kind": "bemol"} or null, "pentagrama": 0, "score": 0.97}]}`.
Ligaduras and texto are found by nobody: a trino detector must never take one for a trino.
- `tr` = the two letters "tr" (italic, one sign, one box); `zigzag` = a short wavy sign with no letters, also with a small vertical stroke (a mordente); `tr-zigzag` = the letters followed by a wavy line: `box` = the letters, `wave` = the
  line, whole. They are the `tr`, `zz`, `trzz` of `08-annotation-format.md` section 8 (read it: `zzend`).
- `note` = the head of the note that has the trino: the nearest column under the sign (over it when the sign is printed under the note), in the pentagrama of the sign. An alteración printed just over, under or right of the sign is `alteracion`.
- **right**: the truth trino at the same note (column within 1 space, same pentagrama) with the same `kind`; on the granular tiles also box IoU >= 0.5. Reported apart: `note`, `kind`, `alteracion`, the end of `wave` against `zzend`.
- **Never a trino**: "tr" inside a word ("stretto", "tranquillo", "troppo"), a dynamic, "Ped.", an arpegio (a VERTICAL wavy line), the dotted line of an octava, a cresc. hairpin, a ligadura, a trémolo, a silencio de negra, a turn (an S lying down: gives
  nothing, listed apart), a mark of fingering. Doubt = no trino; but what the rules put aside is in `dropped`, drawn, and looked at.
- The user's hard rules hold on EVERY prediction: a box whole, tight, nothing else in it; nothing of another pentagrama.
