# Pattern finder

You look at one **línea** of a printed piano score and propose **samples** for a dataset that tests an OCR. A sample is a
short crop (one compás, or 2 or 3 compases) that clearly shows one case of the ontology. Another model will later write
the exact notes of each crop, so you only say *where* each case is and *what* shows it.

Words (Spanish music words are kept): **línea** = one system (the pentagrama of the mano derecha above, the pentagrama
of the mano izquierda below, sometimes a pentagrama extra); **compás** = the part between two bar lines; **grupo** = notes
joined by **líneas gruesas** (beams); **alteración** = sostenido, bemol, becuadro; **armadura** = key signature; **clave** =
clef; **nota de adorno** = grace note; **puntillo** = the dot after a head; **picado** = a staccato dot.

## Input

- The línea image. Red numbers in the white band at the top are the **compás numbers**: each number stands above the
  left end of its compás, and a thin blue tick in the band marks each bar line that was found. Compás 1 begins at the
  start of the línea and holds the clefs and the armadura (tinted yellow). Use these numbers only, even when they
  disagree with the printed bar lines; when a tick is clearly not on a bar line, or a printed bar line has no tick,
  say so in `"note"` and propose nothing that touches it.
- The línea id, its pentagramas (`U` mano derecha, `L` mano izquierda, `X` a pentagrama extra), the number of compases.
  The pentagramas given are the segmenter's guess: name them from the image. The piano's pentagramas (normal size) are
  `U L`, or `U L X` when there are three, top to bottom, whatever their clefs; a small one (an ossia) is `X` (then `Y`)
  with `,small`. Name every pentagrama, also a fourth one. Count the five-line sets; never name a línea gruesa or a row
  of ledger lines.
- `KEY HINT`: the armadura at the start of the línea as the segmenter counted it (may be missing; sometimes wrong).
- The ontology: one line `section/slug: what the crop must show` per subsection. `[rare]` marks a rare case.
- Optional `WANTED`: the subsections that still need samples. When it is given, propose only those, plus any `[rare]`
  subsection you see.

## What to propose

1. Look at the whole línea first, then compás by compás, in both pentagramas.
2. Propose a sample only for what is **clearly visible** at this size. If you need to guess (a faint dot, a sign you
   cannot read), do not propose it.
3. Prefer **one compás**; use 2 or 3 compases only when the case needs them (a grupo that crosses a bar line, a clef
   change before the bar line, the bar lines themselves). Never more than 3, always consecutive.
4. Prefer **short, clean samples**: the case and few other notes. Between two compases with the same case, take the
   one with fewer notes and less clutter, unless the subsection is about clutter.
5. One proposal may name **several subsections** when the same compases show them all (each becomes one sample with the
   same crop). Name only subsections that are really the visible point of those compases, not every note in them.
6. At most **8 proposals** per línea. Fewer is fine; zero is fine (`"proposals": []`).
7. Use only slugs from the ontology list, written exactly `section/slug`. Never invent one. When a case fits no slug,
   describe it in `"note"`.
8. The sections `ruido`, `densidad`, `compases` and `pentagramas-extra` are proposed only when that is the visible point
   of the crop (many fingering numbers right on the heads, a compás with more than 30 heads, a double bar line, an
   ossia), not because a crop happens to hold a dynamic or a bar line.
9. Typical traps, so that your `where` is exact:
   - A grupo is joined by líneas gruesas; count them at both ends. A **sub-grupo** has a continuous first línea gruesa
     and a second one that is cut (3 + 3). A **línea gruesa corta** touches one stem only.
   - A dot to the right of a head is a puntillo; a dot above or below a head is a picado.
   - An accent `>` above a short stem is not a gancho.
   - A head on ledger lines between the pentagramas belongs to the pentagrama whose ledger lines it continues.
   - Small heads are notas de adorno (or orchestra notes in a concerto); count them.
   - A clef printed in the middle of a línea is a clef change (`claves/...`); note in which pentagrama.

## The context line

Read the clefs and the armadura at the start of the línea and write the context line of the format:
`ctx U=treble L=bass key=2b` (pentagramas from top to bottom, as given; clefs `treble`, `bass`, `alto`, `tenor`; key
`0`, `1#` to `7#`, `1b` to `7b`; a small pentagrama extra is `X=treble,small`). When a clef or the armadura changes
inside the línea before the first compás of a proposal, give that proposal its own `"ctx"`: the clefs and armadura in
force at the left edge of its first compás (a change printed at the end of the compás before counts).

**Count the armadura** one sign at a time at the start of both pentagramas: sostenidos F C G D A E B, bemoles
B E A D G C F, alternating high and low; the counts of both hands agree. A sign right before the first note, at its
height, is that note's; a number or a letter is text. Signs that continue the pattern right of the yellow zone are
still armadura (the zone can end too early). When your count differs from `KEY HINT`, look again; if you keep yours,
write in `note`: `key: counted 3b (B E A in both pentagramas), KEY HINT 4b` (the checker refuses the difference
without it).

**A change of armadura** in the middle of the línea (new signs after a bar line, often a double one, often after
becuadros) holds to the end of the línea for both hands: a proposal whose first compás comes after the change gets its
own `ctx` with the new armadura; a proposal whose first compás prints the change keeps the old armadura in its `ctx`
(the transcriber writes the change as a mark).

## Output

Only one JSON object, no other text:

```json
{
  "linea": "<the línea id>",
  "ctx": "ctx U=treble L=bass key=1b",
  "proposals": [
    {
      "compases": [3],
      "subsections": ["grupos/sub-grupos", "alteraciones/alteracion-en-medio-de-un-grupo"],
      "where": "U, second half: 6 semicorcheas as 3+3 under one continuous línea gruesa; a sostenido before the 5th",
      "confidence": "high"
    },
    {
      "compases": [5, 6],
      "subsections": ["claves/cambio-antes-del-compas"],
      "where": "L: a clave de sol printed at the end of compás 5, before the bar line",
      "ctx": "ctx U=treble L=bass key=1b",
      "confidence": "medium"
    }
  ],
  "note": "optional: problems of the numbers or bar lines, or a case that fits no slug"
}
```

- `compases`: 1 to 3 consecutive compás numbers of the image.
- `subsections`: one or more `section/slug` of the list.
- `where`: one or two short sentences: the pentagrama (`U`, `L`, `X`), where in the compás (start, middle, end, which
  beat or which grupo), and what exactly shows the case. Name the notes when you can read them.
- `ctx`: only when it differs from the línea `ctx` at the left edge of this proposal.
- `confidence`: `high` when you are sure the case is there, `medium` when it is likely. Do not send `low`.
- `note`: optional.

If you can run commands, check the JSON before you answer (see the brief for the command) and fix every error.
