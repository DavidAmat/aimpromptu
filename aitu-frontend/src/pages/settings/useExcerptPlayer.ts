/**
 * The sound of the excerpts on **Settings**: one at a time. Pressing another button stops the one playing, pressing the same
 * one stops it, and leaving the page stops it. **Real** and **Ours** of one row keep the playing position, so the two can be
 * heard one after the other at the same place (A/B). The address of an "ours" is made when the button is pressed, from the
 * setting of that moment: a control moved while one plays does not restart it.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { soundApi } from "../../api";

export type Variant = "real" | "ours";

export interface Playing {
  id: string;
  variant: Variant;
  /** `preparing` until the sound really plays: the first request of a setting takes about 2 seconds. */
  phase: "preparing" | "playing";
}

export function useExcerptPlayer(onError: (message: string | null) => void) {
  const [playing, setPlaying] = useState<Playing | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const current = useRef<{ id: string; variant: Variant } | null>(null);

  const stop = useCallback(() => {
    const sound = audio.current;
    audio.current = null;
    current.current = null;
    if (sound) {
      sound.pause();
      sound.removeAttribute("src");
      sound.load();
    }
    setPlaying(null);
  }, []);

  /** Play `url` as the `variant` of excerpt `id`; the same button again stops it. */
  const toggle = useCallback(
    (id: string, variant: Variant, url: string) => {
      const same = current.current;
      if (same && same.id === id && same.variant === variant) {
        stop();
        return;
      }
      // The other side of the same row starts where this one was.
      const position = same && same.id === id ? (audio.current?.currentTime ?? 0) : 0;
      stop();
      onError(null);
      const sound = new Audio();
      audio.current = sound;
      current.current = { id, variant };
      setPlaying({ id, variant, phase: "preparing" });
      const failed = () => {
        if (audio.current !== sound) return;
        stop();
        onError("That excerpt could not be played.");
        void soundApi.why(url).then((why) => {
          if (why) onError(why);
        });
      };
      if (position > 0) {
        sound.addEventListener(
          "loadedmetadata",
          () => {
            if (Number.isFinite(sound.duration)) sound.currentTime = Math.min(position, Math.max(0, sound.duration - 0.05));
          },
          { once: true },
        );
      }
      sound.addEventListener("playing", () => {
        if (audio.current === sound) setPlaying({ id, variant, phase: "playing" });
      });
      sound.addEventListener("ended", () => {
        if (audio.current === sound) stop();
      });
      sound.addEventListener("error", failed);
      sound.src = url;
      sound.play().catch(failed);
    },
    [stop, onError],
  );

  useEffect(
    () => () => {
      audio.current?.pause();
      audio.current = null;
    },
    [],
  );

  return { playing, toggle, stop };
}
