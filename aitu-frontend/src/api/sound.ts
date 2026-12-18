/**
 * The piano sound (implementation 10, Phase 2): the setting the user tunes on **Settings**, and the excerpts played with it.
 * Mirrors `aitu-backend/src/aitu_backend/api/sound.py`. The setting travels in the backend's own names (snake_case), so the
 * object that the page edits is the object the backend validates.
 */

import { buildUrl, request } from "./client";

export type RoomKind = "maestro" | "synthetic" | "none";

/** The years of the MAESTRO recordings whose hall can be the room (`setting.MAESTRO_YEARS`). */
export const MAESTRO_YEARS = [2004, 2006, 2008, 2009, 2011, 2013, 2014, 2015, 2017, 2018] as const;

export interface RoomSetting {
  kind: RoomKind;
  year: number;
  wet_db: number;
  rt60_s: number;
  predelay_ms: number;
  brightness: number;
}

export interface PedalSetting {
  on: boolean;
  up_before_ms: number;
  down_after_ms: number;
  depth: number;
}

export interface VelocitySetting {
  base: number;
  top_accent: number;
  bar_accent: number;
}

export interface SoundSetting {
  version: 1;
  /** A free label: the preset the setting started from. */
  preset: string;
  level_db: number;
  /** Seven bands: below 125 Hz, 125-250, 250-500, 500-1k, 1k-2k, 2k-4k, above 4k. */
  eq_db: number[];
  room: RoomSetting;
  pedal: PedalSetting;
  velocity: VelocitySetting;
}

/** Where the setting in force comes from: the user's own, the master user's default, or the code's. */
export type SettingSource = "mine" | "master" | "default";

export interface SoundSettingState {
  setting: SoundSetting;
  source: SettingSource;
  /** What **Back to default** gives. */
  default: SoundSetting;
  presets: Record<string, SoundSetting>;
}

export interface SettingAnswer {
  setting: SoundSetting;
  source: SettingSource;
}

/** A real recording of a pianist and the same passage played by the app (the calibration list). */
export interface ReferenceExcerpt {
  id: string;
  work: string;
  /** The year of the MAESTRO recording. */
  year: number;
  seconds: number;
  texture: string;
}

/** An excerpt of a Chopin work of the Classical library, played from the app's own score. */
export interface ChopinExcerpt {
  id: string;
  title: string;
  genre: string;
  seconds: number;
}

export interface ExcerptLists {
  reference: ReferenceExcerpt[];
  chopin: ChopinExcerpt[];
}

/** The fields the backend holds as floats: Python writes `5.0` where JavaScript writes `5`. */
const FLOAT_FIELDS = new Set([
  "level_db",
  "eq_db",
  "wet_db",
  "rt60_s",
  "predelay_ms",
  "brightness",
  "up_before_ms",
  "down_after_ms",
]);

function canonical(value: unknown, float: boolean): string {
  if (typeof value === "number") {
    // Three decimals; `+ 0` turns -0 into 0, as the backend does.
    const rounded = float ? Number(value.toFixed(3)) + 0 : value;
    return float && Number.isInteger(rounded) ? rounded.toFixed(1) : String(rounded);
  }
  if (Array.isArray(value)) return `[${value.map((item) => canonical(item, float)).join(",")}]`;
  if (value !== null && typeof value === "object") {
    const record = value as Record<string, unknown>;
    const parts = Object.keys(record)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${canonical(record[key], FLOAT_FIELDS.has(key))}`);
    return `{${parts.join(",")}}`;
  }
  return JSON.stringify(value);
}

/**
 * The setting as the backend's `canonical_json` writes it: sorted keys, no spaces, floats to 3 decimals and always with
 * a decimal point. The same setting is then the same text, the same address and the same cached audio.
 */
export const canonicalSetting = (setting: SoundSetting) => canonical(setting, false);

/** The `s` of an excerpt's address: the base64url of the canonical JSON, with no padding. */
export function settingParam(setting: SoundSetting): string {
  const bytes = new TextEncoder().encode(canonicalSetting(setting));
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** The excerpt played with `setting`, saved or not. The first request of a new setting takes about 2 seconds. */
export const oursUrl = (id: string, setting: SoundSetting) =>
  buildUrl(`/sound/excerpts/${encodeURIComponent(id)}/ours.wav`, { s: settingParam(setting) });

/** The real recording of a reference excerpt. */
export const realUrl = (id: string) => buildUrl(`/sound/excerpts/${encodeURIComponent(id)}/real.wav`);

export const soundApi = {
  /** The setting in force, where it comes from, the default and the presets. */
  state: (signal?: AbortSignal) => request<SoundSettingState>("/sound/setting", { signal }),
  /** **Save as my sound**. */
  save: (setting: SoundSetting) => request<SettingAnswer>("/sound/setting", { method: "PUT", body: setting }),
  /** **Back to default**: forget the user's own setting; the answer is the one now in force. */
  reset: () => request<SettingAnswer>("/sound/setting", { method: "DELETE" }),
  excerpts: (signal?: AbortSignal) => request<ExcerptLists>("/sound/excerpts", { signal }),
  /** Why an excerpt's address did not play (an audio element says only that it failed): the backend's sentence, or `null`. */
  why: async (url: string): Promise<string | null> => {
    try {
      const response = await fetch(url, { headers: { Range: "bytes=0-0" } });
      if (response.ok) return null;
      const payload = (await response.json()) as { detail?: unknown };
      return typeof payload.detail === "string" ? payload.detail : null;
    } catch {
      return null;
    }
  },
};
