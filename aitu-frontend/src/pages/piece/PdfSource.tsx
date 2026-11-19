/**
 * The Source step of a piece made from a PDF (implementation 07, Phase 8): choose the pages of the piece, read
 * them, and open its sheet.
 *
 * A PDF uploaded from **New project → From source** opens here. Every page is shown as a picture with a box to
 * tick; the field **Pages** holds the same choice as text (`1-3, 5`), for a long PDF. **Read N pages** starts the
 * reading (a job, `pdf-read:<uuid>`): a bar with the page being read and about how long is left, and **Stop**.
 * When it is done the piece opens on its sheet, kept as printed.
 *
 * A piece already read comes back here from its `⋯` menu (**Read other pages**): the pages read last time are
 * ticked, and a new reading replaces the notes and the sheet, after a confirm.
 *
 * A copy of a PDF piece (a duplicate, a version of the library) does not keep the PDF: the step says so.
 */

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Checkbox from "@mui/material/Checkbox";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import LinearProgress from "@mui/material/LinearProgress";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import ChevronLeftIcon from "@mui/icons-material/ChevronLeft";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import StopIcon from "@mui/icons-material/Stop";
import ZoomInIcon from "@mui/icons-material/ZoomIn";
import { useNavigate } from "react-router-dom";
import { ApiError, MAX_PDF_PAGES_READ, PDF_SECONDS_PER_PAGE, pdfApi, type PdfInfo } from "../../api";
import { useProgress } from "../../hooks/useProgress";
import { ROUTES } from "../../layout/routes";
import { ConfirmDialog, EmptyState, IconAction, PillButton, progressSx, ui } from "../../ui";
import { parsePages, pagesText } from "./pdfPages";
import { SAVED_NAVIGATION, stepStatus, usePiece } from "./pieceContext";

/** The width of the pictures asked for: twice the width they are shown at, for sharp screens. */
const THUMB_WIDTH = 360;
const LARGE_WIDTH = 1400;
/** The words the backend's job ends with when Stop was pressed. */
const STOPPED = "The reading was stopped.";

const said = (caught: unknown, fallback: string) => (caught instanceof Error ? caught.message : fallback);

/** "about 3 min" or "about 40 s". */
function about(seconds: number): string {
  if (seconds < 60) return `about ${Math.max(5, Math.round(seconds / 5) * 5)} s`;
  return `about ${Math.round(seconds / 60)} min`;
}

export function PdfSource() {
  const { uuid, status, refresh, readOnly } = usePiece();
  const navigate = useNavigate();
  const [info, setInfo] = useState<PdfInfo | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [chosen, setChosen] = useState<number[]>([]);
  const [text, setText] = useState("");
  const [textError, setTextError] = useState<string | null>(null);
  const [large, setLarge] = useState<number | null>(null);
  const [confirming, setConfirming] = useState(false);

  useEffect(() => {
    if (!uuid) return;
    const controller = new AbortController();
    pdfApi
      .get(uuid, controller.signal)
      .then((found) => {
        setInfo(found);
        // The pages read last time, or every page of a PDF short enough to be one piece.
        const first = found.read?.pages ?? (found.pages <= MAX_PDF_PAGES_READ ? Array.from({ length: found.pages }, (_, k) => k + 1) : []);
        setChosen(first);
        setText(pagesText(first));
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        if (caught instanceof ApiError && caught.status === 404) setMissing(true);
        else setError(said(caught, "The PDF could not be loaded."));
      });
    return () => controller.abort();
  }, [uuid]);

  const choose = useCallback((pages: number[]) => {
    const sorted = [...new Set(pages)].sort((a, b) => a - b);
    setChosen(sorted);
    setText(pagesText(sorted));
    setTextError(null);
  }, []);
  const toggle = (page: number) => choose(chosen.includes(page) ? chosen.filter((p) => p !== page) : [...chosen, page]);
  const takeText = () => {
    if (!info) return;
    const parsed = parsePages(text, info.pages);
    if ("error" in parsed) setTextError(parsed.error);
    else choose(parsed.pages);
  };
  const chosenSet = useMemo(() => new Set(chosen), [chosen]);

  // ------------------------------------------------------------------ the reading

  const notes = stepStatus(status, "notes");
  const runningJob = notes?.state === "running" && typeof notes.details.jobId === "string" ? notes.details.jobId : null;
  const [readJob, setReadJob] = useState<{ id: string; device: string; pages: number[] } | null>(null);
  const job = readJob?.id ?? runningJob ?? info?.jobId ?? null;
  const reading = useProgress(job ? pdfApi.progressUrl(job) : null);
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const readingNow = job !== null && reading.status !== "done" && reading.status !== "error";

  const read = async () => {
    if (!uuid || chosen.length === 0) return;
    setConfirming(false);
    setStarting(true);
    setError(null);
    setStopping(false);
    try {
      const handle = await pdfApi.read(uuid, pagesText(chosen));
      setReadJob({ id: handle.jobId, device: handle.device, pages: handle.pages });
      await refresh();
    } catch (caught) {
      setError(said(caught, "The pages could not be read."));
    } finally {
      setStarting(false);
    }
  };

  const stop = async () => {
    if (!uuid) return;
    setStopping(true);
    try {
      await pdfApi.stop(uuid);
    } catch (caught) {
      setError(said(caught, "The reading could not be stopped."));
      setStopping(false);
    }
  };

  const finished = reading.status === "done" || reading.status === "error" ? reading.status : null;
  useEffect(() => {
    if (!job || !finished) return;
    void refresh().then(() => {
      if (finished === "done" && uuid) navigate(ROUTES.project(uuid, "sheet"), { state: SAVED_NAVIGATION });
    });
    // Once per job: `refresh` and `navigate` start nothing new.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job, finished]);
  const jobError =
    finished === "error" && reading.error !== STOPPED && !stopping ? (reading.error ?? "The pages could not be read.") : null;

  // ------------------------------------------------------------------ render

  if (missing) {
    const sheet = stepStatus(status, "sheet");
    return (
      <EmptyState
        message="This copy does not keep the PDF its notes were read from."
        action={
          sheet?.enabled && uuid ? (
            <PillButton kind="primary" onClick={() => navigate(ROUTES.project(uuid, "sheet"))}>
              Open the sheet
            </PillButton>
          ) : undefined
        }
      />
    );
  }
  if (!info) {
    return error ? (
      <Alert severity="error">{error}</Alert>
    ) : (
      <Stack spacing={2} sx={{ pt: 1 }} aria-busy>
        <Skeleton variant="rounded" width={360} height={40} />
        <PageGrid>
          {Array.from({ length: 4 }, (_, k) => (
            <Skeleton key={k} variant="rounded" sx={{ aspectRatio: "1 / 1.414", height: "auto" }} />
          ))}
        </PageGrid>
      </Stack>
    );
  }

  const read_ = info.read ?? null;
  const total = reading.event?.stage === "read" ? reading.event.total : (readJob?.pages.length ?? null);
  const done = reading.event?.stage === "read" ? reading.event.current : 0;
  const perPage = readJob ? PDF_SECONDS_PER_PAGE[readJob.device] : undefined;
  const left = perPage !== undefined && total !== null ? about((total - done) * perPage) : null;
  const stage = !reading.event
    ? "Starting"
    : reading.event.stage === "measure"
      ? "Measuring the pages"
      : reading.event.stage === "write"
        ? "Writing the sheet"
        : `Reading page ${Math.min(done + 1, reading.event.total)} of ${reading.event.total}`;
  const percent =
    reading.event?.stage === "read" && reading.event.total
      ? (reading.event.current / reading.event.total) * 100
      : reading.event?.stage === "write"
        ? 100
        : 0;
  const tooMany = chosen.length > MAX_PDF_PAGES_READ;
  const readLabel = chosen.length === 0 ? "Read pages" : chosen.length === 1 ? "Read 1 page" : `Read ${chosen.length} pages`;
  const sheetReady = stepStatus(status, "sheet")?.enabled === true;

  return (
    <Stack spacing={2} sx={{ pb: 6 }} data-pdf-source data-pdf-pages={info.pages}>
      {error ? (
        <Alert severity="error" onClose={() => setError(null)}>
          {error}
        </Alert>
      ) : null}
      {jobError && !readingNow ? <Alert severity="error">{jobError}</Alert> : null}

      <Stack direction="row" spacing={1.5} sx={{ alignItems: "flex-start", flexWrap: "wrap", rowGap: 1.5 }}>
        <TextField
          size="small"
          label="Pages"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setTextError(null);
          }}
          onBlur={takeText}
          onKeyDown={(event) => {
            if (event.key === "Enter") takeText();
          }}
          disabled={readingNow || readOnly}
          error={textError !== null || tooMany}
          helperText={textError ?? (tooMany ? `One piece reads at most ${MAX_PDF_PAGES_READ} pages` : undefined)}
          placeholder="1-3, 5"
          sx={{ width: { xs: "100%", sm: 240 } }}
          slotProps={{ htmlInput: { "data-testid": "pdf-pages" } }}
        />
        <Stack direction="row" spacing={0.5} sx={{ alignItems: "center", minHeight: 40 }}>
          <PillButton kind="quiet" size="small" disabled={readingNow || readOnly} onClick={() => choose(Array.from({ length: info.pages }, (_, k) => k + 1))}>
            All
          </PillButton>
          <PillButton kind="quiet" size="small" disabled={readingNow || readOnly || chosen.length === 0} onClick={() => choose([])}>
            None
          </PillButton>
        </Stack>
        <Stack direction="row" spacing={1} sx={{ alignItems: "center", minHeight: 40 }}>
          {readingNow ? (
            <PillButton kind="secondary" startIcon={<StopIcon />} busy={stopping} onClick={() => void stop()} data-testid="pdf-stop">
              Stop
            </PillButton>
          ) : readOnly ? null : (
            <PillButton
              kind="primary"
              startIcon={<PlayArrowIcon />}
              busy={starting}
              disabled={chosen.length === 0 || tooMany}
              onClick={() => (read_ ? setConfirming(true) : void read())}
              data-testid="pdf-read"
            >
              {readLabel}
            </PillButton>
          )}
          {sheetReady && !readingNow ? (
            <PillButton kind="quiet" onClick={() => uuid && navigate(ROUTES.project(uuid, "sheet"))}>
              Open the sheet
            </PillButton>
          ) : null}
        </Stack>
      </Stack>

      {readingNow ? (
        <Box role="status" aria-live="polite" sx={progressSx}>
          <LinearProgress variant={reading.event ? "determinate" : "indeterminate"} value={percent} />
          <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 0.75 }} data-testid="pdf-progress">
            {stage}
            {left && reading.event?.stage !== "write" ? ` · ${left} left` : ""}
          </Typography>
        </Box>
      ) : (
        <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: "tabular-nums" }}>
          {info.pages === 1 ? "1 page" : `${info.pages} pages`}
          {chosen.length > 0 && chosen.length < info.pages ? ` · ${chosen.length} chosen` : ""}
          {read_ ? ` · pages ${pagesText(read_.pages)} read, ${read_.notes} notes` : ""}
        </Typography>
      )}

      <PageGrid>
        {Array.from({ length: info.pages }, (_, k) => k + 1).map((page) => (
          <PageCard
            key={page}
            uuid={uuid ?? ""}
            page={page}
            chosen={chosenSet.has(page)}
            disabled={readingNow || !!readOnly}
            onToggle={() => toggle(page)}
            onOpen={() => setLarge(page)}
          />
        ))}
      </PageGrid>

      {large !== null && uuid ? (
        <LargePage
          uuid={uuid}
          page={large}
          count={info.pages}
          chosen={chosenSet.has(large)}
          disabled={readingNow || !!readOnly}
          onToggle={() => toggle(large)}
          onPage={setLarge}
          onClose={() => setLarge(null)}
        />
      ) : null}

      <ConfirmDialog
        open={confirming}
        title={chosen.length === 1 ? "Read 1 page again?" : `Read ${chosen.length} pages again?`}
        message="The notes and the sheet of this piece are replaced, with your changes to them."
        confirmLabel="Replace the sheet"
        danger
        onConfirm={() => void read()}
        onCancel={() => setConfirming(false)}
      />
    </Stack>
  );
}

function PageGrid({ children }: { children: ReactNode }) {
  return (
    <Box
      sx={{
        display: "grid",
        gridTemplateColumns: { xs: "repeat(2, minmax(0, 1fr))", sm: "repeat(auto-fill, minmax(170px, 1fr))" },
        gap: 2,
      }}
    >
      {children}
    </Box>
  );
}

function PageCard({
  uuid,
  page,
  chosen,
  disabled,
  onToggle,
  onOpen,
}: {
  uuid: string;
  page: number;
  chosen: boolean;
  disabled: boolean;
  onToggle: () => void;
  onOpen: () => void;
}) {
  const [loaded, setLoaded] = useState(false);
  return (
    <Box data-pdf-page={page} data-chosen={chosen ? "true" : "false"} sx={{ minWidth: 0 }}>
      <Box
        onClick={disabled ? undefined : onToggle}
        sx={{
          position: "relative",
          aspectRatio: "1 / 1.414",
          borderRadius: "8px",
          overflow: "hidden",
          backgroundColor: "#fff",
          border: `2px solid ${chosen ? ui.text : ui.line}`,
          opacity: chosen ? 1 : 0.55,
          cursor: disabled ? "default" : "pointer",
          transition: "opacity 120ms, border-color 120ms",
          "&:hover": disabled ? undefined : { opacity: 1 },
        }}
      >
        {loaded ? null : <Skeleton variant="rectangular" sx={{ position: "absolute", inset: 0, height: "100%" }} />}
        <Box
          component="img"
          src={pdfApi.pageUrl(uuid, page, THUMB_WIDTH)}
          alt={`Page ${page}`}
          loading="lazy"
          onLoad={() => setLoaded(true)}
          sx={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", display: "block" }}
        />
      </Box>
      <Stack direction="row" sx={{ alignItems: "center", mt: 0.5 }}>
        <Checkbox
          size="small"
          checked={chosen}
          disabled={disabled}
          onChange={onToggle}
          slotProps={{ input: { "aria-label": `Page ${page}` } }}
          sx={{ ml: -1 }}
        />
        <Typography variant="body2" sx={{ flex: 1, fontVariantNumeric: "tabular-nums" }}>
          {page}
        </Typography>
        <IconAction title="See the page large" size="small" icon={<ZoomInIcon fontSize="small" />} onClick={onOpen} />
      </Stack>
    </Box>
  );
}

function LargePage({
  uuid,
  page,
  count,
  chosen,
  disabled,
  onToggle,
  onPage,
  onClose,
}: {
  uuid: string;
  page: number;
  count: number;
  chosen: boolean;
  disabled: boolean;
  onToggle: () => void;
  onPage: (page: number) => void;
  onClose: () => void;
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "ArrowLeft" && page > 1) onPage(page - 1);
      if (event.key === "ArrowRight" && page < count) onPage(page + 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [page, count, onPage]);
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle sx={{ display: "flex", alignItems: "center", gap: 1 }}>
        <Box component="span" sx={{ flex: 1, fontVariantNumeric: "tabular-nums" }}>
          Page {page} of {count}
        </Box>
        <IconAction title="Page before" icon={<ChevronLeftIcon />} disabled={page <= 1} onClick={() => onPage(page - 1)} />
        <IconAction title="Next page" icon={<ChevronRightIcon />} disabled={page >= count} onClick={() => onPage(page + 1)} />
      </DialogTitle>
      <DialogContent>
        <Box sx={{ aspectRatio: "1 / 1.414", backgroundColor: "#fff", borderRadius: "8px", overflow: "hidden" }}>
          <Box
            component="img"
            src={pdfApi.pageUrl(uuid, page, LARGE_WIDTH)}
            alt={`Page ${page}`}
            sx={{ width: "100%", height: "100%", objectFit: "contain", display: "block" }}
          />
        </Box>
      </DialogContent>
      <DialogActions>
        <Stack direction="row" sx={{ alignItems: "center", flex: 1, pl: 1 }}>
          <Checkbox checked={chosen} disabled={disabled} onChange={onToggle} slotProps={{ input: { "aria-label": `Read page ${page}` } }} />
          <Typography variant="body2">Read this page</Typography>
        </Stack>
        <PillButton kind="quiet" onClick={onClose}>
          Close
        </PillButton>
      </DialogActions>
    </Dialog>
  );
}

export default PdfSource;
