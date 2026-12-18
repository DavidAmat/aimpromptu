# Phase 2: Settings: storage, API and page

## 2.2 The Chopin excerpts (chosen before Phase 2 started, while 1.3 ran)

Scan (read-only) of the master's Classical library: 21 Nocturnes, 4 Ballades, 27 Études, 26 Préludes, 18 Waltzes, 58 Mazurkas of
Chopin, every one with `sheet.f1` and `notes.pmn`; part id = project id. Scan files: `/tmp/claude-1000/s/604762833713/scratchpad/excerpts/`
(`works.json`, `candidates.json`; scratch, may vanish).

Chosen (7 excerpts, from 0 ms to the bar line closest to 25 s; the first bar line is at 0.24-3.5 s so starting at 0 keeps the pickup):

| Genre | Work | project_id | end_ms | bars | notes | why |
|---|---|---|---|---|---|---|
| Nocturnes | Op. 9 No. 2 | c91c002d52214ed2baa1d3e8afe421b8 | 25240 | 9 | 273 | the best known; steady 3.0 s bars |
| Nocturnes | Op. 27 No. 2 | c6de733b357e44bab4f73a2ec906bae3 | 24480 | 13 | 284 | wide left-hand arpeggios: tests the pedal |
| Ballades | Op. 38 | e8e62a45e59b4154b67bdbb45ddbc63c | 25000 | 17 | 264 | chords (Op. 23 opens with a slow unison) |
| Études | Op. 10 No. 3 | 085679bc338849d7804fd0f07b0cf2ab | 24800 | 25 | 540 | melody over a dense accompaniment |
| Préludes | Op. 28 No. 4 | 71edbf3f886e464db611fd10d476dbde | 25000 | 13 | 307 | repeated chords |
| Waltzes | Op. 64 No. 2 | 3c8f1ede67874f5c9a110d3e11bfacc9 | 24120 | 16 | 161 | waltz bass |
| Mazurkas | Op. 7 No. 1 | 00ae65bf181a4fe1ba44059970f1d424 | 24960 | 16 | 179 | dance, short bars |

The excerpts are stored by work (composer, genre, opus, number) and resolved to the master's project at run time, so a new reading
of a work keeps its excerpt. **Ballade No. 1 Op. 23** (4f642033fc304a8293721fa4690da72e, last bar line at 809 s = 13.5 min) is the
long work of the speed target (12 minutes in 60 s).
