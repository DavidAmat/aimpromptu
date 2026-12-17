# Classical: the works read from PDF books

**Classical** (`/classical`, in the sidebar) lists piano works by composer and genre. The works come from scanned books: one PDF with
32 sonatas becomes 32 pieces. Only the master user sees it, because only the master user can read a book into the app.

## What it shows

- **A tree:** composer, then genre (Nocturnes, Sonatas, Waltzes... or the name of a set such as Kinderszenen), then the works by opus and
  number. "Other" goes last.
- **A work:** its title, the first bars of the right hand drawn small, its pages in the book, and a play button that plays those bars
  with both hands. A click opens the piece, which is a normal project.
- **Check:** the app is not sure which work this is. It goes away when the user saves **Edit details**.
- **Search** finds by title, composer, genre, opus and catalogue number. `⌘K` finds the works too.
- **`⋯`:** **Edit details** and **Delete** on a work; **Rename** on a composer or a genre (an existing name joins the two).

The works are not in the list of **Projects**, because hundreds of them would hide the user's own.

## The rules of the titles

- The section lists **works, not scans**. A work found in two books is shown once; an edit or a delete acts on all its copies.
- One form for every title: "Nocturne Op. 9 No. 1", "Sonata Op. 13, Pathétique", "Fugue D. 24B". Never the count of a book ("Trois Nocturnes").
- Two pieces of one book with different printed numbers are two works, always.
- DeepSeek says which work a piece is, and the code checks it and writes the title. A field the user edited is never changed.

## Today

Since 2026-12-16 it has 76 works from three books: Beethoven's 32 sonatas and 6 early ones, 33 piano pieces of Schubert, 5 of Chopin. The
notes are as the PDF reader read them, with its errors. Next: all of Chopin, then the other composers
([09-plan.md](../implementations/09-ocr-fast/09-plan.md) section 10b).

## Where to look deeper

- How a book is read: [pdf-reader.md](../../documentation/services/backend/pdf-reader.md), section 5.
- The table: [paths-and-data.md](../../documentation/services/backend/paths-and-data.md), section 6. The routes:
  [endpoints.md](../../documentation/services/backend/endpoints.md).
- The code: `pages/classical/` in the frontend; `library/classical.py`, `library/ontology.py`, `library/opening.py` in the backend. The check:
  `npm run check:classical`, on a separate app only.
- Why it is like this: [09-implementation-phase-6.md](../implementations/09-ocr-fast/09-implementation-phase-6.md).
