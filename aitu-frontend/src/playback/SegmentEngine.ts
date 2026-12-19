/**
 * Plays a piece that comes as segments of ten seconds, through Web Audio (implementation 10, Phase 3).
 *
 * The sound of a PDF piece is rendered by the backend a segment at a time (`/audio/{uuid}/sound/{key}/{index}.flac`, exactly
 * 10.000 s of 16-bit stereo 44.1 kHz FLAC each), so a piece can start before it is all made. The segments are played end to
 * end by an `AudioContext` at 44.1 kHz, so nothing is resampled: each is decoded to a buffer and started with an
 * `AudioBufferSourceNode` at an exact time of the context (segment `k` at `start + 10 k`), which is gapless and as exact as
 * the sample clock. The position that the cursor shows is read from the context (`getOutputTimestamp`: the sample that is
 * leaving the speakers now, latency included), never from a timer of ours.
 *
 * Only the segments near the playhead stay decoded (one behind, three ahead); the bytes of the others come back from the
 * browser's cache when needed (the address holds the key, and the backend answers `immutable`). A segment that is not made
 * yet answers 202: the engine waits and asks again, and the backend renders that segment first. When the playhead reaches
 * the end of what is ready, the engine stops the clock at that point (`waiting`) and goes on when the next one arrives.
 *
 * Everything here is in seconds of **audio**; the page's seconds of score are the audio's times the tempo.
 */

/** The segments kept decoded round the playhead: one behind, this many ahead. */
const BEHIND = 1;
const AHEAD = 3;
/** How long after `play()` the first sound is scheduled: time for the nodes to be built. */
const LEAD_S = 0.06;
/** A 202 is asked again after this long. */
const RETRY_MS = 400;
/** The clock stops this close to the end of what is scheduled, so a stall is not played as silence. */
const EDGE_S = 0.02;
const SAMPLE_RATE = 44100;

export interface SegmentPlan {
  /** The address of a segment. */
  urlOf: (index: number) => string;
  segmentSeconds: number;
  segmentCount: number;
  /** How much of the audio plays (10 s of a preview). */
  limitSeconds: number;
}

export interface EngineEvents {
  /** The engine is playing (sound is leaving) or not. */
  onPlaying: (playing: boolean) => void;
  /** The playhead waits for a segment that is not made yet (a jump forward, or the render is slower than the music). */
  onWaiting: (waiting: boolean) => void;
  /** It stopped by itself at `reason`: the end of the audio, or the end of what plays (a preview). */
  onStop: (reason: "end" | "limit") => void;
  onError: (message: string) => void;
}

interface Scheduled {
  source: AudioBufferSourceNode;
  /** The context time at which the segment's first sample (or its offset) sounds. */
  when: number;
}

export class SegmentEngine {
  private context: AudioContext | null = null;
  private plan: SegmentPlan | null = null;
  private readonly events: EngineEvents;
  private readonly buffers = new Map<number, AudioBuffer>();
  private readonly pending = new Map<number, Promise<AudioBuffer | null>>();
  private readonly scheduled = new Map<number, Scheduled>();
  private ready = new Set<number>();
  private mode: "paused" | "playing" | "waiting" = "paused";
  /** The position (s of audio) that `anchorTime` of the context is: while playing, the clock runs from here. */
  private anchorPos = 0;
  private anchorTime = 0;
  /** The seconds at which it stops by itself: the end of the audio or of a stretch, and the preview's limit. */
  private stopAt: number | null = null;
  private generation = 0;
  private disposed = false;
  /** How many times the playhead had to wait for a segment while playing (for the checks). */
  stalls = 0;

  constructor(events: EngineEvents) {
    this.events = events;
    if (typeof window !== "undefined" && (window as unknown as { __aituDebug?: boolean }).__aituDebug) {
      (window as unknown as { __aituEngine?: SegmentEngine }).__aituEngine = this;
    }
  }

  // ------------------------------------------------------------------------------------------ the plan

  /** The stream to play. The position stays where it was; a stream that is another one stops the sound. */
  configure(plan: SegmentPlan, keepPlaying = false): void {
    const same = this.plan !== null && this.plan.urlOf(0) === plan.urlOf(0);
    if (!same) {
      const wasPlaying = this.mode !== "paused";
      this.silence();
      this.buffers.clear();
      this.pending.clear();
      this.ready = new Set();
      this.plan = plan;
      if (this.anchorPos > plan.limitSeconds) this.anchorPos = 0;
      this.mode = "paused";
      this.generation += 1;
      if (wasPlaying) {
        this.events.onWaiting(false);
        if (keepPlaying) void this.play();
        else this.events.onPlaying(false);
      }
      return;
    }
    this.plan = plan;
    if (this.mode === "playing" || this.mode === "waiting") this.refill();
  }

  /** The segments that the backend has made (what the page's progress said): only these are fetched ahead of need. */
  setReady(ready: readonly number[]): void {
    this.ready = new Set(ready);
    if (this.mode === "playing" || this.mode === "waiting") this.refill();
  }

  /** Stop by itself at this second of audio (the end of a stretch of a playlist), or `null`. */
  setStopAt(seconds: number | null): void {
    this.stopAt = seconds;
  }

  // ----------------------------------------------------------------------------------------- the clock

  /** The playhead, in seconds of audio. */
  position(): number {
    if (this.mode !== "playing" || !this.context) return this.anchorPos;
    return Math.max(this.anchorPos, this.anchorPos + (this.outputTime() - this.anchorTime));
  }

  isPlaying(): boolean {
    return this.mode !== "paused";
  }

  isWaiting(): boolean {
    return this.mode === "waiting";
  }

  /** The context time that is leaving the speakers now. */
  private outputTime(): number {
    const context = this.context;
    if (!context) return 0;
    if (typeof context.getOutputTimestamp === "function") {
      const stamp = context.getOutputTimestamp();
      if (stamp.contextTime !== undefined && stamp.performanceTime !== undefined && stamp.performanceTime > 0) {
        return stamp.contextTime + (performance.now() - stamp.performanceTime) / 1000;
      }
    }
    return context.currentTime - (context.outputLatency ?? 0) - context.baseLatency;
  }

  /** Called on every animation frame while playing: the position, and the stops and waits the clock decides. */
  tick(): number {
    if (this.mode !== "playing" || !this.plan) return this.anchorPos;
    const position = this.position();
    const end = this.endSeconds();
    if (position >= end - 0.001) {
      const reason = this.stopReason();
      this.anchorPos = end;
      this.halt();
      this.events.onStop(reason);
      return end;
    }
    const covered = this.coveredUntil();
    if (position >= covered - EDGE_S && covered < end) {
      // The next segment is not here: stop the clock at the end of what plays and wait for it.
      this.stalls += 1;
      this.anchorPos = covered;
      this.silence();
      this.mode = "waiting";
      this.events.onWaiting(true);
      void this.resume(this.generation);
      return covered;
    }
    return position;
  }

  private endSeconds(): number {
    const plan = this.plan;
    if (!plan) return 0;
    const whole = plan.segmentCount * plan.segmentSeconds;
    return Math.min(plan.limitSeconds, whole, this.stopAt ?? Infinity);
  }

  private stopReason(): "end" | "limit" {
    const plan = this.plan;
    if (!plan) return "end";
    const stretch = this.stopAt;
    if (stretch !== null && stretch <= plan.limitSeconds) return "end";
    return plan.limitSeconds < plan.segmentCount * plan.segmentSeconds ? "limit" : "end";
  }

  /** Where the scheduled sound ends: the end of the last segment of the run that starts at the playhead's segment. */
  private coveredUntil(): number {
    const plan = this.plan;
    if (!plan) return 0;
    let index = Math.floor(this.anchorPos / plan.segmentSeconds);
    let last = -1;
    while (this.scheduled.has(index)) {
      last = index;
      index += 1;
    }
    return last < 0 ? this.anchorPos : (last + 1) * plan.segmentSeconds;
  }

  // ------------------------------------------------------------------------------------------ transport

  /** Start playing from the playhead (from 0 when it is at the end). */
  async play(): Promise<void> {
    if (!this.plan || this.disposed) return;
    const plan = this.plan;
    if (this.anchorPos >= this.endSeconds() - 0.05) this.anchorPos = 0;
    this.silence();
    this.generation += 1;
    this.mode = "waiting";
    this.events.onPlaying(true);
    const context = this.ensureContext();
    try {
      await context.resume();
    } catch (error) {
      this.mode = "paused";
      this.events.onPlaying(false);
      this.events.onError(error instanceof Error ? error.message : "The sound could not start.");
      return;
    }
    if (this.plan === plan) await this.resume(this.generation);
  }

  pause(): void {
    if (this.mode === "paused") return;
    const position = this.position();
    this.halt();
    this.anchorPos = Math.min(position, this.endSeconds());
  }

  /**
   * Move the playhead. Refused (returns `false`) past what plays, so a preview cannot be dragged beyond its 10 s.
   * While playing, the sound jumps there; the engine waits for the segment when it is not made.
   */
  seek(seconds: number): boolean {
    const plan = this.plan;
    const target = Math.max(0, seconds);
    if (plan && target > plan.limitSeconds + 1e-6) return false;
    this.anchorPos = plan ? Math.min(target, this.endSeconds()) : target;
    if (this.mode === "paused") {
      this.refill();
      return true;
    }
    this.silence();
    this.generation += 1;
    this.mode = "waiting";
    void this.resume(this.generation);
    return true;
  }

  /** Where to continue from (a new stream: the position in its own seconds), without any sound. */
  setPosition(seconds: number): void {
    this.anchorPos = Math.max(0, seconds);
  }

  dispose(): void {
    this.disposed = true;
    this.silence();
    this.buffers.clear();
    this.pending.clear();
    const context = this.context;
    this.context = null;
    if (context && context.state !== "closed") void context.close().catch(() => undefined);
    if (typeof window !== "undefined") {
      const holder = window as unknown as { __aituEngine?: SegmentEngine };
      if (holder.__aituEngine === this) delete holder.__aituEngine;
    }
  }

  // ---------------------------------------------------------------------------------- scheduling

  private ensureContext(): AudioContext {
    if (this.context) return this.context;
    try {
      this.context = new AudioContext({ sampleRate: SAMPLE_RATE, latencyHint: "interactive" });
    } catch {
      this.context = new AudioContext();
    }
    return this.context;
  }

  /** Stop every sound that is scheduled (the clock is not touched). */
  private silence(): void {
    for (const { source } of this.scheduled.values()) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // already stopped
      }
      source.disconnect();
    }
    this.scheduled.clear();
  }

  private halt(): void {
    const was = this.mode;
    this.silence();
    this.generation += 1;
    this.mode = "paused";
    if (was === "waiting") this.events.onWaiting(false);
    if (was !== "paused") this.events.onPlaying(false);
  }

  /** From `anchorPos`: wait for its segment, then start the sound there and queue the segments after it. */
  private async resume(generation: number): Promise<void> {
    const plan = this.plan;
    const context = this.context;
    if (!plan || !context) return;
    const index = Math.floor(this.anchorPos / plan.segmentSeconds);
    if (!this.buffers.has(index)) this.events.onWaiting(true);
    const buffer = await this.segment(index, true);
    if (this.disposed || generation !== this.generation || this.mode === "paused") return;
    if (!buffer) return;
    const when = context.currentTime + LEAD_S;
    this.anchorTime = when;
    this.silence();
    this.queue(index, buffer, when, this.anchorPos - index * plan.segmentSeconds);
    this.mode = "playing";
    this.events.onWaiting(false);
    this.refill();
  }

  private queue(index: number, buffer: AudioBuffer, when: number, offset: number): void {
    const context = this.context;
    if (!context) return;
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    source.start(when, offset);
    this.scheduled.set(index, { source, when });
  }

  /** Keep the segments round the playhead decoded and the ones after the sound queued end to end. */
  private refill(): void {
    const plan = this.plan;
    if (!plan || this.disposed) return;
    const here = Math.floor(this.anchorPos / plan.segmentSeconds);
    const last = Math.min(plan.segmentCount - 1, Math.ceil(plan.limitSeconds / plan.segmentSeconds) - 1);
    for (const index of [...this.buffers.keys()]) {
      if (index < here - BEHIND || index > here + AHEAD) this.buffers.delete(index);
    }
    for (let index = Math.max(0, here - BEHIND); index <= Math.min(last, here + AHEAD); index += 1) {
      // The one under the playhead and the next one are asked for at once (that asks the backend to make them first); the
      // others only once they are made, so a preview or a slow render is not asked for what it has not got to.
      if (this.buffers.has(index) || this.pending.has(index)) continue;
      if (this.ready.has(index) || index <= here + 1) void this.segment(index, false);
    }
    if (this.mode !== "playing" || !this.context) return;
    // Queue the segments after the last one scheduled, each at its exact time.
    let index = here;
    while (this.scheduled.has(index)) index += 1;
    for (; index <= Math.min(last, here + AHEAD); index += 1) {
      const buffer = this.buffers.get(index);
      if (!buffer) break;
      const when = this.anchorTime + (index * plan.segmentSeconds - this.anchorPos);
      if (when < this.context.currentTime - 0.001) break;
      this.queue(index, buffer, when, 0);
    }
  }

  // ------------------------------------------------------------------------------------ the segments

  /** The decoded segment, fetched when it is not (and waited for when it is not made yet). `null` when it was dropped. */
  private segment(index: number, urgent: boolean): Promise<AudioBuffer | null> {
    const have = this.buffers.get(index);
    if (have) return Promise.resolve(have);
    const asked = this.pending.get(index);
    if (asked) return asked;
    const plan = this.plan;
    if (!plan) return Promise.resolve(null);
    const job = this.fetchSegment(plan, index, urgent).then((buffer) => {
      this.pending.delete(index);
      if (buffer && this.plan === plan && !this.disposed) {
        this.buffers.set(index, buffer);
        // A segment that arrives while the sound waits for it, or just behind what is queued, goes on at once.
        queueMicrotask(() => this.refill());
      }
      return this.plan === plan ? buffer : null;
    });
    this.pending.set(index, job);
    return job;
  }

  private async fetchSegment(plan: SegmentPlan, index: number, urgent: boolean): Promise<AudioBuffer | null> {
    const url = plan.urlOf(index);
    let failures = 0;
    for (;;) {
      if (this.disposed || this.plan !== plan) return null;
      try {
        const answer = await fetch(url);
        if (answer.status === 202) {
          await new Promise((done) => setTimeout(done, RETRY_MS));
          continue;
        }
        if (!answer.ok) {
          this.events.onError(
            answer.status === 404 || answer.status === 410
              ? "The sound changed: it is being prepared again."
              : `The sound could not be loaded (${answer.status}).`,
          );
          return null;
        }
        const bytes = await answer.arrayBuffer();
        if (this.disposed || this.plan !== plan) return null;
        return await this.ensureContext().decodeAudioData(bytes);
      } catch (error) {
        failures += 1;
        if (failures >= 4 || !urgent) {
          this.events.onError(error instanceof Error ? `The sound could not be loaded: ${error.message}` : "The sound could not be loaded.");
          return null;
        }
        await new Promise((done) => setTimeout(done, RETRY_MS * failures));
      }
    }
  }

  // ----------------------------------------------------------------------------- for the checks

  /** What is scheduled: the segment and the context time it starts at (read by the browser check). */
  debug(): { mode: string; position: number; contextTime: number; scheduled: Array<{ index: number; when: number }>; stalls: number } {
    return {
      mode: this.mode,
      position: this.position(),
      contextTime: this.context?.currentTime ?? 0,
      scheduled: [...this.scheduled.entries()].map(([index, item]) => ({ index, when: item.when })),
      stalls: this.stalls,
    };
  }
}
