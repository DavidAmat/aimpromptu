/**
 * The rows of the **Classical** tree (implementation 09, Phase 6b, section 8.2): a composer or genre, and a work.
 *
 * A work's row is a grid: play, title (with its key in grey), the opening (the first right-hand notes, drawn by the
 * backend), **Check**, pages and `⋯`. The title column has a fixed share of the row, so the opening starts at the same x
 * in every row; a work with no sheet leaves the room of the opening and of the button empty. When the tree is narrow (a
 * container query, so it follows the room the tree has, not the window) the key and the pages go under the title, and the
 * opening under them.
 *
 * One step of indentation is 16 px. Both rows are memoised: opening one branch draws none of the others again.
 */

import { memo } from "react";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import Chip from "@mui/material/Chip";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import { keyframes } from "@mui/material/styles";
import DeleteIcon from "@mui/icons-material/DeleteOutlined";
import DriveFileRenameIcon from "@mui/icons-material/DriveFileRenameOutline";
import EditIcon from "@mui/icons-material/EditOutlined";
import LaunchIcon from "@mui/icons-material/Launch";
import PlayIcon from "@mui/icons-material/PlayArrowRounded";
import StopIcon from "@mui/icons-material/StopRounded";
import { openingSvgUrl, type WorkRow } from "../../api";
import { FolderLeading } from "../../components/folders/FolderLeading";
import { IconAction, radius, RowMenu } from "../../ui";
import { pagesText, workCount } from "./classicalTree";

/** One step of indentation, in px. */
export const STEP = 16;
/**
 * What the tree does as it gets narrower (container queries: they follow the room the tree has, not the window).
 * Below 900 px the key and the pages go under the title, and the opening stays beside it; below 600 px the opening goes
 * under them too.
 */
const MID = "@container (max-width: 899px)";
const NARROW = "@container (max-width: 599px)";
/** The least height of the opening's room, so most rows do not jump when its picture loads. */
const OPENING_ROOM = 56;

const sweep = keyframes`from { width: 0; } to { width: 100%; }`;

/** A composer or a genre: opens and closes. */
export const BranchRow = memo(function BranchRow({
  branch,
  level,
  composer,
  genre,
  testId,
  name,
  count,
  open,
  onToggle,
  onRename,
}: {
  branch: string;
  level: 1 | 2;
  /** What **Rename** renames: a composer (`genre: null`), or one genre of it. */
  composer: string;
  genre: string | null;
  testId: string;
  name: string;
  count: number;
  open: boolean;
  onToggle: (branch: string) => void;
  onRename: (target: { composer: string; genre: string | null }) => void;
}) {
  return (
    <Box role="treeitem" aria-level={level} aria-expanded={open} data-branch={branch}>
      <Box
        data-testid={testId}
        sx={(theme) => ({
          display: "flex",
          alignItems: "center",
          pr: 0.5,
          borderRadius: `${radius.row}px`,
          "&:hover": { backgroundColor: (theme.vars ?? theme).palette.action.hover },
        })}
      >
        <ButtonBase
          data-row-button
          onClick={() => onToggle(branch)}
          focusRipple
          sx={{
            flex: 1,
            minWidth: 0,
            justifyContent: "flex-start",
            textAlign: "left",
            gap: 1.5,
            py: 0.875,
            pl: `${8 + (level - 1) * STEP}px`,
            borderRadius: `${radius.row}px`,
          }}
        >
          <FolderLeading open={open} />
          <Typography noWrap title={name} sx={{ fontWeight: 500, minWidth: 0 }}>
            {name}
          </Typography>
          <Typography variant="body2" color="text.secondary" noWrap sx={{ flexShrink: 0, fontVariantNumeric: "tabular-nums" }}>
            {workCount(count)}
          </Typography>
        </ButtonBase>
        <RowMenu items={[{ label: "Rename", icon: <DriveFileRenameIcon fontSize="small" />, onClick: () => onRename({ composer, genre }) }]} />
      </Box>
    </Box>
  );
});

/**
 * One work. `active`: its opening is chosen to play; `duration`: how long it lasts once it really plays (a line then moves
 * under the opening). The row opens the work; the play button and the menu never do.
 */
export const WorkRowView = memo(function WorkRowView({
  work,
  active,
  duration,
  onOpen,
  onEdit,
  onDelete,
  onPlay,
}: {
  work: WorkRow;
  active: boolean;
  duration: number | null;
  onOpen: (work: WorkRow) => void;
  onEdit: (work: WorkRow) => void;
  onDelete: (work: WorkRow) => void;
  onPlay: (work: WorkRow) => void;
}) {
  const key = work.musicalKey ?? "";
  const pages = pagesText(work);
  const hasOpening = work.opening !== null;
  return (
    <Box role="treeitem" aria-level={3}>
      <Box
        data-testid={`work-${work.projectId}`}
        onClick={() => onOpen(work)}
        sx={(theme) => ({
          display: "grid",
          alignItems: "center",
          columnGap: 1,
          pl: `${8 + 2 * STEP}px`,
          pr: 0.5,
          minHeight: 40,
          cursor: "pointer",
          borderRadius: `${radius.row}px`,
          gridTemplateAreas: '"play title open check pages menu"',
          gridTemplateColumns: "32px minmax(220px, 30%) minmax(0, 1fr) 64px 84px 34px",
          "&:hover, &:has(.Mui-focusVisible)": { backgroundColor: (theme.vars ?? theme).palette.action.hover },
          [MID]: {
            gridTemplateAreas: '"play title open check menu" ". sub open check menu"',
            gridTemplateColumns: "32px minmax(200px, 30%) minmax(0, 1fr) 64px 34px",
          },
          [NARROW]: {
            gridTemplateAreas: '"play title check menu" ". sub sub sub" ". open open open"',
            gridTemplateColumns: "32px minmax(0, 1fr) auto 34px",
          },
        })}
      >
        <Box sx={{ gridArea: "play", display: "flex" }}>
          {hasOpening ? (
            <IconAction
              title={active ? "Stop" : "Play the opening"}
              icon={active ? <StopIcon fontSize="small" /> : <PlayIcon fontSize="small" />}
              onClick={(event) => {
                event.stopPropagation();
                onPlay(work);
              }}
              data-testid={`play-${work.projectId}`}
            />
          ) : null}
        </Box>
        <ButtonBase
          data-row-button
          focusRipple
          sx={{ gridArea: "title", display: "flex", justifyContent: "flex-start", textAlign: "left", minWidth: 0, py: 0.75, px: 0.5, borderRadius: `${radius.row}px` }}
        >
          <Typography
            component="p"
            noWrap
            title={work.title}
            sx={{
              fontWeight: 500,
              minWidth: 0,
              // Narrow: up to two lines, so a long title still says what it is.
              [MID]: { whiteSpace: "normal", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflowWrap: "anywhere" },
            }}
          >
            {work.title}
          </Typography>
          {key ? (
            <Typography component="span" variant="body2" color="text.secondary" noWrap sx={{ ml: 1, flexShrink: 0, maxWidth: "45%", [MID]: { display: "none" } }}>
              {key}
            </Typography>
          ) : null}
        </ButtonBase>
        {/* Narrow only: the key and the pages, under the title. */}
        <Typography
          variant="body2"
          color="text.secondary"
          noWrap
          sx={{ gridArea: "sub", display: "none", px: 0.5, [MID]: { display: key || pages !== "–" ? "block" : "none" } }}
        >
          {[key, pages === "–" ? "" : pages].filter(Boolean).join(" · ")}
        </Typography>
        <Box sx={{ gridArea: "open", minWidth: 0, minHeight: hasOpening ? OPENING_ROOM : 0, display: "flex", alignItems: "center" }}>
          {hasOpening ? (
            <Box sx={{ maxWidth: "100%", py: 0.5 }}>
              <Box
                component="img"
                loading="lazy"
                decoding="async"
                alt=""
                src={openingSvgUrl(work)}
                data-testid={`opening-${work.projectId}`}
                onError={(event) => {
                  event.currentTarget.style.visibility = "hidden";
                }}
                sx={[
                  { display: "block", maxWidth: "100%", height: "auto" },
                  // Black ink on transparent: white in the dark scheme.
                  (theme) => theme.applyStyles("dark", { filter: "invert(1)" }),
                ]}
              />
              <Box sx={{ height: 2, mt: "3px" }}>
                {active && duration !== null ? (
                  <Box
                    data-testid={`progress-${work.projectId}`}
                    sx={{ height: 2, bgcolor: "text.primary", animation: `${sweep} ${duration}s linear forwards` }}
                  />
                ) : null}
              </Box>
            </Box>
          ) : null}
        </Box>
        <Box sx={{ gridArea: "check", display: "flex", justifyContent: "flex-end" }}>
          {work.review ? (
            <Tooltip title="Check the details, then save">
              <Chip label="Check" size="small" variant="outlined" data-testid="check-mark" sx={{ fontWeight: 600, height: 20 }} />
            </Tooltip>
          ) : null}
        </Box>
        <Typography
          variant="body2"
          color="text.secondary"
          noWrap
          sx={{ gridArea: "pages", textAlign: "right", fontVariantNumeric: "tabular-nums", [MID]: { display: "none" } }}
        >
          {pages}
        </Typography>
        <Box sx={{ gridArea: "menu", display: "flex" }}>
          <RowMenu
            items={[
              { label: "Open", icon: <LaunchIcon fontSize="small" />, onClick: () => onOpen(work) },
              { label: "Edit details", icon: <EditIcon fontSize="small" />, onClick: () => onEdit(work) },
              { label: "Delete", icon: <DeleteIcon fontSize="small" />, onClick: () => onDelete(work), danger: true },
            ]}
          />
        </Box>
      </Box>
    </Box>
  );
});
