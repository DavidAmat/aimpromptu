/**
 * **Settings** (`/settings`, implementation 10, Phase 2, section D7): where the user tunes the piano sound of the app by
 * ear and saves it. Every score the user plays afterwards uses the saved sound.
 *
 * Two lists of excerpts play with the setting on the page, saved or not (`ExcerptLists`); the controls (`SoundControls`)
 * change that setting and nothing else. **Save as my sound** keeps it, **Back to default** forgets the saved one. The
 * controls stay in view beside the lists on a wide screen, so a change is heard without scrolling.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Link from "@mui/material/Link";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import {
  canonicalSetting,
  soundApi,
  type ExcerptLists as Lists,
  type SettingSource,
  type SoundSetting,
  type SoundSettingState,
} from "../../api";
import { PageBody, PageHeader, PillButton, Section } from "../../ui";
import { said } from "../library/shared";
import ExcerptLists from "./ExcerptLists";
import SoundControls from "./SoundControls";
import { useExcerptPlayer } from "./useExcerptPlayer";

const SAMPLES_URL = "https://www.ir.isas.jaxa.jp/~cyamauch/AccurateSalamander/";
const LICENCE_URL = "https://creativecommons.org/licenses/by/3.0/";

/** The credit the CC-BY licence of the piano samples asks for: author, licence and a link to the project. */
function Credit() {
  return (
    <>
      Piano samples:{" "}
      <Link href={SAMPLES_URL} target="_blank" rel="noopener noreferrer" color="inherit">
        Accurate-Salamander Grand Piano 6.3
      </Link>{" "}
      (Accurate-Salamander Project, from the Salamander Grand Piano V3 by Alexander Holm),{" "}
      <Link href={LICENCE_URL} target="_blank" rel="noopener noreferrer" color="inherit">
        CC-BY 3.0
      </Link>
      . Rooms learned by DDSP-Piano on MAESTRO recordings (non-commercial).
    </>
  );
}

const SOURCE_TEXT: Record<SettingSource, string> = {
  mine: "Your saved sound",
  master: "The default sound",
  default: "The default sound",
};

export function SettingsPage() {
  const [state, setState] = useState<SoundSettingState | null>(null);
  const [lists, setLists] = useState<Lists | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  /** The setting on the page: what the controls show and the excerpts play. */
  const [draft, setDraft] = useState<SoundSetting | null>(null);
  /** The setting in force (what a save or a reset last answered), to tell whether the page holds unsaved changes. */
  const [kept, setKept] = useState<SoundSetting | null>(null);
  const [source, setSource] = useState<SettingSource>("default");
  const [busy, setBusy] = useState<"save" | "reset" | null>(null);
  const [note, setNote] = useState<{ kind: "saved" | "error"; text: string } | null>(null);
  const [playError, setPlayError] = useState<string | null>(null);
  const { playing, toggle } = useExcerptPlayer(setPlayError);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([soundApi.state(controller.signal), soundApi.excerpts(controller.signal)])
      .then(([sound, excerpts]) => {
        setState(sound);
        setLists(excerpts);
        setDraft(sound.setting);
        setKept(sound.setting);
        setSource(sound.source);
      })
      .catch((caught: unknown) => {
        if (!controller.signal.aborted) setLoadError(said(caught, "Settings could not be loaded."));
      });
    return () => controller.abort();
  }, []);

  const unsaved = useMemo(
    () => draft !== null && kept !== null && canonicalSetting(draft) !== canonicalSetting(kept),
    [draft, kept],
  );

  const change = useCallback((next: SoundSetting) => {
    setDraft(next);
    setNote(null);
  }, []);

  const preset = useCallback(
    (name: string) => {
      const chosen = state?.presets[name];
      if (chosen) change(chosen);
    },
    [state, change],
  );

  const room = useCallback(
    (year: number) => {
      setDraft((now) => (now ? { ...now, room: { ...now.room, kind: "maestro", year } } : now));
      setNote(null);
    },
    [],
  );

  const save = async () => {
    if (!draft || busy) return;
    setBusy("save");
    setNote(null);
    try {
      const answer = await soundApi.save(draft);
      setKept(answer.setting);
      setSource(answer.source);
      setNote({ kind: "saved", text: "Saved. Your scores now play with this sound." });
    } catch (caught) {
      setNote({ kind: "error", text: said(caught, "The sound could not be saved.") });
    } finally {
      setBusy(null);
    }
  };

  const reset = async () => {
    if (busy) return;
    setBusy("reset");
    setNote(null);
    try {
      const answer = await soundApi.reset();
      setDraft(answer.setting);
      setKept(answer.setting);
      setSource(answer.source);
      setNote({ kind: "saved", text: "Back to the default sound." });
    } catch (caught) {
      setNote({ kind: "error", text: said(caught, "The default could not be restored.") });
    } finally {
      setBusy(null);
    }
  };

  const ready = state !== null && lists !== null && draft !== null;

  return (
    <PageBody wide>
      <Box sx={{ maxWidth: 1240, mx: "auto" }}>
        <PageHeader title="Settings" />
        <Section title="Piano sound">
          <Typography sx={{ fontSize: 14, color: "text.secondary", maxWidth: 640 }}>
            Tune how the piano sounds by ear, then save it: every score you play uses your saved sound.
          </Typography>
        </Section>

        {loadError ? (
          <Alert severity="error" sx={{ mb: 2 }}>
            {loadError}
          </Alert>
        ) : null}

        {!ready && !loadError ? (
          <Box sx={{ display: "grid", gap: 4, gridTemplateColumns: { xs: "1fr", lg: "minmax(0, 1fr) 400px" } }}>
            <Box>
              <Skeleton variant="rounded" height={32} sx={{ mb: 1.5, maxWidth: 240 }} />
              {Array.from({ length: 6 }, (_, index) => (
                <Skeleton key={index} variant="rounded" height={40} sx={{ mb: 1 }} />
              ))}
            </Box>
            <Skeleton variant="rounded" height={420} />
          </Box>
        ) : null}

        {ready ? (
          <Box
            sx={{
              display: "grid",
              gap: { xs: 2, lg: 5 },
              gridTemplateColumns: { xs: "1fr", lg: "minmax(0, 1fr) 400px" },
              alignItems: "start",
            }}
          >
            <Box sx={{ minWidth: 0 }}>
              <ExcerptLists lists={lists} setting={draft} playing={playing} onPlay={toggle} onRoom={room} error={playError} />
            </Box>
            <Box
              data-testid="sound-controls"
              sx={{
                position: { lg: "sticky" },
                top: { lg: 8 },
                maxHeight: { lg: "calc(100vh - 24px)" },
                display: "flex",
                flexDirection: "column",
                order: { xs: -1, lg: 0 },
              }}
            >
              <Stack direction="row" spacing={1} useFlexGap sx={{ alignItems: "center", flexWrap: "wrap", mb: 0.5 }}>
                <Typography data-testid="sound-source" sx={{ fontSize: 14, fontWeight: 600 }}>
                  {SOURCE_TEXT[source]}
                </Typography>
                {unsaved ? (
                  <Typography data-testid="not-saved" sx={{ fontSize: 13, color: "text.secondary" }}>
                    Not saved
                  </Typography>
                ) : null}
              </Stack>
              <Stack direction="row" spacing={1} useFlexGap sx={{ mb: 0.5, flexWrap: "wrap" }}>
                <PillButton kind="primary" busy={busy === "save"} disabled={busy !== null} onClick={() => void save()}>
                  Save as my sound
                </PillButton>
                <PillButton kind="secondary" busy={busy === "reset"} disabled={busy !== null} onClick={() => void reset()}>
                  Back to default
                </PillButton>
              </Stack>
              <Typography
                role="status"
                sx={{ fontSize: 13, minHeight: 20, mb: 2, color: note?.kind === "error" ? "error.main" : "text.secondary" }}
              >
                {note?.text ?? ""}
              </Typography>
              {/* Only the controls scroll: the source, the two buttons and their answer stay in view. */}
              <Box sx={{ overflowY: { lg: "auto" }, minHeight: 0, pt: 1, pr: { lg: 1 } }}>
                <SoundControls setting={draft} presets={state.presets} onChange={change} onPreset={preset} />
              </Box>
            </Box>
          </Box>
        ) : null}

        <Typography component="footer" sx={{ fontSize: 12, color: "text.secondary", mt: 4, maxWidth: 720 }}>
          <Credit />
        </Typography>
      </Box>
    </PageBody>
  );
}

export default SettingsPage;
