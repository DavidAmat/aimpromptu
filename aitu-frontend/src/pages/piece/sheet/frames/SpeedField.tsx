/**
 * The speed the sheet plays at, beside Play (implementation 07, Phase 9): a field that takes any number from 0.25 to
 * 4 (0.87, 1.24). Enter or leaving the field sets it, Escape puts the number back. The pitch stays the same.
 */

import { useRef, useState, type KeyboardEvent } from "react";
import InputAdornment from "@mui/material/InputAdornment";
import TextField from "@mui/material/TextField";
import Tooltip from "@mui/material/Tooltip";
import { MAX_SPEED, MIN_SPEED, parseSpeed } from "./speed";

export function SpeedField({
  speed,
  onSpeed,
  placement = "top",
  "data-testid": testId,
}: {
  speed: number;
  onSpeed: (next: number) => void;
  placement?: "top" | "bottom";
  "data-testid"?: string;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  // Escape leaves the field too: its blur must not set what was typed.
  const dropped = useRef(false);
  const commit = () => {
    const next = dropped.current || draft === null ? null : parseSpeed(draft);
    dropped.current = false;
    setDraft(null);
    if (next !== null && next !== speed) onSpeed(next);
  };
  const onKey = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key !== "Enter" && event.key !== "Escape") return;
    event.stopPropagation();
    dropped.current = event.key === "Escape";
    // Out of the field: Space plays again.
    event.currentTarget.querySelector("input")?.blur();
  };
  return (
    <Tooltip title={`Speed (${MIN_SPEED} to ${MAX_SPEED})`} placement={placement} describeChild disableInteractive>
      <TextField
        size="small"
        value={draft ?? String(speed)}
        onChange={(event) => setDraft(event.target.value)}
        onFocus={(event) => event.target.select()}
        onBlur={commit}
        onKeyDown={onKey}
        slotProps={{
          input: { endAdornment: <InputAdornment position="end" sx={{ ml: 0.25 }}>×</InputAdornment> },
          htmlInput: { inputMode: "decimal", "aria-label": "Speed", autoComplete: "off", "data-testid": testId },
        }}
        sx={{
          width: 76,
          flexShrink: 0,
          "& .MuiInputBase-root": { pr: 1 },
          "& input": { py: 0.5, pl: 1, pr: 0, textAlign: "right", fontVariantNumeric: "tabular-nums" },
        }}
      />
    </Tooltip>
  );
}

export default SpeedField;
