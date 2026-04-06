import { useEffect, useRef, useState } from "react";
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Fade,
  LinearProgress,
  Typography,
  alpha,
  keyframes,
  useTheme,
} from "@mui/material";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ErrorOutlineIcon from "@mui/icons-material/ErrorOutline";
import RadioButtonUncheckedIcon from "@mui/icons-material/RadioButtonUnchecked";
import NewReleasesIcon from "@mui/icons-material/NewReleases";
import AccessTimeIcon from "@mui/icons-material/AccessTime";
import ArticleIcon from "@mui/icons-material/Article";
import DnsIcon from "@mui/icons-material/Dns";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import CelebrationIcon from "@mui/icons-material/Celebration";
import { getPortals, type Portal, type ScrapeRun } from "../api/client";

interface Props {
  open: boolean;
  run: ScrapeRun | null;
  onClose: () => void;
}

type PortalStage = "success" | "failed" | "scraping" | "waiting";

interface PipelineRow {
  portalId: number;
  name: string;
  stage: PortalStage;
  articlesFound: number;
  articlesNew: number;
  errorMessage: string | null;
}

// ── Animations ──────────────────────────────────────────

const pulse = keyframes`
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
`;

const slideIn = keyframes`
  from { opacity: 0; transform: translateX(-8px); }
  to   { opacity: 1; transform: translateX(0); }
`;

// ── Pipeline builder ────────────────────────────────────

function buildPipeline(portals: Portal[], run: ScrapeRun | null): PipelineRow[] {
  if (!run)
    return portals.map((p) => ({
      portalId: p.id,
      name: p.name,
      stage: "waiting" as const,
      articlesFound: 0,
      articlesNew: 0,
      errorMessage: null,
    }));

  const resultMap = new Map(run.portal_results.map((rp) => [rp.portal_id, rp]));
  const rows: PipelineRow[] = [];
  let foundCurrent = false;

  for (const portal of portals) {
    const result = resultMap.get(portal.id);
    if (result) {
      rows.push({
        portalId: portal.id,
        name: result.portal_name ?? portal.name,
        stage: result.status === "success" ? "success" : "failed",
        articlesFound: result.articles_found,
        articlesNew: result.articles_new,
        errorMessage: result.error_message,
      });
    } else if (!foundCurrent && run.status === "running") {
      foundCurrent = true;
      rows.push({
        portalId: portal.id,
        name: portal.name,
        stage: "scraping",
        articlesFound: 0,
        articlesNew: 0,
        errorMessage: null,
      });
    } else {
      rows.push({
        portalId: portal.id,
        name: portal.name,
        stage: "waiting",
        articlesFound: 0,
        articlesNew: 0,
        errorMessage: null,
      });
    }
  }

  return rows;
}

// ── Elapsed time hook ───────────────────────────────────

function useElapsed(startedAt: string | null | undefined, running: boolean) {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!startedAt || !running) return;
    const start = new Date(startedAt).getTime();
    const tick = () => setElapsed(Math.floor((Date.now() - start) / 1000));
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [startedAt, running]);

  if (!running && startedAt) return elapsed; // freeze on stop
  return elapsed;
}

function formatElapsed(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}m ${s}s`;
}

// ── Sub-components ──────────────────────────────────────

function StageIcon({ stage }: { stage: PortalStage }) {
  switch (stage) {
    case "success":
      return <CheckCircleIcon sx={{ color: "success.main", fontSize: 20 }} />;
    case "failed":
      return <ErrorOutlineIcon sx={{ color: "error.main", fontSize: 20 }} />;
    case "scraping":
      return <CircularProgress size={18} thickness={5} sx={{ color: "primary.main" }} />;
    case "waiting":
      return <RadioButtonUncheckedIcon sx={{ color: "text.disabled", fontSize: 20 }} />;
  }
}

function PortalRow({ row, isActive }: { row: PipelineRow; isActive: boolean }) {
  const theme = useTheme();
  const rowRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (isActive && rowRef.current) {
      rowRef.current.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [isActive]);

  const bgColor =
    row.stage === "success"
      ? alpha(theme.palette.success.main, 0.06)
      : row.stage === "failed"
        ? alpha(theme.palette.error.main, 0.06)
        : row.stage === "scraping"
          ? alpha(theme.palette.primary.main, 0.06)
          : "transparent";

  const borderColor =
    row.stage === "success"
      ? alpha(theme.palette.success.main, 0.2)
      : row.stage === "failed"
        ? alpha(theme.palette.error.main, 0.2)
        : row.stage === "scraping"
          ? alpha(theme.palette.primary.main, 0.25)
          : theme.palette.divider;

  return (
    <Box
      ref={rowRef}
      sx={{
        display: "flex",
        alignItems: "center",
        gap: 1.5,
        px: 1.5,
        py: 1,
        borderRadius: 2,
        bgcolor: bgColor,
        border: "1px solid",
        borderColor,
        transition: "all 0.3s ease",
        ...(row.stage === "scraping" && {
          animation: `${pulse} 2s ease-in-out infinite`,
        }),
        ...(row.stage !== "waiting" &&
          row.stage !== "scraping" && {
            animation: `${slideIn} 0.3s ease-out`,
          }),
      }}
    >
      <StageIcon stage={row.stage} />

      <Typography
        variant="body2"
        sx={{
          fontWeight: row.stage === "waiting" ? 400 : 600,
          color: row.stage === "waiting" ? "text.disabled" : "text.primary",
          flex: 1,
          minWidth: 0,
          overflow: "hidden",
          textOverflow: "ellipsis",
          whiteSpace: "nowrap",
        }}
      >
        {row.name}
      </Typography>

      {row.stage === "success" && row.articlesNew > 0 && (
        <Chip
          icon={<NewReleasesIcon sx={{ fontSize: "14px !important" }} />}
          label={`${row.articlesNew} new`}
          size="small"
          color="success"
          variant="outlined"
          sx={{ height: 24, fontSize: "0.7rem", fontWeight: 600, "& .MuiChip-icon": { ml: 0.5 } }}
        />
      )}

      {row.stage === "success" && row.articlesNew === 0 && (
        <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 500 }}>
          Up to date
        </Typography>
      )}

      {row.stage === "failed" && (
        <Chip
          label="Error"
          size="small"
          color="error"
          variant="outlined"
          sx={{ height: 24, fontSize: "0.7rem", fontWeight: 600 }}
        />
      )}

      {row.stage === "scraping" && (
        <Typography
          variant="caption"
          color="primary.main"
          sx={{ fontWeight: 600, whiteSpace: "nowrap" }}
        >
          Scraping…
        </Typography>
      )}
    </Box>
  );
}

// ── Completion summary ──────────────────────────────────

function CompletionSummary({ run }: { run: ScrapeRun }) {
  const theme = useTheme();
  const isSuccess = run.status === "success";
  const isPartial = run.status === "partial";

  const accentColor = isSuccess
    ? theme.palette.success.main
    : isPartial
      ? theme.palette.warning.main
      : theme.palette.error.main;

  return (
    <Fade in timeout={400}>
      <Box
        sx={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          textAlign: "center",
          py: 1.5,
          mb: 2,
        }}
      >
        <Box
          sx={{
            width: 56,
            height: 56,
            borderRadius: "50%",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            bgcolor: alpha(accentColor, 0.1),
            mb: 1.5,
          }}
        >
          {isSuccess ? (
            <CelebrationIcon sx={{ fontSize: 28, color: accentColor }} />
          ) : isPartial ? (
            <WarningAmberIcon sx={{ fontSize: 28, color: accentColor }} />
          ) : (
            <ErrorOutlineIcon sx={{ fontSize: 28, color: accentColor }} />
          )}
        </Box>

        <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
          {isSuccess ? "Scrape Complete" : isPartial ? "Completed with Errors" : "Scrape Failed"}
        </Typography>

        <Box sx={{ display: "flex", gap: 2, mt: 1 }}>
          <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
            <ArticleIcon sx={{ fontSize: 18, color: "text.secondary" }} />
            <Typography variant="body2" color="text.secondary">
              <Box component="span" sx={{ fontWeight: 700, color: "text.primary" }}>
                {run.total_articles}
              </Box>{" "}
              new articles
            </Typography>
          </Box>
          <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
            <DnsIcon sx={{ fontSize: 18, color: "text.secondary" }} />
            <Typography variant="body2" color="text.secondary">
              <Box component="span" sx={{ fontWeight: 700, color: "text.primary" }}>
                {run.total_portals}
              </Box>{" "}
              portals
            </Typography>
          </Box>
          {run.total_errors > 0 && (
            <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
              <ErrorOutlineIcon sx={{ fontSize: 18, color: "error.main" }} />
              <Typography variant="body2" color="error.main" sx={{ fontWeight: 600 }}>
                {run.total_errors} failed
              </Typography>
            </Box>
          )}
        </Box>
      </Box>
    </Fade>
  );
}

// ── Main dialog ─────────────────────────────────────────

export default function ScrapeProgressDialog({ open, run, onClose }: Props) {
  const theme = useTheme();
  const [portals, setPortals] = useState<Portal[]>([]);

  useEffect(() => {
    if (!open) return;
    getPortals()
      .then((all) => setPortals(all.filter((p) => p.is_active).sort((a, b) => a.id - b.id)))
      .catch(() => {});
  }, [open]);

  const isRunning = run?.status === "running";
  const isDone = run != null && !isRunning;
  const completed = run?.portal_results.length ?? 0;
  const total = (run?.total_portals ?? portals.length) || 1;
  const pct = isDone ? 100 : (completed / total) * 100;
  const elapsed = useElapsed(run?.started_at, isRunning ?? false);

  const pipeline = buildPipeline(portals, run);

  // Find the currently active portal index for auto-scroll
  const activeIdx = pipeline.findIndex((r) => r.stage === "scraping");

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      {/* Gradient accent bar */}
      <Box
        sx={{
          height: 4,
          background: isDone
            ? run?.status === "success"
              ? `linear-gradient(135deg, ${theme.palette.success.main}, ${theme.palette.success.light})`
              : run?.status === "partial"
                ? `linear-gradient(135deg, ${theme.palette.warning.main}, ${theme.palette.warning.light})`
                : `linear-gradient(135deg, ${theme.palette.error.main}, ${theme.palette.error.light})`
            : `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
          transition: "background 0.5s ease",
        }}
      />

      <DialogTitle sx={{ pb: 1 }}>
        {/* Header row: title + elapsed timer */}
        <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            {isRunning ? (
              <CircularProgress size={20} thickness={5} />
            ) : isDone ? (
              run?.status === "success" ? (
                <CheckCircleIcon sx={{ color: "success.main", fontSize: 22 }} />
              ) : run?.status === "partial" ? (
                <WarningAmberIcon sx={{ color: "warning.main", fontSize: 22 }} />
              ) : (
                <ErrorOutlineIcon sx={{ color: "error.main", fontSize: 22 }} />
              )
            ) : (
              <CircularProgress size={20} thickness={5} />
            )}
            <Typography variant="h6" component="span">
              {isRunning
                ? `Scraping… ${completed}/${total}`
                : isDone
                  ? "Done"
                  : "Starting…"}
            </Typography>
          </Box>

          {(isRunning || isDone) && elapsed > 0 && (
            <Chip
              icon={<AccessTimeIcon sx={{ fontSize: "16px !important" }} />}
              label={formatElapsed(elapsed)}
              size="small"
              variant="outlined"
              sx={{
                height: 26,
                fontSize: "0.75rem",
                fontWeight: 600,
                borderColor: alpha(theme.palette.text.secondary, 0.2),
                "& .MuiChip-icon": { ml: 0.5 },
              }}
            />
          )}
        </Box>

        {/* Progress bar */}
        <LinearProgress
          variant={isRunning || isDone ? "determinate" : "indeterminate"}
          value={pct}
          color={
            isDone
              ? run?.status === "success"
                ? "success"
                : run?.status === "partial"
                  ? "warning"
                  : "error"
              : "primary"
          }
          sx={{
            mt: 1.5,
            height: 6,
            borderRadius: 3,
            bgcolor: alpha(theme.palette.primary.main, 0.08),
            transition: "all 0.3s ease",
          }}
        />
      </DialogTitle>

      <DialogContent sx={{ pt: 1 }}>
        {/* Completion summary when done */}
        {isDone && run && <CompletionSummary run={run} />}

        {/* Pipeline rows */}
        {pipeline.length === 0 ? (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        ) : (
          <Box sx={{ display: "flex", flexDirection: "column", gap: 0.75, pb: 0.5 }}>
            {pipeline.map((row, i) => (
              <PortalRow key={row.portalId} row={row} isActive={i === activeIdx} />
            ))}
          </Box>
        )}
      </DialogContent>

      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button
          onClick={onClose}
          variant={isDone ? "contained" : "text"}
          color={isDone && run?.status === "success" ? "success" : "primary"}
          sx={{
            minWidth: 100,
            ...(isDone && {
              background: `linear-gradient(135deg, ${
                run?.status === "success"
                  ? theme.palette.success.main
                  : theme.palette.primary.main
              }, ${
                run?.status === "success"
                  ? theme.palette.success.light
                  : theme.palette.primary.light
              })`,
              color: "#fff",
              "&:hover": {
                background: `linear-gradient(135deg, ${
                  run?.status === "success"
                    ? theme.palette.success.dark
                    : theme.palette.primary.dark
                }, ${
                  run?.status === "success"
                    ? theme.palette.success.main
                    : theme.palette.primary.main
                })`,
              },
            }),
          }}
        >
          {isDone ? "Done" : "Close"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
