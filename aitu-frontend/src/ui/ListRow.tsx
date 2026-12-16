/**
 * One row of a list: a title, its meta (a date, a count), its status, and the `⋯` menu of its
 * secondary actions (plan section 7.4). Flat, with a hover colour; the whole row opens the thing.
 *
 * The title is truncated with the full value on hover, so a 200-character title never sets the
 * height of the row (guidelines 5.3). Meta and status have fixed widths, so they line up from one
 * row to the next.
 */

import type { HTMLAttributes, ReactNode } from "react";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import Typography from "@mui/material/Typography";
import { radius } from "./tokens";
import RowMenu, { type RowMenuItem } from "./RowMenu";

export interface ListRowProps {
  title: string;
  /** Before the title: an icon or a small picture. */
  leading?: ReactNode;
  /** A small mark right after the title that never shrinks (the "Check" of a classical work). */
  after?: ReactNode;
  /** A short state ("Sheet", "Notes"), in its own column. */
  status?: ReactNode;
  /** A date or a count, right-aligned in its own column. */
  meta?: ReactNode;
  menu?: readonly RowMenuItem[];
  onOpen?: () => void;
  selected?: boolean;
  /** Steps of indentation before the row's content (the Folders view: one step per level of folder). */
  indent?: number;
  /**
   * For a list of long titles (the classical works): on a narrow screen the title takes the room of the date and the
   * state, has up to two lines, and the steps of indentation are narrower.
   */
  compact?: boolean;
  /** Under the title, on a narrow screen only: what the hidden state and date column say. */
  detail?: ReactNode;
  /** Props of the row's box: drag and drop in the Folders view (implementation 04-3). */
  rowProps?: HTMLAttributes<HTMLDivElement> & { "data-drop-over"?: string };
  "data-testid"?: string;
}

/** One step of indentation, in px: about the width of the disclosure triangle and the folder icon. */
export const INDENT_STEP = 28;

export function ListRow({
  title,
  leading,
  after,
  status,
  meta,
  menu,
  onOpen,
  selected,
  compact,
  detail,
  indent = 0,
  rowProps,
  "data-testid": testId,
}: ListRowProps) {
  /** The indentation of a narrow screen is narrower in a compact list. */
  const step = compact ? 16 : INDENT_STEP;
  return (
    <Box
      {...rowProps}
      data-testid={testId}
      sx={(theme) => ({
        display: "flex",
        alignItems: "center",
        gap: 1,
        pr: 0.5,
        borderRadius: `${radius.row}px`,
        backgroundColor: selected ? (theme.vars ?? theme).palette.action.selected : "transparent",
        "&:hover": { backgroundColor: (theme.vars ?? theme).palette.action.hover },
        // A folder a dragged row is over (the Folders view).
        "&[data-drop-over]": { outline: `2px solid ${(theme.vars ?? theme).palette.primary.main}`, outlineOffset: -2 },
      })}
    >
      <ButtonBase
        onClick={onOpen}
        focusRipple
        sx={{
          flex: 1,
          minWidth: 0,
          display: "flex",
          alignItems: "center",
          gap: 1.5,
          justifyContent: "flex-start",
          textAlign: "left",
          px: { xs: 1, sm: 1.5 },
          ...(indent > 0 ? { pl: { xs: `${8 + indent * step}px`, sm: `${12 + indent * INDENT_STEP}px` } } : {}),
          py: 1.25,
          borderRadius: `${radius.row}px`,
        }}
      >
        {leading}
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography
            noWrap
            title={title}
            sx={{
              fontWeight: 500,
              ...(compact
                ? {
                    // Two lines on a narrow screen, so a long title still says what it is.
                    whiteSpace: { xs: "normal", sm: "nowrap" },
                    display: { xs: "-webkit-box", sm: "block" },
                    WebkitLineClamp: { xs: 2, sm: "unset" },
                    WebkitBoxOrient: "vertical",
                    overflowWrap: "anywhere",
                  }
                : {}),
            }}
          >
            {title}
          </Typography>
          {detail ? (
            <Typography variant="body2" color="text.secondary" noWrap sx={{ display: { xs: "block", sm: "none" } }}>
              {detail}
            </Typography>
          ) : null}
        </Box>
        {after}
        <Box sx={{ width: 96, flexShrink: 0, color: "text.secondary", display: { xs: "none", sm: "block" } }}>
          {typeof status === "string" ? <Typography variant="body2" color="text.secondary">{status}</Typography> : status}
        </Box>
        <Typography
          variant="body2"
          color="text.secondary"
          noWrap
          sx={{
            width: { xs: compact ? 0 : 76, sm: 112 },
            flexShrink: 0,
            textAlign: "right",
            fontVariantNumeric: "tabular-nums",
            ...(compact ? { display: { xs: "none", sm: "block" } } : {}),
          }}
        >
          {meta}
        </Typography>
      </ButtonBase>
      {menu && menu.length > 0 ? <RowMenu items={menu} /> : <Box sx={{ width: 34 }} />}
    </Box>
  );
}

export default ListRow;
