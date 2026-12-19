/**
 * The controls of the piano sound (implementation 10, Phase 2, section D7): preset, level, equalizer, room, pedal and
 * notes. A group has one plain line under its title. The controls only change the setting held by the page; nothing is sent
 * until **Save as my sound**.
 */

import type { ReactNode } from "react";
import Box from "@mui/material/Box";
import MenuItem from "@mui/material/MenuItem";
import Slider from "@mui/material/Slider";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { MAESTRO_YEARS, type SoundSetting } from "../../api";
import { PillButton, Segmented } from "../../ui";
import { EQ_LABELS, EQ_NAMES, presetLabel, signed } from "./words";

interface ControlsProps {
  setting: SoundSetting;
  presets: Record<string, SoundSetting>;
  onChange: (next: SoundSetting) => void;
  onPreset: (name: string) => void;
}

const FLAT: number[] = [0, 0, 0, 0, 0, 0, 0];

function Group({ title, line, action, children }: { title: string; line: string; action?: ReactNode; children: ReactNode }) {
  return (
    <Box component="section" aria-label={title} sx={{ mb: 3 }}>
      <Stack direction="row" sx={{ alignItems: "center", minHeight: 28 }}>
        <Typography variant="h4" sx={{ fontSize: 15, fontWeight: 600, flexGrow: 1 }}>
          {title}
        </Typography>
        {action}
      </Stack>
      <Typography sx={{ fontSize: 13, color: "text.secondary", mb: 1 }}>{line}</Typography>
      {children}
    </Box>
  );
}

interface LineSliderProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  /** How the value is written beside the label. */
  show: (value: number) => string;
  onChange: (value: number) => void;
  disabled?: boolean;
}

function LineSlider({ label, value, min, max, step, show, onChange, disabled }: LineSliderProps) {
  return (
    <Box sx={{ mb: 0.5 }}>
      <Stack direction="row" sx={{ justifyContent: "space-between", fontSize: 13 }}>
        <Typography component="span" sx={{ fontSize: 13 }}>
          {label}
        </Typography>
        <Typography component="span" sx={{ fontSize: 13, color: "text.secondary", fontVariantNumeric: "tabular-nums" }}>
          {show(value)}
        </Typography>
      </Stack>
      <Slider
        size="small"
        aria-label={label}
        value={value}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        getAriaValueText={show}
        onChange={(_event, next) => onChange(next as number)}
      />
    </Box>
  );
}

export function SoundControls({ setting, presets, onChange, onPreset }: ControlsProps) {
  const { room, pedal, velocity } = setting;
  const room_ = (patch: Partial<SoundSetting["room"]>) => onChange({ ...setting, room: { ...room, ...patch } });
  const pedal_ = (patch: Partial<SoundSetting["pedal"]>) => onChange({ ...setting, pedal: { ...pedal, ...patch } });
  const notes_ = (patch: Partial<SoundSetting["velocity"]>) => onChange({ ...setting, velocity: { ...velocity, ...patch } });
  const hasRoom = room.kind !== "none";
  const names = Object.keys(presets);

  return (
    <Box>
      <Group title="Preset" line="A starting point: choosing one replaces every control below.">
        <TextField
          select
          size="small"
          fullWidth
          label="Preset"
          value={names.includes(setting.preset) ? setting.preset : ""}
          onChange={(event) => onPreset(event.target.value)}
          slotProps={{ select: { displayEmpty: true, renderValue: () => presetLabel(setting.preset) } }}
        >
          {names.map((name) => (
            <MenuItem key={name} value={name}>
              {presetLabel(name)}
            </MenuItem>
          ))}
        </TextField>
      </Group>

      <Group title="Level" line="How loud the whole piano is.">
        <LineSlider
          label="Level"
          value={setting.level_db}
          min={-12}
          max={12}
          step={0.5}
          show={(value) => signed(value, "dB")}
          onChange={(level_db) => onChange({ ...setting, level_db })}
        />
      </Group>

      <Group
        title="Equalizer"
        line="Tone by pitch, low to high in Hz: lower the booming low end, lift the sparkle on top."
        action={
          <PillButton kind="quiet" size="small" onClick={() => onChange({ ...setting, eq_db: [...FLAT] })}>
            Flat
          </PillButton>
        }
      >
        <Stack direction="row" sx={{ justifyContent: "space-between", px: 0.5 }}>
          {EQ_LABELS.map((label, band) => (
            <Stack key={label} sx={{ alignItems: "center", width: 40 }}>
              <Typography sx={{ fontSize: 12, color: "text.secondary", fontVariantNumeric: "tabular-nums" }}>
                {signed(setting.eq_db[band], "", 1).trim()}
              </Typography>
              <Slider
                size="small"
                orientation="vertical"
                aria-label={`Equalizer ${EQ_NAMES[band]}`}
                data-testid={`eq-${band}`}
                value={setting.eq_db[band]}
                min={-9}
                max={9}
                step={0.5}
                getAriaValueText={(value) => signed(value, "dB")}
                onChange={(_event, next) => {
                  const eq_db = [...setting.eq_db];
                  eq_db[band] = next as number;
                  onChange({ ...setting, eq_db });
                }}
                sx={{ height: 110, my: 1 }}
              />
              <Typography sx={{ fontSize: 12 }}>{label}</Typography>
            </Stack>
          ))}
        </Stack>
        <Typography sx={{ fontSize: 12, color: "text.secondary", textAlign: "right" }}>Hz, in dB</Typography>
      </Group>

      <Group title="Room" line="The space around the piano: the hall of a MAESTRO recording, a made room, or none.">
        <Box sx={{ mb: 1.5 }}>
          <Segmented
            label="Room"
            value={room.kind}
            options={[
              { value: "maestro", label: "MAESTRO hall" },
              { value: "synthetic", label: "Made room" },
              { value: "none", label: "None" },
            ]}
            onChange={(kind) => room_({ kind })}
          />
        </Box>
        {room.kind === "maestro" ? (
          <TextField
            select
            size="small"
            fullWidth
            label="Year of the hall"
            value={room.year}
            onChange={(event) => room_({ year: Number(event.target.value) })}
            sx={{ mb: 1.5 }}
          >
            {MAESTRO_YEARS.map((year) => (
              <MenuItem key={year} value={year}>
                {year}
              </MenuItem>
            ))}
          </TextField>
        ) : null}
        {hasRoom ? (
          <LineSlider
            label="Room level"
            value={room.wet_db}
            min={-30}
            max={-6}
            step={0.5}
            show={(value) => signed(value, "dB")}
            onChange={(wet_db) => room_({ wet_db })}
          />
        ) : null}
        {room.kind === "synthetic" ? (
          <>
            <LineSlider
              label="Rings for"
              value={room.rt60_s}
              min={0.3}
              max={3}
              step={0.05}
              show={(value) => `${value.toFixed(2)} s`}
              onChange={(rt60_s) => room_({ rt60_s })}
            />
            <LineSlider
              label="Brightness"
              value={room.brightness}
              min={-1}
              max={1}
              step={0.05}
              show={(value) => (value > 0 ? "+" : "") + value.toFixed(2)}
              onChange={(brightness) => room_({ brightness })}
            />
            <LineSlider
              label="Delay before the room"
              value={room.predelay_ms}
              min={0}
              max={50}
              step={1}
              show={(value) => `${value.toFixed(0)} ms`}
              onChange={(predelay_ms) => room_({ predelay_ms })}
            />
          </>
        ) : null}
      </Group>

      <Group title="Pedal" line="Lifted at every bar line, so each bar rings but bars do not blur.">
        <Box sx={{ mb: 1.5 }}>
          <Segmented
            label="Pedal"
            value={pedal.on ? "on" : "off"}
            options={[
              { value: "on", label: "On" },
              { value: "off", label: "Off" },
            ]}
            onChange={(value) => pedal_({ on: value === "on" })}
          />
        </Box>
        <LineSlider
          label="Lifted before the bar line"
          value={pedal.up_before_ms}
          min={0}
          max={100}
          step={5}
          show={(value) => `${value.toFixed(0)} ms`}
          onChange={(up_before_ms) => pedal_({ up_before_ms })}
          disabled={!pedal.on}
        />
        <LineSlider
          label="Down again after"
          value={pedal.down_after_ms}
          min={0}
          max={300}
          step={5}
          show={(value) => `${value.toFixed(0)} ms`}
          onChange={(down_after_ms) => pedal_({ down_after_ms })}
          disabled={!pedal.on}
        />
        <LineSlider
          label="Depth"
          value={pedal.depth}
          min={1}
          max={127}
          step={1}
          show={(value) => `${value}`}
          onChange={(depth) => pedal_({ depth })}
          disabled={!pedal.on}
        />
      </Group>

      <Group title="Notes" line="The score has no loudness, so every note starts at the base; accents lift the tune and the first note of each bar.">
        <LineSlider
          label="Base velocity"
          value={velocity.base}
          min={20}
          max={110}
          step={1}
          show={(value) => `${value}`}
          onChange={(base) => notes_({ base })}
        />
        <LineSlider
          label="Top voice accent"
          value={velocity.top_accent}
          min={0}
          max={20}
          step={1}
          show={(value) => `+${value}`}
          onChange={(top_accent) => notes_({ top_accent })}
        />
        <LineSlider
          label="Bar accent"
          value={velocity.bar_accent}
          min={0}
          max={20}
          step={1}
          show={(value) => `+${value}`}
          onChange={(bar_accent) => notes_({ bar_accent })}
        />
      </Group>
    </Box>
  );
}

export default SoundControls;
