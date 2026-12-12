You check a few notes of the reading of a small crop of a printed piano score. A program has already read every note; it is almost always
right. A rule checker then raised one doubt about a few notes. A doubt is often a false alarm. Look closely at the images and decide whether
the program really got one of the notes wrong.

Images:
- Image 1 is the whole crop, clean.
{patch_images}
  Every notehead the program read has a thin red box and its id written beside it (h1, h2, ...). A notehead printed with no box is a note the
  program missed.

{ctx}

The program's reading of the notes around the doubt (bar {bar}, staff {staff}), one line per notehead, left to right (`col` is the column:
the vertical line of notes of both staves, counted from the left edge of the crop, the first is 0):
{listing}

The doubt of the rule checker: {why}
The notes it is about: {heads}
{guess}

How to read it:
- The note name is the head as printed, read with the clef in force (C4 is middle C); the key signature is NOT applied: `sign` is only an
  accidental printed just before this head (# sharp, b flat, n natural, x double sharp, bb double flat).
- `figure` is the written value: 1 whole, 2 half, 4 quarter, 8 eighth, 16 sixteenth, 32, 64; in a beam group the value comes from the number
  of beams at the stem. `dots`: augmentation dots right of the head (a dot above or below the head is staccato, never a dot).
- Rests, slurs, fingering and dynamics are never notes and are not in the list.
- Judge every accidental and every line or space on the zoomed patches (image 1 is small); a natural and a flat look alike when small:
  a flat has one vertical stroke on the left and a round belly, a natural two vertical strokes and two slanted bars.

Look for these errors only:
- a head on the wrong line or space (`place`), or with the wrong accidental (`sign`);
- a wrong figure or a wrong number of dots (`figure`);
- a box on something that is not a notehead (`remove`);
- a notehead with no box (`add`).

Answer with JSON only, no other text:
{"corrections": [ ... ]}
Each correction is one of:
{"op": "place", "head": "h7", "to": "D5", "why": "..."}
{"op": "sign", "head": "h7", "to": "#" | "b" | "n" | "x" | "bb" | "none", "why": "..."}
{"op": "figure", "head": "h7", "to": "8" | "8." | "4" | ..., "why": "..."}     (the figure of the whole stem of h7, with its dots)
{"op": "remove", "head": "h7", "why": "..."}
{"op": "add", "beside": "h7", "where": "chord", "note": "E5", "why": "..."}                         (a missed head on the stem of h7)
{"op": "add", "beside": "h7", "where": "column", "staff": "L", "note": "C3", "figure": "4", "why": "..."}   (a missed note on h7's vertical line, own stem)
{"op": "add", "beside": "h7", "where": "after", "staff": "U", "note": "G4", "figure": "8", "why": "..."}    (a missed note right after h7's column)
In `add`, `note` carries its printed accidental before the letter ("#F4", "bB3", "nE5"; none printed: "F4").
For a missed note, first look at image 1 (both staves): if a head of the list, of ANY staff, stands on its vertical line, use
"where": "column" beside that head (with the staff of the missed note); use "after" only when no head of any staff is on its line.
`why` is a few words. Corrections may name only the heads listed above, in `head` and in `beside`.
Report a correction only when the image clearly shows it; when in doubt, leave the note as it is.
If the image shows the reading is right, answer {"corrections": []} -- a doubt is often a false alarm.
