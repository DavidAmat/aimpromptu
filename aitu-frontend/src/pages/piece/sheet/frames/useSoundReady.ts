/**
 * Whether the piano sound of a piece read from a PDF is ready to be loaded (implementation 10).
 *
 * The backend makes the sound in the background (1 s to about a minute): the sheet says `soundState`, and
 * `/audio/{uuid}/sound-state` is asked every second while it is `"preparing"`. The player is given no address
 * to load until the sound is ready, so no `<audio>` ever meets the "not yet" answer of the file route.
 *
 * `playKey` is the key of the last sound that was ready: it moves on only when the new one is, so the player
 * keeps its place (and loads the new sound, and seeks back, only then). A piece with no such sound (a recording)
 * is ready at once.
 */

import { useCallback, useEffect, useState } from "react";
import { audioApi, type SoundState } from "../../../../api";

const POLL_MS = 1000;

export interface SoundReady {
  /** `"ready"`: load it. `"preparing"` and `"failed"`: the player waits. */
  state: "ready" | "preparing" | "failed";
  /** The key of the sound the player may load; `null` until the first one is ready. */
  playKey: string | null;
  /** After `"failed"`: ask for the sound again, and wait for it. */
  retry: () => void;
}

export function useSoundReady(
  audioUuid: string,
  /** `undefined`: the sheet has not come yet. `null`: the piece plays a recording. */
  soundKey: string | null | undefined,
  /** The state the sheet carried with that key. */
  sheetState: SoundState | null | undefined,
): SoundReady {
  // What the last poll (or retry) said, for one key: it beats the state the sheet came with.
  const [answer, setAnswer] = useState<{ uuid: string; key: string; state: SoundState } | null>(null);
  const [lastReady, setLastReady] = useState<string | null>(null);

  const said = answer !== null && answer.uuid === audioUuid && answer.key === soundKey ? answer.state : sheetState;
  const state: SoundReady["state"] =
    soundKey == null ? "ready" : said === "preparing" ? "preparing" : said === "failed" ? "failed" : "ready";

  const current = soundKey == null ? (soundKey === null ? "" : null) : state === "ready" ? soundKey : null;
  if (current !== null && current !== lastReady) {
    // Set while drawing (React's pattern for state that follows a value).
    setLastReady(current);
  }

  const polling = soundKey != null && state === "preparing";
  useEffect(() => {
    if (!polling || soundKey == null) return;
    const stop = new AbortController();
    let timer = 0;
    const ask = async () => {
      try {
        const now = await audioApi.soundState(audioUuid, stop.signal);
        if (stop.signal.aborted) return;
        // An answer for another key is the sound of the notes before: the sheet will come with the new key.
        if (now.state !== "preparing") setAnswer({ uuid: audioUuid, key: soundKey, state: now.state });
      } catch {
        // The network or the backend for a moment: the next second asks again.
      }
      if (!stop.signal.aborted) timer = window.setTimeout(() => void ask(), POLL_MS);
    };
    timer = window.setTimeout(() => void ask(), POLL_MS);
    return () => {
      stop.abort();
      window.clearTimeout(timer);
    };
  }, [polling, audioUuid, soundKey]);

  const retry = useCallback(() => {
    if (soundKey == null) return;
    setAnswer({ uuid: audioUuid, key: soundKey, state: "preparing" });
    void audioApi.retrySound(audioUuid).catch(() => {
      // The next poll tells what became of it.
    });
  }, [audioUuid, soundKey]);

  return { state, playKey: lastReady, retry };
}
