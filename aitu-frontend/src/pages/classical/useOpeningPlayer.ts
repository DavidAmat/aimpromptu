/**
 * The sound of a work's opening (implementation 09, Phase 6b, section 8.2): one at a time. Playing a second work stops the
 * first, playing the same one again stops it, and leaving the page stops it. `duration` is known only once the sound is
 * really playing, so the line that moves under the opening starts with the sound, not with the click.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { openingWavUrl, type WorkRow } from "../../api";

export interface OpeningPlayer {
  /** The work chosen (loading or playing), and, once it plays, how long it lasts in seconds. */
  id: string | null;
  duration: number | null;
}

export function useOpeningPlayer(onError: (message: string) => void) {
  const [player, setPlayer] = useState<OpeningPlayer>({ id: null, duration: null });
  const audio = useRef<HTMLAudioElement | null>(null);
  const current = useRef<string | null>(null);

  const stop = useCallback(() => {
    const sound = audio.current;
    audio.current = null;
    current.current = null;
    if (sound) {
      sound.pause();
      sound.removeAttribute("src");
      sound.load();
    }
    setPlayer({ id: null, duration: null });
  }, []);

  const toggle = useCallback(
    (work: Pick<WorkRow, "projectId" | "opening">) => {
      const id = work.projectId;
      if (current.current === id) {
        stop();
        return;
      }
      stop();
      const sound = new Audio(openingWavUrl(work));
      audio.current = sound;
      current.current = id;
      setPlayer({ id, duration: null });
      const failed = () => {
        if (audio.current !== sound) return;
        stop();
        onError("The opening could not be played.");
      };
      sound.addEventListener("playing", () => {
        if (audio.current === sound) setPlayer({ id, duration: Number.isFinite(sound.duration) ? sound.duration : null });
      });
      sound.addEventListener("ended", () => {
        if (audio.current === sound) stop();
      });
      sound.addEventListener("error", failed);
      sound.play().catch(failed);
    },
    [stop, onError],
  );

  // Leaving the page stops the sound.
  useEffect(
    () => () => {
      audio.current?.pause();
      audio.current = null;
    },
    [],
  );

  return { player, toggle, stop };
}
