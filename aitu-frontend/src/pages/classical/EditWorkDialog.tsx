/**
 * **Edit details** of a classical work (implementation 09, Phase 6, section 3.4): the title, the composer and the genre
 * (both suggest what already exists), the opus, the number, the key and the catalogue number. Only what changed is sent;
 * a save with no change still goes through, because any save takes the work's **Check** mark off. A composer or genre
 * that the score does not print says so under its field.
 */

import { useState, type FormEvent } from "react";
import Alert from "@mui/material/Alert";
import Autocomplete from "@mui/material/Autocomplete";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import { classicalApi, type WorkChanges, type WorkRow } from "../../api";
import { PillButton } from "../../ui";
import { said } from "../library/shared";

/** Where a name is not in the score: the file's folder or name, or nothing at all. */
const NOT_PRINTED = new Set(["folder", "filename", "none"]);

interface Values {
  title: string;
  composer: string;
  genre: string;
  opus: string;
  number: string;
  musicalKey: string;
  catalogue: string;
}

const valuesOf = (work: WorkRow): Values => ({
  title: work.title,
  composer: work.composer,
  genre: work.genre,
  opus: work.opus ?? "",
  number: work.number ?? "",
  musicalKey: work.musicalKey ?? "",
  catalogue: work.catalogue ?? "",
});

const REQUIRED: (keyof Values)[] = ["title", "composer", "genre"];

export function EditWorkDialog({
  work,
  composers,
  genres,
  onClose,
  onSaved,
}: {
  work: WorkRow;
  /** Every composer and genre that exists, for the suggestions. */
  composers: readonly string[];
  genres: readonly string[];
  onClose: () => void;
  /** The saved row. */
  onSaved: (saved: WorkRow) => void;
}) {
  const initial = valuesOf(work);
  const [values, setValues] = useState<Values>(initial);
  const [touched, setTouched] = useState<Set<keyof Values>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (key: keyof Values, value: string) => setValues((now) => ({ ...now, [key]: value }));
  const touch = (key: keyof Values) => setTouched((now) => new Set(now).add(key));
  const blank = (key: keyof Values) => REQUIRED.includes(key) && values[key].trim() === "";
  const valid = !REQUIRED.some(blank);

  const save = async () => {
    if (!valid || busy) return;
    const changes: WorkChanges = {};
    for (const key of Object.keys(values) as (keyof Values)[]) {
      const next = values[key].trim();
      if (next !== initial[key].trim()) changes[key] = next;
    }
    setBusy(true);
    setError(null);
    try {
      onSaved(await classicalApi.update(work.projectId, changes));
    } catch (caught) {
      setError(said(caught, "The details could not be saved."));
      setBusy(false);
    }
  };

  const field = (key: keyof Values, label: string, extra?: string) => (
    <TextField
      fullWidth
      label={label}
      value={values[key]}
      onChange={(event) => set(key, event.target.value)}
      onBlur={() => touch(key)}
      error={touched.has(key) && blank(key)}
      helperText={touched.has(key) && blank(key) ? "Required" : extra}
      slotProps={{ htmlInput: { maxLength: key === "title" ? 300 : 200 } }}
    />
  );

  const suggest = (key: "composer" | "genre", label: string, options: readonly string[], source: string) => (
    <Autocomplete
      freeSolo
      fullWidth
      options={options}
      inputValue={values[key]}
      onInputChange={(_, value) => set(key, value)}
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          onBlur={() => touch(key)}
          error={touched.has(key) && blank(key)}
          helperText={touched.has(key) && blank(key) ? "Required" : NOT_PRINTED.has(source) ? "Not printed in the score" : undefined}
        />
      )}
    />
  );

  return (
    <Dialog
      open
      onClose={busy ? undefined : onClose}
      maxWidth="sm"
      fullWidth
      slotProps={{ paper: { component: "form", onSubmit: (event: FormEvent) => { event.preventDefault(); void save(); } } }}
      data-testid="edit-work"
    >
      <DialogTitle>Edit details</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          {field("title", "Title")}
          <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
            {suggest("composer", "Composer", composers, work.composerSource)}
            {suggest("genre", "Genre", genres, work.genreSource)}
          </Stack>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
            {field("opus", "Opus")}
            {field("number", "Number")}
          </Stack>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
            {field("musicalKey", "Key")}
            {field("catalogue", "Catalogue")}
          </Stack>
          {error ? <Alert severity="error">{error}</Alert> : null}
        </Stack>
      </DialogContent>
      <DialogActions>
        <PillButton kind="quiet" onClick={onClose} disabled={busy}>
          Cancel
        </PillButton>
        <PillButton kind="primary" type="submit" disabled={!valid} busy={busy} data-testid="edit-work-save">
          Save
        </PillButton>
      </DialogActions>
    </Dialog>
  );
}

export default EditWorkDialog;
