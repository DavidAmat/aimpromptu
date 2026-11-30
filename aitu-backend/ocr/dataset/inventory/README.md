# Inventory of the PDFs (08, task 1.2)

Built by `aitu-backend/ocr/lab/inventory.py` from `/mnt/ssd2/aimpromptu/ocr/partituras/`. Nothing here is an image.

Rebuild (from `aitu-backend`; the scan takes about 20 min on 6 processes, the cache is in `/tmp/claude-1000/inventory/cache`):

    PYTHONPATH=ocr taskset -c 16-31 env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 uv run python ocr/lab/inventory.py scan --workers 6
    PYTHONPATH=ocr uv run python ocr/lab/inventory.py build

## Counts

271 PDFs, 8 164 pages: 7 872 music pages, 192 no-staff pages, 100 unsure pages. 0 duplicates (no equal hash, no PDF with the same page count and the
same first pages; Beethoven `piano-compositions-ii` (196 pages, Google Books) and `piano_compositions_ii` (340 pages) are two different scans).
44 prints, of which 18 are Paderewski volumes. 263 PDFs are scans, 8 are vector or mixed (Rachmaninoff x5, Mozart concerto no7, Debussy, Liszt rhapsodies I).
231 PDFs are in the 07 books: the 18 `Chopin/archive/` books (the 17 books of 07 plus `Feuille_d_Album`) and 213 single pieces.
The pieces reproduce the pages of the archive books: a dataset that reads both counts every page twice, so build crops per print from one of them.

Pages with `same_as`: 1 297 (all Chopin piece pages but 4). Unique pages: 6 867 (6 575 of them music). Matches score 1.000 to 0.999 at the lowest; no page of any
PDF scores between 0.90 and 0.97 against the archive books, so the threshold is not sensitive. The 4 Chopin piece pages without a match are page 1 of
`prelude_op28_no20`, `no21`, `no7` and `no8` (best score about 0.3 to 0.4): those pages are cropped or laid out differently from the preludes book, so they are unique pages of the
same print, and the same music appears in the book.

## Files

* `pdfs.csv`, one row per PDF: `pdf_id, path` (below partituras), `composer, work` (from the path), `pages`, `kind` (scan: every page is one
  embedded image that fills the page; vector: no such image; mixed), `img_w, img_h` (median of the pages), `bpc, compression, nominal_dpi` (median),
  `text_chars` (sum), `staff_space_px` (median over the music pages, px), `staff_space_basis`, `staff_space_min, staff_space_max`, `music_pages`,
  `sha256`, `duplicate_of`, `year_or_edition, publisher` (from the print, else from the file name / metadata / text layer: empty when not read),
  `print_id`, `in_07_books` (yes when at least half of the pages match a page of the 17 books of 07), `match_07_book`, `match_07_fraction`, `producer, creator`.
* `pages.csv`, one row per page: `pdf_id, page` (from 1), `img_w, img_h`, `staff_space_px`, `page_kind`, `seconds`, `same_as` (`pdf_id:page` of the page of a
  `Chopin/archive/` book that this page reproduces, thumbnail correlation > 0.97; empty for archive pages and pages without a match), `same_as_score` (3 decimals),
  `unique_page` (yes when `same_as` is empty: count these, not all rows, and never put a page and its `same_as` page in different splits).
* `prints.csv`, one row per print: `print_id, family, publisher, year_or_edition, n_pdfs, n_pages, staff_space_median, description, evidence`.
  `family` groups prints that share an engraving (all Paderewski volumes, the Edition Peters prints): hold out a family to be safe, a print for a lighter test.

## How it was made

* Staff space: `omr.pages.staff_space` of the 07 reader (page drawn about 2 400 px wide, `quick_staff_space`), in pixels of the embedded image at native
  resolution. A page with no embedded image, or whose image is not the page (Rachmaninoff concerto no3: a 1204x291 strip), is drawn at 300 dpi.
* `page_kind`: no-staff when no staff was found; unsure when the staff space is outside 0.7 to 1.4 times the PDF median; music otherwise. A text or
  title page where the quick look still finds a staff stays music (about 20 such pages on a contact sheet: Beethoven contents pages, Schubert foreword).
  Chopin autograph facsimile pages (handwritten, in etudes, mazurkas, polonaises, preludes, waltzes) are counted as music.
* `seconds`: time of the whole page work (info, staff space, 600 px thumbnail) with 6 processes at once.
* 07 match and duplicates: 48x64 grey thumbnails per page, normalised correlation (> 0.97 for a page of a 07 book, > 0.99 on the first 4 pages for a duplicate).
* Prints: signals first (size, dpi, compression, producer, dates, staff space, text layer), then contact sheets of the first music pages of every PDF and
  of the title pages. A Chopin piece goes to the Paderewski volume whose pages it reproduces. When not sure the PDFs are not merged (`unknown-NN`).
* Year and publisher come only from what was read: title pages (Paderewski: Fryderyk Chopin Institute / PWM, MCMXLIX on six volumes, twelfth and sixteenth edition on
  etudes and preludes), text layers (Augener, Scriptorium) and page footers seen on contact sheets (Edition Peters, G. Schirmer, Kalmus, U.E.). Everything else is empty.
