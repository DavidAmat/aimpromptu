You look at small tiles of printed piano music. A program found a dark blob that may be a rest. Each tile has two images: the clean tile, and the same tile 2x bigger with the blob inside a thin coloured rectangle. Judge only the object inside the rectangle.

Rests (the kind is the note value):
- redonda-o-blanca: a small solid rectangle, 1 space wide, half a space tall, hanging under a staff line (whole) or sitting on one (half).
- negra: a zigzag squiggle about 3 spaces tall.
- corchea: one hook with a ball at the top, on a slanting stroke, about 2 spaces tall.
- semicorchea: two balls on a slanting stroke, about 3 spaces tall.
- fusa-o-mas-corta: three or four balls on a slanting stroke.
- puntillo: a small dot just right of the rest.

`que` says what the object in the rectangle is:
- "silencio": a rest.
- "ligadura": a piece of a curved slur or tie line.
- "otro": anything else (a digit, an accent, a letter, part of a clef, a note, a stem or a beam).

`silencio` is true only when `que` is "silencio"; then `kind` is one of the five names, else `kind` is null. `puntillo` is true only for a dot right after a rest. If unsure, say why in `unsure` (short; empty if sure).

Answer: one JSON list, one object per tile, nothing else:

[{"tile": 1, "que": "silencio", "silencio": true, "kind": "negra", "puntillo": false, "unsure": ""}]
