/**
 * The tempo saved for a PDF piece (implementation 10, Phase 3): read when the Sheet tab opens, saved by **Save**.
 *
 * `version` counts the changes of the saved tempo, so the player asks the backend for its plan again (a preview becomes the
 * whole piece once the tempo is saved).
 */

import { useCallback, useEffect, useState } from "react";
import { audioApi, type SoundTempo } from "../../../../api";

export interface SavedTempo {
  /** The saved tempo has been read (a piece with none is loaded too). */
  loaded: boolean;
  /** The saved tempo in force for the user, `null` when none. */
  saved: number | null;
  source: SoundTempo["source"];
  saving: boolean;
  /** A failed save, in words; `null` when there is none. */
  error: string | null;
  version: number;
  save: (tempo: number) => Promise<void>;
}

export function useSavedTempo(audioUuid: string, enabled: boolean): SavedTempo {
  const [state, setState] = useState<{ uuid: string; tempo: number | null; source: SoundTempo["source"] } | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (!enabled) return;
    const stop = new AbortController();
    audioApi
      .soundTempo(audioUuid, stop.signal)
      .then((now) => {
        if (!stop.signal.aborted) setState({ uuid: audioUuid, tempo: now.tempo, source: now.source });
      })
      .catch(() => {
        // No saved tempo to read (the piece has no sound yet): it plays a preview, as with none saved.
        if (!stop.signal.aborted) setState({ uuid: audioUuid, tempo: null, source: null });
      });
    return () => stop.abort();
  }, [audioUuid, enabled]);

  const save = useCallback(
    async (tempo: number) => {
      setSaving(true);
      setError(null);
      try {
        const plan = await audioApi.saveSoundTempo(audioUuid, tempo);
        setState({ uuid: audioUuid, tempo: plan.savedTempo, source: plan.tempoSource });
        setVersion((now) => now + 1);
      } catch (caught) {
        setError(caught instanceof Error ? caught.message : "The speed could not be saved.");
      } finally {
        setSaving(false);
      }
    },
    [audioUuid],
  );

  const mine = state !== null && state.uuid === audioUuid;
  return {
    loaded: !enabled || mine,
    saved: mine ? state.tempo : null,
    source: mine ? state.source : null,
    saving,
    error,
    version,
    save,
  };
}
