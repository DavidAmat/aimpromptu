/**
 * Play the piano sound of a piece read from a PDF, a segment at a time (implementation 10, Phase 3).
 *
 * The sound is not a file: the backend renders the piece at a **tempo** (every note, bar and time divided by it, so at 0.5 the
 * notes last twice as long and nothing is stretched by the browser) and delivers it in 10-second segments. A tempo that is
 * not saved for the piece is a **preview** of the first 10 s, made in about two seconds; once it is saved the whole piece is
 * rendered, segment after segment, ahead of the playhead (`SegmentEngine` plays them through Web Audio, gapless).
 *
 * It has the props and the handle of `ScorePlayer`, and speaks the same unit: `onTime`, `seek` and `stopAt` are seconds of
 * the **score**. The bar shows seconds of **audio**, which are the score's divided by the tempo, so a two-minute work shows
 * 4:00 at 0.5. The bar's lighter band is what the backend has made.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Alert from "@mui/material/Alert";
import Button from "@mui/material/Button";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import PauseIcon from "@mui/icons-material/Pause";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import ReplayIcon from "@mui/icons-material/Replay";
import { ApiError, audioApi, soundSegmentUrl, type SoundPlan } from "../../api";
import { formatTime } from "../../audio/time";
import ProgressBar from "../../playback/ProgressBar";
import { SegmentEngine } from "../../playback/SegmentEngine";
import { PillButton } from "../../ui";
import type { ScorePlayerControls } from "./ScorePlayer";

/** What the page needs to know of the sound: whether it can play now, and the plan it plays. */
export interface SegmentStatus {
  /** The first segment is made: Play can start. */
  playable: boolean;
  state: "loading" | "preparing" | "ready" | "failed";
  plan: SoundPlan | null;
}

export interface SegmentPlayerProps {
  audioUuid: string;
  /** Names the notes and the setting of the piece: another one, and the sound is planned again (a paste, its undo). */
  soundKey: string | null;
  /**
   * The tempo to play at (0.25 to 4). Without one, the tempo saved for the piece (or 1) and the whole piece: for a page
   * with no speed field.
   */
  tempo?: number;
  /** Changes when the saved tempo changed (Save): the plan is asked again, and a preview becomes the whole piece. */
  planVersion?: number;
  /** Space plays and pauses. Off for a second player on the same page. */
  keys?: boolean;
  /** Where the sheet ends, in seconds of score. */
  scoreSeconds: number;
  /** Where the sound is, in seconds of score, on every animation frame while it plays. */
  onTime?: (seconds: number | null) => void;
  controlsRef?: React.RefObject<ScorePlayerControls | null>;
  onScrollToCursor?: () => void;
  onPlaying?: (playing: boolean) => void;
  /** Only the scrub bar (the Sheet step plays from its floating bar). */
  compact?: boolean;
  /** Nothing drawn but a refused start (Play mode). */
  headless?: boolean;
  /** Where the sound stops by itself, in seconds of score. */
  stopAt?: number | null;
  /** It stopped by itself at its end or at `stopAt`. Not on a pause, nor at the end of a preview. */
  onEnded?: () => void;
  /** `"metadata"`: nothing is asked of the backend until the first play (Play mode draws many parts at once). */
  preload?: "auto" | "metadata";
  /** The state of the sound, whenever it changes. */
  onStatus?: (status: SegmentStatus) => void;
}

const POLL_MS = 600;

/** The runs of segments that are made, as `[from, to]` seconds of audio, cut at `limit`. */
function bufferedBands(ready: readonly number[], segmentSeconds: number, limit: number): Array<[number, number]> {
  const bands: Array<[number, number]> = [];
  for (const index of [...ready].sort((a, b) => a - b)) {
    const from = index * segmentSeconds;
    if (from >= limit) break;
    const to = Math.min((index + 1) * segmentSeconds, limit);
    const last = bands[bands.length - 1];
    if (last && Math.abs(last[1] - from) < 1e-6) last[1] = to;
    else bands.push([from, to]);
  }
  return bands;
}

export function SegmentPlayer({
  audioUuid,
  soundKey,
  tempo,
  planVersion = 0,
  scoreSeconds,
  onTime,
  controlsRef,
  onScrollToCursor,
  onPlaying,
  compact = false,
  keys = true,
  headless = false,
  stopAt = null,
  onEnded,
  preload = "auto",
  onStatus,
}: SegmentPlayerProps) {
  const engine = useRef<SegmentEngine | null>(null);
  const report = useRef(onTime);
  const ended = useRef(onEnded);
  const stopping = useRef(stopAt);
  useEffect(() => {
    report.current = onTime;
    ended.current = onEnded;
    stopping.current = stopAt;
  }, [onTime, onEnded, stopAt]);

  const [plan, setPlan] = useState<SoundPlan | null>(null);
  const planRef = useRef<SoundPlan | null>(null);
  const [planState, setPlanState] = useState<"loading" | "failed" | "ok">("loading");
  const [planError, setPlanError] = useState<string | null>(null);
  const [ready, setReady] = useState<number[]>([]);
  const [playing, setPlaying] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [retries, setRetries] = useState(0);
  const [wanted, setWanted] = useState(preload === "auto");
  /** Where the sound is in seconds of score: it is what stays when the tempo or the stream changes. */
  const scorePos = useRef(0);
  /** Play when the plan arrives (Play was pressed before it did), or when the new tempo's first segment is made. */
  const playWhenReady = useRef(false);
  /** The last plan or render failed: the next plan asks the backend to try the render again. */
  const failed = useRef(false);

  const tempoNow = plan?.tempo ?? tempo ?? 1;
  const tempoRef = useRef(tempoNow);
  useEffect(() => {
    tempoRef.current = tempoNow;
  }, [tempoNow]);
  const barSeconds = Math.max(scoreSeconds / tempoNow, 0.001);
  const barRef = useRef(barSeconds);
  useEffect(() => {
    barRef.current = barSeconds;
  }, [barSeconds]);

  // The engine: one for the life of the player, so the clock and the decoded segments survive a new plan of the same stream.
  useEffect(() => {
    const made = new SegmentEngine({
      onPlaying: setPlaying,
      onWaiting: setWaiting,
      onStop: (reason) => {
        setPlaying(false);
        if (reason === "end") ended.current?.();
      },
      onError: (message) => {
        setError(message);
        // A stream that is gone (the notes changed under the page, a render that was pruned): plan again.
        if (/changed|prepared again/.test(message)) setRetries((count) => count + 1);
      },
    });
    engine.current = made;
    report.current?.(scorePos.current);
    return () => {
      made.dispose();
      engine.current = null;
      report.current?.(null);
    };
  }, []);

  useEffect(() => {
    onPlaying?.(playing);
  }, [playing, onPlaying]);

  // ------------------------------------------------------------------------------------------ the plan

  useEffect(() => {
    if (!wanted || soundKey === null) return;
    const stop = new AbortController();
    const before = planRef.current;
    const tempoChanged = before !== null && tempo !== undefined && before.tempo !== tempo;
    if (tempoChanged) {
      // Another tempo: what was playing stops, and plays again from the start of the preview when its first segment is made.
      playWhenReady.current = playWhenReady.current || (engine.current?.isPlaying() ?? false);
      engine.current?.pause();
    }
    if (before === null || tempoChanged) setPlanState("loading");
    audioApi
      .soundPlan(audioUuid, tempo, stop.signal, retries > 0 && failed.current)
      .then((next) => {
        if (stop.signal.aborted) return;
        const prior = planRef.current;
        const sameStream = prior !== null && prior.key === next.key;
        planRef.current = next;
        tempoRef.current = next.tempo;
        setPlan(next);
        setReady(next.ready);
        failed.current = next.state === "failed";
        setPlanState(next.state === "failed" ? "failed" : "ok");
        setPlanError(next.error);
        setError(null);
        const made = engine.current;
        if (!made) return;
        if (!sameStream) {
          // A preview of another tempo starts from the beginning; otherwise the place in the score stays.
          if (next.preview && prior !== null && prior.tempo !== next.tempo) scorePos.current = 0;
          const audioPos = scorePos.current / next.tempo;
          made.setPosition(audioPos > next.playableSeconds ? 0 : audioPos);
          if (audioPos > next.playableSeconds) scorePos.current = 0;
        }
        made.configure({
          urlOf: (index) => soundSegmentUrl(audioUuid, next.key, index),
          segmentSeconds: next.segmentSeconds,
          segmentCount: next.segmentCount,
          limitSeconds: next.playableSeconds,
        });
        made.setReady(next.ready);
        const position = made.position();
        setSeconds(position);
        report.current?.(position * next.tempo);
      })
      .catch((caught: unknown) => {
        if (stop.signal.aborted) return;
        failed.current = true;
        setPlanState("failed");
        setPlanError(
          caught instanceof ApiError && caught.status === 404
            ? "This piece has no sound yet."
            : caught instanceof Error
              ? caught.message
              : "The sound could not be planned.",
        );
        playWhenReady.current = false;
        setPlaying(false);
      });
    return () => stop.abort();
    // `retries` plans again after an error or a try again; `planVersion` after Save; the others when the sound changed.
  }, [audioUuid, soundKey, tempo, planVersion, retries, wanted]);

  // The stretch where it stops by itself, in seconds of audio.
  useEffect(() => {
    const made = engine.current;
    if (!made) return;
    const ends = [barSeconds, stopAt !== null ? stopAt / tempoNow : Infinity];
    made.setStopAt(Math.min(...ends));
  }, [barSeconds, stopAt, tempoNow, plan]);

  // What the backend has made, while it makes it: the band on the bar, and what the engine may ask for ahead.
  useEffect(() => {
    if (!plan) return;
    const needed = plan.preview ? [0] : Array.from({ length: plan.segmentCount }, (_, index) => index);
    if (plan.state === "failed" || needed.every((index) => plan.ready.includes(index))) return;
    const stop = new AbortController();
    let timer = 0;
    const ask = async () => {
      try {
        const now = await audioApi.soundProgress(audioUuid, plan.key, stop.signal);
        if (stop.signal.aborted) return;
        setReady(now.ready);
        engine.current?.setReady(now.ready);
        if (now.state === "failed") {
          failed.current = true;
          setPlanState("failed");
          setPlanError(now.error);
          return;
        }
        if (needed.every((index) => now.ready.includes(index))) return;
      } catch (caught) {
        if (stop.signal.aborted) return;
        if (caught instanceof ApiError && caught.status === 404) {
          setRetries((count) => count + 1);
          return;
        }
      }
      timer = window.setTimeout(() => void ask(), POLL_MS);
    };
    timer = window.setTimeout(() => void ask(), POLL_MS);
    return () => {
      stop.abort();
      window.clearTimeout(timer);
    };
  }, [audioUuid, plan]);

  // Play was pressed before there was anything to play, or the tempo changed while it played: start when segment 0 is there.
  useEffect(() => {
    if (!plan || !playWhenReady.current || !ready.includes(0)) return;
    playWhenReady.current = false;
    void engine.current?.play();
  }, [plan, ready]);

  const playable = plan !== null && ready.includes(0);
  const state: SegmentStatus["state"] =
    planState === "failed" ? "failed" : plan === null || planState === "loading" ? "loading" : playable ? "ready" : "preparing";
  useEffect(() => {
    onStatus?.({ playable: playable && planState === "ok", state, plan });
  }, [playable, planState, state, plan, onStatus]);

  // ----------------------------------------------------------------------------------------- the clock

  // The cursor is read from the audio clock on each frame the browser draws: the engine reports the sample that is leaving
  // the speakers now (latency included), and the line on the staves is that time in seconds of score.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const step = () => {
      const made = engine.current;
      if (made) {
        const position = made.tick();
        const score = position * tempoRef.current;
        scorePos.current = score;
        setSeconds(position);
        report.current?.(score);
        const end = stopping.current;
        if (end !== null && end !== undefined && score >= end) {
          made.pause();
          setPlaying(false);
          ended.current?.();
          return;
        }
      }
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  const toggle = useCallback(() => {
    const made = engine.current;
    if (!made) return;
    setError(null);
    if (playWhenReady.current) {
      // Pause pressed while the sound was still being prepared.
      playWhenReady.current = false;
      setPlaying(false);
      return;
    }
    if (made.isPlaying()) {
      made.pause();
      // The line stays exactly where the sound stopped, not where the last frame left it.
      const position = made.position();
      scorePos.current = position * tempoRef.current;
      setSeconds(position);
      report.current?.(scorePos.current);
      return;
    }
    if (planRef.current === null) {
      // Not planned yet (a part that waits for its first play): plan it, and play when it is there.
      playWhenReady.current = true;
      setWanted(true);
      setPlaying(true);
      return;
    }
    void made.play();
  }, []);

  /** Move the sound to a moment of the score. Refused past the preview. */
  const seekTo = useCallback((score: number) => {
    const made = engine.current;
    if (!made) return;
    const bounded = Math.max(0, Math.min(score, barRef.current * tempoRef.current));
    if (!made.seek(bounded / tempoRef.current)) return;
    scorePos.current = bounded;
    setSeconds(bounded / tempoRef.current);
    report.current?.(bounded);
  }, []);

  useEffect(() => {
    if (!controlsRef) return;
    controlsRef.current = { seek: seekTo, toggle };
    return () => {
      controlsRef.current = null;
    };
  }, [controlsRef, seekTo, toggle]);

  useEffect(() => {
    if (!keys) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.code !== "Space" && event.key !== " ") return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.isContentEditable ||
          ["INPUT", "TEXTAREA", "SELECT", "BUTTON", "OPTION"].includes(target.tagName) ||
          target.closest('[role="combobox"], [role="textbox"], [role="button"]'))
      ) {
        return;
      }
      event.preventDefault();
      onScrollToCursor?.();
      toggle();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onScrollToCursor, toggle, keys]);

  // ------------------------------------------------------------------------------------------ drawing

  const limit = plan ? Math.min(plan.playableSeconds, barSeconds) : 0;
  const bands = useMemo(
    () => (plan ? bufferedBands(ready, plan.segmentSeconds, Math.min(plan.playableSeconds, barSeconds)) : []),
    [plan, ready, barSeconds],
  );
  const onBarSeek = useCallback((audioSeconds: number) => seekTo(audioSeconds * tempoRef.current), [seekTo]);

  const restart = () => {
    seekTo(0);
    onScrollToCursor?.();
  };

  const status =
    planState === "failed" ? (
      <Stack direction="row" spacing={1} sx={{ alignItems: "center" }} role="status" data-testid="sound-state">
        <Typography variant="body2" color="text.secondary">
          {planError ? `The sound could not be made: ${planError}` : "The sound could not be made."}
        </Typography>
        <PillButton kind="quiet" size="small" onClick={() => setRetries((count) => count + 1)} data-testid="sound-retry">
          Try again
        </PillButton>
      </Stack>
    ) : !playable && wanted ? (
      <Typography variant="body2" color="text.secondary" role="status" data-testid="sound-state">
        Preparing the sound…
      </Typography>
    ) : waiting ? (
      <Typography variant="body2" color="text.secondary" role="status" data-testid="sound-loading">
        Loading…
      </Typography>
    ) : null;

  const alert = error ? (
    <Alert severity="warning" onClose={() => setError(null)}>
      {error}
    </Alert>
  ) : null;

  if (headless) return alert;

  const bar = (
    <ProgressBar
      currentSeconds={seconds}
      durationSeconds={barSeconds}
      onSeek={onBarSeek}
      bufferedRanges={plan ? bands : undefined}
    />
  );
  const previewLine = plan?.preview ? (
    <Typography variant="caption" color="text.secondary" data-testid="sound-preview">
      Preview: plays the first {Math.round(limit)} s. Save plays the whole piece.
    </Typography>
  ) : null;

  if (compact) {
    return (
      <Stack spacing={1}>
        {alert}
        {status}
        {bar}
        {previewLine}
      </Stack>
    );
  }

  return (
    <Stack spacing={1}>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
        <Button
          variant="outlined"
          size="small"
          onClick={toggle}
          disabled={wanted && !playable}
          startIcon={playing ? <PauseIcon /> : <PlayArrowIcon />}
        >
          {playing ? "Pause" : "Play"}
        </Button>
        <Button size="small" onClick={restart} startIcon={<ReplayIcon />}>
          Back to the start
        </Button>
        <Typography variant="body2" color="text.secondary">
          of {formatTime(barSeconds)}
        </Typography>
      </Stack>
      {alert}
      {status}
      {bar}
      {previewLine}
    </Stack>
  );
}

export default SegmentPlayer;
