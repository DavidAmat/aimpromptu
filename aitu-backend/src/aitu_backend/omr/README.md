# aitu_omr: the PDF sheet reader

This package reads the PDF of a printed piano sheet and gives the notes to press: for each note its key, onset, figure and hand, and what the
drawing keeps (beam groups, decoration notes, octava lines, key signature, clefs, ties, trills, small print). It was built and measured in the
research repository (`poc-aitu-research`, plans 02, 02b and 02c) and is copied as it is into aimpromptu (`aitu_backend/omr/`). It is changed only
in the research; the app gets each new version from the copy script, with a `SOURCE` file that names the research commit.

## Use

```python
from aitu_omr import app, models, reader

nets = models.load("/path/to/model/folder")          # the three networks, checked against models.json; device: GPU when it has room, else CPU
out = reader.read_pdf("piece.pdf", [3, 4, 5], nets)   # pages from 1, in order; one Reading for the whole piece
notes = app.to_notes(out.reading)                     # the notes of notes.pmn (a negra lasts 500 ms)
body = app.pmn_body(notes.notes)                      # the notes.pmn file body
sheet, info = app.to_frames(out.reading)              # the F1 frames sheet
text = app.frames_text(sheet)                         # its F1 text
```

`reader.read_image(gray, nets)` reads one page image at 20 px per staff space.

## The one reader path

Every measure of the research read a page this way, and `reader.py` does the same:

1. the page drawn from the PDF at 20 px per staff space (`pages.normalised`), with **one staff size for the whole PDF**: the median over all
   its pages of each page's own size rounded to 0.1 px (`pages.pdf_space`, `read_pdf(space="pdf")`, the default; the measures' size per book).
   `space="upload"` (the median of the pages read) and `space="page"` (each page's own) lose a few notes and stay as options. `pdf_space` looks
   at every page once (0.2 to 0.4 s per page): compute it once per uploaded PDF;
2. the staff lines on the grey page (`staffs.find_staffs`), and the two networks on the grey page and on the page without ledger lines
   (`symnet.detect`, the pair `symnet-a4.pt` + `symnet-a6.pt`);
3. the two images without lines made black and white (ink below 128): the steps after the networks never see the grey images;
4. the symbols (`symbols.read_symbols`) and the notes (`assembly.read_page` with `symbols.beam_ink`, ties on); the state (clefs, key signature,
   bar length) goes on from one page to the next.

## The networks

The three files are not in the package. `models.json` names each with its size and SHA-256, and `models.load(folder)` refuses a file that differs:

| role | file | size |
|---|---|---|
| the symbol network | `symnet-a4.pt` | 14 MB |
| the signs network (alterations the first one misses) | `symnet-a6.pt` | 14 MB |
| the text detector (PP-OCRv6 small of PaddleOCR, Apache-2.0) | `ppocr-v6-det-small.onnx` | 9.9 MB |

The networks are the only step that uses the GPU. On the CPU the networks take most of the time of a page (see the research report of plan 02c,
phase 1).

## Dependencies

numpy, scipy, pillow, opencv-python-headless, pymupdf, and torch (loaded only when the networks run). The notation comes only from the app's sheet
package (`aitu_app_sheet` in the research, `aitu_backend.sheet` in the app): the `Note` and `Sheet` of a reading, the F1 bars and frames texts
(with the trill tags and `small` of aimpromptu's implementation 07, Phase 4), the spelling and the checks. The copy script rewrites the name.

## Modules

| module | what |
|---|---|
| `pages`, `staff_space` | PDF page to grey image at 20 px per staff space |
| `staffs` | the staff lines, the pentagramas and systems, the images without lines |
| `symnet` | the two networks: maps of note heads, signs, stems, beams, curves |
| `textboxes` | the text detector (a letter is not a note head) |
| `symbols` | heads, stems, beams, flags, signs, octava lines of a page |
| `trills` | trill signs and their wavy lines |
| `rhythm` | the times of the notes of a bar |
| `assembly` | symbols to notes, system by system |
| `reading` | the `Reading` (a sheet in bars, plus ties and extras) |
| `reader` | the one path: `read_pdf`, `read_image`, `detect`, `read_maps` |
| `app` | a reading to `notes.pmn` and to the F1 frames sheet (spelling, columns, beam groups, trills) |
| `models` | the network files, their fingerprints, the device |

## Tests

The research's tests of the package are in `tests/aitu_omr/`; the reader tests of `tests/test_omr_*.py` that need no research go with them to
aimpromptu (`aitu-backend/tests/omr/`, by `copy_code.py` of plan 02c; files named `*_research.py` stay). The golden pages (`tests/aitu_omr/golden/`, 30 pages of made-up music) need the
networks: set `AITU_OMR_MODELS` to their folder. Each page, read on the CPU, must give exactly its stored reading, F1 frames text and `notes.pmn`.
