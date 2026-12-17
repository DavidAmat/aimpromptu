# 04-3 · Plan: folders and metadata, and the whole song simplification by levels

Status: written 2026-10-29, from the brief [`04-3-prompt.md`](04-3-prompt.md); Phase 1 built on 2026-10-29,
changed the same day after the user's first look (section 10, Phase 1, point 10), checked by the user and merged
into `master` the same day ([`04-3-checklist.md`](04-3-checklist.md)); Phase 2 approved by the user and merged into
`master` on 2026-10-29. **This is the living
plan**: the agents update it when a phase changes direction (section 10 lists the changes, with the reason).

Audience: the AI agents that build it on the Ubuntu machine, and the user, who checks each phase in the browser at
`http://ubuntu:5173` from the Mac.

# 1. How to read and report

## 1.1 Read first

Every agent of this plan reads, before any work:

1. This file.
2. [`04-3-prompt.md`](04-3-prompt.md): the brief in the user's own words. When the brief and this plan differ, the
   brief wins, unless section 10 records a later decision of the user.
3. [`context/guidelines/guidelines-implementation-plan.md`](../../archive/guidelines/guidelines-implementation-plan.md): how
   to report to the user (the walkthrough with SUMMARY, CRITICAL ISSUES, DECISIONS, HUMAN INTERVENTION and HAND OFF).
4. [`context/guidelines/guidelines-communication-with-user.md`](../../archive/guidelines/guidelines-communication-with-user.md):
   how to write for the user (plain English, the user's terms, the reason before the action, numbered headings, no
   em dashes, no phrasal verbs).
5. [`04-context.md`](04-context.md) and [`../03-apply-poc-research/03-context.md`](../03-apply-poc-research/03-context.md):
   how the sheet, the AI runs and the Enhance with AI dialog work today, and the decisions that bind.
6. The report of the previous phase of this plan (`04-3-implementation-phase-N.md`), when there is one.

## 1.2 How each phase reports

Each phase ends with two texts, as `guidelines-implementation-plan.md` asks:

- **The phase report** `04-3-implementation-phase-N.md` in this folder. It is technical and is read by agents only.
  It holds the study, what was built, the measures, the checks, and the notes "needed later, at Phase M".
- **The walkthrough** in the chat, for the user. It follows the structure of `guidelines-implementation-plan.md`
  (SUMMARY, then CRITICAL ISSUES, DECISIONS and HUMAN INTERVENTION only when they exist, then HAND OFF only when the
  phase is fully done) and the writing rules of `guidelines-communication-with-user.md`. HUMAN INTERVENTION holds only
  what the user must do now. HAND OFF is one line, the prompt for the next agent, and nothing else.
- Every link to a page for the user (a gallery, a screenshot) is an `http://ubuntu:<port>/...` address served from
  Ubuntu (`python3 -m http.server 8099 --bind 0.0.0.0` in the folder), checked with `curl` first. The user works on
  the Mac and cannot open a file path of the Ubuntu machine.

## 1.3 The hand-off prompts

Each phase has its start prompt in section 8. They all have the same form, so that every new agent reads the two
guideline files and knows how to talk to the user:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-3-implementation-phase-<N-1>.md.
> Start Phase N.

## 1.4 Terms

The plan uses the user's words. When the code has another name, the code name is given once here and only used when
the plan points at code.

| The user's word | What it is | The code's name today |
|---|---|---|
| **My projects** | The page `http://ubuntu:5173/projects`: the projects of the Personal Vault | `projects` rows with `layer = "vault"` |
| **My Library** | The page `http://ubuntu:5173/library/songs`: the user's private songs and their versions | `songs` rows with `scope = "private"`, `private_versions` |
| **public library** | The songs shared with everyone. It gets **no folders** | `songs` rows with `scope = "public"` |
| **pills** | The three choices at the top of My projects and My Library: **Folders**, **All**, **Filter** | (new) |
| **folder**, **parent folder** | A named group of songs or projects, inside another folder or at the top | (new) `folders` |
| **metadata** | The information of a song that the user adds to group and filter: a **primary key** and a **secondary key** | tag category and tag value |
| **primary key** | The kind of metadata: Film, TV show, Video game, Advert (the same list as the public library) | `tag_categories`: `films`, `tv_shows`, `video_games`, `adverts` |
| **secondary key** | The value inside a primary key, such as "The Lord of the Rings" | `tag_values` (public), new private values |
| **info button** | The usual "i" icon on the sheet page and on the song page of My Library that opens the metadata | (new) |
| **Whole Song simplification** | Making a hard sheet (often a machine transcription) easy to play, at a chosen level | (new run kind) |
| **level**: **easy**, **medium**, **hard**, **super hard** | How hard the new sheet is to play. Super hard comes later and is not in this plan | (new) |
| **left-hand companion** | What the left hand plays under the melody (bass notes, chords, arpeggios) | |
| **pattern** | A way of playing that repeats, named in the gallery of patterns (for example, a low note and then a chord) | |
| **gallery of patterns** | The HTML page of Phase 2: snapshots of Chopin passages, one tab per hand, filtered by level | |
| **decoration note** | A very short note before a main note (the code calls it a grace note) | `Note.grace`, `find_graces` |
| **catalog** | The gallery of patterns inside **Enhance with AI**: the same patterns, numbered, that the user selects (section 5.10) | (new) |
| **pattern number** | The number of a pattern inside its hand and level, such as "left hand, hard 3" | `number`, `ref` in `patterns.json` |
| **frame number** | The number of a frame (40 ms) of the sheet, as the F1 text writes it (`f112`); shown on the sheet from time to time | `Note.frame` |

Music terms stay in Spanish as the user writes them: negra, corchea, semicorchea, fusa, blanca, redonda, octava. The
user names notes in solfège (Do, Re, Mi, Fa, Sol, La, Si); the sheet text and the code use letters (C, D, E, F, G, A,
B). Both appear in this plan: "Fa3-La3-Do4" is "F3+A3+C4".

# 2. Context

Implementation 04 (done on 2026-10-28) polished the sheet page and the AI's sheet: the decoration-note rule, prompt
version 6 with the rules of simplicity, and the **Enhance with AI** dialog with **Simplify** for one hand or both.
Using the app after that, the user found two new needs.

The first need is about order. My projects and My Library show every song in one flat list. When the user works on
several topics (the songs of one film, the songs of one project), there is no way to group them, and a playlist is
not the right tool for that. The user wants folders that nest as in the macOS Finder list view, and metadata (a
primary key and a secondary key, as the public library has) to filter by.

The second need is about the sheet itself. Many sheets come from audio transcriptions that a machine played, not a
human. The image [`images/whole-song-simplification.png`](images/whole-song-simplification.png) shows a typical case:
chords in the left hand that span more than one octave, octavas that the recording does not have, a left hand that
jumps on every note, and a right hand whose melody is hidden among chords and decoration notes. The image
[`images/99-red-ballons-issue.png`](images/99-red-ballons-issue.png) shows the worst case, from 99 Red Balloons: the
left hand plays three octaves at once, while the right hand plays nothing except a very high chord that adds nothing
to the melody.

Today's **Simplify** (implementation 04, Phase 4) cannot fix this. It was designed to make small corrections: it
changes at most a tenth of the notes of a batch, keeps every note at its place, never moves a note to the other hand,
and never writes a note at a time where its hand plays nothing. Those limits are correct for the rules of simplicity,
but a sheet like 99 Red Balloons needs a new left-hand companion and a new right hand. That is a different kind of AI
run, with a different prompt for each level.

The research already studied this kind of work. Research Phase 11 (folder
`/home/david/Documents/projects/music/poc-aitu-research`, `experiments/E11-difficulty-enrichment/README.md`) built a
five-level ladder (level 5 was Ballade No. 4), and the user's reviews of it gave three rules that this plan keeps:

- Difficulty is mostly **hand motion**, not the number of notes: a hand that stays in one position, or that repeats
  one shape, plays many notes easily.
- The **melody comes first**: the top note of the right hand is kept at its time, also when a simpler hand position
  would drop it.
- A simple right-hand line is kept whole; dropping a note of it needs a reason.

The research also graded the 32 transcriptions of the library with its difficulty model, and 99 Luftballons was the
hardest (grade 8.8 of 10). This is why it is the test song of this plan.

The research worked with compases (its format F1-bars). The app has no compases since implementation 03, so the
level runs must place their patterns on the time of the recording (section 5.3).

# 3. Objective

At the end of this plan:

1. My projects and My Library have three pills: **Folders**, **All** (the list of today) and **Filter**.
2. In **Folders**, the user creates folders, folders inside folders, and parent folders on top of existing folders,
   and puts a song or a project in one folder or in several. The list opens and closes folders as the Finder list view
   does, with the items of a folder indented under it.
3. In **Filter**, the user filters by artist and by each primary key and its secondary keys.
4. The user adds and changes the metadata of a song or a project with the **info button**, on the sheet page and on
   the song page of My Library.
5. A **gallery of patterns** from Chopin (Phase 2), with a tab for the right hand and a tab for the left hand, a name
   and a one-line explanation for each pattern, and pills to filter by level, approved by the user.
6. One prompt per level (easy, medium, hard), written from the approved gallery and approved by the user on passages
   of 99 Red Balloons.
7. **Enhance with AI** offers the levels: on a selected range (both hands, the right hand or the left hand) and on the
   whole sheet (the whole sheet, the right hand only, the left hand only).
8. 99 Red Balloons has an easy, a medium and a hard version that the user approved in the browser.
9. A comparison of other AI models for the level runs (OpenAI's GPT-6 Luna, GPT-6.1 Terra and GPT-6.1 Sol) with
   Sonnet 5.5, on quality (judged by Opus 5.5), cost and time per song, in an HTML report (Phase 5).

Not in this plan: the super hard level (the code keeps the list of levels open so that it can be added later); a
piano sound that plays the sheet (playback stays the recording, see section 9); folders in the public library.

# 4. Design: folders, the pills and the metadata (Phase 1)

## 4.1 What exists today

The code study of this plan found the following, so that Phase 1 starts from facts (Phase 1 confirms them):

- **My projects** (`aitu-frontend/src/pages/ProjectsPage.tsx`) is a list of `ListRow` rows (not a table) loaded from
  `GET /projects?layer=vault`. It has no search, no filter and no sort. Each row has a `⋯` menu (Open, Duplicate,
  Export, Rename, Play, Open the song, Delete).
- **My Library** (`aitu-frontend/src/pages/library/SongsPage.tsx`) is a `DataTable` (Title, Artist, Versions,
  Changed) loaded from `GET /library/songs`, with sortable columns, a text filter and row checkboxes ("Make a
  playlist of N").
- **Ids**: a project id is a uuid (`String(36)`); a song id is an integer.
- **The public library's metadata** is in `tag_categories` (fixed: `films`, `video_games`, `tv_shows`, `adverts`;
  `TAG_CATEGORIES` in `db/models.py`), `tag_values` (a value inside a category, such as "Shrek", added by request) and
  `song_tags`. The screen labels are in `pages/public/shared.ts` (`tagCategoryLabel`), and the public songs page
  filters with a `FilterChip` grouped by category. The private songs have no metadata today, and **Add to my
  library** (`library/pull.py`) copies no tags.
- **Playlists** (`library/playlists.py`, `api/playlists.py`) are the nearest model of a group of songs, but they are
  ordered lists of versions, not a tree.
- The UI kit (`aitu-frontend/src/ui/`) has `Segmented`, `Pill`, `FilterChip`, `DataTable`, `ListRow`, `RowMenu`,
  `ConfirmDialog`. The public library uses `FilterChip` for its filters.
- **Migrations**: Alembic, in `aitu-backend/src/aitu_backend/db/migrations/versions/` (the last is `0007_inferred.py`),
  with `HEAD_REVISION` in `db/database.py`. The running backend reloads on any `src/` change and **migrates the real
  database at once** (`context/07-database.md`, Migrations section).

## 4.2 Folders

The user wants a folder to keep its identity when the tree changes: when a parent folder is created on top of an
existing folder, the songs of that folder must not need any change. This is why a folder is a row with its own id and
the id of its parent folder, and a song points at the folder id, never at a path. The path of a folder is computed
from the parent ids when the page draws the tree, so moving a folder or creating a parent folder changes one row.

- **Table `folders`**: `id` (integer), `owner_id`, `area` (`projects` for My projects, `library` for My Library: two
  independent trees, as the brief asks), `parent_id` (null at the top, the id of the parent folder otherwise), `name`,
  `created_at`. Two folders with the same parent cannot have the same name.
- **Membership**, many to many (a song can be in several folders, as the brief asks): `folder_projects` (folder id,
  project id) for My projects and `folder_songs` (folder id, song id) for My Library. Two tables keep the foreign keys
  exact, because the two ids have different types. Deleting a project or a song deletes its memberships.
- **Operations**: create a folder (at the top or inside a folder); rename it; move it to another parent folder (the
  backend refuses a move into the folder itself or into one of its own children); create a parent folder on top of
  folders that are selected (one new folder, then those folders are moved into it); delete a folder.
- **Deleting a folder** deletes the folder and its child folders, never a song or a project: they stay in **All** and
  in their other folders. The confirmation says how many folders and items it touches.
- **Adding to a folder**: from the `⋯` menu of a row ("Folders…", a dialog with the tree and a checkbox per folder,
  so that one item can be in several folders), and by drag and drop of a row onto a folder in the **Folders** pill
  (this moves the row from the folder where the drag started; dropped from the top level, it adds the row). The study
  checks that the drag does not conflict with the row's own click.
- **Rights**: only the owner sees and changes his folders. The rights table (`tests/test_rights.py`) gets the new
  routes.
- **A project that leaves My projects** (Save to library moves its bundle to My Library with the same ids) loses its
  project folders, because the two trees are independent. The study checks this path and the Edit path (a vault copy
  `based_on` a library version), and writes what it decided in the report.

## 4.3 The pills

- The top of both pages gets three pills: **Folders**, **All**, **Filter**. **All** is the list of today, unchanged.
  The pill chosen is kept in the address (`?view=folders`) and in the browser, so that a reload and the back button
  keep it. The first visit opens **All**.
- **Folders** draws the tree: the folders of the top level first (sorted by name), each with a disclosure triangle;
  an open folder shows its child folders and its items under it, indented one step per level; then the items that are
  in no folder. The open folders are kept in the browser. A **New folder** button sits next to the pills; inside a
  folder's `⋯` menu, **New folder inside**, **Rename**, **Move to…**, **New parent folder**, **Delete**. On My
  Library, the rows keep their columns (Title, Artist, Versions, Changed): only the title cell is indented.
- **Filter** shows the list of **All** with dropdowns above it (`FilterChip`, as the public library): **Artist**, then
  one dropdown per primary key that the user's items use (for example **Film**), whose options are its secondary keys
  with their counts. Choices combine (an artist and a film). The filter is kept in the address. On My projects, the
  artist of a project comes from its link to My Library or from the sheet's titles; the study checks where each
  project has one and writes it in the report.
- Minimal UI (`context/09-coding-conventions.md` and the minimal UI rules of 03): no long texts, the words of the
  brief.

## 4.4 The metadata

The user wants the same primary keys as the public library, with free secondary keys of his own. The public
`tag_values` cannot hold them directly, because a value added there would be shown to every user of the public
library. This is why the private secondary keys need their own rows.

- **Primary keys**: the fixed list of the public library (`tag_categories`: Film, TV show, Video game, Advert). The
  user does not create new primary keys in this plan.
- **Secondary keys**: a new table `private_tag_values` (`owner_id`, `category_id`, `value`), unique per owner and
  category. The secondary-key field suggests both the user's own values and the public values of that primary key
  (so "The Lord of the Rings" is typed once and reused).
- **Links**: `project_tags` (project id, private tag value id) and `private_song_tags` (song id, private tag value
  id). A song or a project can have several metadata rows (for example a Film and a TV show).
- **Add to my library** copies the public song's tags as private metadata (a small change in `library/pull.py`), so a
  song taken from the public library arrives with its film. The study confirms that this does not touch the public
  rows.
- **The info button**:
  - On the sheet page (`FramesSheetPage.tsx`), in the header next to the title and the AI mark. It is about the song,
    not a tool of the sheet, so it is not part of `sheetButtons` and not in the floating toolbox. `SheetStep` does not
    know the project id today, so it is passed down from `SheetTab.tsx` (which has `projectId` and `library`).
  - On the song page of My Library (`pages/library/SongPage.tsx`), in the header next to Play and the song actions.
  - It opens one dialog, the same component in both places: the title and the artist (read only here: they keep their
    own dialogs), the **metadata** (rows of primary key and secondary key, add and remove; the fields of
    `pages/requests/SongFieldsForm.tsx` are the model), and the **folders** (the checkbox tree of section 4.2).
  - On a sheet that is read only for the user (a version of the public library), the dialog shows the metadata and
    does not allow changes. On the sheet of a My Library version, the dialog changes the metadata of the My Library
    song. On the sheet of a project of My projects (also an edit copy of a library version, such as the 99 Red Balloons
    project `c0e39afe`), it changes the project's metadata. The study confirms these three cases and writes them in
    the report.

## 4.5 The database revision

- One revision, `0008_folders_and_metadata.py`, with the five tables; `HEAD_REVISION = "0008"`.
- Before the revision file goes into `src/`: check the full process list (`docker ps` without `head`, `pgrep -fa
  uvicorn`), run `make db-backup`, then add the file. The running backend migrates the real database as soon as the
  file is in `src/`.
- After the merge of Phase 1, a branch made before it refuses the database (the code knows only revision 0007). The
  later phases of this plan therefore branch from `master` after Phase 1 is merged.

# 5. Design: the whole song simplification by levels (Phases 2 to 4)

## 5.1 What the levels are

The brief describes the levels in detail. The prompts of Phase 3 are written from the brief and from the approved
gallery; this section only fixes the main lines, in the brief's words, so that every phase uses the same definition.

The user's principle is that difficulty is a matter of hand movement, of keeping patterns, and of how many notes each
hand plays. Corcheas are not hard when they always follow one pattern: a pianist who knows the chord knows which notes
to play. The easy and medium levels must therefore keep one pattern through the song.

| Level | Right hand | Left hand (left-hand companion) |
|---|---|---|
| **Easy** | The main melody in single notes, no chords. Every note of the melody is kept; a short one may be simplified, never dropped. Accompaniment chords that the transcription put in the right hand move to the left hand, or are dropped when the left hand already plays chords | Simple chords: triads such as Fa-La-Do, major or minor (Fa-Lab-Do), symmetric. A low note and then the chord is allowed (Fa2, then Fa3-La3-Do4). Chords may move in steps when the melody climbs or falls. No hard chords such as Do-Mi-Sol-Sib |
| **Medium** | Single notes in fast passages (corcheas, semicorcheas). On negras, blancas and redondas, two notes (Do3-La3, Do3-Mi3, Do3-Fa3: no octavas, because the right hand must stay fluent); three notes only to land on a long note | As easy, plus rhythms and patterns as in Chopin's Waltzes: a low note then two chords; the same chord repeated; the same chord with one note changing as time passes; octavas in the bass; a broken chord in corcheas up and down (La4, Do5, Mi5, Do5, La4) after a low note. **One pattern kept through most of the song**: the agent identifies what kind of left hand the sheet has and finds its simple equivalent |
| **Hard** | The melody with small pieces of chords that add to it (Ballade No. 4) | The medium patterns with movement: the second chord moves (La4-Do5-Mi5, then Do5-Mi5-La5); irregular lines in corcheas that belong to no well-known chord (Si2-Fa3-Lab3-Re4-Lab3-Fa3). Once the hand is in a position, it does not make big jumps. Symmetric up and down figures (Ballade No. 1, page 12, `images/chopin_passages/ballade1-ex1.png`) |
| **Super hard** | Later, not in this plan. Typical hard classical pieces: fast runs up and down in the left hand with big jumps while the right hand also jumps (the hard parts of Ballade No. 4) | |

The right hand, from the user's reviews of the gallery (2026-10-29 and 30):

- A right hand that **stays in one position** is easy, also with chords; fast notes that the hand plays without
  moving are cheap for an experienced pianist.
- **Medium**: fast, but with a shape that repeats (also going up and down); small usual chords of two or three notes,
  now and then a usual chord of four; a few alterations (one note of the chord changed). Slow chords, even of four or
  five notes with a jump, are medium when they are the usual chords of the key.
- **Hard**: chords that move up and down in one run; fast notes without a repeated shape; many alterations or
  ornaments. A fast **scale** or **usual arpeggio** that keeps its pattern, with the alterations of its key only, is
  hard at most (the scale of Ballade No. 1, bars 255-256).
- **Super hard** needs all of these at once: fast notes, a hand that must move, and shapes that are irregular (no
  scale, no usual chord, many alterations) or full chords that move fast. Slow chords (negras, blancas) are never
  super hard.
- **The range is never the reason** for a level: a fast scale of the key over many octavas, without any variation,
  is easy for the hand (one variation, as at the end of Ballade No. 1, makes it hard). What makes a fast run super
  hard is, for example, **chords inside it whose spacing changes from one chord to the next** (a fifth, then a third,
  then a second), so the hand cannot keep one shape while it moves (the cadenza of Nocturne Op. 32 No. 1, bars
  60-61; the user, 2026-10-30).
- **Jumps of changing size** in a fast line are hard: a line that moves by jumps of different sizes (never one tone
  or one semitone at a time), with alterations, cannot follow a scale or a chord (Ballade No. 1, bars 130-131).
- **A pattern that starts and then breaks** is super hard when it is fast: for example a frame of an octava with notes
  inside it, then a frame of another distance (Do4-Do5, then Mi4 natural to Reb5), with naturals, sharps and flats
  and no clear pattern, so the hand cannot keep one opening (Ballade No. 1, bars 150-152; the user, 2026-10-30).
- **Two voices in one hand** are super hard when the left hand is busy at the same time: a melody on top (stems up,
  fingers 4 and 5, held and sung) over an inner line of semicorcheas (stems down, the thumb and fingers 1 to 3) that
  fills the time between two melody notes so the melody sounds continuous. Its forms: the inner line walking between
  the notes of the chord; **chords or octavas on the beats with single notes between them** that keep the pulse while
  the melody waits (accompaniment notes, not a new voice); **thirds going down and up** under the melody, now and then
  with a third note (Ballade No. 4, bars 58-66, page 44; the user, 2026-10-30).

Rules for every level, from the brief and from the earlier decisions:

- **Decoration notes** only when it is very clear that the note is an ornament (the rule of implementation 04: one
  or two fusas or shorter before a main note). Otherwise a note gets its own figure, or it is an artifact.
- **Artifacts** of the transcription may go: for example a very high chord far above the melody (the 8va chord of
  `99-red-ballons-issue.png`), which only forces the left hand to cover for the right hand. In that case the right hand
  takes over notes that help the left hand, so that both hands become simple.
- The **melody is never lost**: the research rule "melody first" holds at every level.
- The harmony of the recording is kept: the left-hand companion changes the way the chord is played, not the chord.

## 5.2 Why a new run kind

Today's runs cannot write a level, because each one has limits that a level must break:

| Run (today) | Limit that a level must break |
|---|---|
| **Write it all again** (the whole run) | Changes at most a tenth of the notes of a window; notes keep their frame |
| **Simplify** (left, right, both) | The same limits; hands do not move; the answer is change lines only |
| **A stretch** with the user's words | One window; the check refuses notes at frames where the hand did not play |

A level rewrites the notes of a hand: it adds notes at new times (a bass note then a chord), drops many notes (the
octavas the recording does not have), and moves notes from one hand to the other. The new run (called here a **level
run**) therefore has its own prompt per level, its own answer format, and its own check. It still uses the parts of
implementation 04 that work: batches that see the earlier batches (the auto-regressive Simplify), the earlier passage
most like this one (`like_before`), declared changes, the check with feedback, and storing through
`edits.change_notes` with one step of undo.

## 5.3 The time of the new notes

The sheet has no compases, so a pattern cannot be written as "beat 1, beat 2". A new note of a pattern needs a time
that matches the recording, or the cursor and the lit notes will not match what the user hears. The proposal, which
the Phase 3 study measures on 99 Red Balloons before it is fixed:

- A new note may start only on the **grid of the song**: the onsets of the original notes (both hands), and the
  divisions of the reference figure (`quarterMs`, 600 ms in 99 Red Balloons) placed from the pulse of the algorithm.
- The study measures how stable that grid is in 99 Red Balloons (a machine played it, so the tempo should be steady)
  and in one song played by a human, and writes the decision in the report.

## 5.4 How a level run works

The user asked that the left hand keep one pattern through the song. A run that decides the pattern batch by batch
would change it often. This is why the run has two steps:

1. **The plan of the song** (one request): the AI receives a short summary of the whole song (the harmony of each
   passage as the app computes it from the notes, the passages that repeat as `like_before` finds them, the measures of
   section 5.6) and answers with the sections of the song and, for each section, the pattern of each hand, named as in
   the gallery of patterns (for example "the chorus: a low note then a chord, in negras"). It chooses only among the
   patterns the user selected in the catalog or named in the words, and follows the places the user gave with frame
   numbers (section 5.10).
2. **The batches**, one after the other, as Simplify: each batch receives the plan, the batches before it as they were
   written, the earlier passage most like it (a chorus is written the same way each time), and its own notes. It
   answers with the notes of the hand or hands it rewrites (in the F1 frames text), and comment lines that declare the
   pattern used, the melody notes shortened, and the notes dropped as artifacts, each with its reason.

**One hand only** (the right hand only, the left hand only, or a range with one hand): the other hand stays exactly as
it is, as implementation 04 decided for a stretch of one hand. The AI sees it and cannot change it. Accompaniment
chords of the right hand that the easy level would move to a fixed left hand are dropped instead, as the brief allows.

## 5.5 The check of a level run

The check is code, with no AI call. An answer that fails goes back with feedback, as today. The proposal, which Phase
3 measures on the test passages:

- **Melody**: every note of the right hand's top line is still there at its time (or the same name an octave lower,
  where an octava doubled it), unless the answer declares it an artifact and it is far from the melody around it (more
  than an octave above, alone). A shortened melody note keeps its onset.
- **Harmony**: the lowest left-hand note at each change of harmony keeps its name (the research's `check_up` did this
  per compás; here per change of harmony on the grid).
- **Playable at the level**: the number of notes per column and hand, and the span of one hand, within the limits of
  the level (for example easy: one note in the right hand, at most three in the left; medium: two in the right hand on
  short figures, three on long ones; no right-hand octavas below hard). Phase 3 fixes the numbers from the gallery.
- **Hand motion**: the moves of each hand per second (section 5.6) are not above the original, and a lower level does
  not move more than a higher one.
- **Pattern**: the declared pattern is one the level allows, and the notes of the passage follow it.
- **Time**: every new note starts on the grid of section 5.3.

## 5.6 The measures

The research's hand tracker (`poc-aitu-research/src/aitu_research/difficulty/hands.py`: an open hand of one octave
placed over the notes, which moves only when a note is out of reach; moves inside a repeated shape count less) and
its `measures` (notes per second, hand positions, jumps, chords) say how hard a passage is to play. They were written
per compás. Phase 3 ports them to the app's time (per second and per reference figure), so that:

- the gallery of each level shows numbers next to the sheet, and the user sees that easy moves less than medium;
- the check of section 5.5 can use them;
- the plan of the song (section 5.4) receives them.

## 5.7 The Enhance with AI dialog

Today's `EnhanceDialog.tsx` has two tabs: **A stretch** (Both, Right, Left, the user's words) and **The whole song**
(Simplify the left hand, the right hand, both hands; Write it all again). The levels are added to both, as the brief
asks, with the brief's words:

- **With a range selected**: Both, Right, Left (as today), and a level (Easy, Medium, Hard) in place of, or together
  with, the user's words. The study decides with the user whether the words stay possible with a level.
- **With nothing selected**: the whole sheet, the right hand only, the left hand only, and a level (Easy, Medium,
  Hard), next to today's Simplify and Write it all again.
- The cost estimate shows before the run, as today. The page says "AI", never the model's name.
- The **catalog** of section 5.10 is part of the dialog: first the left-hand patterns, then the right-hand patterns,
  selected by the user.

## 5.8 Where a level version is stored

The brief does not say whether an easy version replaces the sheet or is kept beside it. The proposal of this plan,
which Phase 4 confirms with the user before it builds it:

- **A level of the whole sheet** writes a **new project** in My projects, a copy of the song named with the level (for
  example "99 Red Balloons · Easy"), and leaves the original sheet as it is. The reason is that each level must
  be written from the original transcription, not from another level, and the user will want to compare the levels.
  The public library already has versions named Easy, Medium and Hard (`song_versions`), so a level copy can later be
  saved to My Library as a version with that name.
- **A level of a range** changes the sheet in place, with one step of undo, as a stretch does today.
- **The level copy has its own link, not `based_on`** (the user, 2026-10-30; section 10, Phase 4). A duplicate of an
  edit copy keeps `based_on`, so it would be a second edit copy of the version, and **Edit** on that version could
  open the level copy instead of the user's own copy. The level copy therefore points at its original with
  `projects.level_of` (revision `0010`), and `based_on` stays empty.
- **The level copy shares the song's metadata** (the user, 2026-10-29; section 10, Phase 1, point 10). The metadata
  and the folders of My Library belong to the song, never to one version, so "99 Red Balloons · Easy" must show and
  change the same rows as the original. A level copy of an edit copy gets this for free if it is made with
  `POST /projects/{id}/duplicate`: the duplicate keeps `based_on`, so it is an edit copy of the same version. A level
  copy of a project with no song has no song to share, so Phase 4 links it to the original project (for example a
  column that names the project whose metadata it uses) and makes `metadata.tags_of_projects` and
  `metadata.set_project_tags` follow that link, as they follow `based_on` today.

## 5.9 The AI model and the cost

The runs of today use Sonnet 5.5. A level run writes whole hands, so it costs more than Simplify (a tenth of a dollar
per hand on 7 Years) and is closer to a whole run (about $1.80 for 99 Red Balloons with prompt 5, 32 requests). These
are estimates. Phase 3 measures the cost of each level on the test passages and, if Sonnet 5.5 fails the level
prompts, tries Opus 5.5 on one passage (the research ladder used Opus). Every test that calls the AI is announced to
the user with its estimated cost and starts only after the user's ok.

## 5.10 The catalog of patterns and the frame numbers (the user, 2026-10-29)

The plan first gave the AI the names of the gallery, one part of the prompt per level. In the review of the gallery
the user asked for more control over which patterns a run uses, and for a way to say where each one goes. This
section records the decisions; they change sections 5.4, 5.7 and Phases 3 and 4, and add Phase 2b.

1. **Every pattern in the app's notation.** Each pattern of the gallery is written in F1 frames text and drawn by the
   app's engine: the drawn ones from their templates, the Chopin ones from the kern of the first edition through the
   app's own path (`propose_frames`, `f1.write`, `render_frames`). Done in Phase 2: `gallery/04-3-phase-2/transcribed/`
   and `drawn/`, listed in `patterns.json`.
2. **Numbers.** The patterns are numbered from 1 inside each hand and level ("left hand, medium 2"). A number never
   changes once the user has approved the gallery: a new pattern takes the next number of its level.
3. **The catalog in Enhance with AI.** The dialog shows the gallery as a catalog, with the pills Easy, Medium, Hard
   and Super hard and the numbers. The user selects several patterns: first for the left hand, then for the right
   hand. **Only the F1 text of the selected patterns goes into the prompt**, not the whole gallery, so that the prompt
   stays short and the AI uses what the user chose.
4. **References in the words.** The user may also write "medium 2", "hard 3" in the words of the dialog, for example
   "at the start apply medium 2; at frame 112 use hard 3". The code finds these references and adds the F1 text of
   those patterns, also when they are not selected; the frame numbers tell the AI where each one applies.
5. **A range in another style.** With a range selected (both hands or one), the user chooses Enhance with AI and one
   or more patterns of the catalog, and the AI writes that passage in that style.
6. **Frame numbers on the sheet.** The sheet shows a frame number from time to time (at the start of each line and
   at regular places, as a score shows bar numbers), so that the user can refer to a place.
7. **The range toolbox** shows the first and the last frame number of the selected range.

Open points, for the phase that builds each part: whether a run with no pattern selected uses the patterns of its
level (and which); whether the prompt gets both hands of a pattern's text (the other hand shows what the pattern
accompanies) or only its own hand; how often the sheet shows a frame number.

# 6. Binding rules

From implementations 03 and 04 ([`03-context.md`](../03-apply-poc-research/03-context.md) section 2,
[`04-context.md`](04-context.md) section 2) and the project's standing rules. All are kept. The level run changes three
of them **on purpose and only for the level run**, as section 5.2 explains.

| Rule | In this plan |
|---|---|
| No compases, tempo, puntillos or silencios; the figure from the note's own length | kept: the patterns use the grid of the song (section 5.3) |
| The decoration-note rule of 04 | kept at every level |
| Hands: one numeric truth in `notes.pmn` | kept: the notes a level adds, drops or moves go there |
| A change of notes uses `edits.change_notes` and stores one step of undo | kept |
| An AI change of notes is declared in comment lines and checked by code | kept, with the new check of section 5.5 |
| After every AI change of notes, the notation is laid again on the new notes by the app's rules (figures, spelling, decoration notes, clefs and 8va, beam groups of new or moved notes), keeping the AI's and the user's decisions where their note is | added in Phase 4 (the user, 2026-10-30); the steps are listed in `part_sheet/edits.py` |
| Simplify and a whole run change at most a tenth of a window; notes keep their frame and hand | **not for a level run** (section 5.2); still true for Simplify and Write it all again |
| A run of one hand leaves the other hand exactly as it is | kept |
| The page says "AI", never the model's name; the enhanced mark is never lost | kept |
| A new sheet button goes into `sheetButtons` once | kept; the info button is not a sheet tool (section 4.4) |
| Minimal UI | kept |
| Credits: every test with the AI starts small and asks the user first | kept |
| Browser scripts work on temporary copies, never on a real library piece | kept: folders and metadata of tests are made on copies and deleted |
| A backend `.py` edit reloads uvicorn and stops a running AI job: check the logs first | kept |
| No `src/` edits while a browser check runs | kept |
| The running backend migrates the real database at once: check the processes and run `make db-backup` first | kept (Phase 1) |
| Every drawing is checked zoomed in and against the data before the user sees it | kept (galleries of Phases 2 to 4) |
| Every visible change is checked by the user in the browser at `http://ubuntu:5173` | kept |
| Pytest runs on the CPU when another project holds the GPU | kept |

# 7. Method

## 7.1 Documents

In this folder: `04-3-prompt.md` (the brief), this plan, `04-3-checklist.md` (the status lookup, written at the start
of Phase 1), one report per phase (`04-3-implementation-phase-N.md`), galleries in `gallery/04-3-phase-N/`,
screenshots in `screenshots/04-3-phase-N/`, the Chopin snapshots in `images/chopin_passages/`. The folder's
[`README.md`](README.md) lists them.

## 7.2 Every phase

1. **Study first**: read the code and the data the phase changes; write what exists in the report.
2. **Adapt the plan** from what the study found; section 10 says what changed and why.
3. **Ask the user** only for product choices that the code and the data cannot settle (DECISIONS of the walkthrough).
4. **Build small, then larger**: a few passages, then 99 Red Balloons; for Phase 1, a temporary user's data, then the
   user's pages.
5. **Show the result**: the app at `http://ubuntu:5173`; for a drawing, a gallery served at `http://ubuntu:8099`.
6. **Keep the checks green**: `pytest` in the container (on the CPU when another project holds the GPU), `tsc`,
   `lint`, `vite build`, the browser checks of `context/04-local-development.md` (one at a time, not during pytest),
   `scripts/docs/check-links.py`.
7. **Update the documentation** that the phase makes stale.
8. **Report**: the phase report, then the walkthrough as section 1.2 says.

## 7.3 Branch

Each phase on its own branch `feat/04-3-phase-N`, made from `master` (the names `feat/04-phase-N` are taken by the
first part of implementation 04). After the user's ok, merge into `master` locally and push `master`. No pull requests.
Phases 3 and 4 branch after Phase 1 is merged (section 4.5).

## 7.4 Phase 2 in parallel with Phase 1

The user decided on 2026-10-29 to run Phase 2 in a second session while Phase 1 runs, because the gallery needs
nothing from Phase 1. Two sessions in one folder would change each other's branch, so the Phase 2 session follows
these rules:

1. **Its own folder.** The main checkout (`/home/david/Documents/projects/music/aimpromptu`) belongs to Phase 1 (branch
   `feat/04-3-phase-1`). Phase 2 never runs `git checkout` or `git switch` there. It works in a git worktree (a second
   checkout of the same repository):
   `git -C /home/david/Documents/projects/music/aimpromptu worktree add -b feat/04-3-phase-2 /home/david/Documents/projects/music/aimpromptu-04-3-phase-2 master`.
2. **The documents of this plan.** When the plan was written, `04-3-prompt.md`, this plan and the images of
   `images/` (`99-red-ballons-issue.png`, `whole-song-simplification.png`, `chopin_passages/ballade1-ex1.png`) were not
   committed. Phase 2 copies them from the main checkout into its worktree and makes them its first commit. Phase 1
   commits the same files; identical files merge without a conflict.
3. **Shared files.** Phase 2 does not write `04-3-checklist.md` (Phase 1 writes it), and writes its status in its
   report and in its own paragraph of section 10. Whichever phase merges second resolves the small conflicts in
   section 10, the checklist and the folder's `README.md`.
4. **The app's engine.** The backend container mounts only the main checkout (`/work/aimpromptu`). To draw the easy
   patterns with the engine (task 2.5), Phase 2 sends its script to the container on standard input
   (`docker exec -i aimpromptu-backend-1 python - < script.py`) and writes the drawings to `/home/app/04-3-phase-2/`
   (on the host: `/mnt/ssd2/aimpromptu/home/04-3-phase-2/`). It then copies them into its worktree. It never writes
   into the main checkout, and it never edits `src/`.
5. **Serving the gallery.** Port 8099 may be in use by Phase 1. Phase 2 checks that the port is free and uses 8098 if it
   is not.
6. **Merging.** As every phase: after the user's ok, merge `feat/04-3-phase-2` into `master` and push, then remove the
   worktree (`git worktree remove`). Phase 2b, then Phase 3, start after both Phase 1 and Phase 2 are merged.

# 8. Phases

The phases run in order, except Phase 2: it does not touch `src/` and needs no part of Phase 1, so it runs in a
second session while Phase 1 runs (the user's decision, section 7.4). Phases 2b, 3 and 4 need Phase 1 merged and
Phase 2 approved and merged.

## Phase 1: Folders, the pills and the metadata

The **Basic Changes** of the brief (section 4). Backend, database and frontend; no AI call.

Start prompt:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-context.md.
> Start Phase 1.

1. Write `04-3-checklist.md` (one line per task of this plan, in the form of [`04-checklist.md`](04-checklist.md)) and
   add the new files to the folder's `README.md`.
2. Study: confirm section 4.1; the Save to library and Edit paths for folders (section 4.2); where a project of My
   projects has an artist (section 4.3); the three cases of the info button (section 4.4).
3. The revision `0008` and the models (sections 4.2, 4.4, 4.5), after the process check and `make db-backup`.
4. The routes: folders (create, rename, move with the cycle check, new parent folder, delete), membership (set the
   folders of an item), private metadata (list, add, remove, the suggestions), the filters' options; the rows of
   `GET /projects` and `GET /library/songs` carry their folder ids and metadata. Tests, also of the rights table.
5. **Add to my library** copies the public tags as private metadata (section 4.4).
6. The pills on both pages; **Folders** (the tree, open and close, indentation, New folder, the folder menu, drag and
   drop, the "Folders…" dialog); **Filter** (Artist and the primary keys).
7. The info button and its dialog on the sheet page and on the song page of My Library.
8. Checks: a new browser check `check:folders` on temporary data (create, nest, add a parent folder, move a song,
   filter, the info dialog; everything deleted at the end), `check:projects`, `check:library`, `check:frames-page`,
   the screenshots of both pages in `screenshots/04-3-phase-1/`. The documentation: `context/07-database.md`,
   `documentation/services/backend/paths-and-data.md`, `documentation/services/backend/endpoints.md`,
   `context/frontend/projects.md`, `context/music-library/private-library.md`,
   `documentation/services/frontend/components.md`.
9. The user checks both pages and the info button in the browser (HUMAN INTERVENTION of the walkthrough).

## Phase 2: The gallery of patterns

The first phase of the **Whole Song simplification**. It needs the user's action twice: to copy the Chopin folder to
Ubuntu, and to approve the gallery. No `src/` change, no AI call.

Start prompt:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-3-implementation-phase-1.md.
> Start Phase 2.

Start prompt when Phase 2 runs in parallel with Phase 1 (section 7.4; the files are read from the main checkout,
because the worktree does not exist yet):

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-context.md.
> Start Phase 2 in parallel with Phase 1, following section 7.4.

1. **The Chopin folder**. The user's PDFs are on the Mac (`/Volumes/DevSSD/Documents/projects/music/chopin`), which
   the agent on Ubuntu cannot read. The user copies them (asked on 2026-10-29, while this plan was written) to
   **`/home/david/Documents/projects/music/chopin`**, a folder outside this repo. It is never copied into the repo and
   never committed: only the cropped snapshots go into `images/chopin_passages/`. **Done on 2026-10-29**: the folder
   holds 17 PDFs (189 MB), among them `ballades.pdf` (57 pages), `waltzes.pdf`, `nocturnes.pdf`, `mazurkas.pdf`,
   `preludes.pdf`. The agent only checks that the folder is still there. If it is not, the walkthrough asks the user
   (HUMAN INTERVENTION) to run the same command again on the Mac:
   `cd /Volumes/DevSSD/Documents/projects/music && zip -r -q chopin.zip chopin -x "*.DS_Store" && scp chopin.zip ubuntu:/home/david/Documents/projects/music/ && ssh ubuntu 'cd /home/david/Documents/projects/music && unzip -q chopin.zip && rm chopin.zip && ls chopin' && rm chopin.zip`.
2. **Sources**. Besides the PDFs, the research has the notes of the same works, which help to find patterns by rule
   and give the notes that the prompts of Phase 3 can quote: the kern files of the first editions
   (`poc-aitu-research/data/raw/kern/humdrum-chopin-first-editions/kern/`: `023` Ballade No. 1, `038` No. 2, `047`
   No. 3, `052` No. 4, the Waltzes `018`, `034`, `042`, `064`, `069`, `070`, the Nocturnes), the research's pattern
   library (`experiments/E11-difficulty-enrichment/ladder/patterns.md`) and its level texts
   (`src/aitu_research/difficulty/ladder.py`: `LEVELS`, `MOTION`).
3. **The passages the user named**: Ballade No. 1, page 10 (simple in both hands: an example of medium); Ballade No.
   1, page 12 (`images/chopin_passages/ballade1-ex1.png`: an octava, then a chord progression up and down that keeps
   the same notes: an example of hard); Ballade No. 4, pages 41 to 56 (several left-hand passages); the Waltzes (the
   user likes their variety of left hands). Other pieces are welcome.
4. **What to leave out**, as the user asked: left hands with many notes that run up and down like scales. Simple
   passages are preferred, also when they have jumps, if they are easy to play at their level.
5. **Easy patterns**: Chopin seldom writes an easy left hand. Where the PDFs have no example, the easy patterns of the
   brief (a held triad; Fa2 then Fa3-La3-Do4) are drawn with the app's engine from a few written notes and marked
   "from the brief, drawn by the app". After the user's review 1 (2026-10-29): also ten drawn variations at each of
   easy, medium and hard (section 10).
6. **Snapshots**: `pdftoppm` (installed) renders a page; a Python crop keeps the passage; files in
   `images/chopin_passages/` named `<piece>-<hand>-<n>.png` (for example `waltz-64-2-left-1.png`). Each one is
   checked zoomed in.
7. **The gallery** `gallery/04-3-phase-2/index.html`: a tab **Right hand** and a tab **Left hand**; pills to filter by
   level (All, Easy, Medium, Hard, and Super hard for the few passages that show where hard ends). Each pattern has a
   short stable name, one line on what the pattern is and why it has its level (the pattern it keeps, the symmetry,
   how much the hand moves), the source (piece, page, compases of the edition), and the snapshot. The same list is
   also written to `gallery/04-3-phase-2/patterns.json`, so that Phase 3 uses exactly the same names (one pattern,
   one name).
8. **The user's review** (HUMAN INTERVENTION): the gallery served at `http://ubuntu:8099/...`. The user may rename
   patterns, change their level, ask for more. The agent changes the gallery until the user approves it; the
   approved names and levels go into section 10.
9. **Every pattern in the app's notation, and the numbers** (the user's review 2, section 5.10 points 1 and 2): the
   Chopin passages transcribed from the kern into F1 frames text and drawn by the app, beside their snapshots; the
   numbers inside each hand and level, on the page and in `patterns.json`.

## Phase 2b: Frame numbers on the sheet and in the range toolbox

Section 5.10 points 6 and 7. Frontend (and the engine, if the numbers are drawn in the SVG); no AI call. It comes
before Phase 3 so that the user can name places by frame number when reviewing the level prompts. Branch
`feat/04-3-phase-2b` from `master` after Phase 1 and Phase 2 are merged.

Start prompt:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-3-implementation-phase-2.md.
> Start Phase 2b.

1. Study: how the engine draws a line (`engrave/frames.py`: `_draw_system`, the columns and their frames), how the
   page lays the SVG and the cursor (`FramesSheetView.tsx`), and the range toolbox of a selection.
2. The frame number on the sheet: at the start of each line and at regular places (the study proposes how often, so
   that the numbers help without filling the sheet), small and grey, as bar numbers; also in the zoom and the print
   of the page.
3. The range toolbox: the first and the last frame number of the selected range.
4. Checks: `check:frames-page` with the numbers, the screenshots in `screenshots/04-3-phase-2b/`; the user checks the
   sheet page in the browser.

## Phase 3: The level prompts, tested on 99 Red Balloons

The prompts for easy, medium and hard, written from the approved gallery and tested in memory (scratch scripts with
`ClaudeComplete`, no change in the app's data). Backend code for the measures and the check, no UI.

Start prompt:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md, @context/implementations/04-app-enhancements/04-3-implementation-phase-2.md
> and @context/implementations/04-app-enhancements/04-3-implementation-phase-2b.md. Start Phase 3.

1. **Study of 99 Red Balloons**. The project of the brief is `c0e39afe-3122-47fb-aada-54952b014783`, which is the
   user's edit copy in the Personal Vault of the My Library version `b2db46eb-b4c7-4f70-b203-1fe02f4c847d`. Its sheet
   was written by the AI with prompt 5 ($1.80, 32 requests) and then edited by the user (stretches). The study finds
   the frames of the passages of `99-red-ballons-issue.png` and `whole-song-simplification.png`, picks two or three
   more passages (a verse, a chorus, a passage where the right hand plays nothing), and measures them (section 5.6).
2. **The measures** ported from the research's hand tracker to the app's time (section 5.6), with tests.
3. **The grid** of section 5.3, measured on 99 Red Balloons and on one song played by a human.
4. **The prompts**: a shared part (the task, the melody first, decoration notes, artifacts, the right hand that helps
   the left hand, the declared lines, the answer format) and one part per level (`easy.md`, `medium.md`, `hard.md`),
   with the pattern names of the gallery and short examples in the F1 frames text (from the kern of the gallery's
   passages or from the brief). The list of levels in the code stays open for super hard. A new `VERSION` for the new
   prompts. The patterns are not written into the prompt files: the prompt has a place for the F1 text of the patterns
   of a run (the ones selected or named, section 5.10), read from the catalog data, and for the user's places by
   frame number.
5. **The plan of the song** (section 5.4) and its prompt.
6. **The check** of section 5.5, with its numbers fixed from the gallery and the test passages; tests with recorded
   answers (no credits).
7. **Tests with the AI** (the user asked first, with the estimated cost): the test passages at each level, Sonnet 5.5
   first, and Opus 5.5 on one passage if Sonnet 5.5 fails (section 5.9). The cost of each level is measured.
8. **The gallery** `gallery/04-3-phase-3/`: for each passage, the original and the easy, medium and hard versions,
   drawn by the app's engine, with the measures and the patterns used; checked zoomed in; served.
9. **The user's review** (HUMAN INTERVENTION). The agent changes the prompts until the user approves the three levels
   on these passages.

## Phase 4: The levels in the app

The level run behind **Enhance with AI** (sections 5.4, 5.7, 5.8). Backend and frontend.

Start prompt:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-3-implementation-phase-3.md.
> Start Phase 4.

1. Study: `EnhanceDialog.tsx`, `job.start_simplify`, `write_simplify`, `edits.apply_simplify`, the copy of a project
   (`/projects/{id}/duplicate`). Confirm section 5.8 with the user before building it (DECISIONS of the walkthrough,
   if the study found a reason to change it).
2. The dialog: the levels on a range (Both, Right, Left) and on the whole sheet (the whole sheet, the right hand only,
   the left hand only), with the cost; the **catalog** (section 5.10 points 3 to 5): the patterns drawn by the app's
   engine from their F1 text, the pills, the numbers, the selection of the left hand and then of the right hand; the
   references in the words ("medium 2", "at frame 112 use hard 3") found by the code. The catalog data (`patterns.json`
   and the F1 texts) moves from the gallery folder into the backend's data.
3. The run: `start_level` and `write_level` (the plan of the song, then the batches that see the earlier batches),
   the check, the feedback, the stand-in tests.
4. Storing: a level of the whole sheet in a new project named with the level; a level of a range in place with one
   step of undo; the notes in `notes.pmn` through `edits.change_notes` (hands changed where notes moved) and the hands
   of the sheet written there, so the Notes tab shows the level (Phase 3 report section 16; a test asserts that every
   live note has the hand the sheet draws it in); the record of `sheet.f1` keeps the level (or the level of each
   hand), the prompt version, the cost and the declared lines.
5. Tests with the AI on a temporary copy of 99 Red Balloons (the user asked first, with the cost): a range at each
   level, then the whole sheet at easy, medium and hard. Gallery `gallery/04-3-phase-4/` (the whole song, original
   and each level, with the measures); checked zoomed in.
6. Checks: `check:enhance-dialog` with the levels (a stand-in answers the requests that would start the AI), the
   existing checks; the user checks the three versions in the browser.
7. The real runs on 99 Red Balloons (`c0e39afe`), after the user's ok and with the cost said first.

## Phase 5: Other AI models for the level runs (OpenAI), judged against Sonnet 5.5

Added by the user on 2026-10-30, after Phase 4 (section 10). The level runs use Sonnet 5.5 today: about $0.20 per
batch and about $2.25 to $2.70 for a whole song such as 99 Red Balloons, and 25 to 30 minutes, because the batches
run one after the other. Public benchmarks place OpenAI's newest models close to it at a much lower cost per task.
This phase measures whether that holds for our task, on passages of the songs of the library, and reports three
numbers per model: the quality of its answers (a score from 0 to 10 given by a judge), the cost, and the time, each
for the passage and extrapolated to a whole song. Nothing in the app changes in this phase: the runs are in memory
(scratch scripts, as Phase 3), and no song of the user is written.

Start prompt:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-3-implementation-phase-4.md.
> Start Phase 5.

**The models.** All with the largest reasoning effort the model offers ("max" as the user calls it):

| Name in this plan | Role | Notes |
|---|---|---|
| **Sonnet 5.5** (`claude-sonnet-5-5`, effort `high` as in the app) | the baseline: the model the app uses today | `sheet_llm.ClaudeComplete` |
| **GPT-6 Luna** (max) | the cheapest and least capable; the model for every test of the OpenAI code (caching, format, retries) | the user does not mind its cost |
| **GPT-6.1 Terra** (max) | the middle one | |
| **GPT-6.1 Sol** (max) | the most capable of the three | |
| **Opus 5.5** (`claude-opus-5-5`) | **the judge** only, never a candidate | the model of this plan's agents |

**Budget.** The user has about $7 of OpenAI credits (`OPENAI_API_KEY` in `.env`; never print it, never write it to a
file). This is a test to play with: a run of a few cents or a few dollars needs no question to the user. The
Anthropic side (Sonnet 5.5 for the same passages, Opus 5.5 as the judge) is allowed at the same small scale. Say the
measured costs in the walkthrough. Stop and ask only if a step would pass about $5 on the OpenAI side, because the
credits would run out.

1. **Prices and model ids** (first, before any code). From the internet (WebSearch, OpenAI's pricing and model
   pages): the exact API model ids of GPT-6 Luna, GPT-6.1 Terra and GPT-6.1 Sol; how their maximum reasoning effort is
   named in the API; and their prices per million tokens for input, **cached input** and output (reasoning tokens are
   billed as output). Also the rules of OpenAI's prompt caching: the smallest prompt it caches, that it caches the
   longest common **prefix**, how long a cache lives, and the `prompt_cache_key` parameter. Confirm the ids with
   `client.models.list()`. The prices of Sonnet 5.5 and Opus 5.5 from the `claude-api` skill. Write the table, with its
   sources and the date, into the report. Then compute, from these prices and the token counts of Phase 3 (the system
   prompt of a run is about 8,500 tokens; a batch sends 2,400 to 5,000 new tokens and receives 4,000 to 18,000 tokens,
   mostly reasoning), a first estimate of one whole song per model (99 Red Balloons: the plan, then 13 batches),
   compared with Sonnet 5.5's measured $2.25 to $2.70.
2. **The OpenAI client.** Add the `openai` SDK to the backend's dependencies (and install it in the running
   container). Write `OpenAIComplete` next to `ClaudeComplete` in `aitu_backend/sheet_llm.py`, with the same contract
   (`complete(system, messages) -> text`, `calls` with one `Call` per request: tokens in, cached tokens, tokens out,
   reasoning tokens, seconds, US dollars, model), so that `levels.write_level` runs with either client and nothing
   else changes. Use the Responses API with the maximum reasoning effort. **Caching is always on**: the system prompt
   is the first part of every request of a run and identical in all of them (it already is: `levels.system_prompt`),
   the stable parts of a batch prompt come before the parts that change, and every request of one run sends the same
   `prompt_cache_key` (for example the song and the level). Unit tests with a stand-in for the API (no request). The
   app does not use this client yet: choosing a model in the app is a later decision of the user.
3. **The cache test, with GPT-6 Luna only.** One passage: the plan request and three or four batches in a row, as a
   whole song runs them. Check in the usage of each answer that the first request has no cached tokens and the
   following ones have about the length of the system prompt cached (`cached_tokens`). If they do not, find why
   (order, length, key) and fix it before any other run. Every cost forecast of this phase assumes this caching:
   the first request at the full price, the following ones with the cached prefix at the cached price.
4. **The test set.** Passages of one batch each (16 to 24 s) from songs of the library: two of the four passages of
   99 Red Balloons of Phase 3 (the riff with the high chords, f783-f1042, and the passage after it, f1042-f1414), one
   passage of 7 Years, and one of a song played by a human (Halleluyah, Pinchivi), read only. Two kinds of case:
   - **a level**: easy, medium, and hard for the right hand with medium for the left hand (the level the user
     approved in Phase 3), with the patterns used when none is selected (Phase 4);
   - **a forced pattern**: the same passage with one pattern of the catalog chosen for each hand, the same for every
     model (for example left medium 15 with right medium 1, and left easy 2 with right easy 2), so the judge can see
     which model follows a named pattern best.
   About 12 to 16 cases, each run by the four models through `levels.write_level` with `span` set to the passage
   (the plan request of the passage, then its batch, with the check and at most 3 replies, as in the app). Start with
   GPT-6 Luna on all the cases, then the others; keep every prompt, answer and `Call` in
   `/home/app/04-3-phase-5/` (on the host `/mnt/ssd2/aimpromptu/home/04-3-phase-5/`). Run the scripts with
   `docker exec`, not through the backend: a reload of the backend does not stop them.
5. **The measures** of each run: accepted or not, and after how many replies (the problems the check found); the
   tokens (new, cached, out, reasoning), the cost and the time of each request; the hand measures of the answer (Phase
   3: moves per negra, widest column, range in two negras) next to the original's. **Per song**: for each model, the
   cost and the time of a whole song extrapolated from the passage runs: the plan request plus the number of batches
   of the song (`levels.level_windows`; 99 Red Balloons has 13 for both hands, 7 Years its own count) times the mean
   batch, with the cache as measured in task 3, and the time as the sum (the batches of a song run one after the
   other). Also say how many batches would fail (they keep their notes) at the rate measured.
6. **The judge.** The agent of this phase (Opus 5.5), in its own session, with no request to an API (the user,
   2026-10-30; it replaces a judge request per case, which cost $1.30). For each case it reads: the criteria of the levels (section
   5.1 of this plan, the user's rules of section 10: never harder than the sheet now, the left hand follows its
   rhythm, the riff in the right hand, the steady rhythm of easy and medium, the melody first, artifacts, decoration
   notes; and the prompt files `shared.md` and the level's `.md`); the patterns asked (their name, line and F1 text);
   the original passage (F1 frames text and its measures); and the answers of the four models as F1 frames text drawn
   by the app, with their measures and declared lines, **without the model names, in a shuffled order** (A, B, C, D),
   so it cannot favour one. It answers in JSON: for each answer a score from 0 to 10 for the melody kept, the fit to
   the level, the pattern followed, how playable it is, and how musical it is, an overall score, and two lines of
   reasons; and whether each is better, similar or worse than the baseline (named to it only in this question, after
   the scores). A last request gives the judge the table of every model (mean scores, acceptance, cost and time per
   passage and per song) and asks for the best trade-off between quality, cost and time, with its reasons.
7. **The report** `gallery/04-3-phase-5/index.html`, served at `http://ubuntu:8097/gallery/04-3-phase-5/index.html`,
   with two tabs (the user, 2026-10-30): the comparison of cost, quality and time of every model, and the examples
   (each case: the passage now, the instructions of the run, Sonnet's version and each GPT model's version, all drawn
   by the app, so that the user can judge them by eye). Its content:
   the prices table (sources, date); the summary table, one row per model: judge score (mean, and by kind of case),
   accepted share, replies, **cost per passage, cost per song, time per passage, time per song**; the judge's
   trade-off verdict; then each case: the original drawn by the app's engine, each model's answer drawn, its measures,
   cost, time and the judge's scores and reasons. Every drawing checked zoomed in before the user sees it.
8. **The user's review and decision** (DECISIONS of the walkthrough): which model the level runs should use, and
   whether the app should get a choice of model (that would be a later phase).

## Phase 6: Documentation and closing

Start prompt:

> You are working on an implementation plan. Read @context/implementations/04-app-enhancements/04-3-plan.md,
> @context/implementations/04-app-enhancements/04-3-prompt.md, @context/guidelines/guidelines-implementation-plan.md,
> @context/guidelines/guidelines-communication-with-user.md and @context/implementations/04-app-enhancements/04-3-implementation-phase-5.md.
> Start Phase 6.

1. The documentation still stale: the core's
   [`README.md`](../../../aitu-backend/src/aitu_backend/sheet/README.md) (the level run, its prompts and its check),
   `context/frontend/annotations.md` and `rendering.md` (the dialog), `context/implementations/README.md`,
   `context/00-index.md`.
2. [`04-context.md`](04-context.md): a new section for 04-3 (folders and metadata, the level run, the decisions that
   bind, where the code is), so that later implementations read one page.
3. The final checks; the open points (the super hard level, a piano sound of the sheet, the licenses of the prompt
   examples taken from the kern files, to add to section 8 of the core's `README.md` before any release).

# 9. Risks

| Risk | What to do |
|---|---|
| The revision 0008 migrates the real database while the app runs | Process check and `make db-backup` before the file goes into `src/` (section 4.5) |
| A branch made before Phase 1 refuses the database after the merge | Phases 3 and 4 branch after the merge (section 7.3) |
| A private secondary key appears in the public library | Private values in their own table (section 4.4); a test checks that the public lists do not change |
| The Chopin PDFs are not on Ubuntu | Phase 2 asks the user to copy them first (task 2.1) |
| Chopin has few easy left-hand patterns | The easy patterns of the brief drawn by the app's engine (task 2.5) |
| The AI loses melody notes or changes the harmony | The check of section 5.5 refuses the answer and sends feedback |
| The left-hand pattern changes from batch to batch | The plan of the song first, and each batch sees the earlier ones (section 5.4) |
| New notes fall between the beats of the recording | The grid of section 5.3, measured first |
| Sonnet 5.5 cannot follow the level prompts | Opus 5.5 tried on one passage, with the cost said first (section 5.9) |
| Cost | Every AI test announced with its cost; passages first, then the whole song |
| **Playback is the recording**: the easy version shows notes that the user does not hear (new left-hand chords), and does not show some that the user hears | Stated in the walkthrough of Phase 4 when the user checks; a piano sound of the sheet is an open point for a later implementation |
| A level of the whole sheet replaces the user's edited sheet | A new project per level (section 5.8); the original stays |
| The OpenAI credits (about $7) run out during Phase 5 | GPT-6 Luna for every test of the code; a cost estimate from the prices before the runs; stop and ask before a step above about $5 |
| The OpenAI cache does not work, and the forecast per song is wrong | The cache test of task 5.3 first, read from the usage of each answer |
| The judge favours the model it knows | The answers are shuffled and unnamed; the baseline is named only after the scores |

# 10. Changes made by the phases

Each phase adds a dated paragraph here: what changed in the plan, and why.

**Before Phase 1** (2026-10-29, the planning session): the user copied the Chopin folder to
`/home/david/Documents/projects/music/chopin` (task 2.1 done), and decided to run Phase 2 in parallel with Phase 1
(section 7.4).

**Phase 1 (2026-10-29).** The study and the build changed these points of section 4. None of them changes what the
user asked in the brief; the report ([`04-3-implementation-phase-1.md`](04-3-implementation-phase-1.md)) has the detail.

1. **Six tables, not five.** Section 4.5 said "the five tables", but sections 4.2 and 4.4 list six: `folders`,
   `folder_projects`, `folder_songs`, `private_tag_values`, `project_tags` and `private_song_tags`. Revision `0008`
   makes the six. The real database moved to it on 2026-10-29, after `make db-backup`.
2. **No route for the Filter's options.** The rows of `GET /projects` and `GET /library/songs` already carry each
   item's artists and metadata, so the page counts the options itself. A separate route would only repeat them.
3. **The metadata of an item is set as one list** (`PUT /metadata/songs/{id}` with every row). This covers "add" and
   "remove" of section 4.4 with one route, and the dialog saves everything at once.
4. **The artist of a project of My projects** comes only from its link to My Library. The study found 13 projects:
   2 have an artist (7 Years and 99 Red Balloons, both edit copies), and the artist line of the sheet's titles exists
   only on 7 Years, which also has the link. Reading every sheet for the list would cost time for nothing.
5. **The metadata follows the work.** Section 4.2 decided only the folders of a project that leaves My projects. The
   study decided the metadata too, so the info button never shows an empty dialog after a move between the pages:
   **Edit** gives the copy the song's metadata; **Save to library** (a new version or **Replace**) adds the project's
   metadata to the song, and the project leaves the folders of My projects; **Duplicate** copies the metadata and, in
   My projects, the folders (a copy stays beside the original, as in the Finder). Point 10 replaces the part about
   **Edit**.
6. **Info in the row menu too.** Setting the film of ten songs through ten sheet pages would be slow, so **Info** is
   also in the `⋯` of a row of both pages. It opens the same dialog as the info button.
7. **The suggestions offer only the user's values in use.** A deleted song leaves its secondary keys behind until the
   user's next change of metadata, which deletes the unused ones; until then they are not suggested.
8. **New parent folder** acts on the folder whose `⋯` was used. The route takes several folders that share a parent,
   so a selection of several folders can be added later without a backend change.
9. **Indentation as in the Finder.** An item in the Folders view leaves the room of a folder's triangle empty, so its
   mark sits under its sibling folders' icons, and a child is one clear step to the right of its folder.
10. **The metadata belongs to the song, never to one version** (the user, 2026-10-29, during the check of Phase 1).
    A song has several versions (the original, an easy one, a hard one), and the metadata is about the song. Point 5
    gave an edit copy a copy of the song's metadata, so a change made from the copy's sheet stayed on the copy until
    **Save to library**. Now an edit copy has no metadata of its own: its info button, its **Info** and the Filter of
    My projects read and change the song's metadata and folders of My Library, the same for every version. A
    duplicate of an edit copy edits the same version, so it shares them too. A project of My projects with no song is
    its own song. Revision `0009` moved the one row an edit copy had (7 Years, Film "A Star Is Born", set by the user
    in the check) to the song; the real database moved to it on 2026-10-29 at 23:13, after `make db-backup`.
    Section 5.8 gets the same rule for the level copies of Phase 4.

**Phase 2** (2026-10-29, in the worktree `aimpromptu-04-3-phase-2`): the gallery is built and waits for the user's
review (task 2.8). The plan changed in three small points. First, the gallery is served on port **8098**, because
8099 was taken (section 7.4 rule 5). Second, each snapshot shows both staves with the other hand in light grey, so
that the pattern is seen with the hand it accompanies; the file names stay `<piece>-<hand>-<n>.png`. Third, a
pattern can have several examples (`low-note-then-two-chords` has three Waltzes), so that one pattern keeps one name.
The patterns, their names and levels are in [`gallery/04-3-phase-2/patterns.json`](gallery/04-3-phase-2/patterns.json)
with the status "proposed"; the approved names and levels go here after the review. Details:
[`04-3-implementation-phase-2.md`](04-3-implementation-phase-2.md).

**Phase 2, review 1** (2026-10-29): the user liked the gallery and asked for more drawn left hands. The plan said that
the app draws only the easy patterns that Chopin does not have (task 2.5). The user now wants about ten drawn
variations at each of easy, medium and hard: positions that stay still, two-note chords at easy, a new rhythm or chord
note at medium, one more note in the chord at hard. The app drew 30 of them on one shared melody (the gallery now has
50 left-hand patterns). A rule for the drawings that Phase 3 also needs: an easy left hand jumps at most from a low note
to its chord, and every chord or figure after that stays in one position (9 semitones or less in the drawings).

**Phase 2, review 2** (2026-10-29): the user approved the patterns and asked for two things the plan did not have.
First, every Chopin example is now also written in the app's notation (F1 frames text from the kern of the first
edition, through `propose_frames`) and drawn by the app, beside its snapshot, and every pattern has a number inside its
hand and level. Second, the patterns become a **catalog** inside Enhance with AI: the user selects them (left hand,
then right hand), only the selected ones go into the prompt, the words may name them ("medium 2") and places by frame
number ("at frame 112 use hard 3"), and the sheet shows frame numbers, also in the range toolbox. Section 5.10 records
these decisions. They change sections 5.4 and 5.7 and Phases 3 and 4, and add **Phase 2b** (frame numbers), which runs
after Phases 1 and 2 are merged and before Phase 3. The catalog itself is built in Phase 4, because it needs the level
run; the frame numbers need `src/`, which Phase 2 does not touch (section 7.4), and the browser, which shows the main
checkout of Phase 1.

**Phase 2, review 3** (2026-10-29): the user asked for more right-hand patterns from more works, with a rule for the
levels of the right hand: a static right hand is easy, also with chords; hard is chords moving up and down in one
run, or fast notes with no pattern and many alterations or ornaments; medium is in between. The plan's task 2.6 took
snapshots of a few named passages; the agent instead measured every two bars of 198 works in the kern files
(`tools/rh_study.py`), drew random candidates of each kind, and kept 28 after looking at them; it also drew 18
right-hand patterns that the works did not give. The study passages are shown in the app's notation only, without a
snapshot. Two right-hand patterns moved from hard to medium under the user's rule; the right-hand tab now has 55
patterns. Phase 3 uses the same rule in the right-hand part of the level prompts and in the check of section 5.5
(a right hand that stays in one position may hold chords at every level).

**Phase 2, review 4** (2026-10-30): the user made the rule for super hard stricter (section 5.1, the right hand).
Slow chords are never super hard, and a fast scale or usual arpeggio that keeps its pattern is hard at most. Because
of this, `full-chords-in-octaves` (Ballade No. 1, bars 106-108) moved from super hard to medium,
`runs-in-groups` (Ballade No. 4, bars 152-153) from super hard to hard, and `scale-run` from medium to hard, with
the scale of Ballade No. 1, bars 255-256, as a second example. The other super hard patterns stay. Then the user corrected the
reason given for the cadenza of Nocturne Op. 32 No. 1: it is super hard because of the irregular chords inside the
fast run, not because it covers more than two octavas; the rule is in section 5.1.

**Phase 2, review 5** (2026-10-30): the user showed two more passages of Ballade No. 1 and their reasons: bars 130-131
(a line of irregular jumps going up: hard) and bars 150-152 (octava frames whose pattern breaks, fast, with many
alterations: super hard). Both are in the gallery (right hand, hard 20 and super hard 10), and their two rules are in
section 5.1.

**Phase 2, review 6** (2026-10-30): the user asked to study page 44 of the Ballades (Ballade No. 4, bars 56-67): the
right hand plays two voices, a melody with stems up over semicorcheas with stems down that keep it continuous, chords
with single notes between them, and thirds going down and up with a chord of three now and then, while the left hand
plays its own jumps; all super hard. Three patterns, two bars each from the five lines of the page, are in the gallery
(right hand, super hard 11 to 13); the rule is in section 5.1. The app draws one voice per hand, so its drawings show
the two voices as one line of chords and single notes.

**Phase 2, approval and merge** (2026-10-30): the user approved the gallery after review 6. The names, levels and
numbers of [`gallery/04-3-phase-2/patterns.json`](gallery/04-3-phase-2/patterns.json) are now the approved ones: a
new pattern takes the next number of its level, and no approved number changes (section 5.10 point 2). The branch
was merged into `master` after Phase 1, and the user confirmed that Phase 2b comes before Phase 3, as section 8 says.

**Phase 2b** (2026-10-30, [`04-3-implementation-phase-2b.md`](04-3-implementation-phase-2b.md)): the open point of
section 5.10 "how often the sheet shows a frame number" is settled. A first version put the number of a column over
the clef of each line and about every third of a line, just above the notes. The user saw that a number so close to
a note reads as a fingering, and asked instead for a grey dashed line every 100 frames across both staves and beyond
them, as a bar line, with the frame number on top and the time above it (`01:09`). The line may cross a note; the
labels of a line share one height above the notes. The zoom and Print to PDF have them because the engine draws them.
The range toolbox shows the first and last frames of the stretch in two fields ("From frame [283] to frame [495]",
not in its title, which the buttons cut): the user asked that typing other numbers marks that stretch. During the
phase the user also asked that a decoration note light only at its own onset, never while the note before it still
sounds (until then it lit with the column before it, a rule of implementation 03); the page now does so. The Phase 3
start prompt also reads the Phase 2b report.

**Phase 2b, approval and merge** (2026-10-30): the user approved the frame marks, the editable frames of the range
toolbox and the lighting of decoration notes; the branch was merged into `master`. Phase 3 is next.

**Phase 3, first part** (2026-10-30, [`04-3-implementation-phase-3.md`](04-3-implementation-phase-3.md)): the grid,
the measures, the prompts, the plan of the song and the check are built and tested without the AI. Four points
differ from sections 5.3 to 5.6. First, the grid tracks the pulse at the negra and at the corchea and keeps the
steadier one, because on 99 Red Balloons the negra of the sheet (600 ms) is two pulses of the song (311 ms) and the
tracker pulled to the negra wanders; a ternary song (7 Years) divides its negra in three. Second, hand motion is
counted **per negra**, not per second: the same pattern moves as often per negra at any tempo, and per negra the
gallery separates the levels (left hand: easy at most 0.6, medium up to 1.4, hard up to 2.0). Third, the answer of a
batch writes only notes, hands and figures; the app draws beams, clefs, 8va and decoration notes by its rules, so the
decoration-note rule holds at every level by construction. Fourth, an artifact is accepted only when it is more than
an octava above the melody around it, or, where the melody line has nothing else (the riff with the high chords),
more than an octava above every other note. The open point of section 5.10 about the pattern's text is settled: the
prompt gets both hands of the first 8 negras of its first example.

**Phase 3, the first AI run** (2026-10-30): the user chose to start with hard, because the sheet now is at the super
hard level, and asked for **a level per hand** (hard for the right hand, medium for the left hand), both hands still
written together. The code takes a level or one level per hand; the prompt then joins the right-hand section of one
level with the left-hand section of the other. The first run showed that the AI kept the high chord of the riff an
octava lower and lost the riff hidden in the left-hand chords, so the prompt now says that an artifact is left out,
and that where the right hand has only artifacts the top notes of the left-hand chords move to the right hand; the
check holds both.

**Phase 3, the user's review of the first run** (2026-10-30): three rules for every level. A level never makes a
passage harder than the sheet now (the sheet now is the super hard version): a left hand that already plays single
notes or one small chord keeps its notes and only gets a regular rhythm (pattern `keep`). The new left hand follows
the rhythm the left hand plays now, simplified, instead of a new rhythm from the catalog. Where the right hand takes a
riff from the left hand, it plays the whole line of the top notes; at hard, with the fifth or the third of the chord
under each note. The prompt and the check hold the three (report section 12).

**Phase 3, three new patterns** (2026-10-30): at the user's request, the left hand of Ballade No. 4, bars 3 and 4
(page 41, the second line), adds left hard 16 (a broken octava, then the chord around its upper note), 17 (a low
note, then a line with a passing note) and 18 (a note the thumb comes back to, with a reach below). They take the next
numbers of their level; no approved number changed.

**Phase 3, approval** (2026-10-30): the user approved the three levels on the four passages (hard right with medium
left, medium, easy; report sections 14 and 15: easy and medium also keep a steady rhythm, no figure shorter than a
semicorchea). The user asked that every change the AI makes reach `notes.pmn` and the Notes tab; this holds for the
runs of today (report section 16), and Phase 4 stores a level run the same way: the notes through
`edits.change_notes` and the hands of the sheet in `notes.pmn`, with a test that every live note has the hand the
sheet draws it in. The galleries are served at `http://ubuntu:8097/gallery/...` (the folder `04-app-enhancements/`).

**Phase 4, the study and the user's answers** (2026-10-30, [`04-3-implementation-phase-4.md`](04-3-implementation-phase-4.md)):
the study found that a level copy made with **Duplicate** keeps `based_on`, so it would be a second edit copy of the
version, and **Edit** could open it instead of the user's own edit copy. The user chose a new project per level linked
by its own column, `projects.level_of` (revision `0010`; the real database moved to it on 2026-10-30 after `make
db-backup`): the level copy shares the metadata of its original's song (or of the original's own rows when it has no
song), goes into the folders of its original in My projects, and **Save to library** makes it an ordinary version.
The open points of section 5.10 are settled: a hand with no pattern selected uses the patterns approved in Phase 3 for
its level (hard for the left hand, never tested, uses the hard form of the medium set: left hard 11, 2, 3, 16); the
dialog offers a level per hand (the same by default). The words stay possible with a level (they name patterns and
places). The tests with the AI change: instead of the three levels on the whole song twice (tasks 4.5 and 4.7, about
$16), one run on the first minute of 99 Red Balloons (a temporary copy split at 60 s), hard for the right hand and
medium for the left hand, about $0.85.

**Phase 4, the first-minute AI test and the rule of the notation** (2026-10-30): the run cost $0.88 (4 of 4 batches).
Zoomed in, the stored level had no beam groups: the run stored the answers as written, and `build.reapply`, the step
every AI change ends with, gave every note new to the reading no beam group. The user asked that after any AI change
the notation is always laid again, because a change of notes can change the layout. The level now stores the answers
as the app draws them, and `reapply` gives a note new to the reading, or moved to the other hand, the beam groups of
the rule (never over a beam decision of the AI or of the user); this also reaches the notes Simplify adds and moves.
The steps after an AI change are a binding rule (section 6). The user had saved the level as the version "medium" of
99 Red Balloons before the fix; at the user's request its notation was drawn again with the beams (same notes and
hands, one step of undo, no AI request).

**Phase 4, approval and merge** (2026-10-30): the user approved Phase 4; the branch was merged into `master`.

**A request between phases** (2026-10-30, branch `feat/04-3-note-clicks`, waiting for the user's ok): one click on
a notehead picks it and never moves the cursor (only playing, a drag of the cursor or a double click move it); each
notehead is caught in a square that grows with its size; the note toolbox gets **Move** (ST and T, +1 and -1: the
picked notes a semitone or a tone up or down, in `notes.pmn` and on the sheet, one step of undo).

**A new phase: other AI models** (the user, 2026-10-30): before the documentation, Phase 5 now compares OpenAI's
GPT-6 Luna, GPT-6.1 Terra and GPT-6.1 Sol (all at their largest reasoning effort) with Sonnet 5.5 on the level runs:
the quality of the answers judged by Opus 5.5 (a score from 0 to 10, the answers shuffled and unnamed), the cost and
the time per passage and extrapolated to a whole song, with OpenAI's prompt caching always on (and tested first with
GPT-6 Luna, the model of every code test). The documentation and closing phase becomes Phase 6.

**Phase 5, the first measures and the user's answers** (2026-10-30,
[`04-3-implementation-phase-5.md`](04-3-implementation-phase-5.md)): on the riff of 99 Red Balloons at medium, the
OpenAI models at `max` effort thought 20,000 to 56,000 tokens per batch and took 7 to 12 minutes (Sonnet 5.5: 7,000
tokens, 1.3 minutes), so Terra and Sol cost about as much as Sonnet and the 16 cases would pass the $7 of credits;
OpenAI's caching for GPT-6 and later bills the writes (1.25x) and needs a breakpoint on every user message to read the
earlier turns of a conversation. The user decided two things. First, measure the OpenAI models at `medium` effort and
project the costs from it before running the cases with Terra and Sol. Second, **no judge through an API**: the agent
of the phase (Opus 5.5 itself) judges the answers in its session, reading them as the app draws them (task 6 changes;
the one judge request already made, $1.30, is not used). The user also asked for the report as an HTML page with a tab
for the comparison of cost, quality and time, and a tab of the examples (the passage now, the instructions of the
run, Sonnet's version and each GPT model's version, drawn by the app) to judge them by eye (task 7).

**Phase 5, the results** (2026-10-30): on the 16 cases, all at `medium` for the OpenAI models, the agent's blind
scores are Terra 7.6, Sonnet 5.5 7.4, Sol 7.0 and Luna 5.2 (5 of Luna's 20 batches were refused by the check). Per
song, Terra costs about $0.33 and 9 minutes against Sonnet's $2.72 and 26 minutes. The agent recommends GPT-6.1 Terra
at `medium` for the level runs; the choice of model is the user's (task 5.8), and building it into the app would be a
later step.

**Phase 5, the user's decision** (2026-10-30): the level runs use **GPT-6.1 Terra at `medium` effort**. The other AI
runs keep Sonnet 5.5, because only the level runs were compared. The dialog's estimates now follow the benchmark (a
level of 99 Red Balloons: about $0.34 and 10 minutes instead of $2.65 and 28), and when the OpenAI account has no
credits left the page tells the user to add credits to it. A real run on the user's new song cost $0.086 in 2.6
minutes (estimate $0.12, 3 minutes). Report section 9.

**Phase 5, every run on Terra** (2026-10-30): the user moved every AI run to GPT-6.1 Terra at `medium` (Write it all
again, Simplify, a stretch with words, the levels). Each run was measured once with Terra on a copy and the dialog's
estimates follow those measures, now with the minutes for every run (for example a whole run of a song of 1.3 minutes:
about $0.07 and 2 minutes, measured $0.064 in 102 s). Report section 10. Phase 6 updates the documentation that still
names Sonnet.

**Phase 5, approval and merge** (2026-10-30): the user approved Phase 5 (the report, Terra for every AI run and the new
estimates); the branch was merged into `master`. Phase 6 is next: its documentation also replaces Sonnet 5.5 by GPT-6.1
Terra where the documents describe the model of the runs (report section 10).

**A request between phases: the AI starts only from the button, and the whole song tab works as the stretch tab**
(2026-10-30, branch `feat/04-3-enhance-dialog`, waiting for the user's ok). First, the AI no longer starts by itself
on a new transcription: implementation 03 had decided that a new transcription goes to the AI when its sheet first
opens (03 plan, decision 5 of 2026-10-25); the user now wants it manual (`llm.auto` is always false, the page's
automatic start is removed). Second, the user found that the whole song tab of **Enhance with AI** did not let a hand
be simplified at a level: the levels were under a separate choice, "A level", beside three Simplify runs without a
level, and the patterns opened in a second window. The tab now offers **A level** or **Write it all again**; a level
has the hands (the whole sheet, the right hand only, the left hand only), a level per hand rewritten, the words, the
cost and the minutes, and the **gallery of patterns inside the dialog** (scrollable; only the hands rewritten, with a
button per hand when both; it opens on the hand's level and shows each pattern's number, such as "medium 2", to name in
the words). The stretch tab has the same gallery. The older Simplify run (small corrections without a level) is no
longer offered in the dialog; its route stays. `check:enhance-dialog` checks the new tab (37 steps).

**The user's rule "an octava as a third or a fifth"** (2026-10-30, same branch): the user often asks to replace an
octava (Si3-Si4) by the third or the fifth of the chord under it (Re4-Si4, Fa#4-Si4), and wants the prompts to know it,
so that short words ("instead of octaves use thirds or fifths") are enough. It is now in the general prompt
(`prompt/frames/instructions.md`, section "An octave as a third or a fifth", octave.1 to octave.4: the note that stays
is the melody on top in the right hand and the bass in the left hand; the new note is the third or the fifth of the
chord that sounds there, or its root when the octava's note is the third or the fifth; the same shape for the same
role; applied when the user's words ask for it) and in the level prompts (`levels/shared.md`, "What you change": also
where a level takes an octava away but allows two notes). Prompt versions: frames 7, levels 2. A real stretch of the
right hand on a copy (`be248152`, f1495-f1795, the words "Instead of octaves, use thirds or fifths."): 40 octavas
became 0, every melody note kept, the new notes the fifth or the root of the chord (C5+C6 -> G5+C6, A4+A5 -> E5+A5,
B4+B5 -> G5+B5), the left hand unchanged; $0.036, 46 s.

**Only keep the selected part** (the user, 2026-10-30, same branch): the Audio step gets a tick button left of the
scissors, "Only keep the selected part": everything before and after the selection becomes a cut, in one step of undo
(the cuts inside the selection stay); then **Save**. `audio/cuts.keepOnly`, 4 new cases in `check:cuts`; looked at on a
temporary copy of the user's project (deleted).

**The time of the moving edge** (the user, 2026-10-30, same branch): while a selection of the Audio step is dragged
(a new one, or one of its edges), the edge that follows the pointer carries its time in the purple badge of the
selection, which moves up and down with the pointer and changes as the edge moves (`CutWaveform` `edgeY`,
`waveformPaint` `paintSelection`). Before, the time showed only on an edge under the pointer, at the top, and never
while a new selection was dragged. Looked at on a temporary copy (deleted).

**Duplicate, Unite and Alteration in the note toolbox** (the user, 2026-10-30, same branch). **Duplicate**: the picked
notes played again at a shorter figure, filling their own time (a negra into two corcheas, four semicorcheas), the
copies of one note joined by one beam group; **Unite**, the opposite: 2, 4 or 8 consecutive chords of one hand, the same
keys and figure, become one chord of the figure that fills them. Both change `notes.pmn` (the piano matrix notation)
through `edits.change_notes`, one step of undo (`edits.duplicate_notes`, `unite_notes`, routes `POST
/sheet/{uuid}/duplicate` and `/unite`). The new notes leave the stored reading first, so the first copy does not keep
the old figure, and print the figure asked as set by hand. **Alteration**, for a note written with a sharp or a flat (or
a double one): the same key under another name (La-# 4 as Si-b 4 in a key of sharps), the reading action `alter`; the
spelling is the user's decision, a new mark `sp` of the F1 text (`Note.spelled`): the spelling rule (`respell`,
`assemble`) keeps it, the sheet's check accepts it, and it never reaches the AI; ⌫ gives the notes back the key's
spelling. Tests in `test_sheet_toolbox.py`; every sheet test passes (313). Looked at on a temporary copy (deleted): Fa#3
written as Solb3; a corchea into two beamed semicorcheas.

**Delete these frames** (the user, 2026-10-30, same branch): a trash button in the title bar of the range toolbox
takes the marked frames out as if that stretch had never been recorded nor transcribed: its notes leave `notes.pmn`,
its audio becomes cuts (the Audio step can restore them), the new sheet and the old one lose the stretch, and
everything after it moves earlier. It reuses `paste.cut` (the cut a part split makes) through `edits.take_out` and
`POST /sheet/{uuid}/take-out`; one step, whose undo puts the part's snapshot back. Test in `test_paste.py` (the notes
after the stretch 1 s earlier, the audio cut, undo gives the files back byte for byte). On a temporary copy of the
user's project (deleted): through the API, frames 203-324 taken out moved every later note 121 frames earlier.

**Select all, Deselect all and Approved in the gallery of patterns** (the user, 2026-10-30, same branch): the gallery
of patterns inside **Enhance with AI** gets three buttons for the hand shown. **Select all** ticks every pattern of the
level on its pill (the user's answer), **Deselect all** unticks every pattern of the hand, **Approved** ticks the
approved ones of the hand's level again. Until then a hand with no pattern ticked quietly got the approved patterns
(`levels.run_refs`), so **Deselect all** would have changed nothing. The dialog now sends `exact` with its ticks: a
hand with none has no pattern, the dialog says "No pattern for the right hand: the AI follows the level and your
words", and the AI declares that hand `free` (in the plan `R=free`, in a batch `# pattern R f...-f...: free`), which
the plan and the check accept only for a hand with no pattern in the run. Level prompts version 3. Tests in
`test_sheet_levels.py` and `test_sheet_levels_app.py`; `check:enhance-dialog` has the three buttons and a level sent
with no pattern (all steps pass). One real run on a temporary copy of 7 Years (deleted): the right hand, f500-f1000,
easy, no pattern: the plan `R=free`, the batch declared `free` and was accepted at the first answer, $0.013 in 15 s; a
single-note melody, the left hand unchanged.

**The Info tab: the title lines editable during an AI run** (the user, 2026-10-30, same branch): the user could not
change the title of a level copy of 20 de enero, because an AI run was going on it and every edit of the sheet waits
for the run (`_not_running`, the toolbox locked). The **Title** tab of the sheet toolbox is now **Info**, and its
title, subtitle and artist stay editable during a run: they touch no note. The route stores them as usual and keeps
them in memory for the run (`store.keep_titles`); every save of the run puts them in its text (`f1.with_titles`, the
title lines only, the rest byte for byte) and the sheet of the moment shows them; the job forgets them when it ends
(`job._submit`). Every other edit still waits for the run. Tests in `test_sheet_toolbox.py`; looked at on a temporary
copy with a faked running state (deleted). One limit: undo of a level stored after such a title edit puts back the
title of before the run.

**The model and the batches of every run** (the user, 2026-10-30, same branch): the user saw that a model sometimes
does not follow the instructions, and that the AI writes small batches well but makes artifacts over long ones. Every
run of **Enhance with AI** (a stretch, a level of a stretch or of the whole song, Write it all again) now chooses its
**model** (GPT-6.1 Terra, the default; GPT-6.1 Sol; Sonnet 5.5 at high effort: `job.MODELS`, with the cost and time
ratios of Phase 5) and its number of **batches**. The batches are cut at about the same time over the hands rewritten
(`frames.split_windows`: each cut within a fifth of a batch, at a column no beam group crosses, after the longest
pause), from 1 batch per 90 s at least to one per 3 s, starting at the number the run makes today (one for a
stretch). The dialog sits at the right without a backdrop, the sheet is laid out beside it, and each batch is drawn on
the sheet (on the staff of the hand rewritten) with a light colour, a solid border and its number; - and + change the
number, and the cost and the minutes follow the batches and the model (`GET /sheet/{uuid}/llm/batches`,
`job.batch_plan`). A stretch in several batches asks them one after the other, each seeing the ones before it, and
stores the whole as one step. The page names the models only in this selector; the AI mark and the buttons still say
"AI". Tests in `test_sheet_batches.py`; `check:enhance-dialog` checks the model, the batches drawn and the dialog
beside the sheet.

**Unite with any figures; the panel of an AI run: Stop and Revert** (the user, 2026-10-30, same branch). First,
**Unite** no longer asks for one figure nor for 2, 4 or 8 chords: consecutive chords of one hand with the same keys
unite whatever their figures. The united figure is their sum when it is a figure (two semicorcheas and a corchea: a
negra); the sheet has no puntillos, so otherwise it is the figure just below or above that sum that is nearer to the
time the chords fill in the recording (`edits.united_figure`). Second, once a run starts, the right of the sheet
holds the **panel of the run** (`AiRunPanel.tsx`) where the dialog was: each batch with its colour, number, time and
state (waiting, being written, written, kept as it was; at the end, not written), also drawn on the sheet; it opens
by itself on a page whose run is going (a reload, the level copy a level run goes to). **Stop** asks no more requests
after the one the AI is answering (`job.stop`, `POST .../llm/stop`; a `Stopped` exception before each request); what
it wrote stays. **Revert** puts the part back as it was before the run: every run that changes the part takes a
snapshot as it starts (`edits.snapshot_before_run`, `before` in its summary), and `POST .../llm/revert` restores it
as one step, whose undo brings the run's result back (Write it all again too, whose steps start again). Pause and
resume were not built: Stop, then a new run on what is left. Tests in `test_sheet_batches.py` and
`test_sheet_toolbox.py`; `check:ai-run-panel` (a faked run in the browser) and `check:enhance-dialog` pass.


**Hand-off: the left hand does not follow the chosen pattern** (the user, 2026-10-31). After the requests above, the
user found that the level runs of the left hand with patterns of the gallery work badly, and asked for a new session.
The stored runs on copies of 20 de Enero show the AI declaring `keep` for most of the left hand, even where the words
ask for `left easy 5` "for ALL the left hand". The likely cause is the rules of "Phase 3, the user's review of the
first run" (a simple stretch keeps its notes; no more left-hand onsets than now), which the check holds and the
words cannot lift. The brief [`04-5-prompt.md`](04-5-prompt.md) has the evidence, the code, the state of the branch
(the last four requests above are not committed) and the points for the first discussion.
