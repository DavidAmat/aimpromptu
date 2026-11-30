/**
 * The note toolbox of the new sheet (implementations 03, Phases 6 and 7): what can be said about the notes picked on
 * it. Every control writes at once (no Save) and is one step of undo; the sheet comes back drawn again.
 *
 * - **The figures**: the seven shapes; one is pressed when every picked chord prints it. Pressing one sets the
 *   figure by hand (the rule keeps it, and it is never a grace note); ⌫ gives the chords back the rule's figure.
 * - **Alteration** (the user, 2026-10-30), for notes written with a sharp or a flat (or a double one): the same key
 *   under another name, pressed by hand (La-# 4 as Si-b 4 in a key of sharps); the spelling rule then keeps it, and ⌫
 *   gives the notes back the spelling of the key. On a sheet read from a PDF (implementation 08) the row is there for
 *   every note, natural ones too, and each button says the name it writes (Sol 5 offers Fa-## 5 and La-bb 5).
 * - **Staff** (implementation 08), on a printed sheet with a pentagrama extra: **Keep this staff** on a note of the
 *   pentagrama extra, or of its hand inside one of its passages, keeps that staff for the passage and removes the
 *   other staff of the hand there (one step of undo). A note of the pentagrama extra is not a note of the part: picked
 *   alone, the toolbox shows this row only; picked with hand notes, the other rows act on the hand notes.
 * - **Finger** 1 to 5: one number on every picked note, or on a single chord one number per note (the smallest from
 *   the lowest note up in the right hand, the largest in the left).
 * - **Hand** Right / Left: written into the notes (Phase 6).
 * - **Beam**: join the picked notes as one group (pressed again, the beam goes away); cut the group in front of the
 *   first one, or join it to the group before.
 * - **Grace**: write the picked notes as grace notes of the next note of their hand, or as normal notes, whatever the
 *   grace rule says (the user's switch, Phase 7); ⌫ back to the rule.
 * - **Duplicate** (the user, 2026-10-30): the picked notes played again at a shorter figure, filling their own time
 *   (a negra into two corcheas, four semicorcheas); the same shapes as the figures above. **Unite**, the opposite:
 *   consecutive chords of the same keys become one chord of the figure that fills them (two semicorcheas into a
 *   corchea), whatever their figures (the user, 2026-10-30: a corchea and a negra unite too; when their sum is no
 *   figure, the backend takes the nearer one to the time they fill). Both change the notes (the piano matrix
 *   notation) and are one step of undo.
 * - **Marks**: a trill, a mordent or a turn over picked onsets that follow one another (the first one is written,
 *   the others are played inside it); a rolled chord; a fermata. Pressed again, the mark goes away.
 * - **Move** (the user's request of 2026-10-30): the picked notes a semitone (**ST**) or a tone (**T**) up (+1) or
 *   down (-1), in the notes and on the sheet; each press is one step of undo and the notes stay picked, so three
 *   presses of +1 T move them three tones.
 * - 🗑 takes the notes off the page (Delete): they leave the notes, and undo brings them back.
 * - **The keyboard** (the user's request of 2026-10-26, Phase 8A), when the picked notes are in one column: the
 *   column's keys lit in their hand's colour, both hands. A dark key adds a note to the column, in the picked hand
 *   and as long as its chord; a lit key takes that note off. Each press is one step of undo. Notes picked in several
 *   columns show no keyboard: like the keyboard panel, it is the chord of one moment. ⌘ (or Control, or Shift) and
 *   a click on a lit key picks that note or lets it go (the user's request of 2026-10-26): the picked notes' keys
 *   keep their full colour with a dot (the other lit keys turn pale), and **Hand** then moves only them. A note added
 *   on the keyboard is the one picked after.
 *
 * The title bar hands the selection to the range toolbox (*Select the frames of these notes*) and asks the AI to write
 * the stretch of these notes again with the user's words. The panel is the old one's: titled with the note's printed
 * name (`Do-# 5`) or the number of notes, the time under it, dragged by its title bar.
 */

import { useEffect, useRef } from "react";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import ButtonGroup from "@mui/material/ButtonGroup";
import CircularProgress from "@mui/material/CircularProgress";
import Divider from "@mui/material/Divider";
import Stack from "@mui/material/Stack";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import BackspaceIcon from "@mui/icons-material/BackspaceOutlined";
import ContentCopyIcon from "@mui/icons-material/ContentCopyOutlined";
import ContentCutIcon from "@mui/icons-material/ContentCutOutlined";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutlineOutlined";
import CallMergeIcon from "@mui/icons-material/CallMerge";
import LinkIcon from "@mui/icons-material/LinkOutlined";
import SwapHorizIcon from "@mui/icons-material/SwapHorizOutlined";
import type { ExtraStaff, ReadingEdit, SheetNote } from "../../../../api";
import FigureGlyph from "../../../../components/time/FigureGlyph";
import { FIGURE_SHORT } from "../../../../music/figures";
import { spanishNoteName, spanishNoteShort } from "../../../../music/noteNames";
import { keepKeyInView } from "../../../../piano/keyPositions";
import { IconAction, Logo, MiniKeys, Segmented, Toolbox } from "../../../../ui";
import { HAND_COLOUR, formatSeconds } from "../sheetConstants";
import {
  CHORD_ORNAMENTS,
  FIGURES,
  FINGERS,
  SPAN_ORNAMENTS,
  chordOf,
  frameOf,
  handColumns,
  handForKey,
  midiOf,
  onExtraStaff,
  oneColumn,
  passageAt,
} from "./readingTools";

type Hand = SheetNote["hand"];

/** The Move buttons, row by row: +1 then -1, a semitone (ST) then a tone (T). */
const SHIFTS = [
  { semitones: 1, label: "+1", title: "A semitone up" },
  { semitones: 2, label: "+1", title: "A tone up" },
  { semitones: -1, label: "-1", title: "A semitone down" },
  { semitones: -2, label: "-1", title: "A tone down" },
];

/** A row of the toolbox: a short label, then its controls (as the old note toolbox). */
function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Stack direction="row" spacing={0.5} sx={{ alignItems: "center", flexWrap: "wrap", rowGap: 0.5 }}>
      <Typography variant="body2" color="text.secondary" sx={{ minWidth: 52 }}>
        {label}
      </Typography>
      {children}
    </Stack>
  );
}

/** An ornament as the page prints it: a short word in the serif italic of the marks. */
function MarkGlyph({ text }: { text: string }) {
  return (
    <Box component="span" sx={{ fontFamily: "serif", fontStyle: "italic", fontWeight: 700, fontSize: 15, lineHeight: 1, px: 0.25 }}>
      {text}
    </Box>
  );
}

/** `C#5` as the sheet prints it, in solfège: `Do-# 5` (a double sharp or flat: `Do-## 5`, `Si-bb 4`). */
function printedName(pitch: string): string {
  const match = /^([A-G])(#{0,2}|b{0,2})(-?\d+)$/.exec(pitch);
  if (!match) return pitch;
  const [, letter, sign, octave] = match;
  if (sign.length === 2) return `${spanishNoteName({ letter, accidental: 0, octave: Number(octave) }).split(" ")[0]}-${sign} ${octave}`;
  return spanishNoteName({ letter, accidental: sign === "#" ? 1 : sign === "b" ? -1 : 0, octave: Number(octave) });
}

/** A sharp, a flat or a natural sign, upright and as large as a figure. */
function AlterGlyph({ text }: { text: string }) {
  return (
    <Box component="span" sx={{ fontFamily: "serif", fontWeight: 700, fontSize: 20, lineHeight: 1, px: 0.25 }}>
      {text}
    </Box>
  );
}

const STEP_PC: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };

/** The alterations a key may be written with: double flat to double sharp. */
const ALTERS: { alter: number; glyph: string; words: string }[] = [
  { alter: -2, glyph: "♭♭", words: "a double flat" },
  { alter: -1, glyph: "♭", words: "a flat" },
  { alter: 0, glyph: "♮", words: "no alteration" },
  { alter: 1, glyph: "♯", words: "a sharp" },
  { alter: 2, glyph: "×", words: "a double sharp" },
];

/** The key `midi` written with `alter` (`B4` with -1 is `Bb4`... `A#4` with 1), or `null` when no letter does. */
function spelledAs(midi: number, alter: number): string | null {
  for (const letter of "CDEFGAB") {
    const octave = Math.floor((midi - alter - STEP_PC[letter]!) / 12) - 1;
    if (12 * (octave + 1) + STEP_PC[letter]! + alter === midi) {
      return `${letter}${alter > 0 ? "#".repeat(alter) : "b".repeat(-alter)}${octave}`;
    }
  }
  return null;
}

/** The alteration a note is printed with, from its pitch (`Bb4` -1, `C##5` 2). */
function alterOf(pitch: string): number {
  const sign = /^[A-G](#{0,2}|b{0,2})-?\d+$/.exec(pitch)?.[1] ?? "";
  return sign.startsWith("#") ? sign.length : -sign.length;
}

/**
 * The picked column's chord on a small keyboard: a dark key adds a note there, a lit key takes it off, and ⌘ and a
 * click on a lit key picks that note or lets it go (the picked ones dotted).
 */
function ChordKeys({
  picked,
  column,
  onKey,
  disabled,
  why,
}: {
  picked: readonly SheetNote[];
  /** Every note of the picked column, both hands. */
  column: readonly SheetNote[];
  onKey: (midi: number, add: boolean) => void;
  disabled: boolean;
  why: string | undefined;
}) {
  const scroller = useRef<HTMLDivElement | null>(null);
  const keys = column.map((note) => midiOf(note.ref));
  const middle = keys.length > 0 ? Math.round((Math.min(...keys) + Math.max(...keys)) / 2) : null;
  const frame = column.length > 0 ? frameOf(column[0]!.ref) : null;
  // The chord in view when another column is picked (a key pressed keeps the place: the chord stays in view).
  useEffect(() => keepKeyInView(scroller.current, middle, 0.5), [frame, middle]);
  const colours: Record<number, string> = {};
  for (const note of column) colours[midiOf(note.ref)] = HAND_COLOUR[note.hand];
  const title = (midi: number) => {
    if (why) return `${spanishNoteShort(midi)}. ${why}`;
    const lit = column.find((note) => midiOf(note.ref) === midi);
    if (lit) return `${spanishNoteShort(midi)}, ${lit.hand} hand: take it off. ⌘-click: pick it or let it go`;
    return `${spanishNoteShort(midi)}: add it to the ${handForKey(midi, picked, column)} hand`;
  };
  return (
    <Box
      ref={scroller}
      role="group"
      aria-label="The keys of this chord"
      sx={{ overflowX: "auto", maxWidth: "100%", borderRadius: 1, opacity: disabled ? 0.5 : 1 }}
      data-chord-keys
    >
      <MiniKeys
        colours={colours}
        picked={new Set(picked.map((note) => midiOf(note.ref)))}
        onPress={onKey}
        title={title}
        disabled={disabled}
        octaves
      />
    </Box>
  );
}

export function FramesNoteToolbox({
  picked,
  notes,
  at,
  frameMs = 40,
  onClose,
  onMoveHand,
  onEdit,
  onRemove,
  onDuplicate,
  onUnite,
  onShift,
  onChordKey,
  onSelectFrames,
  onEnhance,
  onCopy,
  onKeepStaff,
  printed = false,
  extraStaff = null,
  busy,
  locked,
}: {
  /** The refs picked (`"<frame>:<midi>"`, `"<frame>:<midi>:3"` on the pentagrama extra). */
  picked: readonly string[];
  /** Every drawn note, by ref. */
  notes: ReadonlyMap<string, SheetNote>;
  /** Where the panel opens, beside the notes. */
  at: { x: number; y: number } | undefined;
  frameMs?: number;
  onClose: () => void;
  onMoveHand: (hand: Hand) => void;
  /** One reading edit on the picked notes (the refs are added by the page). */
  onEdit: (edit: Omit<ReadingEdit, "notes">) => void;
  onRemove: () => void;
  /** **Duplicate** the picked notes into the shorter `figure`. */
  onDuplicate: (figure: number) => void;
  /** **Unite** the picked chords into one. */
  onUnite: () => void;
  /** Move the picked notes this many semitones (±1 a semitone, ±2 a tone). */
  onShift: (semitones: number) => void;
  /** A key of the chord keyboard pressed: add that key to the picked column, or take it off; with `add`, pick it. */
  onChordKey: (midi: number, add: boolean) => void;
  /** Hand the selection to the range toolbox: the frames these notes cover. */
  onSelectFrames: () => void;
  /** Ask the AI to write the stretch of these notes again (`null`: the AI cannot be asked here). */
  onEnhance: (() => void) | null;
  /** **Copy** the frames these notes cover, for a Paste anywhere (Phase 8B). */
  onCopy: () => void;
  /** **Keep this staff**: the staff of the picked notes stays over their passage, the other staff of the hand goes. */
  onKeepStaff: () => void;
  /** A sheet read from a PDF: the Alteration row offers the other names of every note. */
  printed?: boolean;
  /** The pentagrama extra of a printed sheet, or `null`. */
  extraStaff?: ExtraStaff | null;
  /** An edit is on its way. */
  busy: boolean;
  /** Why the notes cannot be changed now (the AI is writing the sheet), or `null`. */
  locked: string | null;
}) {
  const found = picked.map((ref) => notes.get(ref)).filter((note): note is SheetNote => note !== undefined);
  // The notes of the part picked (the rows below act on them), and those of the pentagrama extra.
  const known = found.filter((note) => !onExtraStaff(note));
  const extraOnly = known.length === 0 && found.length > 0;
  // Keep this staff: notes of the pentagrama extra, or notes of its hand inside one of its passages (not both).
  const keepable =
    extraOnly ||
    (extraStaff !== null &&
      known.length === found.length &&
      known.length > 0 &&
      known.every((note) => note.hand === extraStaff.hand && passageAt(extraStaff, frameOf(note.ref)) !== null));
  const frames = found.map((note) => frameOf(note.ref)).sort((a, b) => a - b);
  const first = frames[0];
  const last = frames[frames.length - 1];
  const time = (frame: number) => formatSeconds((frame * frameMs) / 1000);
  const hands = new Set(known.map((note) => note.hand));
  const handNow: Hand | "mixed" = hands.size === 1 ? [...hands][0]! : "mixed";
  const off = busy || locked !== null;
  const why = locked ?? undefined;

  // The chords the picked notes belong to: a figure, a beam, a grace note and an ornament belong to a chord.
  const all = [...notes.values()].filter((note) => !onExtraStaff(note));
  const chordKeys = [...new Set(known.map(chordOf))];
  const chords = chordKeys.map((key) => all.filter((note) => chordOf(note) === key));
  const heads = chords.map((chord) => chord[0]!).filter(Boolean);
  const figures = new Set(heads.map((note) => (note.grace ? null : note.figure)));
  const figureNow = figures.size === 1 ? [...figures][0] : null;
  const anyFixed = known.some((note) => note.fixed);
  // Alteration: shown for notes written with a sharp or a flat, or spelled by hand; on a printed sheet, for every note,
  // each button with the name it writes and the name printed now left out.
  const midiOf = (note: SheetNote) => Number(note.ref.split(":")[1]);
  const altered = printed ? known.length > 0 : known.some((note) => alterOf(note.pitch) !== 0 || note.spelled);
  const altersNow = new Set(known.map((note) => alterOf(note.pitch)));
  const alterNow = altersNow.size === 1 ? [...altersNow][0]! : null;
  const anySpelled = known.some((note) => note.spelled);
  const alterOptions = ALTERS.filter(
    ({ alter }) => known.every((note) => spelledAs(midiOf(note), alter) !== null) && !(printed && alterNow === alter),
  );
  /** The name an alteration writes: one note with its octave; several, the name they share without it (or none). */
  const writtenName = (alter: number): string | null => {
    const names = new Set(
      known.map((note) => {
        const name = printedName(spelledAs(midiOf(note), alter) ?? "");
        return known.length === 1 ? name : name.replace(/ -?\d+$/, "");
      }),
    );
    return names.size === 1 ? [...names][0]! : null;
  };
  // Duplicate: the figures shorter than the picked chords', up to 16 copies of a note.
  const shorter = figureNow ? FIGURES.filter(({ figure }) => figure > figureNow && figure / figureNow <= 16) : [];
  // Unite: two or more chords of one hand, any figures, become one chord of the figure that fills them. Their sum, in
  // negras, names the figure when it is one; otherwise the backend chooses by the time they fill.
  const unitable = chords.length >= 2 && heads.every((note) => !note.grace);
  const sum = heads.reduce((total, note) => total + (note.figure ? 4 / note.figure : Number.NaN), 0);
  const unitedFigure = unitable ? (FIGURES.find(({ figure }) => Math.abs(4 / figure - sum) < 1e-6) ?? null) : null;
  const oneChord = chords.length === 1 && known.length > 1 ? chords[0]! : null;
  const fingersNow = new Set(known.map((note) => note.finger).filter((finger): finger is number => finger !== null));

  // Beams: one hand, notes that follow one another.
  const oneHand = handNow !== "mixed";
  const columns = oneHand ? handColumns(all)[handNow] : [];
  const picks = [...new Set(heads.filter((note) => !note.grace).map((note) => frameOf(note.ref)))].sort((a, b) => a - b);
  const beams = new Set(heads.map((note) => note.beam));
  const oneGroup = beams.size === 1 && [...beams][0] !== null ? [...beams][0]! : null;
  const groupSize = oneGroup === null ? 0 : new Set(all.filter((note) => note.beam === oneGroup).map(chordOf)).size;
  const joinedHere = oneGroup !== null && groupSize === chords.length;
  const beamable = oneHand && picks.length >= 2 && heads.every((note) => !note.grace && (note.figure ?? 0) >= 8);
  const firstPick = picks[0];
  const before = firstPick === undefined ? undefined : columns[columns.indexOf(firstPick) - 1];
  const beamOf = (frame: number | undefined) =>
    frame === undefined ? null : (all.find((note) => note.hand === handNow && !note.grace && frameOf(note.ref) === frame)?.beam ?? null);
  const startsGroup = firstPick !== undefined && beamOf(firstPick) !== beamOf(before) && beamOf(before) !== null;

  const graceNow = heads.length > 0 && heads.every((note) => note.grace);
  const anyGraceRule = known.some((note) => note.graceRule !== null);
  // A printed short trill (a sheet read from a PDF) is a trill for the toolbox.
  const marked = (note: (typeof heads)[number], kind: string) =>
    note.ornaments.includes(kind) || (kind === "trill" && note.ornaments.includes("shorttrill"));
  const hasMark = (kind: string) => heads.length > 0 && heads.every((note) => marked(note, kind));

  // The keyboard: the picked notes' one column, both hands.
  const columnFrame = oneColumn(known);
  const columnNotes = columnFrame === null ? [] : all.filter((note) => frameOf(note.ref) === columnFrame);

  const staffRow = keepable ? (
    <Row label="Staff">
      <Tooltip title={why ?? "Remove the other staff of this hand here"}>
        <span>
          <Button size="small" variant="outlined" disabled={off} onClick={onKeepStaff} data-testid="keep-staff">
            Keep this staff
          </Button>
        </span>
      </Tooltip>
    </Row>
  ) : null;

  if (extraOnly) {
    return (
      <Toolbox
        open
        title={found.length === 1 ? printedName(found[0]!.pitch) : `${found.length} notes`}
        subtitle={first === undefined ? undefined : first === last ? time(first) : `${time(first)} – ${time(last)}`}
        initialPosition={at ?? { x: 420, y: 140 }}
        onClose={onClose}
      >
        <Stack spacing={1.25} data-frames-note-toolbox>
          {staffRow}
        </Stack>
      </Toolbox>
    );
  }

  return (
    <Toolbox
      open={known.length > 0}
      title={known.length === 1 ? printedName(known[0].pitch) : `${known.length} notes`}
      subtitle={first === undefined ? undefined : first === last ? time(first) : `${time(first)} – ${time(last)}`}
      initialPosition={at ?? { x: 420, y: 140 }}
      onClose={onClose}
      headerAction={
        <>
          {onEnhance ? (
            <IconAction
              title="Enhance these notes with AI, with your own words"
              icon={<Logo height={20} />}
              onClick={onEnhance}
              disabled={off}
              disabledTitle={why}
              data-testid="notes-enhance"
            />
          ) : null}
          <IconAction
            title="Copy the frames of these notes"
            shortcut="⌘C"
            icon={<ContentCopyIcon fontSize="small" />}
            onClick={onCopy}
            data-testid="notes-copy"
          />
          <IconAction
            title="Select the frames of these notes"
            icon={<SwapHorizIcon fontSize="small" />}
            onClick={onSelectFrames}
            data-testid="notes-to-frames"
          />
        </>
      }
    >
      <Stack spacing={1.25} data-frames-note-toolbox>
        {columnFrame !== null ? (
          <>
            <ChordKeys picked={known} column={columnNotes} onKey={onChordKey} disabled={off} why={why} />
            <Divider />
          </>
        ) : null}

        {/* The figures, as the shapes they print as; nothing moves in time. */}
        <Stack direction="row" spacing={0.25} sx={{ alignItems: "center", flexWrap: "wrap", rowGap: 0.5 }}>
          {FIGURES.map(({ figure, name }) => (
            <IconAction
              key={figure}
              title={`Write ${chords.length === 1 ? "as a" : `all ${chords.length} chords as a`} ${FIGURE_SHORT[name].toLowerCase()}`}
              icon={<FigureGlyph figure={name} size={22} />}
              active={figureNow === figure}
              disabled={off}
              disabledTitle={why}
              onClick={() => onEdit({ action: "figure", value: figure })}
              data-testid={`figure-${figure}`}
            />
          ))}
          <IconAction
            title="Back to the figures of the rule"
            icon={<BackspaceIcon fontSize="small" />}
            disabled={off || !anyFixed}
            disabledTitle={why ?? "No figure here was set by hand"}
            onClick={() => onEdit({ action: "figure", value: null })}
          />
        </Stack>

        <Divider />

        <Row label="Finger">
          <ButtonGroup size="small" disabled={off}>
            {FINGERS.map((finger) => (
              <Tooltip
                key={finger}
                title={
                  oneChord
                    ? `Finger ${finger}. Press up to ${oneChord.length} numbers, one per note`
                    : `Finger ${finger} on every note picked`
                }
              >
                <Button
                  variant={fingersNow.has(finger) ? "contained" : "outlined"}
                  onClick={() => {
                    const now = [...fingersNow];
                    const next = oneChord
                      ? now.includes(finger)
                        ? now.filter((one) => one !== finger)
                        : [...now, finger].slice(-oneChord.length)
                      : now.length === 1 && now[0] === finger
                        ? []
                        : [finger];
                    onEdit({ action: "finger", value: next });
                  }}
                  data-finger={finger}
                  sx={{ minWidth: 32, px: 0 }}
                >
                  {finger}
                </Button>
              </Tooltip>
            ))}
          </ButtonGroup>
          <IconAction
            title="Remove the finger numbers"
            icon={<BackspaceIcon fontSize="small" />}
            disabled={off || fingersNow.size === 0}
            disabledTitle={why}
            onClick={() => onEdit({ action: "finger", value: [] })}
          />
        </Row>

        {/*
          Which hand plays them, written into the notes: a note's figure is its length up to the next note of its
          hand, so its neighbours may change figure too. The AI may change it again on its next run.
        */}
        {altered ? (
          <Row label="Alteration">
            {printed
              ? alterOptions.map(({ alter, glyph, words }) => {
                  const name = writtenName(alter);
                  return (
                    <Tooltip
                      key={alter}
                      title={why ?? (known.length === 1 ? `Write as ${name}` : `Write ${known.length} notes with ${words}`)}
                    >
                      <span>
                        <Button
                          size="small"
                          variant="outlined"
                          disabled={off}
                          onClick={() => onEdit({ action: "alter", value: alter })}
                          data-testid={`alter-${alter}`}
                          sx={{ minWidth: 40, textTransform: "none" }}
                        >
                          {name ?? glyph}
                        </Button>
                      </span>
                    </Tooltip>
                  );
                })
              : alterOptions.map(({ alter, glyph, words }) => (
                  <IconAction
                    key={alter}
                    title={
                      known.length === 1
                        ? `Write as ${printedName(spelledAs(midiOf(known[0]!), alter) ?? "")}`
                        : `Write ${known.length} notes with ${words}`
                    }
                    icon={<AlterGlyph text={glyph} />}
                    active={alterNow === alter}
                    disabled={off}
                    disabledTitle={why}
                    onClick={() => onEdit({ action: "alter", value: alter })}
                    data-testid={`alter-${alter}`}
                  />
                ))}
            {!printed || anySpelled ? (
              <IconAction
                title="Back to the spelling of the key"
                icon={<BackspaceIcon fontSize="small" />}
                disabled={off || !anySpelled}
                disabledTitle={why ?? "The spelling of these notes follows the key"}
                onClick={() => onEdit({ action: "alter", value: null })}
              />
            ) : null}
          </Row>
        ) : null}

        {staffRow}

        <Row label="Hand">
          <Segmented<Hand | "mixed">
            label="Which hand plays these notes"
            value={handNow}
            disabled={off}
            options={[
              { value: "right", label: "Right", tooltip: locked ?? "Play with the right hand" },
              { value: "left", label: "Left", tooltip: locked ?? "Play with the left hand" },
            ]}
            onChange={(side) => {
              if (side !== "mixed" && side !== handNow) onMoveHand(side);
            }}
          />
          {busy ? <CircularProgress size={14} sx={{ ml: 1 }} /> : null}
        </Row>

        <Row label="Move">
          <Box
            data-shift-buttons
            sx={{ display: "grid", gridTemplateColumns: "repeat(2, 40px)", gap: 0.5, alignItems: "center", justifyItems: "center" }}
          >
            <Typography variant="caption" color="text.secondary">
              ST
            </Typography>
            <Typography variant="caption" color="text.secondary">
              T
            </Typography>
            {SHIFTS.map(({ semitones, label, title }) => (
              <Tooltip key={semitones} title={why ?? title}>
                <span>
                  <Button
                    size="small"
                    variant="outlined"
                    disabled={off}
                    onClick={() => onShift(semitones)}
                    data-shift={semitones}
                    sx={{ minWidth: 40, px: 0 }}
                  >
                    {label}
                  </Button>
                </span>
              </Tooltip>
            ))}
          </Box>
        </Row>

        <Row label="Beam">
          <IconAction
            title={joinedHere ? "Remove the beam" : "Beam these notes as one group"}
            disabledTitle={why ?? "Pick two or more notes of one hand, all a corchea or shorter"}
            icon={<LinkIcon fontSize="small" />}
            active={joinedHere}
            disabled={off || (!beamable && !joinedHere)}
            onClick={() => onEdit({ action: "beam-join" })}
            data-testid="beam-join"
          />
          <IconAction
            title={startsGroup ? "Join to the beam before" : "Start a new beam here"}
            disabledTitle={why ?? "Pick a note of one hand"}
            icon={<ContentCutIcon fontSize="small" />}
            active={startsGroup}
            disabled={off || !oneHand || picks.length === 0}
            onClick={() => onEdit({ action: "beam-break" })}
            data-testid="beam-break"
          />
        </Row>

        <Row label="Grace">
          <IconAction
            title={graceNow ? "Write as normal notes" : "Write as grace notes of the next note"}
            disabledTitle={why}
            icon={<FigureGlyph figure="corchea" size={graceNow ? 22 : 15} />}
            active={graceNow}
            disabled={off}
            onClick={() => onEdit({ action: "grace", value: graceNow ? "off" : "on" })}
            data-testid="grace"
          />
          <IconAction
            title="Back to the grace rule"
            icon={<BackspaceIcon fontSize="small" />}
            disabled={off || !anyGraceRule}
            disabledTitle={why ?? "These notes follow the grace rule"}
            onClick={() => onEdit({ action: "grace", value: null })}
          />
        </Row>

        <Row label="Duplicate">
          {shorter.length === 0 ? (
            <Typography variant="caption" color="text.secondary">
              {figureNow ? "No shorter figure" : "Pick notes of one figure"}
            </Typography>
          ) : (
            shorter.map(({ figure, name }) => {
              const copies = figure / figureNow!;
              return (
                <IconAction
                  key={figure}
                  title={`Duplicate into ${copies} ${FIGURE_SHORT[name].toLowerCase()}s`}
                  icon={<FigureGlyph figure={name} size={22} />}
                  disabled={off}
                  disabledTitle={why}
                  onClick={() => onDuplicate(figure)}
                  data-testid={`duplicate-${figure}`}
                />
              );
            })
          )}
        </Row>

        <Row label="Unite">
          <IconAction
            title={unitedFigure ? `Unite ${chords.length} into a ${FIGURE_SHORT[unitedFigure.name].toLowerCase()}` : `Unite ${chords.length} chords into one`}
            disabledTitle={why ?? "Pick two or more chords of one hand that follow one another, the same keys"}
            icon={unitedFigure ? <FigureGlyph figure={unitedFigure.name} size={22} /> : <CallMergeIcon fontSize="small" />}
            disabled={off || !oneHand || !unitable}
            onClick={onUnite}
            data-testid="unite"
          />
        </Row>

        <Row label="Marks">
          {SPAN_ORNAMENTS.map(({ kind, glyph, title }) => (
            <IconAction
              key={kind}
              title={hasMark(kind) ? `Print the ${kind} as notes` : title}
              disabledTitle={why ?? "Pick notes of one hand"}
              icon={<MarkGlyph text={glyph} />}
              active={hasMark(kind)}
              disabled={off || !oneHand}
              onClick={() => onEdit({ action: "ornament", value: kind })}
              data-testid={`ornament-${kind}`}
            />
          ))}
          <Divider orientation="vertical" flexItem sx={{ mx: 0.5 }} />
          {CHORD_ORNAMENTS.map(({ kind, glyph, title }) => (
            <IconAction
              key={kind}
              title={hasMark(kind) ? `Remove the ${kind === "arpeggio" ? "rolled chord" : "fermata"}` : title}
              disabledTitle={why}
              icon={<MarkGlyph text={glyph} />}
              active={hasMark(kind)}
              disabled={off}
              onClick={() => onEdit({ action: "ornament", value: kind })}
              data-testid={`ornament-${kind}`}
            />
          ))}
        </Row>

        <Divider />

        <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
          <IconAction
            title={`Take ${known.length === 1 ? "this note" : `these ${known.length} notes`} off the page`}
            shortcut="Delete"
            icon={<DeleteOutlineIcon />}
            danger
            disabled={off}
            disabledTitle={why}
            onClick={onRemove}
            data-testid="notes-remove"
          />
          {known.length > 1 ? (
            <Typography variant="body2" color="text.secondary">
              {oneChord
                ? oneChord.length > known.length
                  ? `${known.length} notes of a chord of ${oneChord.length}`
                  : `One chord of ${oneChord.length}`
                : `${chords.length} chords`}
            </Typography>
          ) : null}
        </Stack>
      </Stack>
    </Toolbox>
  );
}

export default FramesNoteToolbox;
