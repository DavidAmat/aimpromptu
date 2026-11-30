# Check of the context fields: rules (Phase 1, after task 1.4)

Each crop shows the **start of one línea** of a piano score (a system: usually the pentagrama of the mano derecha above and of the mano
izquierda below, sometimes an extra pentagrama), from its left end to a few staff spaces after the end of the context zone. A **red vertical
line** marks where the segmenter says the context zone ends. The context zone must hold the clefs, the armadura (key signature) and the
time signature when there is one, and no note.

For each crop of your batch CSV (`crop`, `roles`: the role of each pentagrama top to bottom), look at the image (Read tool; the crops are in
the folder named in your brief) and write what is **printed**:

- `clefs`: one per pentagrama of `roles`, top to bottom: `"treble"`, `"bass"`, `"alto"`, `"tenor"`, or `null` when no clef is printed at the
  start of that pentagrama (a cut scan edge, an ossia without clef);
- `key`: the armadura printed at the start of this línea: the number of sharps (positive) or flats (negative), 0 when none. Count the signs
  of the **upper hand** (both hands show the same armadura). Signs that belong to the first note (an alteración just before a notehead, at the
  height of that note) are not armadura;
- `time_sig`: true when a time signature (two stacked digits, C or cut C) is printed in the zone at the start of this línea;
- `zone`: `"right"` when the red line is after the last sign of the clefs, armadura and time signature and before the first note or rest
  (or the bar line that opens compás 1); `"short"` when a sign of the armadura or the time signature is right of the red line; `"long"` when
  a note, a rest, an alteración of a note or text of the music is left of it;
- `sure`: false when the print is too faint or cut to be sure; `note`: a few words when something is odd.

Output: one JSON file, `{"batch": "...", "checker": "<model>", "lineas": [{"crop": "...", "clefs": [...], "key": 0, "time_sig": false,
"zone": "right", "sure": true, "note": ""}, ...]}`, one entry per crop, in the order of the CSV. Answer every crop: never skip one. Count the
sharps or flats one by one on a zoomed view when there are more than 3 (crop the PNG larger with Python/PIL if needed, into your scratch
folder only).
