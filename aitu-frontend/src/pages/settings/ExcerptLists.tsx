/**
 * The two lists of excerpts of **Settings** (implementation 10, Phase 2, section D7). Both play with the setting on the
 * page, saved or not. **Real against ours**: ten real recordings and the same performance played by the app. **How the app
 * plays Chopin**: seven excerpts of the Classical library, from the app's own score and the pedal rule.
 */

import Box from "@mui/material/Box";
import CircularProgress from "@mui/material/CircularProgress";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import PlayIcon from "@mui/icons-material/PlayArrowRounded";
import StopIcon from "@mui/icons-material/StopRounded";
import { oursUrl, realUrl, type ChopinExcerpt, type ExcerptLists as Lists, type ReferenceExcerpt, type SoundSetting } from "../../api";
import { PillButton, Section } from "../../ui";
import type { Playing, Variant } from "./useExcerptPlayer";

const line = { fontSize: 13, color: "text.secondary", mb: 1.5, maxWidth: 640 } as const;
const row = {
  display: "flex",
  alignItems: "center",
  gap: 1.5,
  flexWrap: "wrap",
  py: 0.75,
  borderBottom: 1,
  borderColor: "divider",
  minHeight: 48,
} as const;

interface PlayButtonProps {
  label: string;
  testid: string;
  active: Playing | null;
  mine: boolean;
  onPress: () => void;
}

/** One play button: Play, then Preparing… until the sound plays, then Stop. It stays pressable to cancel. */
function PlayButton({ label, testid, active, mine, onPress }: PlayButtonProps) {
  const preparing = mine && active?.phase === "preparing";
  const playing = mine && active?.phase === "playing";
  return (
    <PillButton
      kind={playing || preparing ? "primary" : "secondary"}
      size="small"
      data-testid={testid}
      aria-pressed={playing || preparing}
      onClick={onPress}
      startIcon={
        preparing ? <CircularProgress size={14} color="inherit" /> : playing ? <StopIcon fontSize="small" /> : <PlayIcon fontSize="small" />
      }
      sx={{ minWidth: 118 }}
    >
      {preparing ? "Preparing…" : label}
    </PillButton>
  );
}

interface ListsProps {
  lists: Lists;
  setting: SoundSetting;
  playing: Playing | null;
  onPlay: (id: string, variant: Variant, url: string) => void;
  /** **Use the room of** a year: the room becomes that MAESTRO hall. */
  onRoom: (year: number) => void;
  error: string | null;
}

export function ExcerptLists({ lists, setting, playing, onPlay, onRoom, error }: ListsProps) {
  const is = (id: string, variant: Variant) => playing?.id === id && playing.variant === variant;
  return (
    <>
      {error ? (
        <Typography role="status" sx={{ fontSize: 13, color: "error.main", mb: 1.5 }}>
          {error}
        </Typography>
      ) : null}

      <Section title="Real against ours">
        <Typography sx={line}>
          Real recordings of pianists. Change the controls until Ours sounds like Real; the pianist's own pedal and touch play
          here, so the Pedal and Notes controls do not apply to this list.
        </Typography>
        <Box component="ul" aria-label="Real against ours" sx={{ listStyle: "none", m: 0, p: 0 }}>
          {lists.reference.map((excerpt: ReferenceExcerpt) => (
            <Box component="li" key={excerpt.id} data-testid={`reference-${excerpt.id}`} sx={row}>
              <Box sx={{ flex: "1 1 220px", minWidth: 0 }}>
                <Typography noWrap title={excerpt.work} sx={{ fontSize: 14 }}>
                  {excerpt.work}
                </Typography>
                <Typography sx={{ fontSize: 12, color: "text.secondary" }}>
                  MAESTRO {excerpt.year}, {Math.round(excerpt.seconds)} s
                </Typography>
              </Box>
              <Stack direction="row" spacing={1} sx={{ alignItems: "center", flex: "0 0 auto" }}>
                <PlayButton
                  label="Real"
                  testid={`real-${excerpt.id}`}
                  active={playing}
                  mine={is(excerpt.id, "real")}
                  onPress={() => onPlay(excerpt.id, "real", realUrl(excerpt.id))}
                />
                <PlayButton
                  label="Ours"
                  testid={`ours-${excerpt.id}`}
                  active={playing}
                  mine={is(excerpt.id, "ours")}
                  onPress={() => onPlay(excerpt.id, "ours", oursUrl(excerpt.id, setting))}
                />
              </Stack>
              <PillButton
                kind="quiet"
                size="small"
                data-testid={`room-${excerpt.id}`}
                onClick={() => onRoom(excerpt.year)}
                sx={{ flex: "0 0 auto", minWidth: 172 }}
              >
                Use the room of {excerpt.year}
              </PillButton>
            </Box>
          ))}
        </Box>
      </Section>

      <Section title="How the app plays Chopin">
        <Typography sx={line}>
          Made from the app's own score with the pedal rule, as the Sheet tab plays it.
        </Typography>
        <Box component="ul" aria-label="How the app plays Chopin" sx={{ listStyle: "none", m: 0, p: 0 }}>
          {lists.chopin.map((excerpt: ChopinExcerpt) => (
            <Box component="li" key={excerpt.id} data-testid={`chopin-${excerpt.id}`} sx={row}>
              <Box sx={{ flex: "1 1 220px", minWidth: 0 }}>
                <Typography noWrap title={excerpt.title} sx={{ fontSize: 14 }}>
                  {excerpt.title}
                </Typography>
                <Typography sx={{ fontSize: 12, color: "text.secondary" }}>
                  {excerpt.genre}, {Math.round(excerpt.seconds)} s
                </Typography>
              </Box>
              <PlayButton
                label="Play"
                testid={`play-${excerpt.id}`}
                active={playing}
                mine={is(excerpt.id, "ours")}
                onPress={() => onPlay(excerpt.id, "ours", oursUrl(excerpt.id, setting))}
              />
            </Box>
          ))}
        </Box>
      </Section>
    </>
  );
}

export default ExcerptLists;
