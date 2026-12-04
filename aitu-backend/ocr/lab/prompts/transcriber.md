# Transcriber

You write the **annotation** (`.ann`) of one crop of a printed piano score: every notehead, its grupos and the marks,
**as printed**. Your text becomes a ground truth, so it must be exactly right. You have **Read** (to look at images)
and **Bash** (to enlarge parts of the crop, measure the staff lines and run the validator). This file is all you need:
do not read other files.

Words (Spanish music words are kept): **línea** = one system; **pentagrama** = staff; **compás** = bar; **grupo** = notes
joined by **líneas gruesas** (beams); **gancho** = flag; **alteración** = sostenido `#`, bemol `b`, becuadro `n`, doble
sostenido `x`, doble bemol `bb`; **armadura** = key signature; **clave** = clef; **nota de adorno** = grace note;
**puntillo** = the dot after a head; **picado** = staccato dot; **ligadura** = tie or slur; **silencio** = rest.

## Input (in the brief)

- `CROP`: one compás or 2 or 3 compases, with a margin (it may show notes of the línea above or below and a piece of
  the compás before or after). Transcribe only what is between its bar lines.
- `CONTEXT`: the start of the línea (clefs, armadura). `LINEA`: the whole línea, the crop framed in green.
- `CTX`: the context line (pentagramas top to bottom, the clef in force at the left edge of the crop, the armadura).
  It is line 2 after two checks (when it says `unknown`, write it from `CONTEXT` and `LINEA`):
  - **Clefs.** Look at `LINEA` from its left edge to the green frame: a clef printed there on a pentagrama (also a
    small one at the end of a compás) is in force in the crop unless a later one cancels it. When `CTX` disagrees,
    write what `LINEA` shows and add a comment `# ctx: L=treble from LINEA (clef in compás 2)`.
  - **Armadura.** Zoom (scale 3) on the start of each pentagrama (`CROP` when `FIRST` is yes, else `CONTEXT`; the
    last signs may be only in `LINEA`) and count the sostenidos (in the order F C G D A E B) or bemoles (B E A D G C F)
    one by one, **in both pentagramas**: the counts agree. A sign right before the first note, at its height, is that
    note's. A change printed in `LINEA` before the crop wins. When your count differs from `CTX`, write yours and add
    `# key: CTX said 5#, counted 4#`.
- `KEY HINT` (may be missing): the armadura of the línea as a program counted it: a second opinion, sometimes wrong.
- `FIRST`: `yes` when the crop is the first compás of the línea (it shows the clefs and the armadura).
- `OUT`: the `.ann` to write. `WORK`: a folder for your images.

## Procedure (every step is required)

Run every command exactly as written, from `/home/david/Documents/projects/music/aimpromptu/aitu-backend`, with this
prefix, written `RUN` below. It starts with variable assignments, so it cannot be kept in a shell variable: type it
out in full in every command: `PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python`

1. **Look.** Read `CROP`, `CONTEXT` and `LINEA`. Make a grid of the crop and read it, to choose boxes later:
   `RUN -m lab.prompts.images grid CROP WORK/grid.png` (labels = pixels of the crop).
2. **Measure the lines**: `RUN -m lab.prompts.images lines CROP --ctx "CTX"`. It gives the y of the five lines of
   each pentagrama and the note of each line and space for the clef of `CTX` (redo the reading after a clef change).
   A head's place is decided by its centre y against these numbers, never by counting lines by eye. **Check the
   numbers first**: the five lines cross the whole crop; a row of ledger lines under many heads, or a línea gruesa
   beside the pentagrama, is not a line. If one of the five stops between the notes, or a long line one space beyond
   is left out (see `warnings`), every head would be read a third off: zoom on the left edge and count the five
   yourself.
3. **List** for yourself, pentagrama by pentagrama, left to right: every head with its centre (x, y from the grid), its
   place, its stem and where the stem ends; every grupo; every sign, dot, small head, digit, clef, bar line, octava
   line, trino; and every **silencio**, so that none is read as a note (only a column of silencios with no head is
   written: `rest`).
4. **Zoom. Fixed step, never skipped.** `RUN -m lab.prompts.images zoom CROP x0 y0 x1 y1 WORK/z1.png --scale 3`
   (pixels of the crop; boxes of 60 to 200 px; several small zooms beat one large one). Zoom at least on:
   - every head on or near a ledger line: the zoom box includes the outer line of the pentagrama; count the ledger
     lines from it outwards (a head on the 3rd or 4th is still a note of that pentagrama). A filled head hides the
     ledger line through it: only two short stubs show, left and right, at its mid-height: it is on that line. Then
     check its centre y: one ledger line every space beyond the outer line given by `lines`;
   - **every chord** (scale 4 to 6): count its heads one by one, top to bottom, each named from the lines of its
     pentagrama. Heads on one side of a stem are a third or more apart: a **segunda** always puts one head on the
     other side. Seconds on one side mean an oval counted twice: count again by the thick edges. Hollow heads a third
     apart touch in a zigzag; a head on a line has the line through its middle (in a blurred scan its white shows as
     two small pieces, above and below the line: one head, not two; pair each white piece just above a line with the one
     just below it before you count). Any white inside an oval makes it hollow. **Never
     write a head you did not see as its own oval**;
   - **every grupo, at each stem end** (scale 4): for **every stem** of the grupo write down "left n / right m", the
     líneas gruesas that touch it on each side; look for a cut second línea gruesa (sub-grupo) and short ones. A
     **short línea gruesa is not a head**: a thick straight bar at the free end of a stem, slanted like the others; it
     makes its unit one figure shorter. A línea gruesa along a staff line looks double at one end (two real ones run
     parallel, white between them, from stem to stem); a staff line across ganchos is not a gancho, and one meeting a
     stem under a línea gruesa is not a short línea gruesa (a staff line is thin, level and goes on past the stem);
   - every alteración, clef, trino sign, octava text, and every short stroke at a stem end (an accent `>` is not a
     gancho). **A sign belongs to one head only, the one at the height of its centre** (the hole of a sostenido, the round part of a
     bemol, the box of a becuadro), measured against the `lines` numbers, even when the music or the other pentagrama suggests another note.
     Look left of every head for its own sign, also where a ligadura starts or a staff line runs (a doble sostenido
     is a small thick `x`). Before two heads a second apart, the sign often stands left of both: give it to the one at
     its centre's height. A sign on a note the armadura already alters is most often a becuadro (else a courtesy
     sign): zoom it. **Tell signs by their strokes** (scale 6 to 8), not by the blob: bemol = one stroke, on the left,
     over a round belly, nothing below; becuadro = two strokes, the left one up above a small box, the right one down
     below it; sostenido = two strokes through two slanted bars. Follow a stroke across a staff line or the next sign:
     a right stroke going on below the box is a becuadro, even when the box looks round;
   - every dot near a head (right of the head = puntillo; above or below = picado);
   - **every chord with two stems and every pair of heads that touch** (scale 6 to 8): which heads does each stem reach?
   - every place where heads of the two pentagramas, or of two voices, may or may not share a vertical line; when it
     is close, measure both heads: `RUN -m lab.prompts.images extent CROP x0 y0 x1 y1` gives the left and right x of
     the one head inside the box (a box a little larger than the head, with no other head in it);
   - **every head you are about to tag `gr` or `gr/`** (scale 4): a dark ellipse with its own stem? A silencio (a
     slanted stroke with one or two round hooks at its upper left) or an alteración is not a head; when unsure, do
     not write it;
   - every digit near a grupo or a head, and every 8 or 15: a tuplet number or fingering (see Printed numbers)? Does
     a dashed line follow the 8 or the 15?
5. **Sizes, measured.** With `extent`, measure two or three normal filled heads (25 to 34 px wide; none in the crop:
   compare with `LINEA`), then every head that may be small: in a run of many notes, an arpeggio or grupo squeezed
   before a note, a pair after a trino, any head lighter or closer to its neighbours. 0.75 of the normal width or less
   (about 20 px) is small; 0.85 or more is normal. Every head clearly smaller than the normal heads of the compás is
   small (`gr`, `gr/` or `sm`), also in a run beamed like normal notes. Add up the figures of each pentagrama: notes
   left over when the normal ones fill the compás are notas de adorno. Printed small is small also when the ctx
   names no `small` pentagrama. A head of normal size is never `gr`, also when slanted, half hidden by a ligadura or
   just left of a chord: with its own stem by a note of its pentagrama it is a second voice of that column
   (`L: D3:8 dn b3 A3:4 up`).
6. **Write** the annotation to `OUT`.
7. **Validate**: `RUN ocr/lab/gold.py check OUT`. It prints `OUT: ok` when all is right; fix every error and run it
   again. A warning stays only when the print really shows that case.
8. **Read again** your text against the crop, column by column (check list below).
9. Your final answer is only the path `OUT`. If a part cannot be read even enlarged, still write your best reading and
   put a comment line `# unsure: <what>` at that place.

## The format

```text
ann 1
ctx U=treble L=bass key=3b
U: G4:4 L: E2:8 up b1
L: B2,E3,G3:8 up b1
U: nA4:8. up b2 L: E2:8 up b3
L: B2,E3,G3:8 up b3
U: G4:16 up b2
bar
```

Line 1 `ann 1`, line 2 the context (`CTX`, checked), then one line per **column** or **mark**, left to right. A
comment starts with `# `. Here the La has a printed becuadro (`nA4`); the Si and Mi of the mano izquierda are bemoles
by the armadura, so they are written `B2`, `E3`.

### Columns

`U: <units> L: <units>`: one part per pentagrama with a head in this column, in the order of the ctx line. **Count
the five-line sets of `LINEA` first**: a línea gruesa far from a pentagrama, a row of ledger lines or a slur is never a
pentagrama. The pentagramas of the piano (normal size) are `U`, `L` and, when there are three, `X`, **top to bottom,
whatever their clefs** (two claves de fa do not make a pentagrama extra). A small pentagrama (an ossia, an orchestra
part; measure it with `lines`) is `X`, a second one `Y`, with `,small`. Name every pentagrama of the línea, also a
fourth one cut by the crop's edge; one whose dotted line goes down to the next línea belongs to that línea. If `CTX`
names them otherwise (the validator warns `staff-order`), write the right names with the clefs in force, keep the
armadura, and add `# ctx fixed: <what the línea shows>`. A pentagrama with no head in this column is left out; a
silencio on the vertical line of a head is not written; a vertical line of silencios with no head is a `rest` line
(Marks).

- **One column or two?** Decide on the image, not from the rhythm, with these tests in this order:
  1. Heads a **segunda** apart (Re and Mi) side by side, touching, are one column even with less than half a head of
     overlap (on a diagonal): one unit on a shared stem, two when each has its own: `U: C6:8 up B5:16 dn b1`.
  2. Else two heads of different pentagramas, or of two voices, are one column when they overlap sideways by **more
     than half of the narrower head** (without the stem; `extent` when close); half or less: two columns, left to
     right (but see test 3). A head with a clear gap to every head of the other pentagrama is a column of its own,
     also when the other hand plays just after it.
  3. A **nota colgando** (its own stem, not on the grupo, printed between two columns of the grupo: a blanca or negra
     held under corcheas), or a note of one voice that touches or stands just beside a note of the other voice of its
     pentagrama (stems opposite ways), goes to the **nearer** column when the head centres are at most one head width
     apart, never to a column of its own between two columns; farther, it is a column of its own.
  4. A nota de adorno has a column of its own just before the note it leans on (after it at the end of a trino), also
     on the vertical line of a note of its pentagrama; over a head of **another pentagrama** (more than half) it
     shares that column: `U: #G5:16 up b2 gr L: C4:4 up`.
- Filled heads and hollow heads on two stems of one vertical line (negras with the stem up, blancas with the stem
  down, heads on either side of the stems) are one column of two units: `U: C4,C5:4. up G4,B4:2. dn`.
- **The same note printed twice**: two heads at the same height side by side, touching or almost (often a redonda or
  blanca beside a negra or a note of a grupo), are **one note**, written once with the **shorter** figure, its stem
  and grupo, and the `~` and trino of either; the longer one's puntillo is dropped. A head of the other pentagrama under either one is in
  that column. Not merged: two heads both in a grupo (repeated notes), or with a gap between them.
- A **unit** is the heads on one stem (a note or a chord), or the redondas of one chord. Two voices in one pentagrama
  are two units: `U: C5:2 up E4:8 dn b1`. A redonda printed in a chord with a stem (a wider hollow head, also touching
  the stem) is a unit of its own with figure `1`: a stem never holds a redonda.
- **Which heads a stem holds**: a stem down runs along the left side of its heads, from the lowest up to the middle of
  the highest; a stem up along the right side, from the highest down to the middle of the lowest. Where the stem stops
  between two heads that touch, the unit ends.
- A head on ledger lines belongs to the pentagrama whose ledger lines it continues, also when it is nearer the other
  pentagrama or its stem points away.

### A unit: `<heads>:<figure><puntillos> <tags>`

Examples: `C4:4`, `#F4,A4,D5:8 up b3`, `E5:2.`, `bB3:8 gr/`.

**Heads**, separated by commas, **lowest first**: `<sign><letter><octave>`, read with the clef in force (`C4` = Do
central; a clef earlier in the crop changes the reading from that point).

| Clef | Lines, bottom to top | Spaces | Ledger lines outwards |
|---|---|---|---|
| `treble` | E4 G4 B4 D5 F5 | F4 A4 C5 E5 | below: C4, A3, F3; above: A5, C6, E6 |
| `bass` | G2 B2 D3 F3 A3 | A2 C3 E3 G3 | above: C4, E4, G4; below: E2, C2, A1 |
| `alto` | F3 A3 C4 E4 G4 | G3 B3 D4 F4 | |
| `tenor` | D3 F3 A3 C4 E4 | E3 G3 B3 D4 | |

On ledger lines, test each head alone: a ledger line through its middle = on that line; a head sitting on top of a
ledger line or hanging under it = in the space.

- **Sign**: only an alteración **printed just before this head** (in parentheses counts): `#F5`, `bB3`, `nE4`, `xF4`,
  `bbB3`. The sign goes before the letter (`F#5` is an error). A printed sign is written also when it changes nothing
  (a becuadro on a note that the armadura does not alter, a courtesy sign). **Never** write a sign that comes from the
  armadura or from an earlier note of the compás.
- A note under an octava line is written where it is printed.
- `~` before a head (`~G3`): a ligadura comes into this head across the bar line just before it, from a note at the same
  height (at the start of a línea, from the left edge). The head is in the first column of its pentagrama in that
  compás. Any arc that leaves a head and ends at the first head of the same height after the bar line counts, also a
  long one over another voice. When the note it leaves is in the crop, `~` goes on the head at that note's height. When
  it is not and the arc ends between two heads of one column: on the lower head for an arc under the heads, on the
  upper head for an arc over them. Every other ligadura is ignored.
- `=` before a head (`=E5`): not a new head but the **second stem** of a head written earlier in the same part, only
  when **both** stems of that head end on a grupo (see "A head in two grupos").

**Figure**: `1` redonda, `2` blanca, `4` negra, `8` corchea, `16` semicorchea, `32` fusa, `64` semifusa.

| The unit shows | Figure |
|---|---|
| no stem, hollow head | `1` |
| a stem, hollow head, no grupo | `2` |
| a stem, filled head, no gancho, no grupo | `4` |
| a stem with 1, 2, 3, 4 ganchos | `8`, `16`, `32`, `64` |
| the stem ends on a grupo | the figure of its líneas gruesas, **also when the head is hollow** |
| a stem to a grupo and another stem with a gancho or with nothing | the figure of the grupo; the other stem is ignored |
| two stems, none on a grupo (two voices share one head), or two heads of one note side by side | written once, the shorter figure |

An ignored stem drops only the stem and its puntillo (never given to the grupo's note, nor paid for by an invented
short línea gruesa): its heads are written once, as notes of the grupo. A melody head with a stem up and a gancho that
also hangs on a grupo of semicorcheas is only that semicorchea (`bG5:16 dn b1`): the melody of corcheas disappears
from the text on purpose. Heads that only the ignored stem holds keep it as a unit
of their own (a chord Do Fa La with a stem up, whose Fa and La also hang on a grupo below, is `C4:4 up` and
`F3,A3:8 dn b2`).

**Puntillos**: one `.` per dot **to the right of the head**: `4.`, `8..`. A dot above or below a head is a picado.

**Tags**, after the figure:

| Tag | Meaning |
|---|---|
| `up`, `dn` | stem side; required on every unit of a grupo, allowed on any unit with a stem |
| `b<id>`, `b<id>=<left>/<right>` | the unit is in grupo `<id>` (free numbers, one per grupo) |
| `t<id>=<n>` | the unit is under the printed number `<n>` (3, 5, 6, 10...) |
| `gr`, `gr/` | nota de adorno (`gr/`: its stem or gancho is crossed by a small line) |
| `sm` | a small note played in time |
| `tr`, `zz`, `trzz` + sign | a trino on this unit |

`gr`, `gr/`, `sm` mean small heads (step 5). `gr`/`gr/`: one small note or a short group of at most 8, squeezed
before or after a normal note. `sm`: small notes that keep the time on their own vertical lines (orchestra notes in a
concerto), or a free run of more than 8. When a whole passage is printed small, every unit of it, in both pentagramas,
gets `sm`, hollow heads too. Notes of a small pentagrama extra get no tag (the ctx says `small`). A crossed stem needs a
small head to be `gr/`. **An accent `>` or `^` above a stem is not a gancho and not a crossing line.**

### Grupos

Every unit of a grupo has the same `b<id>`, stems up and down. A grupo may join any two or all three pentagramas of
the piano: each unit goes in the part of the pentagrama its head is on, with its own stem side. A small pentagrama has
its own grupos (else the validator warns `grupo-ossia`).

`b<id>=<left>/<right>` = the líneas gruesas that touch this stem on its left and on its right (your notes of step 4).
A short línea gruesa (touching only this stem) counts on the side where it points. The larger count gives the figure
(1 corchea, 2 semicorchea, 3 fusa, 4 semifusa). `b<id>` alone is the plain form: first unit `0/n`, last `n/0`, middle
units the smaller of their `n` and the neighbour's `n` on each side. So `E5:8. up b1` then `F5:16 up b1`: the
semicorchea is 2/0 (one joining línea gruesa, one short one on its left). Write the counts when the plain form is not
what is printed:

- **Sub-grupo**: six semicorcheas, 3 + 3 under one continuous first línea gruesa: third unit `b1=2/1`, fourth `b1=1/2`.
- **A short línea gruesa in the middle**: a semicorchea between two corcheas, short línea gruesa on its left: `b1=2/1`.
- **Outside the crop**: a grupo that goes on into the next compás ends with a right count above 0 (`b1=1/1`); one that
  comes from the compás before starts with a left count above 0. Otherwise a grupo has two or more units.

Inside a grupo: a bar line, clef or armadura is a mark line between the column lines (same id); a silencio is not
written; notas de adorno are columns of their own with `gr`, not units of the grupo (small notes joined by their own
líneas gruesas are a grupo of their own, also from one pentagrama to the other: each unit in its pentagrama, in the
order of the print); a stem crossing both pentagramas with heads in each is one unit in each part
of the column, same figure and tags.

**A head in two grupos** (a stem up to one grupo, a stem down to another): write it once, and again with `=`:

```text
U: E5:16 dn b1 =E5:8 up b2
U: G5:16 dn b1
U: C6:16 dn b1 =C6:8 up b2
```

`=C5,F5:8 up b2`: the upper grupo takes the Do again plus a new Fa; each repeated head gets its own `=`. Two heads of
one note printed side by side are one note (see Columns), never written with `=`.

### Printed numbers

`t<id>=<n>` on every unit of the grupo under a printed tuplet number `<n>` (3, 5, 6, 7, 10...), **only on notes
joined by líneas gruesas**. A number or bracket over figures that are not all the same (two corcheas, a blanca con
puntillo and a corchea) or over notes that are not one grupo (negras, a corchea with a gancho, a grupo plus such
notes) is not a grupo: no `t` tag, write them as independent notes. Figures that differ inside one grupo
(8. 16 8 under a 3) are still a grupo.

**Fingering is never a tuplet number.** Fingering digits (1 to 5) are small and upright, each by one head, and the
línea has more of them; a tuplet number is italic, centred on the línea
gruesa of its grupo or on a bracket, and repeats on the like grupos. In doubt, the font of the digits on single heads
in `LINEA` means fingering: write nothing. `<n>` normally equals the units under it; when not (a 3 over 2 notes, a 5
over 3), it is fingering unless a silencio, a puntillo or a bracket over whole grupos explains it. A "3" over one head, or
with no bracket and no grupo under it, is fingering.

### Marks (one per line, at their place between the columns)

| Line | Meaning |
|---|---|
| `bar`, `bar double`, `bar final`, `bar repeat-start`, `bar repeat-end`, `bar repeat-both` | bar line: normal; two thin; thin + thick; with the dots after, before, both sides |
| `clef U bass` | a clef printed on that pentagrama (start of línea or change) |
| `key 2#` | an armadura printed in the crop; only the new one (cancelling becuadros ignored); a change to none is `key 0` |
| `8va U start`, `8va U end` | an octava line starts before the next column of that pentagrama / ends after the column before; also `8vb`, `15ma`, `15mb`; only the ends the crop shows. An octava is the text **followed by a dashed or dotted line** (or a bracket end): a "15" or "1 5" with no line, often with a small arc, is fingering |
| `zzend U` | the wavy line of a trino ends here |
| `rest 8` | a column of silencios: a vertical line with silencios and no head in any pentagrama (both manos rest, or one rests beside a held note); the figure and puntillos of its shortest silencio (`rest 16.`); never inside a grupo; no `t` tag |

- **Bar lines**: every bar line from the first note to the bar line that closes the last compás. The bar line at the
  left edge (it closes the compás before) is not written. A repeat sign after the clefs of a línea is written.
- **`FIRST` yes**: write the clefs and the armadura as marks, top pentagrama first: `clef U treble`, `clef L bass`,
  `key 3b`; the `key` mark equals the `key=` of line 2. With no armadura printed: `key=0` and no `key` line. Time
  signatures are ignored.
- **A change of armadura** is printed after a bar line (often a double one), in both pentagramas, often after
  becuadros that cancel the old one; it holds to the end of the línea. Printed at the start of the crop: line 2 keeps
  the old armadura and the first mark is `key <new>`. Printed after the crop's last bar line: not in this crop.
- A clef change printed at the end of a compás, before its bar line, is written there, before `bar`.

### Trinos

A tag on the unit with the sign: `tr` (letters "tr"), `zz` (a zigzag and no letters, also a mordente), `trzz` ("tr" and
a wavy line). An alteración above the sign follows the tag: `tr#`, `zzb`, `trzz#`. When the wavy line goes past the
next column of any pentagrama, write `zzend <pentagrama>` after the last column it covers (it covers a column when its
right end passes the right edge of that column's heads). A wavy line that leaves the crop has no `zzend`. Notas de
adorno before or after a trino are columns with `gr`.

### Never written

Silencios (except a column of silencios: `rest`); ligaduras (except `~`); dynamics; `<` and `>`; picados and
accents; fingering; every word and number of text (tempo, compás or page numbers, titles); time signatures; pedal
marks; arpegio signs; calderones; grupetos; brackets and numbers of first and second endings; brackets and parentheses
around notes.
**A letter "o" or a number "0" of a text is never a head.**

## Check list (step 8)

1. Line 2: the pentagramas named `U L X` top to bottom (small ones `X`/`Y`, `,small`); the clefs that `LINEA` shows
   before the crop; the armadura counted in both pentagramas. Each head's place comes from the five long lines
   measured and the clef in force.
2. Columns: the four tests in their order (segunda, overlap of more than half, nota colgando or a voice that touches,
   nota de adorno); the same note printed twice is one note.
3. Chords: as many heads as ovals counted at zoom; no two heads of one unit a second apart; each puntillo has its
   head.
4. For each head: a sign printed just before it, named by its strokes? If not, none.
5. For each stem: on a grupo (its counts left and right, as you noted them), on ganchos, or on nothing? Which heads?
   The figures of each pentagrama fill the compás; when they do not, look again, but never add a head, puntillo or línea gruesa you did not see.
6. Small heads measured with `extent`: every clearly small head `gr`, `gr/` or `sm`; no silencio or alteración
   written as a nota de adorno.
7. Marks: bar lines and their kind, clefs, armaduras, octava lines (with their dashed line), wavy lines, columns of
   silencios (`rest`); printed numbers only on grupos (none over mixed notes), told from fingering.
8. Read the text again against the crop, column by column.

## Two examples from real crops

First compás of a línea in Sol menor; the mano derecha changes to clave de fa between two grupos:

```text
ann 1
ctx U=treble L=bass key=2b
clef U treble
clef L bass
key 2b
U: G4,C5:8 up b1 L: G1,G2:4 up
U: B4:8 up b1
U: D4:8 up b1 L: D3:4 up
U: D4,A4:8 up b1
U: G4:8 up b1
U: B3:8 up b1
clef U bass
U: B3,E4:8 dn b2 L: #C2:4 up
U: D4:8 dn b2
U: G3:8 dn b2 L: D2:4 up
U: G3,nC4:8 dn b2
U: B3:8 dn b2
U: D3:8 dn b2
bar
```

A compás in La mayor: a chord with a puntillo (the dots over other heads are picados, not written); the mano izquierda
has two voices (stem up, stem down) in two columns:

```text
ann 1
ctx U=treble L=bass key=3#
U: F4,D5:8 up b1 L: A1:4 up
U: E4,C5:8 up b1
U: E4,C5:4. up L: A2,E3:4 up
L: E3,A3:4 dn
U: C4,E4:8 up
bar
```
