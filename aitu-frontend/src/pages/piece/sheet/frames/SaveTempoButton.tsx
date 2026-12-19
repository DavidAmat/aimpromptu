/**
 * Save the speed of a PDF piece (implementation 10, Phase 3), beside the speed field.
 *
 * The sound of such a piece is rendered at its tempo: a tempo that is not saved plays only a preview of the first 10 s,
 * which is how the right one is found quickly; **Save** keeps it for the piece and has the whole piece rendered at it.
 * It is enabled only when the field differs from the saved tempo (or none is saved), and shows **Saved** once it is.
 */

import Button from "@mui/material/Button";
import Tooltip from "@mui/material/Tooltip";
import CheckIcon from "@mui/icons-material/Check";

export function SaveTempoButton({
  tempo,
  saved,
  busy,
  onSave,
  placement = "top",
  "data-testid": testId,
}: {
  /** What the speed field says. */
  tempo: number;
  /** The tempo saved for the piece, or `null`. */
  saved: number | null;
  busy: boolean;
  onSave: () => void;
  placement?: "top" | "bottom";
  "data-testid"?: string;
}) {
  const isSaved = saved !== null && Math.abs(saved - tempo) < 0.0005;
  return (
    <Tooltip
      title={isSaved ? "This speed is saved for the piece" : "Save this speed: the whole piece is made at it"}
      placement={placement}
      describeChild
      disableInteractive
    >
      <span>
        <Button
          size="small"
          variant={isSaved ? "text" : "outlined"}
          disabled={isSaved || busy}
          onClick={onSave}
          startIcon={isSaved ? <CheckIcon fontSize="small" /> : undefined}
          data-testid={testId}
          sx={{ flexShrink: 0, minWidth: 0 }}
        >
          {isSaved ? "Saved" : busy ? "Saving…" : "Save"}
        </Button>
      </span>
    </Tooltip>
  );
}

export default SaveTempoButton;
