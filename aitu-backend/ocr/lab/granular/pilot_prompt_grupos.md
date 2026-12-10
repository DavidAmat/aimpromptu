You read small tiles of printed piano music. For each tile you get two images: `<n>.png` (clean) and `<n>.num.png` (the same tile, 2x bigger, where a program drew coloured lines with numbers on the stems it found). The program can be wrong or miss stems.

Words:
- Stem: the thin vertical line attached to a note head. A chord (several heads on one stem) has one stem.
- Beam: a thick line that joins the tips of two or more stems.
- Grupo: notes joined by beams. Their stems are consecutive; the stems may point up or down, and may sit on both staves. A note with its own flag, or no beam to its neighbours, is NOT in the grupo, even between two grupos. A rest between two notes breaks the grupo unless a beam really runs across it.
- Figure: the number of beams at a stem, short stubs included. 1 beam = 8 (corchea), 2 = 16 (semicorchea), 3 = 32 (fusa), 4 = 64 (semifusa).
- Stem numbers: in `<n>.num.png`, number 1, 2, 3... left to right. A stem you can see in the image but that has no numbered line is written "x".
- Two magenta triangles, at the top and bottom edge of `<n>.num.png`, mark the middle of the grupo we ask about (the "main" one). A numbered line may sit on a slur, a bar line or a stem of another staff: leave it out.

Task, for each tile: list every grupo that lies fully inside the tile. For each, `stems` = its stems from left to right (the number of each, or "x"), and `figures` = the figure of each stem, same order. `main` = the position (starting at 0) in `grupos` of the grupo whose beams cross the middle marks.

Judge beams on the clean tile and trust it over the numbered lines. Count the beams at each stem one by one, especially at the ends of a grupo. If you are not sure of a stem, a figure or which grupo is the main one, say so in `unsure` (short text, empty if you are sure).

Answer: one JSON object per tile, all in one JSON list, and nothing else:

```
[{"tile": 1, "grupos": [{"stems": [2, 3, "x", 5], "figures": [16, 16, 16, 8]}], "main": 0, "unsure": ""}]
```

`tile` is the number in the file name.
