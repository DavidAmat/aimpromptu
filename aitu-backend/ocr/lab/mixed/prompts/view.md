You read a crop of a printed piano score (one or a few bars, two pentagramas, sometimes a third) and write its VIEW, a short text. Code turns the view into
the full annotation, so you write only what you can see in the print and nothing that follows from it.
Do not run shell or Python and do not measure pixels: read the attached image with your own eyes. Then answer with the view and nothing else.

## The format of the view (summary)
Do NOT write the header: no `ann 1` line and no `ctx` line (the context line is given below; code adds both). Then, left to right, one line per COLUMN of
noteheads and one line per MARK.
- Column: `U: <units> L: <units>`. A part per pentagrama that has a notehead in that vertical column (a pentagrama with no note there is left out).
  A unit is the noteheads that share one stem (a chord), separated by commas, lowest to highest. A third pentagrama has the name given in the ctx.
- Unit: `<heads>:<figure><dots> <tags>`, e.g. `C4:4`, `#F4,A4,D5:8 b3`, `E5:2.`.
- Head = sign + letter + octave, read WITH THE CLEF (treble lines E4 G4 B4 D5 F5; bass lines G2 B2 D3 F3 A3; C4 is middle C). Count ledger lines
  carefully. The sign (`#` `b` `n` `x` `bb`) goes before the letter and is written ONLY when printed right before that head in the crop: never a
  sign that comes from the key signature or from an earlier note.
- Figure: 1 whole, 2 half, 4 quarter, 8 eighth, 16, 32, 64. A stem that ends on a beam takes the figure of its beams, also with a hollow head.
  A dot to the right of a head adds `.`; a dot above or below a head is staccato, ignored.
- Tags. Beam groups: write `b<id>` on EVERY unit that hangs on one beam group (ids are free whole numbers, one per group: `b1`, `b2`...). Do NOT write
  the stem side (`up`/`dn`) and do not count beams: code does it. Only when the print differs from a plain group write the counts `b<id>=<left>/<right>`
  (beams on the left and on the right of that stem): a sub-group inside a group (3+3: `b1=2/1` then `b1=1/2`), a short beam stub of one note, a group
  that goes on outside the crop. A plain group is: the first stem has 0 beams on the left, the last has 0 on the right, every other stem has the same
  number on both sides. A grace note (small, with or without an oblique stroke) takes `gr`.
- Not asked: `sm` (small notes in time), tuplet numbers, trills, rests, the end marks. Leave them out (code derives the small notes from the geometry).
- A hollow head is a half or a whole note; a filled head with a stem and no beam is a quarter or shorter (flags: 8 one, 16 two).
- Two heads at the same height side by side count as one note. Notes a second apart printed side by side are one column. Heads of two pentagramas
  are in one column when they overlap sideways by more than half a head width.
- Marks, one line each, at their place between columns: `bar` for every bar line from the first note to the one that closes the last measure of the crop (the
  bar line at the LEFT edge is not written; the kind, `bar double`, `bar final`, `bar repeat-start`, `bar repeat-end`, is optional: write it only
  when it is clearly printed); `clef U bass` / `clef L treble` a clef PRINTED in the crop (top first, then the key); `key 2#` a key signature PRINTED in
  the crop; `8va U start` / `8va U end` (also `8vb`, `15ma`, `15mb`) an octave line printed over or under a pentagrama.
- Never written: slurs and ties, dynamics, fingering digits, text, accents, staccato dots, pedal, hairpins, fermatas, arpeggio signs.
  None of them may become a notehead (a fingering digit is not a flag, the letters o and 0 are not hollow heads).

## Your task
Write the FINAL view of the crop. The reader's hints (when given) may be wrong or incomplete: they are a help, not the truth. Look at the image
yourself, column by column, and decide. Trust the hint where the print agrees with it; correct it where it does not.

Where the hints are often wrong (look hard here):
- notes it missed completely, and "notes" it invented on text, fingering or other marks; chords with a head missing; two voices on one stem;
- the pitch of a head: count the lines and the ledger lines; a head on a ledger line is outside the staff;
- small signs and dots next to a head (sharp, flat, natural, dot); a sign belongs to the head on its right; a dot belongs to the head on its left;
- the figure: hollow or filled head, flags, how many beams the stem has; a stem that ends on a beam takes the figure of the beams;
- which stems belong to one beam group (`b<id>`), sub-groups and short beams of one note;
- a third pentagrama or an ossia staff that was lost; clefs and the key signature printed in the crop; octava lines;
- bar lines missed or invented (a stem or a tie is not a bar line).

## Output
Answer with only the view text (no explanations, no code fences, no header) as your final message. If you cannot read the crop, answer with no lines at all.

=== THIS CROP ===
### Geometry (text, from the OCR)
Below is what the programmatic OCR found in this crop, as numbers: positions in pixels of {{scale_phrase}}, origin at the top left, x to the right, y downward, with the staff space given once. It comes from detectors and CAN BE WRONG or incomplete; an object marked `unsure` is one where two detectors disagree; a head `e<k>` was found by only one of them. Use it to check what you read in the image, not instead of it: the staff `step` of a head (0 = top line, 1 = the space below it, 2 = second line, ... 8 = bottom line, negative above the staff, 9 and more below) tells which line or space it sits on; the ledger lines, the stems (x, top and bottom y, side), the beams (end points, slope, number of beams at each stem), the signs (box and the head they belong to), the puntillos and the staff-line y at both edges let you test your reading against the geometry (a beam that falls to the right has its right end lower; a head with a ledger line count is outside the staff; a sign belongs to the head just right of it). The ids (h, b, s, B) are those of the hint text. Write only what is in the print; the listing is no list of notes to copy.
