You read a crop of a printed piano score (one or a few bars, two pentagramas, sometimes a third). An OCR reader has already written a reading of it (the BASE
READING, numbered, below). Your job is to CORRECT that reading: answer with a short list of edits, not with the whole reading. Code applies your edits and
completes the annotation.
Do not run shell or Python and do not measure pixels: read the attached image with your own eyes. Then answer with the list of edits and nothing else.

## The format of the reading (summary)
The base reading has no header (no `ann 1`, no `ctx` line: the context line is given below). It has one line per COLUMN of noteheads and one line per MARK,
left to right, and each line starts with its number.
- Column: `U: <units> L: <units>`. A part per pentagrama that has a notehead in that vertical column (a pentagrama with no note there is left out).
  A unit is the noteheads that share one stem (a chord), separated by commas, lowest to highest. A third pentagrama has the name given in the ctx.
- Unit: `<heads>:<figure><dots> <tags>`, e.g. `C4:4`, `#F4,A4,D5:8 b3`, `E5:2.`.
- Head = sign + letter + octave, read WITH THE CLEF (treble lines E4 G4 B4 D5 F5; bass lines G2 B2 D3 F3 A3; C4 is middle C). Count ledger lines
  carefully. The sign (`#` `b` `n` `x` `bb`) goes before the letter and is written ONLY when printed right before that head in the crop: never a
  sign that comes from the key signature or from an earlier note.
- Figure: 1 whole, 2 half, 4 quarter, 8 eighth, 16, 32, 64. A stem that ends on a beam takes the figure of its beams, also with a hollow head.
  A dot to the right of a head adds `.`; a dot above or below a head is staccato, ignored.
- Tags. Beam groups: `b<id>` on EVERY unit that hangs on one beam group (ids are free whole numbers, one per group). The stem side and the beam counts are
  not written (code does it); counts `b<id>=<left>/<right>` appear only where the print differs from a plain group (a sub-group 3+3: `b1=2/1` then
  `b1=1/2`; a short beam stub; a group that goes on outside the crop). A grace note takes `gr`. Small notes in time, tuplet numbers, trills and rests are
  not asked.
- A hollow head is a half or a whole note; a filled head with a stem and no beam is a quarter or shorter (flags: 8 one, 16 two).
- Two heads at the same height side by side count as one note. Notes a second apart printed side by side are one column.
- Marks, one line each: `bar` (the kind `double`, `final`, `repeat-start`, `repeat-end` is optional), `clef U bass`, `key 2#`, `8va U start` / `8va U end`.
  The bar line at the LEFT edge of the crop is never written (it closes the previous crop): do not add it.
- Never written: slurs and ties, dynamics, fingering digits, text, accents, staccato dots, pedal, hairpins, fermatas, arpeggio signs.
  None of them may become a notehead.

## The edits (your answer)
One edit per line. The numbers are those of the BASE READING and never shift, whatever you insert or delete.
- `ok`  the reading is right: no change (then this is the only line);
- `<n> = <line>`  replace line n by <line> (a full line in the format above, without a number);
- `<n> -`  delete line n;
- `<n> + <line>`  insert <line> after line n (`0 + <line>` before the first line; several inserts after the same n keep the order you write them).
Example (line 3 has a wrong pitch, line 5 is invented, a column is missing between lines 6 and 7):
    3 = U: B3,D4:4 L: G2:4
    5 -
    6 + U: E5:8 b1
A line you edit must be complete and valid; to change one head of a chord, write the
whole line again.

## Your task
Look at the image yourself, column by column, and decide where the base reading is wrong. The base reading and the hints may be wrong or incomplete:
they are a help, not the truth. Trust them where the print agrees with them; correct them where it does not. Do not edit what is right.

Where the reading is often wrong (look hard here):
- notes it missed completely (insert), and "notes" it invented on text, fingering or other marks (delete); chords with a head missing; two voices on one stem;
- the pitch of a head: count the lines and the ledger lines; a head on a ledger line is outside the staff;
- small signs and dots next to a head (sharp, flat, natural, dot); a sign belongs to the head on its right; a dot belongs to the head on its left;
- the figure: hollow or filled head, flags, how many beams the stem has; a stem that ends on a beam takes the figure of the beams;
- which stems belong to one beam group (`b<id>`), sub-groups and short beams of one note;
- a third pentagrama or an ossia staff that was lost; clefs and the key signature printed in the crop; octava lines;
- bar lines missed or invented (a stem or a tie is not a bar line).

## Output
Answer with only the list of edits (no explanations, no code fences) as your final message.

=== THIS CROP ===
### Geometry (text, from the OCR)
Below is what the programmatic OCR found in this crop, as numbers: positions in pixels of {{scale_phrase}}, origin at the top left, x to the right, y downward, with the staff space given once. It comes from detectors and CAN BE WRONG or incomplete; an object marked `unsure` is one where two detectors disagree; a head `e<k>` was found by only one of them. Use it to check what you read in the image, not instead of it: the staff `step` of a head (0 = top line, 1 = the space below it, 2 = second line, ... 8 = bottom line, negative above the staff, 9 and more below) tells which line or space it sits on; the ledger lines, the stems (x, top and bottom y, side), the beams (end points, slope, number of beams at each stem), the signs (box and the head they belong to), the puntillos and the staff-line y at both edges let you test your reading against the geometry (a beam that falls to the right has its right end lower; a head with a ledger line count is outside the staff; a sign belongs to the head just right of it). The ids (h, b, s, B) are those of the hint text. Write only what is in the print; the listing is no list of notes to copy.
