/**
 * `/sheet` — the new piano sheet of a part (implementation 03, Phase 5).
 *
 * The backend draws the sheet (the engine without compases of `aitu_backend.sheet`) for the width the page asks for,
 * and answers the SVG with the cursor map: one row per drawn column (its system, its x, its time) and one box per
 * system. While the AI writes the sheet in the background, the answer is the sheet of that moment, with the state
 * of each segment; the page follows the job's stream and asks again at each `sheet` message.
 */

import { buildUrl, request } from "./client";

/** One drawn column: what sounds together in either hand, at one x. */
export interface SheetColumn {
  system: number;
  frame: number;
  /** In SVG units (staff spaces), the margin included. */
  x: number;
  /** Audio time of the column, in ms. */
  ms: number;
}

/** One line of the sheet (a system: the two staves), in SVG units. */
export interface SheetSystem {
  index: number;
  first: number;
  last: number;
  top: number;
  bottom: number;
  staff_top: number;
  staff_bottom: number;
  left: number;
  right: number;
  /** A line that draws the pentagrama extra (staff 3, a sheet read from a PDF): its top and bottom lines. */
  extra_top?: number;
  extra_bottom?: number;
}

/**
 * A segment of the piece-by-piece view (one window of the AI): `llm` written by the AI, `algorithm` kept from the
 * algorithm (a window that failed), `working` at the AI now, `waiting` not sent yet.
 */
export interface SheetSegment {
  start: number;
  end: number;
  state: "llm" | "algorithm" | "working" | "waiting";
  /** While the AI writes one hand only (a level or a stretch of one hand): its staff, 1 right or 2 left. */
  staff?: 1 | 2;
}

export interface SheetLlm {
  /**
   * The AI wrote this sheet, or part of it: the page shows **Enhanced with AI** for good, whatever changes later.
   * Only a new transcription (new notes) forgets it.
   */
  enhanced: boolean;
  /** How many AI runs wrote it. */
  runs: number;
  /** `none`: never written by the AI; `running`: a run is going; `done`: a run ended (it may have failed). */
  state: "none" | "running" | "done";
  jobId: string | null;
  /** The API key and the SDK are there. */
  available: boolean;
  /** A new transcription: the page starts the AI by itself. */
  auto: boolean;
  /** The page may offer **Enhance with AI**, or **Enhance it again with AI** (the user may change this part). */
  canRun: boolean;
  /** The owner's own version of My library: the button opens the edit copy and starts there. */
  viaEdit: boolean;
  usd: number | null;
  written: string | null;
}

/**
 * The pentagrama extra of a printed sheet (an ossia or a third staff, implementation 08): the hand it is an
 * alternative of, where it is drawn, and its passages (runs of compases that hold its notes; `end` inclusive, the last
 * frame of the passage's last compás).
 */
export interface ExtraStaff {
  hand: "right" | "left";
  place: "above" | "between" | "below";
  passages: { start: number; end: number }[];
}

/** One drawn note as its notehead names it (implementation 03, Phase 6), and its reading (Phase 7). */
export interface SheetNote {
  /**
   * `"<frame>:<midi>"`: the `data-note` of its notehead (a head of merged unisons lists several). A head of the
   * pentagrama extra is `"<frame>:<midi>:3"` (implementation 08): the frame and the key read the same way, and it never
   * names a hand note.
   */
  ref: string;
  /** Its hand; a note of the pentagrama extra: the hand it is an alternative of (`FramesSheet.extraStaff.hand`). */
  hand: "right" | "left";
  /** The staff it is drawn on: 1 the right hand's, 2 the left hand's, 3 the pentagrama extra (not in the notes). */
  staff: 1 | 2 | 3;
  /** The name the sheet prints, as it sounds: `C#5`, `Bb3`. */
  pitch: string;
  /** The figure printed: 1 redonda, 2 blanca, 4 negra, 8 corchea, 16 semicorchea, 32 fusa, 64 semifusa. */
  figure: number | null;
  /** The beam group (a number unique in the sheet), or `null`. */
  beam: number | null;
  /** Drawn as a grace note. */
  grace: boolean;
  /** The figure was set by hand: the rule keeps it. */
  fixed: boolean;
  /** The user's grace note switch: `on` a grace note, `off` a normal note, `null` the rule decides. */
  graceRule: "on" | "off" | null;
  /** The spelling (Sib for La#) was set by the user: the spelling rule keeps it. */
  spelled?: boolean;
  finger: number | null;
  /** `trill`, `mordent`, `turn`, `arpeggio`, `fermata`, `tremolo`. */
  ornaments: string[];
  /** The octave line over it: 1 8va, 2 15ma, -1 8vb, -2 15mb, 0 none. */
  ottava: number;
  /** The frame it stops sounding at (Phase 8: the keyboard panel lights the keys still held). */
  end?: number | null;
}

/**
 * A lyrics piece of the new sheet (implementation 03, Phase 8): its words (`\n` breaks a line) over the frames
 * `[start, end)`, drawn above the upper staff from `start`; `size` in staff spaces (`null`: the sheet's own),
 * `lift` in staff spaces above the line of words of its system. The drawing names it `data-lyric` by its place
 * in this list.
 *
 * Phase 8A++ (the user's request): a block moved by hand sits where it was put, whatever its frames: `at` is the
 * frame of the column under its left edge, `dx` how far right of that column it starts, `dy` its last line's
 * baseline below the top staff line (`null`: in the line of words, as before), all in staff spaces. `width` wraps its
 * words (the backend wraps them); `font`, `bold` and `italic` are its style. The frames say only when it sounds.
 */
export interface SheetLyric extends SheetLyricBlock {
  start: number;
  end: number;
  text: string;
  size: number | null;
  lift: number;
}

/** The fonts of a lyrics block (the backend's `LYRIC_FONTS`). */
export type LyricFont = "lora" | "geist" | "montserrat";

/** Where a lyrics block was put, how wide it is and its style (all optional: absent is the default). */
export interface SheetLyricBlock {
  at?: number | null;
  dx?: number;
  dy?: number | null;
  width?: number | null;
  font?: LyricFont;
  bold?: boolean;
  italic?: boolean;
}

/** The title lines printed above the new sheet. */
export interface SheetTitles {
  title?: string;
  subtitle?: string;
  artist?: string;
}

/** The armaduras and clefs of the sheet (Phase 7, the range toolbox). An armadura is in fifths: 3 is three
 * sostenidos, -2 two bemoles. */
export interface SheetReading {
  key: number;
  keyChanges: [number, number][];
  clefs: { right?: string; left?: string };
  clefChanges: [number, "right" | "left", string][];
}

/** One reading edit of the toolboxes (Phase 7): the backend's `POST /sheet/{uuid}/reading`. */
export interface ReadingEdit {
  action:
    | "figure"
    | "alter"
    | "finger"
    | "beam-join"
    | "beam-break"
    | "grace"
    | "ornament"
    | "key"
    | "clef"
    | "clef-rule"
    | "ottava"
    // The sheet toolbox (Phase 8): the whole sheet.
    | "titles"
    | "piece-key"
    | "line-space"
    | "lyrics"
    | "figures";
  notes?: readonly string[];
  start?: number;
  end?: number;
  staff?: "both" | "right" | "left";
  value?:
    | number
    | number[]
    | string
    | null
    | SheetTitles
    | { pieces: readonly SheetLyric[]; label?: string };
}

/** The armadura in force at a stretch, and the one that prints the fewest signs over it. */
export interface StretchKeys {
  key: number;
  signs: number;
  fewest: number;
  fewestSigns: number;
}

/** What the AI is asked to write again (Phase 7): a stretch of frames, with what was picked and the user's words. */
/**
 * The name of an AI model, as a run asks for it. The page keeps no list of its own (implementation 04-6): the
 * choices of the **Model** selector and the model of the setting come from the backend (`LlmCosts.models`, `.model`);
 * a run that names none uses the setting's.
 */
export type AiModel = string;

/** One choice of the dialog's **Model** selector: the name a run asks with, and what the selector shows. */
export interface AiModelChoice {
  value: AiModel;
  label: string;
}

/** What every run of Enhance with AI may choose: the model, and the number of batches (as previewed on the sheet). */
export interface RunChoice {
  model?: AiModel;
  batches?: number;
}

/** The batches a run would make (`GET /sheet/{uuid}/llm/batches`), for the preview on the sheet, and its estimate. */
export interface BatchPlan {
  run: "all" | "level" | "stretch";
  hand: LevelHand;
  model: AiModel;
  /** `[first frame, end frame)` of each batch. */
  windows: [number, number][];
  count: number;
  /** As many as the run makes without a choice; `min` and `max` the numbers allowed. */
  default: number;
  min: number;
  max: number;
  /** About how many seconds of music a batch holds. */
  seconds: number;
  usd: number;
  minutes: number;
}

export interface BatchQuery {
  run: BatchPlan["run"];
  hand: LevelHand;
  start?: number;
  end?: number;
  batches?: number;
  /** None: the setting's model. */
  model?: AiModel;
}

export interface StretchRequest extends RunChoice {
  start: number;
  end: number;
  staff: "both" | "right" | "left";
  notes?: readonly string[];
  instruction: string;
}

/** A run of the AI over the whole song that is not a level: the full run (**Write it all again**). The Simplify runs
 * of implementation 04, Phase 4 were removed in implementation 04-6. */
export type SongRun = "all";

/** About what one run of the Enhance with AI dialog costs: its requests and US dollars. */
export interface LlmCost {
  requests: number;
  usd: number;
  /** A level run: its batches and about how many minutes it takes (the backend's estimate). */
  batches?: number;
  minutes?: number;
}

export type LlmCosts = Record<SongRun | "stretch", LlmCost> &
  Partial<Record<`level-${LevelHand}` | `level-stretch-${LevelHand}`, LlmCost>> & {
    /** The choices of the **Model** selector, the setting's first. */
    models: AiModelChoice[];
    /** The model of the setting (`AITU_LLM_MODEL`): the one a run uses when none is chosen. */
    model: AiModel;
  };

/** The levels of the whole song simplification (implementation 04-3, Phase 4). Super hard comes later. */
export type LevelName = "easy" | "medium" | "hard";
/** The hands a level writes: both, or one (the other stays exactly as it is). */
export type LevelHand = "both" | "right" | "left";

/** A level run: the level of each hand, the hands, the patterns selected in the catalog, the user's words. */
export interface LevelChoice extends RunChoice {
  right: LevelName;
  left: LevelName;
  hand: LevelHand;
  patterns: string[];
  words: string;
  /**
   * `patterns` are exactly the ones ticked in the gallery: a hand with none has no pattern, and the AI writes it by the
   * rules of its level and the words only. Without it, a hand with none gets the patterns approved for its level.
   */
  exact?: boolean;
  /**
   * The refs of `patterns` ticked **Strict** (implementation 04-5): the hand plays them on every chord, the same way
   * through the whole song. The others are **Suggested**: used where they suit the passage.
   */
  strict?: string[];
  /** The song's chords as a guitar guide gives them with the lyrics (implementation 04-5): saved with the part. */
  chords?: string;
}

/** A place of the song like the reference, as the code found it (**Copy this style**, implementation 06). */
export interface StylePassage {
  /** `[start, end)` in frames. */
  start: number;
  end: number;
  /** How similar, from 0 to 1. */
  score: number;
  /** In semitones: the passage plays the reference this much higher (0: the same key). */
  shift: number;
}

/** What `GET /sheet/{uuid}/llm/style` answers: free, no AI. */
export interface StylePassages {
  reference: [number, number];
  hand: LevelHand;
  model: AiModel;
  /** In the order of the song. */
  passages: StylePassage[];
  /** The reference is longer than a batch can hold, or holds too few columns: no passage is searched. */
  tooLong: boolean;
  tooShort: boolean;
  /** The estimate of a run with each number of passages ticked, none first. */
  costs: LlmCost[];
}

export interface StyleQuery {
  start: number;
  end: number;
  hand: LevelHand;
  model?: AiModel;
}

/** A run of **Copy this style**: the reference, its hand, the user's words and the passages ticked. */
export interface StyleRequest extends StyleQuery {
  words: string;
  passages: [number, number][];
}

/** A passage of a Copy this style run, after the AI's check: kept or dropped, and why. */
export interface AiRunPassage extends StylePassage {
  k: number;
  keep: boolean;
  why: string;
}

/** A run of the history of AI runs, in short (implementation 04-5): the latest first. */
export interface AiRunShort {
  id: string;
  /** `style`: **Copy this style**. A run of an older log has none: a level. */
  kind?: "level" | "style";
  /** A run of Copy this style: the frames of its reference, and its passages. */
  reference?: [number, number];
  passages?: AiRunPassage[];
  /** The run has its log (its conversations); `false`: a level run stored before the logs (from the record only). */
  log: boolean;
  created: string | null;
  /** `running`, `waiting` (batch 1 written; the user checks it), `done`, `stopped`, `failed`. */
  state: string;
  level: LevelName | Record<"right" | "left", LevelName> | null;
  hand: LevelHand | null;
  patterns: string[];
  strict: string[];
  words: string;
  model: string | null;
  batches: { k: number; start: number; end: number; status: string }[];
  total: number;
  usd: number;
  /** Only for a run without a log: its plan and declared lines from the record. */
  plan?: string[];
  declared?: string[];
}

export interface AiRunRule {
  text: string;
  /** `plan`, or `batch 2`. */
  source: string;
  ref: string | null;
}

/** One conversation of a run with the AI: the plan (`k` -1) or a batch. */
export interface AiRunTalk {
  k: number;
  start: number;
  end: number;
  status: string;
  messages: { role: "user" | "assistant"; content: string }[];
  /** The check's refusals, one list per refused reply. */
  errors: string[][];
  explain: string[];
  rules: string[];
  declared: string[];
  /** The user's answers to this batch, in order. */
  answers?: { words: string; at: string }[];
  /** A passage of Copy this style: the marks the code copied, in words ("3 spellings, 2 fingers copied"). */
  copiedText?: string;
}

/** A run of the history, whole. */
export interface AiRun {
  id: string;
  kind?: "level" | "style";
  created: string;
  state: string;
  request: {
    /** A level run only. */
    level?: LevelName | Record<"right" | "left", LevelName>;
    hand: LevelHand;
    patterns?: string[];
    strict?: string[];
    /** A run of Copy this style: the frames of its reference. */
    start?: number;
    end?: number;
    words: string;
    model: string;
    windows: [number, number][];
  };
  /** A run of Copy this style: each passage ticked, with the AI's check. */
  passages?: AiRunPassage[];
  plan: AiRunTalk | null;
  batches: AiRunTalk[];
  rules: AiRunRule[];
  usd: number;
  requests: number;
  /** Why the run ended early, when the backend says so ("The backend stopped during the run."). */
  note?: string;
}

/** A level of a range: in place, one step of undo. */
export interface LevelRequest extends LevelChoice {
  start: number;
  end: number;
}

/** A level of the whole sheet: written into a new project of My projects (the level copy). */
export interface LevelCopy {
  jobId: string;
  projectId: string;
  partId: string;
  title: string;
}

/** A pattern of the catalog of Enhance with AI (the gallery of patterns). */
export interface CatalogPattern {
  /** `"left medium 2"`. */
  ref: string;
  hand: "left" | "right";
  level: "easy" | "medium" | "hard" | "super hard";
  number: number;
  name: string;
  line: string;
  source: string | null;
  bars: string | null;
}

export interface LevelCatalog {
  patterns: CatalogPattern[];
  /** `hand -> level -> refs`: the patterns a run uses for a hand when none is selected. */
  defaults: Record<"left" | "right", Record<string, string[]>>;
}

/** What the next undo and redo of the part's steps are about (`null`: nothing). */
export interface SheetHistory {
  undo: string | null;
  redo: string | null;
}

export interface FramesSheet {
  svg: string;
  columns: SheetColumn[];
  systems: SheetSystem[];
  width: number;
  height: number;
  notes: SheetNote[];
  reading: SheetReading;
  segments: SheetSegment[];
  /** Who decided the hands and the reading: `llm`, `mixed` or `algorithm`. */
  source: "llm" | "mixed" | "algorithm";
  /** Written for older notes or hands, and laid again on the current ones. */
  stale: boolean;
  llm: SheetLlm;
  /** The user may change this part, and the AI is not writing it: the notes can be edited (plan section 3.7). */
  editable: boolean;
  history: SheetHistory;
  /** What the user wrote about the whole sheet (Phase 8): the title lines, the lyrics pieces, the reference figure
   * (one negra, in ms) and the one the spacing keeps after Transpose figures, the space between lines (`null`: the
   * engine's own, 5 staff spaces). */
  titles: SheetTitles;
  lyrics: SheetLyric[];
  quarterMs: number | null;
  spaceMs: number | null;
  lineSpace: number | null;
  /** The audio's revision: a paste, or its undo, changes the audio too, and the player loads it again. */
  audioRevision: number;
  /**
   * A sheet read from a PDF (implementation 07): kept as printed, and the AI does not write it (`llm.canRun` is
   * false).
   */
  printed: boolean;
  /** The pentagrama extra of a printed sheet, or `null`. */
  extraStaff: ExtraStaff | null;
  /** A piece read from a PDF plays a piano sound made from its notes: this names it, and changes with the notes. */
  soundKey: string | null;
  /** The sound of a PDF piece is made in the background: `"preparing"` until it is `"ready"` (`null`: not a PDF piece). */
  soundState: "ready" | "preparing" | "failed" | "none" | null;
  timings: Record<string, number>;
}

/** A sheet as an edit would leave it (a preview: nothing stored), with what it would do. */
export interface SheetPreview {
  svg: string;
  columns: SheetColumn[];
  systems: SheetSystem[];
  width: number;
  height: number;
  edited: string;
  /** Transpose notes: the notes moved, and those that would leave the keyboard. */
  moved?: number;
  outside?: number;
}

/** One page of the sheet on paper (Print to PDF): an SVG in staff spaces, and the frames of its first and last
 * columns. */
export interface SheetPage {
  svg: string;
  width: number;
  height: number;
  first: number;
  last: number;
}

/** The answer of an edit: the sheet drawn again. */
export interface SheetEdited extends FramesSheet {
  /** A hand move: the notes whose hand changed, and the ones the sheet does not hold. */
  moved?: number;
  unmatched?: number;
  /** An undo or a redo: the step it walked (`null`: there was none). */
  walked?: string | null;
  /** A reading edit: the step it made (`null`: nothing changed). */
  edited?: string | null;
  /** A paste: where the passage went and how long it is, in ms of the part. */
  atMs?: number;
  lengthMs?: number;
}

// ------------------------------------------------------------------ the vocabulary of a reading

/** The pasted lyrics of a part and its pool of pieces not placed yet. */
export interface SheetWords {
  text: string | null;
  pool: string[] | null;
}

/** The plain figures, and the two dotted ones a figure set by hand on an old sheet could name. */
export type FigureName =
  | "redonda"
  | "blanca"
  | "dottedBlanca"
  | "negra"
  | "dottedNegra"
  | "corchea"
  | "semicorchea"
  | "fusa"
  | "semifusa";

/**
 * The fifteen signatures a staff can be written in, sharpest to flattest.
 *
 * A transcription arrives with no key at all: the recording says which keys were pressed and
 * nothing about how they should be spelled. Until someone chooses, everything is written in C and
 * every black key prints an accidental.
 */
export const KEY_SIGNATURES = [
  "C",
  "G",
  "D",
  "A",
  "E",
  "B",
  "F#",
  "C#",
  "F",
  "Bb",
  "Eb",
  "Ab",
  "Db",
  "Gb",
  "Cb",
] as const;

export type KeySignatureName = (typeof KEY_SIGNATURES)[number];

/**
 * What each signature is called on a picker, with the major key first.
 *
 * Both names are shown because a reader who knows the piece is in D minor should not have to
 * remember that D minor and F major print the same one flat.
 */
export const KEY_LABELS: Record<KeySignatureName, string> = {
  C: "C major / A minor — no sharps or flats",
  G: "G major / E minor — 1 sharp",
  D: "D major / B minor — 2 sharps",
  A: "A major / F# minor — 3 sharps",
  E: "E major / C# minor — 4 sharps",
  B: "B major / G# minor — 5 sharps",
  "F#": "F# major / D# minor — 6 sharps",
  "C#": "C# major / A# minor — 7 sharps",
  F: "F major / D minor — 1 flat",
  Bb: "Bb major / G minor — 2 flats",
  Eb: "Eb major / C minor — 3 flats",
  Ab: "Ab major / F minor — 4 flats",
  Db: "Db major / Bb minor — 5 flats",
  Gb: "Gb major / Eb minor — 6 flats",
  Cb: "Cb major / Ab minor — 7 flats",
};

/** A line of words under the staff, over a stretch of columns. */
export interface LyricLine {
  fromColumn: number;
  /** Exclusive. */
  toColumn: number;
  text: string;
  /**
   * Where the reader dragged the block, in pixels from where the page would have put it.
   *
   * The columns are still what the words belong to, so a re-wrap carries them to wherever that
   * music went and this offset with them. Absent (or `null`, as the backend answers) is a block
   * nobody has moved.
   */
  offsetX?: number | null;
  offsetY?: number | null;
  /** How wide the block is drawn, in pixels. The words wrap inside it. */
  width?: number | null;
  /** How large the words are drawn, in pixels. Absent is the page's own size. */
  fontSize?: number | null;
  /**
   * The new sheet only (implementation 03, Phase 8A++): where the block was put, its width and style, in the new
   * sheet's units, carried as they are through every change of the list.
   */
  block?: SheetLyricBlock;
}

/** What **Copy** puts in the clipboard: a stretch of a part, in milliseconds (plan section 12). */
export interface PassageRef {
  part: string;
  fromMs: number;
  toMs: number;
}


export const sheetApi = {
  /** The sheet now, drawn for a page `width` staff spaces wide. */
  get: (audioUuid: string, width: number, signal?: AbortSignal) =>
    request<FramesSheet>(`/sheet/${audioUuid}`, { query: { width: Math.round(width) }, signal }),

  /** Start the AI on the part (or get the run already going); follow it on `progressUrl(jobId)`. */
  runLlm: (audioUuid: string, choice?: RunChoice) =>
    request<{ jobId: string; status: string }>(`/sheet/${audioUuid}/llm`, {
      method: "POST",
      ...(choice ? { body: choice } : {}),
    }),

  /** **Stop** the AI run of the part before its next request; what it wrote stays (the user, 2026-10-30). */
  stopLlm: (audioUuid: string) => request<{ stopping: boolean }>(`/sheet/${audioUuid}/llm/stop`, { method: "POST" }),

  /** **Revert** an AI run: the part as it was before it (`before` of the run's summary); one step of undo. */
  revertLlm: (audioUuid: string, version: number, width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/llm/revert`, { method: "POST", query: { width }, body: { version } }),

  /** The batches a run of Enhance with AI would make, with its cost and minutes (the preview on the sheet). */
  llmBatches: (audioUuid: string, query: BatchQuery, signal?: AbortSignal) =>
    request<BatchPlan>(`/sheet/${audioUuid}/llm/batches`, { signal, query: { ...query } }),

  progressUrl: (jobId: string) => buildUrl(`/matrix/progress/${jobId}`),

  /** Give the notes to one hand, in the notes themselves (one step of undo); the sheet drawn again. */
  moveHands: (audioUuid: string, notes: readonly string[], hand: "right" | "left", width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/hands`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: { notes, hand },
    }),

  /** One reading edit of the toolboxes (one step of undo); the sheet drawn again. A refused edit says why. */
  read: (audioUuid: string, edit: ReadingEdit, width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/reading`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: edit,
    }),

  /** Take notes off the page: they leave the notes (one step of undo); the sheet drawn again. */
  /** The picked notes a semitone (±1) or a tone (±2) up or down; `picked` names the same notes after the move. */
  shift: (audioUuid: string, notes: readonly string[], semitones: number, width: number) =>
    request<SheetEdited & { picked: string[] }>(`/sheet/${audioUuid}/shift`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: { notes, semitones },
    }),

  /**
   * **Keep this staff** (implementation 08): over the passage of the picked note, the staff it is on stays the hand's
   * staff and the other staff of that hand goes (the pentagrama extra, or the hand's notes there); one step of undo.
   */
  mainStaff: (audioUuid: string, notes: readonly string[], width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/main-staff`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: { notes },
    }),

  remove: (audioUuid: string, notes: readonly string[], width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/remove`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: { notes },
    }),

  /** **Delete the frames** `[start, end)`: their notes and their audio taken out, everything after moved earlier. */
  takeOut: (audioUuid: string, start: number, end: number, width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/take-out`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: { start, end },
    }),

  /** **Duplicate**: each picked note played again at the shorter `figure`, filling its own time (one step). */
  duplicate: (audioUuid: string, notes: readonly string[], figure: number, width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/duplicate`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: { notes, figure },
    }),

  /** **Unite**: consecutive chords of the same keys and figure become one chord of the figure that fills them. */
  unite: (audioUuid: string, notes: readonly string[], width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/unite`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: { notes },
    }),

  /** The armadura in force at a stretch, and the one with the fewest signs over it. */
  stretchKeys: (audioUuid: string, start: number, end: number, signal?: AbortSignal) =>
    request<StretchKeys>(`/sheet/${audioUuid}/stretch`, { query: { start, end }, signal }),

  /** The AI writes a stretch again with the user's words; follow the job on `progressUrl(jobId)`. */
  enhanceStretch: (audioUuid: string, stretch: StretchRequest) =>
    request<{ jobId: string; status: string }>(`/sheet/${audioUuid}/llm/stretch`, {
      method: "POST",
      body: stretch,
    }),

  /** About what each run of the Enhance with AI dialog would cost (with a range: a level of that range too). */
  llmCosts: (audioUuid: string, signal?: AbortSignal, range?: { start: number; end: number }) =>
    request<LlmCosts>(`/sheet/${audioUuid}/llm/costs`, { signal, ...(range ? { query: range } : {}) }),

  /** The AI writes a range again at a level, in place; follow the job on `progressUrl(jobId)`. */
  level: (audioUuid: string, body: LevelRequest) =>
    request<{ jobId: string; status: string }>(`/sheet/${audioUuid}/llm/level`, { method: "POST", body }),

  /** The passages of the song like the reference, found by the code (free), with the cost of a run. */
  stylePassages: (audioUuid: string, query: StyleQuery, signal?: AbortSignal) =>
    request<StylePassages>(`/sheet/${audioUuid}/llm/style`, { signal, query: { ...query } }),

  /** **Copy this style**: the AI checks the passages, then writes the first; follow the job on `progressUrl(jobId)`. */
  copyStyle: (audioUuid: string, body: StyleRequest) =>
    request<{ jobId: string; status: string }>(`/sheet/${audioUuid}/llm/style`, { method: "POST", body }),

  /** A level of the whole sheet, in a new project of My projects: open `partId`'s sheet to follow it. */
  levelCopy: (audioUuid: string, body: LevelChoice) =>
    request<LevelCopy>(`/sheet/${audioUuid}/llm/level-copy`, { method: "POST", body }),

  /** The song's chords saved with the part (a guitar guide), so Enhance with AI opens with them. */
  chords: (audioUuid: string, signal?: AbortSignal) =>
    request<{ text: string }>(`/sheet/${audioUuid}/chords`, { signal }),

  /** The history of the AI runs of the part, the latest first (implementation 04-5). */
  aiRuns: (audioUuid: string, signal?: AbortSignal) => request<AiRunShort[]>(`/sheet/${audioUuid}/llm/runs`, { signal }),

  /** One run of the history, whole: the plan, the rules, each batch's conversation and explanation. */
  aiRun: (audioUuid: string, runId: string, signal?: AbortSignal) =>
    request<AiRun>(`/sheet/${audioUuid}/llm/runs/${runId}`, { signal }),

  /** A run waiting after its first batch: write the other batches; follow the job on `progressUrl(jobId)`. */
  continueRun: (audioUuid: string, runId: string) =>
    request<{ jobId: string; status: string }>(`/sheet/${audioUuid}/llm/runs/${runId}/continue`, { method: "POST" }),

  /** Write one batch of a run again with the user's answer to the AI; one step of undo. */
  runBatchAgain: (audioUuid: string, runId: string, k: number, words: string) =>
    request<{ jobId: string; status: string }>(`/sheet/${audioUuid}/llm/runs/${runId}/batches/${k}/again`, {
      method: "POST",
      body: { words },
    }),

  /** The catalog of patterns and the patterns used when none is selected. */
  levelCatalog: (signal?: AbortSignal) => request<LevelCatalog>("/sheet/levels/catalog", { signal }),

  /** What a reading edit would leave, without storing it (the preview of Transpose figures). */
  previewRead: (audioUuid: string, edit: ReadingEdit, width: number) =>
    request<SheetPreview>(`/sheet/${audioUuid}/reading`, {
      method: "POST",
      query: { width: Math.round(width), preview: true },
      body: edit,
    }),

  /** Transpose notes: every note of the part moved, the sheet with it (one step of undo); `preview` writes nothing. */
  transpose: (audioUuid: string, semitones: number, width: number, preview = false) =>
    request<SheetEdited & SheetPreview>(`/sheet/${audioUuid}/transpose`, {
      method: "POST",
      query: { width: Math.round(width), ...(preview ? { preview: true } : {}) },
      body: { semitones },
    }),

  /** A note added on the keyboard panel, into the notes (one step of undo); the sheet drawn again. */
  addNote: (
    audioUuid: string,
    note: { frame: number; midi: number; hand: "right" | "left"; lengthMs?: number },
    width: number,
  ) =>
    request<SheetEdited>(`/sheet/${audioUuid}/add`, {
      method: "POST",
      query: { width: Math.round(width) },
      body: note,
    }),

  /** The sheet on paper: whole lines dealt onto pages `height` staff spaces high (`first` for page one). */
  pages: (
    audioUuid: string,
    paper: { width: number; height: number; first: number; gap: number },
    signal?: AbortSignal,
  ) =>
    request<{ pages: SheetPage[] }>(`/sheet/${audioUuid}/pages`, {
      query: {
        width: Math.round(paper.width * 10) / 10,
        height: Math.round(paper.height * 10) / 10,
        first: Math.round(paper.first * 10) / 10,
        gap: Math.round(paper.gap * 10) / 10,
      },
      signal,
    }),

  /** Paste a copied passage at `atMs`, or over `[atMs, replaceToMs)`: its notes, sheet and audio (one step of undo). */
  paste: (
    audioUuid: string,
    body: { source: { part: string; fromMs: number; toMs: number }; atMs: number; replaceToMs?: number },
    width: number,
  ) =>
    request<SheetEdited>(`/sheet/${audioUuid}/paste`, {
      method: "POST",
      query: { width: Math.round(width) },
      body,
    }),

  /** Take the last step of the part back, or put it again; the sheet drawn again. */
  walk: (audioUuid: string, to: "undo" | "redo", width: number) =>
    request<SheetEdited>(`/sheet/${audioUuid}/${to}`, { method: "POST", query: { width: Math.round(width) } }),

  /**
   * The pasted lyrics and the pool of the part (the Lyrics tab's **Save lyrics**): the song's words, kept in
   * `project.json` and not in the sheet, so they outlive a new transcription. `pool` is `null` until saved there.
   */
  words: (audioUuid: string, signal?: AbortSignal) =>
    request<SheetWords>(`/sheet/${audioUuid}/words`, { signal }),

  /** Save the pasted lyrics and the pool with the part. An empty text removes them. */
  saveWords: (audioUuid: string, text: string, pool: readonly string[], signal?: AbortSignal) =>
    request<SheetWords>(`/sheet/${audioUuid}/words`, { method: "PUT", body: { text, pool }, signal }),
};
