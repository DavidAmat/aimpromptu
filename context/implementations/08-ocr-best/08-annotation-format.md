# 08. The annotation format (`.ann`)

An annotation is a small text that says what one crop of a printed piano sheet holds: the notes, their grupos and the marks, as printed. The
ground truth of the dataset and the output of the OCR are both annotations, so the metrics compare two texts of this format. The code is
`aitu-backend/ocr/aitu_ocr/annotation/` (parser, writer, validator). Plan: [`08-plan.md`](08-plan.md), sections 2.3, 2.4 and 2.6.

This document is complete alone: an agent that reads only this file can write the annotation of a crop.

## 1. The idea

- **As printed.** The annotation says what the eye sees in the crop. It does not say what sounds. The armadura is not applied to the notes, an
  octava line does not move them, a ligadura removes nothing. A later step (the second pass) computes what sounds.
- **One line per column**, left to right. A column is every notehead printed on one vertical line, in all the pentagramas of the línea: the notes
  that are played at the same moment.
- **Marks have their own line**, at their place in the left to right order: bar lines, clefs, armaduras, the start and the end of an octava line,
  the end of the wavy line of a trino.
- **No pixel coordinates.**

A first example, one compás in Mi bemol mayor:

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

The mano derecha plays a negra, then a corchea with puntillo and a semicorchea in one grupo. The La has a printed becuadro (`nA4`). The Si and
the Mi of the mano izquierda are bemoles by the armadura, so they have no printed sign and are written `B2` and `E3`.

## 2. The file

| Line | Content |
|---|---|
| 1 | `ann 1` (the format and its version) |
| 2 | `ctx ...` (the context, section 3) |
| 3 and later | one column (section 4) or one mark (section 7) per line, in the left to right order of the print |

Empty lines are allowed. A comment starts with `# ` (a `#` and a space) at the start of a line or after a space, and goes to the end of the line
(the parser drops comments). Tokens are separated by one or more spaces.

## 3. The context line

`ctx U=treble L=bass key=3b`

- It names the pentagramas of the crop **from top to bottom**, each with the clef in force at the left edge of the crop: `treble` (clave de sol)
  or `bass` (clave de fa). `alto` and `tenor` exist for other prints.
- `U` is the main pentagrama of the mano derecha, `L` the main pentagrama of the mano izquierda. A línea of **three pentagramas of one size**
  (the piano on three pentagramas, as Debussy writes it) names them `U`, `L`, `X` from top to bottom, whatever their clefs (two claves de fa
  do not make a pentagrama extra); all three are played, and a column or a grupo may hold units of any of them. A **small** pentagrama is an
  ossia or the part of another instrument, `X` (a second one, `Y`), above or below; it is not played and has its own grupos. It says so:
  `ctx U=treble L=bass X=bass,small key=2b`. The notes of a small pentagrama are small because their pentagrama is small: they get no `sm`
  tag. Count the five-line sets of the línea: a línea gruesa or a row of ledger lines is never a pentagrama. The names follow the print
  strictly from top to bottom: `U`, `L`, `X` for three pentagramas of one size; small ones get `X`, then `Y`, also top to bottom (added
  2026-12-08, 3.1.3: a truth had swapped them).
- `key=` is the armadura in force at the left edge of the crop: `0`, `1#` to `7#`, `1b` to `7b`. A change of armadura printed at the start
  of the crop is not in force at its left edge: the ctx keeps the old one and the crop starts with a `key` mark (section 7).
- The context is **given** with the crop (it comes from the start of the línea and from the changes before the crop). The transcriber checks
  it before writing it: the clefs against the whole línea (a clef printed earlier in the línea is in force until another cancels it), the
  armadura counted sign by sign in both pentagramas (sostenidos F C G D A E B, bemoles B E A D G C F; a sign right before the first note, at
  its height, is that note's). It is needed to read the notes: the clef turns a place on the pentagrama into a note name.

## 4. A column

`U: <units> L: <units>`

- A column line holds one part per pentagrama that has a notehead in this column, in the order of the context line. A pentagrama with no note in
  this column is left out. A hand that rests gives no line: a silencio is not written, except a column of silencios (section 7,
  `rest`).
- A part holds one or more **units**. A unit is the noteheads that share one stem (one note, or a chord), or the redondas of one chord.
  Two voices in one pentagrama are two units: `U: C5:2 up E4:8 dn b1`.
- **One column or two.** Decide it on the image, not from the rhythm, with these tests in this order:
  1. Heads on neighbouring places (a second apart: Re and Mi) that are printed side by side, touching, are **one column**, also when they
     overlap by less than half a head (they stand on a diagonal): one unit when they share a stem, two units when each has its own stem (two
     voices, one up and one down: `U: C6:8 up B5:16 dn b1`).
  2. **The same vertical line.** Otherwise two heads of different pentagramas, or of two voices, are one column when they overlap sideways by
     more than half the width of the narrower head (the width without its stem). An overlap of half or less means two columns, in their left
     to right order (a grupo of 10 notes against 6: only the notes that really stand above each other share a column). A head with a clear
     gap to every head of the other pentagrama is a column of its own, also when the other hand plays just after it.
  3. **A nota colgando** (a head with its own stem that is not on the grupo, printed between two columns of a grupo: a blanca or a negra held
     inside a grupo of corcheas) goes to the **nearer** of the two columns when the centres of the heads are at most one head width apart.
     Only when both are farther is it a column of its own.
  4. A nota de adorno has a column of its own, just before the note it leans on (or after it, at the end of a trino), also when the print
     puts it on the vertical line of a note of the same pentagrama. When its head overlaps a head of **another pentagrama** by more than half
     of the narrower head (often the first small note of a grupo of adorno over a note of the mano izquierda), it is in that column:
     `U: #G5:16 up b2 gr L: C4:4 up`.
- Filled heads and hollow heads printed on two stems of one vertical line (negras with the stem up, blancas with the stem down, heads on
  either side of the stems) are one column with two units: `U: C4,C5:4. up G4,B4:2. dn`, not two columns.
- **The same note printed twice.** Two heads at the same height side by side, touching or almost (often a redonda or a blanca beside a negra,
  a corchea or a semicorchea), are **one note**: write it once, with the **shorter** figure (a negra over a blanca or a redonda; the note of a
  grupo over a note that is not in one). It keeps the stem side and the grupo of the shorter one, and the `~` and the trino of either; a
  puntillo of the longer one is dropped. The pair is one column: a head of the other pentagrama under either head of the pair is in that
  column. Not merged: two heads that are both in a grupo (repeated notes), and two heads with a gap between them (a note and a later one,
  often joined by a ligadura).
- Heads on the same side of a stem are always a third or more apart: a segunda always puts one head on the other side of the stem. A chord
  with seconds on one side of its stem has an invented head.
- A redonda printed in a chord that has a stem (a wider hollow head, also when it touches the stem) is a unit of its own with the figure `1`: a
  stem never holds a redonda.

### 4.1 A unit

`<heads>:<figure><puntillos> <tags>`

Examples: `C4:4`, `#F4,A4,D5:8 up b3`, `E5:2.`, `bB3:8 gr/`.

**Heads.** One or more heads, separated by commas, from the lowest to the highest. A head is `<sign><letter><octave>`:

- On ledger lines, count each ledger line from the pentagrama outwards (above a clave de fa: C4, then E4, then G4) and test each head alone: a
  head that a ledger line crosses through its middle is on that line; a head that sits on top of a ledger line, or hangs under it, is in the
  space. Enlarge the image for this.
- The letter and the octave are the note **as read with the clef in force**: `C4` is the Do central. In clave de sol the lines are E4 G4 B4 D5 F5
  from the bottom; in clave de fa they are G2 B2 D3 F3 A3. A clef change earlier in the crop changes the reading from that point.
- The sign is the alteración **printed just before this head** in the crop, and only then: `#` sostenido, `b` bemol, `n` becuadro, `x` doble
  sostenido, `bb` doble bemol. A sign in parentheses counts as printed. **Never write a sign that comes from the armadura or from an earlier note of the
  compás.** With 3 bemoles in the armadura, a Si with no printed sign is `B4`, not `bB4`.
- The sign goes **before** the letter, as in the print: `#F5`, `bB3`, `nE4`, `xF4`, `bbB3`. `F#5` and `Bb3` are errors.
- A note under an octava line is written where it is printed, not where it sounds.
- `~` before a head (`~bE5`, `~G3`): a ligadura comes into this head across the bar line just before it, from a note at the same height (from the
  compás before, inside or outside the crop; at the start of a línea, the ligadura comes from the left edge). The head is in the first column of
  its pentagrama in that compás. The arc may be long, with notes of another voice under it: any arc that leaves a head and ends at the first head
  of the same height after the bar line counts. When the note it leaves is in the crop, the `~` goes on the head at the same height as that note,
  wherever the arc ends between the heads of a chord. When that note is not in the crop and the arc ends between two heads of one column, the `~`
  goes on the lower head for an arc under the heads and on the upper head for an arc over them. It is the only ligadura that is written. Every other
  ligadura is ignored.
- `=` before a head (`=E5`): this is **not a new head**. It is the second stem of the head `E5` written earlier in the same part, and it is used
  only when both stems of that head end on a grupo (section 5.4).
- **Which heads a stem holds.** A head is on a stem only when the stem reaches it: a stem down runs along the left side of its heads, from the
  lowest one up to the middle of the highest; a stem up runs along the right side, from the highest one down to the middle of the lowest. Two
  voices whose heads touch are two units with different heads. Enlarge the image: where the stem stops between two heads that touch, the unit
  ends.

**Figure.** `1` redonda, `2` blanca, `4` negra, `8` corchea, `16` semicorchea, `32` fusa, `64` semifusa.

| What the unit shows | Figure |
|---|---|
| no stem, hollow head | `1` |
| a stem, hollow head, no grupo | `2` |
| a stem, filled head, no gancho, no grupo | `4` |
| a stem with 1, 2, 3 or 4 ganchos, no grupo | `8`, `16`, `32`, `64` |
| the stem ends on a grupo | the figure of its líneas gruesas (section 5), **also when the head is hollow** |
| a stem to a grupo and another stem with a gancho, or with nothing (a negra or a blanca held under the grupo) | the figure of the grupo; the other stem is ignored |
| two stems, none on a grupo (two voices that share one head), or two heads of one note side by side (section 4) | written once, with the shorter of the two figures |

When a head takes the figure of its grupo and its other stem is ignored, a puntillo that belongs to the ignored stem is not written (a blanca or
negra con puntillo held under a grupo of corcheas is a corchea with no puntillo). A puntillo of the grupo itself is written (the next note of the
grupo then has a short línea gruesa). When the ignored stem also holds heads that are not on the grupo, those heads keep that stem: a chord Do Fa
La with a stem up, whose Fa and La also hang on a grupo below, is `C4:4 up` and `F3,A3:8 dn b2`.

The shape of the head is not written: it follows from the figure (`1` and `2` are hollow, the others filled). A hollow head on a grupo is drawn
filled, with the figure of the grupo.

**Puntillos.** One `.` per puntillo, after the figure: `4.`, `8..`. A puntillo is the dot **to the right of the head**. A dot above or below a
head is a picado and is ignored.

**Tags**, after the figure, separated by spaces. The parser accepts them in any order; the writer writes them in this order:

| Tag | Meaning |
|---|---|
| `up`, `dn` | The side of the stem. Needed on every unit of a grupo (also a grupo of small notes); allowed on any unit with a stem |
| `b<id>` or `b<id>=<left>/<right>` | The unit is in the grupo `<id>` (section 5) |
| `t<id>=<n>` | The unit is under the printed number `<n>` of a tresillo or of a grupo with a number (section 6) |
| `gr`, `gr/` | A nota de adorno (`gr/` when its stem or gancho is crossed by a small line). It takes no time of the compás |
| `sm` | A small note played in time: a note of the orchestra, a long run of small notes that fills the compás |
| `tr`, `zz`, `trzz` (+ sign) | A trino on this unit (section 8) |
| `@...` | An extra field of a program (for example `@x=412`). The validator and the metrics ignore it |

`gr`, `gr/` and `sm` all mean that the heads are **small** (smaller than the normal heads of the same page). Use `gr` or `gr/` for one small note,
or a short group of at most 8, squeezed before or after a normal note and not counted in the compás. Use `sm` when the small notes keep the time like
normal notes (they stand on their own vertical lines with the other pentagrama, their figures fill the compás), and for a long free run of more than
8 small notes. The figure of a small note is the printed one. Judge the size against the normal heads of the línea (the image of the whole
línea), not only of the crop: when a whole passage is printed small (the orchestra before the piano starts), every unit of it, in both
pentagramas, gets `sm`, hollow heads too. **Measure, do not guess**: a small head is 0.75 of the width of the normal heads or less (normal
heads are 25 to 34 px wide at 24 px per staff space, small ones 12 to 20 px); 0.85 or more is normal. A head printed small is small also
when the ctx names no small pentagrama. Notes left over when the normal notes already fill the compás are notas de adorno. A nota de adorno
is **clearly** small: a head of normal size is never `gr`, also when it is slanted, half hidden by a ligadura or printed just left of a
chord (with its own stem by a note of its pentagrama it is a second voice of that column). A silencio (a slanted stroke with round hooks),
a becuadro, a sostenido or a bemol is never a small head.

A crossed stem needs a small head to be `gr/`. **An accent `>` or a `^` printed above a stem is not a gancho and not a crossing line**: a normal
head with a short stem and an accent above it is a normal note.

## 5. Grupos

A grupo is the notes joined by líneas gruesas. Every unit of the grupo has the same `b<id>`; the ids are whole numbers, free, one per grupo of
the annotation. A grupo may hold units of two or three pentagramas (a grupo between the two manos, or across the three pentagramas of
section 3) and units with `up` and with `dn`; each unit is written in the part of the pentagrama its head is on. A small pentagrama has its
own grupos.

A **short línea gruesa** is never a head: it is a thick straight bar at the free end of a stem, slanted like the other líneas gruesas of the
grupo; it makes its unit one figure shorter.

### 5.1 The count of líneas gruesas

`b<id>=<left>/<right>`: how many líneas gruesas touch the stem of this unit on its left side and on its right side. A short línea gruesa (one
that touches only this stem) counts on the side where it points.

- The figure of the unit follows from the larger count: 1 is a corchea, 2 a semicorchea, 3 a fusa, 4 a semifusa. The validator refuses a unit
  whose figure and counts do not agree.
- Between two units next to each other, the líneas gruesas that join them are the smaller of the right count of the first and the left count of
  the second. The rest are short ones.

### 5.2 The short form

`b<id>` alone is enough for a plain grupo. The counts are then, with `n` the number of líneas gruesas of the figure (corchea 1, semicorchea 2...):

| Unit | Left | Right |
|---|---|---|
| first of the grupo | 0 | `n` |
| last of the grupo | `n` | 0 |
| in the middle | the smaller of `n` and the `n` of the unit before | the smaller of `n` and the `n` of the unit after |

So a corchea with puntillo and a semicorchea is `E5:8. up b1` then `F5:16 up b1`: the semicorchea gets 2/0, one línea gruesa that joins and one
short one on its left.

Write the counts when the short form is not what the print shows:

- **A sub-grupo.** Six semicorcheas joined 3 + 3 by one continuous línea gruesa: the second línea gruesa stops after the third note and starts
  again at the fourth. The third unit is `b1=2/1`, the fourth `b1=1/2`.
- **A short línea gruesa in the middle** of a grupo: say on which side it points. A semicorchea between two corcheas with its short línea gruesa
  on the left is `b1=2/1`. The validator asks for the counts here.
- **A grupo that goes on outside the crop.** The last unit of the crop has a right count above 0 (`b1=1/1`): the grupo goes on into the next
  compás. The first unit has a left count above 0: the grupo comes from the compás before.

```text
U: C5:16 up b1
U: D5:16 up b1
U: E5:16 up b1=2/1
U: F5:16 up b1=1/2
U: G5:16 up b1
U: A5:16 up b1
```

### 5.3 What stands inside a grupo

- A bar line, a clef or an armadura between two units of a grupo is a mark line between their column lines. The grupo keeps its id.
- A silencio inside a grupo is not written. The units before and after it stay in the grupo.
- Notas de adorno between the units of a grupo are columns of their own with `gr`. They are not units of that grupo. Small notes joined by their
  own líneas gruesas are a grupo of their own.
- A stem that crosses both pentagramas with heads in each is written as one unit in each part of the column, with the same figure and the same tags.

### 5.4 A note in an upper and a lower grupo

One head with two stems, one up to a grupo and one down to another grupo. Write the head once, and write it again with `=` for the second stem:

```text
U: E5:16 dn b1 =E5:8 up b2
U: G5:16 dn b1
U: C6:16 dn b1 =C6:8 up b2
U: G5:16 dn b1
```

The four notes are semicorcheas in the lower grupo `b1`. The first and the third are also corcheas in the upper grupo `b2`. There are four heads.

A unit may hold a head with `=` and new heads together (`=C5,F5:8 up b2`: the upper grupo takes the Do that the lower grupo also holds, and a
new Fa). Each head that is there again gets its own `=`: `=B4,=D5:8 up b2`.

`=` is only for two grupos. A head on a grupo that also has a stem with a gancho, or a plain stem (a negra or a blanca that is held), is written
once, as a note of the grupo: a note has one figure, the one of its grupo.

Two heads of one note printed side by side at the same height are one note (section 4, "The same note printed twice"), never written with
`=`.

## 6. Tresillos and grupos with a number

`t<id>=<n>` on every unit that the printed number covers: the units of the grupo under the number. `<n>` is the printed number (3, 5, 6, 7,
10, 22...). The ids are free, one per printed number. The tag is written only on notes joined by líneas gruesas: a number or a bracket over
notes with no línea gruesa (negras, blancas, corcheas with a gancho) is not written.

```text
U: C5:8 up b1 t1=3
U: E5:8 up b1 t1=3
U: G5:8 up b1 t1=3
```

Write the tag **only when a number is printed**. Three corcheas in the place of two with no printed number have no `t` tag.

**Fingering is never a tuplet number.** Fingering digits (1 to 5) are small and upright, each just above or below one head, and the línea has
more of them; a tuplet number is italic, centred on the línea gruesa of its grupo or on a bracket, and repeats on the like grupos. `<n>`
normally equals the units under it: a 3 over 2 notes, a 4 or a 5 over 3, or a 3 over one head is fingering, unless a silencio, a puntillo or
a bracket over whole grupos explains the difference.

A number (often with a bracket) that covers a silencio and two separate grupos, not one grupo, is not written (the user's rule of the
review round 3; added here 2026-12-08, 3.1.3).

## 7. Marks

One mark per line, at its place between the column lines.

| Line | Meaning |
|---|---|
| `bar` | A bar line. `bar double` two thin lines; `bar final` a thin and a thick line; `bar repeat-start`, `bar repeat-end`, `bar repeat-both` a bar line with the two dots of a repetition after it, before it, or on both sides |
| `clef U bass` | A clef printed on that pentagrama: at the start of a línea or as a change. The notes of that pentagrama after it are read with it |
| `key 2#` | An armadura printed in the crop: at the start of a línea or as a change. Write only the new armadura; the becuadros that cancel the old one are ignored. A change to no armadura is `key 0` |
| `8va U start`, `8va U end` | An octava line starts before the next column of that pentagrama, or ends after the column before. Kinds: `8va` (above, one octave up), `8vb` (below, one octave down), `15ma`, `15mb`. A line that starts or ends outside the crop has only the mark that the crop shows. An octava is the text (8, 8va, 15, 15ma, 8a bassa) **followed by a dashed or dotted line** or a bracket end; a "15" or "1 5" with no line after it (often with a small arc) is fingering: a change of fingers on one note |
| `zzend U` | The wavy line of a trino of that pentagrama ends here (section 8) |
| `rest 8` | A **column of silencios**: a vertical line of the print where silencios stand and no head of any pentagrama (both manos rest there, or one rests while the other holds a note). The value is the figure of its shortest silencio with its puntillos: `rest 8`, `rest 16.`, `rest 2`. It is drawn as blank space, the room a note of that figure takes |

- **Columns of silencios.** One `rest` line per vertical line of silencios with no head, at its place between the column lines (after a
  `bar` when it starts the compás, before it when it ends the compás). A silencio on the vertical line of a head (of any pentagrama) is not
  written, and a silencio inside a grupo is not written (section 5.3). Silencios of two pentagramas on one vertical line are one line with the
  shorter figure; a silencio under a tresillo bracket keeps its printed figure (no `t` tag).

```text
U: C4:8 up L: C3:8 up
rest 8
rest 8
rest 16.
U: D4:32 up L: D3:32 up
bar
```

- **Which bar lines.** A compás owns the bar line that closes it. Write every bar line from the first note of the crop to the bar line that
  closes the last compás of the crop. The bar line at the left edge, which closes the compás before, is not written. A sign printed after the
  clefs at the start of a línea (a repeat start) is written.
- **The first compás of a línea** shows the clefs and the armadura: write them as marks, top pentagrama first, then the armadura
  (`clef U treble`, `clef L bass`, `key 3b`). The `key` mark equals the `key=` of the context line; with no armadura printed, `key=0` and no
  `key` mark. The numbers of the compás (3/4, C) are ignored.
- **A change of armadura** is printed after a bar line (often a double one), in both pentagramas, often after becuadros that cancel the old
  one; it holds to the end of the línea. Printed at the start of the crop, the context keeps the old armadura and the first mark is
  `key <new>`. Printed after the last bar line of the crop, it is not in the crop. A **courtesy armadura** at the end of a línea (the new
  armadura printed after the last bar line, announcing the next línea) is never written, also when the segmenter makes it a compás of its
  own (added 2026-12-08, 3.1.3).
- A clef change printed at the end of a compás, before its bar line, is written there, before `bar`.
- A mark may carry `@...` extra fields at its end.

## 8. Trinos

A tag on the unit that has the sign:

| Tag | The print shows |
|---|---|
| `tr` | the letters "tr" |
| `zz` | a zigzag (a short wavy sign) and no letters, also when a small vertical stroke crosses it (a mordente) |
| `trzz` | the letters "tr" followed by a wavy line |

- An alteración printed above the sign follows the tag: `tr#`, `trb`, `trn`, `zzb`, `trzz#`.
- When the wavy line goes on past the next column (of any pentagrama), a line `zzend <pentagrama>` says where it ends: after the last column that
  the line covers (the line covers a column when its right end passes the right edge of the heads of that column). A zigzag that stands only above its own note needs no `zzend`. A wavy line that leaves the crop has no `zzend`.
- The notas de adorno before or after a trino are columns of their own with `gr`.
- A trino on a note of a grupo is the same tag on that unit.

```text
U: E5:2 trzz# L: A2:8 up b1
L: E3:8 up b1
L: A3:8 up b1
L: E3:8 up b1
zzend U
U: D5:16 up b2 gr
U: E5:16 up b2 gr
bar
```

## 9. What is never written

Silencios (except the columns of silencios of section 7); ligaduras (except the `~` of section 4.1); dynamics (f, p, cresc.); the signs <
and >; picados and accents; fingering numbers (small upright digits at a head: never a `t` tag and never an octava, section 6); every
word and number of text (tempo, "1 negra = 190", numbers of compás, of page and of line, titles); the numbers of the compás (3/4); pedal marks;
arpegio signs; calderones; grupetos; the brackets and numbers of a first and a second ending ("1.", "2."); brackets and parentheses around
notes. **A letter "o" or a number "0" of a text is never a head.**

The crop has a margin, so it can show notes of the línea above or below, and a piece of the compás before or after. Write only what is between
the bar lines of the crop, on the pentagramas of the context line. A head on ledger lines belongs to the pentagrama that its ledger lines
continue, also when it is nearer the other pentagrama or its stem points away.

## 10. Check list for a transcriber

1. Check the context line: the pentagramas named `U L X` top to bottom (small ones `X`, `Y`), the clefs that the línea shows before the
   crop, the armadura counted in both pentagramas. Read each note with the clef in force.
2. Go left to right. One line per vertical line of heads. Which heads stand on the same vertical line: segundas first, then an overlap of
   more than half the narrower head, a nota colgando in the nearer column, a nota de adorno over a note of another pentagrama in its column;
   the same note printed twice is one note.
3. For each chord: the heads counted one by one; no two heads on one side of a stem a second apart.
4. For each head: is a sign printed just before it (told by its strokes)? If not, write none.
5. For each stem: where does it end? On a grupo (count the líneas gruesas on its left and on its right), on ganchos, or on nothing.
6. Small heads, measured against the normal ones: `gr`, `gr/` or `sm`; no silencio or alteración written as a nota de adorno.
7. Marks: bar lines and their kind, clefs, armaduras, octava lines (only with their dashed line), wavy lines; columns of silencios with no
   head (`rest`); printed numbers only on grupos, never fingering.
8. Read the text again against the crop, column by column.

## 11. How two annotations are compared

The metrics of plan section 2.6 compare a ground truth and a reading. The code is `aitu_ocr/metrics/`.

- **Items.** Every head is an item (a head with `=` is not a new item). Every mark is an item: a clef, an armadura, a bar line, an octava
  line (its start and its end are one item when the crop shows both), a trino (its kind, its alteración and its `zzend`), a printed number of
  section 6 (the number and the units it covers) and a column of silencios (`rest`: its figure, in its gap, like a bar
  line).
- **Place of a head.** The pentagrama and the place on it (line or space), computed from the letter, the octave and the clef in force in **its
  own** annotation. So a reading that missed a clef change still has its heads at the right places.
- **Columns.** The two column sequences are aligned (the alignment that matches the most heads by pentagrama and place). A head is in the right
  column when its column is matched with the column of the same head in the ground truth.
- **accuracy (notas).** A head is right when its pentagrama, its place and its column are right.
- **accuracy (intra-muestra).** A head is right when, besides, these are equal: the sign, the figure, the puntillos, small or normal, `gr` /
  `gr/` / `sm`, the `~`, and its grupos. The grupos of a head are right only when each whole grupo is right: the same heads in it, and for each of
  its units the same stem side and the same counts. A mark is right when its kind and its values are equal and it stands in the same gap between two
  matched columns (for a clef or an octava line: between the same two columns that hold notes of its pentagrama). The order of several marks in
  one gap does not count.
- **Not compared:** `up` and `dn` outside a grupo, the ids of grupos and numbers, comments, `@` fields.

The details that the code fixes (`aitu_ocr/metrics/README.md`):

- Heads match only inside an aligned pair of columns, one to one. Two columns with no head in common are never aligned. Among several best
  alignments, the one with the most heads whose fields are also equal wins.
- A wrong item counts once (as an item of the ground truth that is not right), never also as an extra item. An item of the reading with no
  partner is extra.
- An octava line is one item (the start and end marks that the crop shows). A trino is one item with its `zzend`. A printed number is one item:
  the number and the heads it covers.
- The context line is given, so it is not an item. Two transcriptions **agree** (plan section 2.8) when the comparison is fully right in both
  directions and their context lines are equal.
- A reading that does not parse counts as an empty reading.
- For a set of samples: `accuracy` is the share of fully right samples; `accuracy (intra-muestra)` is the mean of the samples; `accuracy (notas)`
  is the right heads of all the samples over all their heads (ground truth and extra).

## 12. Examples from real crops

Twenty-three crops of printed piano sheets (Chopin, Op. 2 and Brahms), one or more per section of the ontology. Each example gives the source, what
the crop shows, its annotation and what to see in it. The annotations are the files `aitu-backend/ocr/dataset/examples/ann/<crop id>.ann`.

### 12.1 01-figuras-prelude-21-blancas-negras

Section: figuras / acordes. Source: preludes.pdf, page 46, línea 3, compases 3 to 4.

Prelude 21, m. 21-22: mano derecha chords of a blanca and a negra in each compás, with bemoles printed before Re and Sol (not in the armadura); mano izquierda one grupo of 6 corcheas (two-note chords) per compás, where a Re bemol repeated later in the compás has no sign.

```text
ann 1
ctx U=treble L=bass key=2b
U: bD5,B5,bD6:2 dn L: bG3,bD4:8 dn b1
L: bD3,B3:8 dn b1
L: G3,D4:8 dn b1
L: B3,E4:8 dn b1
U: B4,bG5,B5:4 dn L: G3,D4:8 dn b1
L: D3,B3:8 dn b1
bar
U: bG5,B5,bG6:2 dn L: bG3,bD4:8 dn b2
L: B3,E4:8 dn b2
L: G3,D4:8 dn b2
L: bD3,B3:8 dn b2
U: bD5,B5,bD6:4 dn L: G3,D4:8 dn b2
L: B3,E4:8 dn b2
bar
```

What to see:

- The second Re of the mano izquierda in each compás has no printed sign, so it is `D3`, not `bD3`, although the first Re of the compás has a bemol (section 4.1).
- A chord on one stem is one unit, heads from low to high: `bD5,B5,bD6:2 dn`. The Si is bemol by the armadura and is written `B5`.

### 12.2 02-grupos-concerto1-semicorcheas

Section: grupos / semicorcheas. Source: piano_concerto_1.pdf, page 21, línea 2, compás 1.

First compás of the línea (clefs, 1 sostenido): each hand plays three grupos of 4 semicorcheas, the two hands on the same vertical lines; accents and fingering.

```text
ann 1
ctx U=treble L=bass key=1#
clef U treble
clef L bass
key 1#
U: nD4:16 up b1 L: F3:16 dn b2
U: C4:16 up b1 L: E3:16 dn b2
U: C5:16 up b1 L: B2:16 dn b2
U: C4:16 up b1 L: E3:16 dn b2
U: E4:16 up b3 L: G3:16 dn b4
U: C4:16 up b3 L: E3:16 dn b4
U: C5:16 up b3 L: B2:16 dn b4
U: C4:16 up b3 L: E3:16 dn b4
U: G4:16 up b5 L: B3:16 dn b6
U: C4:16 up b5 L: E3:16 dn b6
U: C5:16 up b5 L: B2:16 dn b6
U: C4:16 up b5 L: E3:16 dn b6
bar
```

What to see:

- The first compás of a línea writes the clefs and the armadura as marks (section 7).
- The Re of the mano derecha has a printed becuadro (`nD4`); the Fa of the mano izquierda is sostenido by the armadura and is written `F3`.

### 12.3 03-tresillos-nocturne-grupo-de-10

Section: tresillos / grupo-de-x-con-numero. Source: nocturnes.pdf, page 84, línea 5, compás 1.

First compás of the línea: mano derecha negra con puntillo, negra, corchea, then a grupo of 10 corcheas under a bracket with 10; the mano izquierda corcheas stand under the notes of the 10 only three times.

```text
ann 1
ctx U=treble L=bass key=3b
clef U treble
clef L bass
key 3b
U: B5:4. dn L: B1:8 up b1
L: B2:8 up b1
L: E3:8 up b1
U: nA4:4 up L: bA3:8 dn b2
L: E4:8 dn b2
U: B4:8 up L: bA4:8 dn b2
U: bC5:8 up b3 t1=10 L: nG4:8 dn b5
U: D4:8 up b3 t1=10
L: F4:8 dn b5
U: bA4:8 up b3 t1=10
U: nA4:8 up b3 t1=10
L: B3:8 dn b5
U: nC5:8 up b3 t1=10
U: B4:8 up b3 t1=10 L: A3:8 dn b4
U: #C5:8 up b3 t1=10
U: D5:8 up b3 t1=10 L: F3:8 dn b4
U: bA5:8 up b3 t1=10
L: B2:8 dn b4
U: G5:8 up b3 t1=10
bar
```

What to see:

- Every unit under the bracket gets `t1=10`, also the Re far below the others (section 6).
- The 10 corcheas of the mano derecha share a vertical line with the mano izquierda three times: the Do bemol with the Sol, the Si with the La, the Re with the Fa (the heads overlap 22 of 31 px). The other heads are columns of their own, ordered by their place.
- The trap of the columns: the Fa of the mano izquierda and the La bemol after it overlap 15 px of heads 30 px wide, exactly half, so they are two columns (more than half is needed, section 4); the Fa 3 and the Re 5 overlap far more and are one column. One transcription joined the first pair, the other split the second: measure the overlap, do not judge it by eye.
- The trap of the sign: the fifth note of the 10 has a becuadro (`nC5`), the seventh a sostenido (`#C5`). The two signs look alike at this size; in the becuadro the right stroke starts at the upper bar and goes down, in the sostenido both strokes rise above the upper bar.
- The mano izquierda has four grupos of three corcheas, not a grupo of six in the middle: the línea gruesa stops after the La bemol 4 and a new
  one starts at the Sol 4. Two readings and a judge missed this break; the check of the drawing against the crop found it.

### 12.4 04-adorno-concerto1-orquesta

Section: adorno / notas-pequenas-de-orquesta (also tamano-normal-frente-a-pequeno). Source: piano_concerto_1.pdf, page 6, línea 3, compases 1 to 2.

First two compases of the línea, orchestra tutti: under the normal blancas con puntillo of the mano derecha, small orchestra notes (a small blanca and small negras on ledger lines), two tied across the bar line.

```text
ann 1
ctx U=treble L=bass key=1#
clef U treble
clef L bass
key 1#
U: E4:2. up sm G3:2 dn sm L: E2,E3:2. up sm
U: G3:4 dn sm
bar
U: ~E4,A4:2. up sm ~G3:4 dn sm L: A2:2. up sm
L: F3:4 up sm
U: C4:4 dn sm
bar
```

What to see:

- `sm` on the small orchestra notes that keep the time; the normal heads of the piano have no tag (section 4.1).
- Two ligaduras cross the bar line, each ending in a head of compás 2: `~E4` (from the Mi of compás 1) and `~G3`.
- The trap: a first reading tagged only the small Sol. Every head of this orchestra passage is small, hollow heads too, so every unit has `sm`; judge the size against the normal heads later in the línea (section 4.1).

### 12.5 05-alteraciones-ballade1-dobles-sostenidos

Section: alteraciones / doble-sostenido (also alteracion-en-medio-de-un-grupo). Source: ballades.pdf, page 13, línea 1, compás 2.

Ballade 1, m. 123: two grupos of corcheas in octaves in the mano derecha with sostenidos, dobles sostenidos and becuadros on every note; a mordente with a sostenido above it.

```text
ann 1
ctx U=treble L=bass key=2b
U: #G4,#G5:4 dn zz# L: #C2,#C3:4 up
U: xF4,xF5:8 dn b1 L: C3,#G3:4 dn
U: G4,G5:8 dn b1
U: #A4,#A5:8 dn b1 L: nE3,#C4:4 dn
U: nB4,nB5:8 dn b1
U: #C5,#C6:8 dn b2 L: #G1,#G2:4 up
U: #D5,#D6:8 dn b2
U: #E5,#E6:8 dn b2 L: nB2,G3:4 dn
U: xF5,xF6:8 dn b2
U: #G5,#G6:8 dn b2 L: #D3,nB3:4 dn
U: #A5,#A6:8 dn b2
bar
```

What to see:

- Every sign is written as printed, also `x` for the doble sostenido: `xF4,xF5`.
- The mordente of the first chord is a short zigzag with a sostenido above it: `zz#` (section 8).
- The trap: the lower head of the last chord of the mano izquierda has the line of Re through its middle, so it is `#D3`, not `#E3` (Mi would fill the space above that line). Check a head against the line that crosses it, not against the music.
- The low Sol of the mano izquierda hangs under the third ledger line: `#G1`, not `#A1`.

### 12.6 06-claves-ballade1-clave-mano-derecha

Section: claves / en-medio-del-compas (also en-una-sola-mano). Source: ballades.pdf, page 9, línea 4, compás 1.

Ballade 1, m. 53, first compás of the línea: in the mano derecha a clave de fa between two grupos of 6 corcheas, so the second grupo is read in clave de fa.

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

What to see:

- `clef U bass` stands between the two grupos; after it the heads of the upper pentagrama are read in clave de fa: `B3,E4`, not `G5,C6`.

### 12.7 07-armaduras-nocturne-op62-cambio

Section: armaduras / armadura-al-inicio-de-linea (also cambio-de-armadura-con-becuadros). Source: nocturnes.pdf, page 90, línea 1, compases 1 to 3.

Nocturne Op. 62 No. 1, m. 35-37, the whole línea: clefs and the armadura of 5 sostenidos at the start.

```text
ann 1
ctx U=treble L=bass key=5#
clef U treble
clef L bass
key 5#
U: D4,nA4,F5:4 up
L: #B2:8 dn b1
U: E4,G4,E5:8 up b2 L: C3,C4:8 dn b1
U: G4,D5:8 up b2 L: D3,nB3:8 dn b1
U: D5:8 up b3 G4:4 dn L: B3:4. up E3:4 dn
U: C5:8 up b3
U: D5:8. up b3 F4:4 dn L: D3:4 dn
L: G3:8 up
U: B4:16 up b3
bar
U: B4:8 up b4 E4:2 dn L: C3,G3:4. dn
U: A4:8 up b4
U: B4:8 up b4
U: G4:8 up b4 L: xC3,B3:8 dn
U: #B3,D4:4 up L: D3:4 dn
U: A3,xF4,#C5:4 up L: D2:4 up
bar double
key 4b
U: C5:2 dn L: E2:8 up
L: G3,D4:4 dn
L: G3,D4:4 dn
U: B4:4.. dn
L: E3:4 dn
L: E2:8 up
U: C5:16 dn
bar
```

What to see:

- The change writes only `key 4b` after `bar double`; the becuadros that cancel the 5 sostenidos are ignored (section 7).
- A head with a stem up to a grupo and another head with a stem down in the same pentagrama are two units of one column: `D5:8 up b3 G4:4 dn`.
- The trap: in the chord `#B3,D4:4 up` the alteración stands before the Si, not before the Re. Its centre is at the height of the Si; the Re has no sign because the armadura already gives its sostenido.

### 12.8 08-trinos-nocturne-op62-trino

Section: trinos / alteracion-encima-del-trino (also ambos, con-notas-de-adorno-antes-o-despues). Source: nocturnes.pdf, page 90, línea 5, compás 2.

Nocturne Op. 62 No. 1, m. 50: a blanca with "tr", a becuadro above it and a wavy line.

```text
ann 1
ctx U=treble L=bass key=4b
U: nE5:4 dn L: #G2:8 up
L: nE3,nB3,nE4:4 dn
U: nB4:4 dn
L: E3,B3,E4:8 dn
U: #C5:2 dn trzzn L: nG2:8 up
L: E3,bB3,E4:4 dn
L: E3,B3,E4:8 dn
zzend U
U: #B4:16 up b1 gr
U: C5:16 up b1 gr
bar
```

What to see:

- `trzzn`: the letters, the wavy line and the becuadro above (section 8).
- `zzend U` stands after the last column under the wavy line, before the two small notes `gr` that end the trino.

### 12.9 09-octavas-etude-op10-8-8va

Section: octavas / inicio-y-fin-exactos. Source: etudes.pdf, page 40, línea 3, compases 1 to 2.

Étude Op. 10 No. 8, m. 6-7: the 8va line starts before the last grupo of compás 1 and ends with a hook after the first grupo of compás 2.

```text
ann 1
ctx U=treble L=bass key=1b
clef U treble
clef L bass
key 1b
L: E1,E2:8 dn G3:16 up b1
L: A3:16 up b1
L: B3:16 up b1
L: C4:16 up b1
U: G4:16 up b2 L: D3:8. dn b3
U: A4:16 up b2
U: B4:16 up b2
U: C5:16 up b2 L: C3:16 dn b3
U: G5:16 dn b4 L: B3:4 dn
U: A5:16 dn b4
U: B5:16 dn b4
U: C6:16 dn b4
8va U start
U: G5:16 dn b5 L: G3:8. dn b6
U: A5:16 dn b5
U: B5:16 dn b5
U: A5:16 dn b5 L: G2:16 dn b6
bar
U: G5:16 dn b7 L: E2:1 C3:2 up
U: C5:16 dn b7
U: B4:16 dn b7
U: A4:16 dn b7
8va U end
U: G5:16 dn b8
U: C5:16 dn b8
U: B4:16 dn b8
U: A4:16 dn b8
L: nB2:8 up gr/
U: G4:16 up b9 L: C3:8 dn
U: C4:16 up b9
U: B3:16 up b9
U: A3:16 up b9
L: G3:16 up b10 C3:8 dn
L: C3:16 up b10
L: G3:16 up b10
L: B3:16 up b10
bar
```

What to see:

- The first grupo of semicorcheas is printed in the lower pentagrama, so its units are `L:` units, in the column of the low Mi chord.
- `8va U start` before the column where the line starts, `8va U end` after the last column it covers; the heads under the line are written where they are printed.
- The small Si with a crossed gancho is `gr/`, in a column of its own.

### 12.10 10-lineas-adicionales-concerto1-p23-sol-colgando

Section: lineas-adicionales / notas-colgando-de-la-mano-izquierda-hacia-arriba (also adorno / nota-de-adorno-suelta). Source: piano_concerto_1.pdf, page 23, línea 2, compás 2.

The user's case: after a grupo of 4 semicorcheas that ends on Si, a Sol on three ledger lines above the lower pentagrama, with a short stem up and an accent `>` above it; it belongs to the mano izquierda.

```text
ann 1
ctx U=treble L=bass key=1#
U: G4,E5:4 dn L: E2:16 dn b1
L: B2:16 dn b1
L: E3:16 dn b1
L: B3:16 dn b1
L: B3:4. dn G4:4 up
U: B4:16 dn b2
U: B5:16 dn b2
U: B4:16 dn b2
U: D5:8 up gr/
U: C5:16 dn b3 L: F4:8 up
U: B4:16 dn b3
U: A5:16 dn b3
U: B4:16 dn b3
bar
```

What to see:

- The Sol above the lower pentagrama is a normal negra with an accent `>` above its short stem, not a nota de adorno: the accent is not a gancho and not a crossing line (section 4.1). It stands on the vertical line of the Si con puntillo, so both are units of one column: `L: B3:4. dn G4:4 up`.
- The next hanging note of the mano izquierda is a Fa in the space above the Mi ledger line, `F4`, not a Sol on the next ledger line.
- These heads belong to the lower pentagrama because their ledger lines continue it (section 9), although they stand nearer the upper one.
- The trap: a first reading took the accent above the short stem for a crossed gancho (`G4:8 up gr/` in a column of its own) and the Fa for a Sol. Enlarging the image 3 times settles both.
- The Si and the La of the mano derecha have a stem down to the grupo and a stem up with a gancho: the figure is the one of the grupo, the gancho is ignored.

### 12.11 11-manos-mazurka-op7-3-mano-derecha-parada

Section: manos / una-mano-parada. Source: mazurkas.pdf, page 24, línea 1, compases 1 to 2.

Mazurka Op. 7 No. 3, m. 1-2: the mano derecha pentagrama is empty, with no notes and no silencios; the mano izquierda plays two voices.

```text
ann 1
ctx U=treble L=bass key=4b
clef U treble
clef L bass
key 4b
L: F2:8 dn b1 C3:2. up
L: nE2:8 dn b1
L: C2:2 dn
bar
L: F2:2. dn ~C3:4 up
L: D3:4 up
L: nB2:4 up
bar
```

What to see:

- No line has a `U:` part: a pentagrama with no notes gives nothing, and a silencio beside a head of the other hand is not written.
- Two voices in the lower pentagrama are two units of one column: `F2:8 dn b1 C3:2. up`.
- The trap: the ligadura from the Do of compás 1 crosses the bar line and ends in the Do of compás 2 at the same height, so that head is `~C3:4 up` (section 4.1).

### 12.12 12-puntos-polonaise-puntillo-picado

Section: puntos / puntillo-frente-a-picado. Source: polonaises.pdf, page 50, línea 2, compás 3.

A chord negra con puntillo in the mano derecha (the dot after the heads) next to picado dots above and below chords of the mano izquierda.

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

What to see:

- The dot after the heads of the Mi-Do chord is a puntillo (`E4,C5:4.`); the dots above and below the chords of the mano izquierda are picados and are not written.

### 12.13 13-compases-mazurka-op7-1-volta-final

Section: compases / repeticion-con-puntos (also barra-final). Source: mazurkas.pdf, page 21, línea 6, compases 5 to 6.

Volta 1 ends with a repeat bar: two dots, a thin and a thick line.

```text
ann 1
ctx U=treble L=bass key=2b
U: D5:8 up b1 L: B2:4 up
U: F4:16 up b1
U: B4:4 up L: F3,B3,D4:4 dn
bar repeat-end
U: D5:8 up b2 L: B2:4 up
U: F4:8 up b2
U: B4,B5:4 dn L: B2,F3,D4:4 dn
bar final
```

What to see:

- `bar repeat-end` for the bar with two dots before it, `bar final` for the thin and thick line (section 7).
- The silencio de semicorchea inside the first grupo is not written; the Fa after it keeps the short form.

### 12.14 14-pentagramas-extra-op2-pentagrama-extra

Section: pentagramas-extra / pentagrama-extra-de-la-mano-izquierda. Source: chopin_op2_variations.pdf, page 9, línea 2, compás 2.

Op. 2, Var. II: two piano pentagramas with grupos of 4 fusas, and under them the smaller pentagrama extra in clave de fa with a corchea and a grupo of three chords, joined by dotted bar lines.

```text
ann 1
ctx U=treble L=bass X=bass,small key=2b
U: A4:32 up b1 L: A3:32 dn b2 X: F2:8 up
U: F4:32 up b1 L: F3:32 dn b2
U: G4:32 up b1 L: G3:32 dn b2
U: #G4:32 up b1 L: #G3:32 dn b2
U: A4:32 up b3 L: A3:32 dn b4 X: F3,bE4,F4:8 dn b5
U: A4:32 up b3 L: A3:32 dn b4
U: D5:32 up b3 L: D4:32 dn b4
U: C5:32 up b3 L: C4:32 dn b4
U: B4:32 dn b6 L: B3:32 dn b7 X: F3,D4,F4:8 dn b5
U: B4:32 dn b6 L: B3:32 dn b7
U: E5:32 dn b6 L: E4:32 dn b7
U: D5:32 dn b6 L: D4:32 dn b7
U: C5:32 dn b8 L: C4:32 dn b9 X: F3,A3,E4,F4:8 dn b5
U: C5:32 dn b8 L: C4:32 dn b9
U: nG5:32 dn b8 L: nG4:32 dn b9
U: F5:32 dn b8 L: F4:32 dn b9
bar
```

What to see:

- The context names the small pentagrama extra, `X=bass,small`; its units come after `X:` in each column line.
- The chord with Mi bemol and Fa printed side by side (a second) is one unit: `F3,bE4,F4`. The trap: a first reading put these two heads a step too low (`bD4,E4`); the flat head is on the Mi ledger line and the right head, with no ledger line, is in the Fa space.
- The dotted bar lines of the pentagrama extra are the same `bar` as the bar line of the piano pentagramas.

### 12.15 15-ruido-mazurka-op7-1-inicio

Section: ruido / texto-con-o-y-0. Source: mazurkas.pdf, page 20, línea 1, compases 1 to 2.

Start of a mazurka: "Vivace (♩. = 50)" with a 0, the número 1 of the compás, fingering, f, "cresc." with dashes, Ped. and *, ligaduras, picado dots and a silencio inside a grupo; none of it is a note.

```text
ann 1
ctx U=treble L=bass key=2b
clef U treble
clef L bass
key 2b
U: F4:8 up b1 L: F2:4 up
U: F4:16 up b1
U: G4:4 up L: F3,C4,E4:4 dn
U: A4:4 up L: F3,C4,E4:4 dn
bar
U: B4:8 dn b2 L: B2:4 up
U: C5:16 dn b2
U: D5:4 dn L: F3,B3,D4:4 dn
U: E5:8 dn b3 L: B2:4 up
U: F5:8 dn b3
bar
```

What to see:

- None of the text is written: "Vivace (♩. = 50)", the 1, fingering, f, "cresc.", Ped., *, picados (section 9).
- The silencios inside the two grupos are not written; the semicorchea after each one keeps the short form.

### 12.16 16-densidad-nocturne-final-arpegios

Section: densidad / arpegio-y-alteraciones. Source: nocturnes.pdf, page 82, línea 5, compases 5 to 6.

End of a nocturne (m. 99-100): chords of four redondas and blancas with arpegio signs across both pentagramas and becuadros in front of the heads.

```text
ann 1
ctx U=treble L=bass key=4b
U: nA3,C4,F4,nA4:1 L: F2,C3,F3:1
bar
U: nA3,C4,F4,nA4:2 up L: F2,C3,F3:2 up
U: A3,C4,F4,A4:2 up L: F2,C3,F3:2 up
bar
```

What to see:

- The arpegio signs are ignored; redondas are `:1` and have no stem side.
- The becuadros are printed again on the first chord of compás 2 and are written; the second chord has none, so it has no signs.

### 12.17 17-grupos-ballade4-gancho-y-grupo

Section: grupos / gancho-y-grupo-en-la-misma-nota. Source: ballades.pdf, page 52, línea 1, compás 1.

Ballade 4, m. 175: six grupos of 3 semicorcheas in the mano derecha; five of their notes also have a stem up with a gancho (the upper voice), which the format ignores.

```text
ann 1
ctx U=treble L=bass key=4b
clef U treble
clef L bass
key 4b
U: bG5:16 dn b1 L: E2:16 dn b7
U: bG4:16 dn b1
L: B2:16 dn b7
U: B4:16 dn b1
U: B3:16 dn b2 L: E3:16 dn b7
U: B4:16 dn b2
L: bG3:16 dn b7
U: E4:16 dn b2
U: G4:16 dn b3 L: E3:16 dn b7
U: B3:16 dn b3
L: B2:16 dn b7
U: nC5:16 dn b3
U: G4:16 dn b4 L: E2:16 dn b8
U: B4:16 dn b4
L: B2:16 dn b8
U: D4:16 dn b4
U: D5:16 dn b5 L: E3:16 dn b8
U: G4:16 dn b5
L: B3:16 dn b8
U: B4:16 dn b5
U: G4:16 dn b6 L: E3:16 dn b8
U: G5:16 dn b6
L: B2:16 dn b8
U: B4:16 dn b6
bar
```

What to see:

- Five notes have a stem down to a grupo of semicorcheas and a stem up with a gancho: each is written once, as `:16 dn` in its grupo; the gancho is ignored (section 4.1).
- The semicorcheas of the mano izquierda share a vertical line with the mano derecha only on every second note.

### 12.18 18-grupos-fantasia-grupo-entre-manos

Section: grupos / grupo-entre-las-dos-manos (also nota-en-grupo-superior-e-inferior, palos-arriba-y-abajo-en-el-mismo-grupo). Source: fantasia-berceuse-barcarolle.pdf, page 5, línea 2, compás 3.

Fantasia Op. 49, m. 45: in the mano izquierda arpeggio the last grupo joins a Do on ledger lines of the lower pentagrama to two notes of the upper pentagrama.

```text
ann 1
ctx U=treble L=bass key=4b
U: ~C4:4 up L: ~F3,~A3:8 dn b1 A1:8 dn b2
L: A2:8 up b1 =A2:8 dn b2
L: E3:8 up b1 =E3:8 dn b2
L: A3:8 up b3 A2,E3:2. dn
L: B3:8 up b3
L: D4:8 up b3
L: C4:8 up b4
L: B3:8 up b4
L: A3:8 up b4
L: C4:8 up b5
U: D4:8 up b5
U: F4:8 up b5
bar
```

What to see:

- The La and the Mi of the first beat each have two stems, both to a grupo: `A2:8 up b1 =A2:8 dn b2` (section 5.4). The upper grupo `b1` mixes a stem down (the Fa-La chord) and stems up.
- The Fa-La chord hangs on the plain stem up of the Do of the upper pentagrama (a negra) and on a stem down to the grupo `b1`. The plain stem is ignored for Fa and La, which are corcheas of the grupo; the Do keeps it: `U: ~C4:4 up` and `L: ~F3,~A3:8 dn b1` (section 4.1, the chord Do Fa La).
- The La at the end of the grupo `b4` and the Do at the start of `b5` also have a plain stem down (a negra con puntillo and a negra held under the grupos): each is written once, as a corchea of its grupo, with no `=` and with no puntillo, because the puntillo belongs to the ignored stem (section 4.1).
- The trap of the stems: one transcription wrote the plain stems with `=` (`=A3:4. dn`, `=C4:4 dn`, and the Fa-La chord as `:4 up` with `=F3,=A3` to the grupo); the other kept the puntillo of the ignored stem (`A3:8.`). `=` is only for two grupos (section 5.4).
- The trap of the hollow chord: its upper head fills the space between the lines of Fa and Re, so it is `E3`, not `D3`; its puntillos stand in the spaces of Mi and La.
- The last grupo goes from the lower to the upper pentagrama: its units are in `L:` and `U:` parts with the same `b5`.

### 12.19 19-grupos-mazurka-op7-1-grupo-largo

Section: grupos / grupo-con-silencio-en-medio (also linea-gruesa-corta-de-una-nota). Source: mazurkas.pdf, page 21, línea 6, compás 4.

Mazurka Op. 7 No. 1: one grupo over the whole compás in the mano derecha, with a silencio de semicorchea after the first note.

```text
ann 1
ctx U=treble L=bass key=2b
U: F4:8 dn b1 L: F2:4 up
U: A4:16 dn b1=2/1
U: C5:8 dn b1 L: F3,E4:4 dn
U: E5:8 dn b1
U: D5:8. dn b1 zz L: F3,A3,E4:4 dn
U: C5:16 dn b1
bar
```

What to see:

- `A4:16 dn b1=2/1`: a semicorchea between corcheas with its short línea gruesa on the left must have its counts (section 5.2).
- The mordente of the Re is `zz`; the dot after the Re is a puntillo.

### 12.20 20-grupos-berceuse-mixtos-dos-voces

Section: grupos / mixtos (also linea-gruesa-corta-de-una-nota). Source: fantasia-berceuse-barcarolle.pdf, page 21, línea 4, compás 1.

Berceuse, m. 13: two voices in the mano derecha; the lower grupos mix corcheas and semicorcheas, the upper voice is a corchea with gancho, a negra and a grupo of 3 corcheas.

```text
ann 1
ctx U=treble L=bass key=5b
clef U treble
clef L bass
key 5b
U: A4:8 up ~G4:16 dn b1 L: D2:8 dn b2
U: F4:8 dn b1
U: D5:4 up L: A3:8 dn b2
U: E4:16 dn b1
U: D4:16 dn b1 L: F4:8 dn b2
U: B4:16 dn b1
U: E5:8 up b3 D5:16 dn b4 L: E4,G4:8 dn
U: C5:8 dn b4
U: G5:8 up b3 L: A3:4 dn
U: B4:16 dn b4
U: B5:8 up b3 A4:16 dn b4
U: G5:16 dn b4
bar
```

What to see:

- The La of the upper voice and the Sol of the lower voice, and later the Mi and the Re, are a second apart, printed side by side and touching on one stem line: each pair is one column with two units of the upper pentagrama (section 4). The trap: one transcription wrote each pair as two columns.
- `~G4`: the short arc that comes from the left edge, under the first heads, is a ligadura into the Sol of the lower voice. The línea before ends on a Sol with a ligadura going out (page 21, línea 3); at the edge of the crop the end of the arc lies between the La and the Sol, so take the head at the height of the note the ligadura leaves. The trap: one transcription left the `~` out.
- The first semicorchea of each lower grupo has a short second línea gruesa pointing right; the short form (0/2) already says it.

### 12.21 21-grupos-ballade4-nota-en-dos-grupos

Section: grupos / nota-en-grupo-superior-e-inferior. Source: ballades.pdf, page 44, línea 2, compás 1.

Ballade 4, m. 59: two voices in the mano derecha, semicorcheas (often chords) with stems down and corcheas with stems up; the heads of the two voices touch, and only one head hangs on both stems.

```text
ann 1
ctx U=treble L=bass key=4b
clef U treble
clef L bass
key 4b
U: C4,B4:16 dn b1 D5:8 up b2 L: F2,F3:8 dn b5
U: A4:16 dn b1
U: A4:16 dn b1 C5:8 up b2 L: F3,A3,C4:8 dn b5
U: G4:16 dn b1
U: G4:16 dn b1 C5,F5:8 up b2 L: A3,C4,A4:8 dn b5
U: F4:16 dn b1
U: B4,D5:16 dn b3 nE5:8 up b4 L: F2,D3,G3:8 dn b6
U: A4,C5:16 dn b3
U: G4,B4:16 dn b3 =B4:8 up b4 L: F3,B3,D4:8 dn b6
U: F4,A4:16 dn b3
U: nE4,G4:16 dn b3 D5:8 up b4 L: B3,D4,G4:8 dn b6
U: G4,B4:16 dn b3
bar
```

What to see:

- A head hangs on a stem only when the stem reaches it. A stem down runs along the left side of its chord up to the middle of its top head; a stem up runs along the right side down to the middle of its lowest head. Enlarge the chord and look at the side of the stem between two heads that touch: a white notch there means the stem stops at the head before it.
- First column: the stem down stops at the Si and the stem up stops at the Re (a notch on both sides between them), so the Re is a corchea of the upper voice only: `C4,B4:16 dn b1 D5:8 up b2`. The same holds for the Do of the third and the fifth columns: `A4:16 dn b1 C5:8 up b2`, `G4:16 dn b1 C5,F5:8 up b2`.
- `G4,B4:16 dn b3 =B4:8 up b4`: here the stem down goes on along the Si up to its middle and the stem up ends at the Si, so the Si is the one head on two stems (section 5.4). The Sol is not on the stem up.
- The becuadro Mi of the upper voice and the Re of the chord are a second apart and touch: one column (section 4).
- The trap: both transcriptions put the shared-looking heads on both stems (one wrote `=D5`, `=C5`, `G4,C5 ... =C5,F5`; the other `=B4,=D5`, `=A4,=C5`, `=G4,=B4`), and one split the Mi and the Re into two columns. Two voices whose heads touch are not one head with two stems.

### 12.22 22-grupos-brahms-op118-1-grupo-cruza-compas

Section: grupos / grupo-que-cruza-el-compas (also grupo-entre-las-dos-manos). Source: Brahms/works_2.pdf, page 86, línea 1, compases 2 to 3.

Brahms Op. 118 No. 1, m. 1-2: the arpeggio of corcheas of the mano izquierda goes on across the bar line with one línea gruesa.

```text
ann 1
ctx U=treble L=bass key=0
U: bB4,bB5:2. dn E5:1 L: C2:8 up b1
L: E2:8 up b1
L: C3:8 up b1
L: E3:8 up b1
L: C4:8 up b1
L: E3:8 up b1
U: A4,A5:4 dn L: C3:8 up b1
L: A3:8 up b1
bar
U: C4:8 dn b1 L: E3,~A3,E4:2. dn
U: A4:8 dn b1
U: C5:8 dn b1
U: E5:8 dn b1
U: C6:8 dn
U: A4,A5:4 dn
bar
```

What to see:

- One grupo `b1` holds the 8 corcheas of compás 1 and 4 of compás 2: the `bar` line stands between its units (section 5.3).
- After the bar line the grupo goes on in the upper pentagrama with the stems down: `U: C4:8 dn b1`.
- The trap: the middle head of the first chord is a redonda in the space of the Mi, wider than the blancas and with no puntillo, so it is its own unit `E5:1` (not `F5` on the blanca stem). The ligadura at the end of the bass grupo ends in the La of the chord of compás 2: `~A3`.

### 12.23 23-grupos-prelude-24-clave-en-el-grupo

Section: grupos / grupo-con-clave-en-medio (also octavas / inicio-y-fin-exactos, adorno / tamano-normal-frente-a-pequeno). Source: preludes.pdf, page 55, línea 4, compás 2.

Prelude 24, m. 66: a run of 22 small corcheas under one línea gruesa in the mano derecha, with a clave de fa between two of its notes.

```text
ann 1
ctx U=treble L=bass key=1b
8va U start
U: F5,F6:4 dn L: D2:16 dn b1
L: #G2:16 dn b1
L: F3:16 dn b1
L: D2:16 dn b1
U: F6:8 dn b2 sm L: #G3:8 dn b1
U: E6:8 dn b2 sm
U: D6:8 dn b2 sm
U: nB5:8 dn b2 sm
U: nG5:8 dn b2 sm
U: F5:8 dn b2 sm L: D2:16 dn b3
U: E5:8 dn b2 sm
U: D5:8 dn b2 sm
8va U end
U: nB5:8 dn b2 sm L: G2:16 dn b3
U: nG5:8 dn b2 sm
U: F5:8 dn b2 sm
U: E5:8 dn b2 sm L: F3:16 dn b3
U: D5:8 dn b2 sm
U: nB4:8 dn b2 sm
U: nG4:8 dn b2 sm L: D2:16 dn b3
U: F4:8 dn b2 sm
U: E4:8 dn b2 sm
U: D4:8 dn b2 sm L: G3:8 dn b3
clef U bass
U: nB3:8 dn b2 sm
U: nG3:8 dn b2 sm
U: F3:8 dn b2 sm
U: E3:8 dn b2 sm
bar
```

What to see:

- `clef U bass` stands between two units of the grupo `b2`; the four notes after it are read in clave de fa (section 5.3).
- The run is printed in small notes that fill the compás: `sm`, the printed figure (corchea), no `t` tag because no number is printed.
- `8va U end` after the eighth note of the run, where the hook is.
- The small heads of the run stand close together, so match each head of the mano izquierda to the one above it by measure: the Fa 3 overlaps the Mi 5 (16 px), not the Fa 5 before it (no overlap). The trap: one transcription put it one column early. The Sol becuadro 4 and the Re 2 overlap 15 px, more than half of either head: one column.
