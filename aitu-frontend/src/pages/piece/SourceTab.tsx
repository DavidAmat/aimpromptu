/**
 * Step 1, **Source**: where the audio of a project comes from (implementation 02, plan section 10.2).
 *
 * On a new project: one drop zone for an audio or a video file, and one field for a YouTube link
 * with the choice **Audio** or **Video**. Nothing else, and no name is asked for: a project takes the
 * name of its file or of its video, and the user names it later.
 *
 * - An audio file is uploaded and the project opens on its Audio step.
 * - A video file (a piano roll video) is uploaded: its audio is taken out and stored, the video is
 *   kept as a temporary file of the project, and the project opens on its Video step (Phase 5).
 * - A YouTube link as **Audio** downloads as a job with a thin progress bar, then opens the Audio step.
 * - A YouTube link as **Video** downloads the video (its audio comes with it) and opens the Video
 *   step, where the piano is fitted and the notes are read.
 * - A PDF of a printed sheet (implementation 07, Phase 8; closed for now, `state/pdfImport.ts`) is uploaded as a piece with no audio, and the
 *   project opens here again, on the choice of its pages (`PdfSource`); once they are read it opens
 *   on its sheet.
 *
 * On a project that has its audio, the step lists its audio files in the order they play, to
 * rename, reorder, remove, and add more (`SourceFiles`). On a video project it says where the video
 * came from. A piece made from a PDF shows its pages (`PdfSource`).
 */

import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import InputAdornment from "@mui/material/InputAdornment";
import LinearProgress from "@mui/material/LinearProgress";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import UploadFileIcon from "@mui/icons-material/UploadFileOutlined";
import { useNavigate } from "react-router-dom";
import { audioApi, matrixApi, pdfApi, SUPPORTED_AUDIO_SUFFIXES, videoApi, youtubeApi } from "../../api";
import { formatTimeShort } from "../../audio/time";
import { useProgress } from "../../hooks/useProgress";
import { ROUTES } from "../../layout/routes";
import { pdfImportOpen } from "../../state/pdfImport";
import { IconAction, PillButton, Segmented, ui, useScheme } from "../../ui";
import { PdfSource } from "./PdfSource";
import { usePiece } from "./pieceContext";
import { SourceFiles } from "./SourceFiles";

type LinkKind = "audio" | "video";

/** The video files the backend takes (`video/download.py`, `VIDEO_SUFFIXES`); `.webm` is read as audio. */
const VIDEO_SUFFIXES = [".mp4", ".mov", ".m4v", ".mkv"] as const;

const isAudioFile = (file: File) => SUPPORTED_AUDIO_SUFFIXES.some((suffix) => file.name.toLowerCase().endsWith(suffix));
const isVideoFile = (file: File) => VIDEO_SUFFIXES.some((suffix) => file.name.toLowerCase().endsWith(suffix));
const isPdfFile = (file: File) => file.name.toLowerCase().endsWith(".pdf");
/** Every file the drop zone of a new project takes, and how it names them. */
const newSource = () =>
  pdfImportOpen()
    ? { suffixes: [...SUPPORTED_AUDIO_SUFFIXES, ...VIDEO_SUFFIXES, ".pdf"], words: "audio, video or PDF" }
    : { suffixes: [...SUPPORTED_AUDIO_SUFFIXES, ...VIDEO_SUFFIXES], words: "audio or video" };

export function SourceTab() {
  const { uuid, audio } = usePiece();
  if (!uuid) return <NewSource />;
  if (audio?.source === "pdf") return <PdfSource />;
  return audio?.hasVideo ? <SourceOfVideo /> : <SourceFiles />;
}

/** Where the video of a video project came from: the file it was uploaded from, or its link. */
function SourceOfVideo() {
  const { audio } = usePiece();
  if (!audio) return null;
  const from =
    audio.source === "youtube" && audio.sourceUrl ? (
      <Link href={audio.sourceUrl} target="_blank" rel="noreferrer" underline="hover" sx={{ wordBreak: "break-all" }}>
        {audio.sourceUrl}
      </Link>
    ) : (
      <Typography component="span" sx={{ wordBreak: "break-all" }}>
        {audio.originalFilename ?? audio.alias}
      </Typography>
    );
  const kind = audio.hasVideo
    ? audio.source === "youtube"
      ? "YouTube video"
      : "Video file"
    : { upload: "Audio file", youtube: "YouTube", recording: "Recording", segment: "Part of another project", composed: "Composed", pdf: "PDF" }[
        audio.source
      ];
  return (
    <Box sx={{ maxWidth: 640, mx: "auto", pt: 4 }}>
      <Stack spacing={0.5}>
        <Typography variant="body2" color="text.secondary">
          {kind}
          {audio.originalDurationSeconds ? ` · ${formatTimeShort(audio.originalDurationSeconds)}` : ""}
        </Typography>
        {from}
      </Stack>
    </Box>
  );
}

function NewSource() {
  useScheme();
  const navigate = useNavigate();
  const fileInput = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState<string | null>(null);
  const [url, setUrl] = useState("");
  const [kind, setKind] = useState<LinkKind>("audio");
  const [jobId, setJobId] = useState<string | null>(null);
  const [downloadingVideo, setDownloadingVideo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const progress = useProgress(jobId ? matrixApi.progressUrl(jobId) : null);

  const openAudio = useCallback((id: string) => navigate(ROUTES.project(id, "audio")), [navigate]);

  // The YouTube audio job ends with the id of the stored audio.
  const done = progress.status === "done" ? progress.result : null;
  const downloaded = typeof done?.audioUuid === "string" ? done.audioUuid : null;
  useEffect(() => {
    if (downloaded) openAudio(downloaded);
  }, [downloaded, openAudio]);

  const failed = progress.status === "error" ? progress.error : null;
  const busyLink = downloadingVideo || (jobId !== null && progress.status !== "error" && progress.status !== "done");
  const busy = busyLink || uploading !== null;

  const takes = newSource();
  const upload = async (file: File | undefined) => {
    if (!file || busy) return;
    const video = isVideoFile(file);
    const pdf = pdfImportOpen() && isPdfFile(file);
    if (!video && !pdf && !isAudioFile(file)) {
      setError(`“${file.name}” is not an ${takes.words} file this app reads (${takes.suffixes.join(", ")}).`);
      return;
    }
    setError(null);
    setUploading(file.name);
    try {
      if (pdf) {
        // The pages of the piece are chosen on its Source step.
        const stored = await pdfApi.upload(file);
        navigate(ROUTES.project(stored.partId, "source"));
      } else if (video) {
        const stored = await videoApi.upload(file);
        openAudio(stored.audioUuid);
      } else {
        const stored = await audioApi.upload(file);
        openAudio(stored.uuid);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The file could not be uploaded.");
      setUploading(null);
    }
  };

  const download = async () => {
    const link = url.trim();
    if (!link || busy) return;
    setError(null);
    if (kind === "audio") {
      try {
        const handle = await youtubeApi.startDownload({ url: link });
        setJobId(handle.jobId);
      } catch (caught) {
        setError(caught instanceof Error ? caught.message : "The download could not start.");
      }
      return;
    }
    setDownloadingVideo(true);
    try {
      const video = await videoApi.download(link);
      openAudio(video.audioUuid);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The video could not be downloaded.");
      setDownloadingVideo(false);
    }
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    void upload(event.dataTransfer.files?.[0]);
  };

  const percent = progress.event?.total ? progress.event.fraction * 100 : null;

  return (
    <Stack spacing={3} sx={{ maxWidth: 640, mx: "auto", pt: { xs: 2, md: 6 } }}>
      {error || failed ? (
        <Alert severity="error" onClose={() => setError(null)}>
          {error ?? failed}
        </Alert>
      ) : null}

      <Box
        onDragOver={(event) => {
          event.preventDefault();
          if (!busy) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        data-testid="drop-zone"
        sx={(theme) => ({
          border: `1.5px dashed ${dragging ? ui.text : ui.lineStrong}`,
          borderRadius: "16px",
          backgroundColor: dragging ? (theme.vars ?? theme).palette.action.hover : "transparent",
          minHeight: 200,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 2,
          p: 3,
          textAlign: "center",
        })}
      >
        <UploadFileIcon sx={{ color: "text.secondary" }} />
        <Typography color="text.secondary">{uploading ? `Uploading ${uploading}` : `Drop an ${takes.words} file`}</Typography>
        {uploading ? (
          <LinearProgress sx={{ width: 200 }} />
        ) : (
          <PillButton onClick={() => fileInput.current?.click()} disabled={busy}>
            Choose file
          </PillButton>
        )}
        <input
          ref={fileInput}
          type="file"
          hidden
          accept={takes.suffixes.join(",")}
          aria-label={`Choose an ${takes.words} file`}
          onChange={(event) => {
            void upload(event.target.files?.[0]);
            event.target.value = "";
          }}
        />
      </Box>

      <Stack spacing={1.5}>
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ alignItems: { sm: "center" } }}>
          <TextField
            fullWidth
            label="Paste a YouTube link"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void download();
            }}
            disabled={busy}
            slotProps={{
              input: {
                endAdornment: (
                  <InputAdornment position="end">
                    <IconAction
                      title={kind === "audio" ? "Download the audio" : "Download the video"}
                      icon={<ArrowForwardIcon fontSize="small" />}
                      onClick={() => void download()}
                      disabled={!url.trim() || busy}
                    />
                  </InputAdornment>
                ),
              },
            }}
          />
          <Segmented<LinkKind>
            label="What to download"
            value={kind}
            onChange={setKind}
            disabled={busy}
            options={[
              { value: "audio", label: "Audio", tooltip: "Download the audio and transcribe it" },
              { value: "video", label: "Video", tooltip: "Download a piano roll video and read its notes" },
            ]}
          />
        </Stack>
        {busyLink ? (
          <Box role="status" aria-live="polite">
            <LinearProgress variant={percent === null ? "indeterminate" : "determinate"} value={percent ?? 0} />
            <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 0.75 }}>
              {downloadingVideo ? "Downloading the video" : percent === null ? "Downloading" : `Downloading · ${Math.round(percent)}%`}
            </Typography>
          </Box>
        ) : null}
      </Stack>
    </Stack>
  );
}

export default SourceTab;
