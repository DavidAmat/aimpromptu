/** The words of **Settings**: the names of the presets and the equalizer's bands. */

/** The preset's name as the user reads it: "maestro-hall" is "MAESTRO hall", "maestro-2011" is "MAESTRO hall 2011". */
export function presetLabel(name: string): string {
  if (name === "maestro-hall") return "MAESTRO hall";
  if (name === "dry") return "Dry";
  const year = /^maestro-(\d{4})$/.exec(name);
  return year ? `MAESTRO hall ${year[1]}` : name;
}

/** The seven bands of the equalizer, low to high. */
export const EQ_LABELS = ["<125", "125", "250", "500", "1k", "2k", ">4k"] as const;
/** The same bands in full, for a screen reader. */
export const EQ_NAMES = [
  "below 125 Hz",
  "125 to 250 Hz",
  "250 to 500 Hz",
  "500 Hz to 1 kHz",
  "1 to 2 kHz",
  "2 to 4 kHz",
  "above 4 kHz",
] as const;

export const signed = (value: number, unit: string, digits = 1) =>
  `${value > 0 ? "+" : ""}${value.toFixed(digits)} ${unit}`;
