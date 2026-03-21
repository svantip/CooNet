import { useEffect, useState } from "react";
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  LinearProgress,
  Typography,
  alpha,
  useTheme,
} from "@mui/material";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ErrorIcon from "@mui/icons-material/Error";
import RadioButtonUncheckedIcon from "@mui/icons-material/RadioButtonUnchecked";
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

function buildPipeline(
  portals: Portal[],
  run: ScrapeRun | null,
): PipelineRow[] {
  if (!run) return portals.map((p) => ({
    portalId: p.id,
    name: p.name,
    stage: "waiting" as const,
    articlesFound: 0,
    articlesNew: 0,
    errorMessage: null,
  }));

  const resultMap = new Map(
    run.portal_results.map((rp) => [rp.portal_id, rp]),
  );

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

function StageIcon({ stage }: { stage: PortalStage }) {
  switch (stage) {
    case "success":
      return <CheckCircleIcon sx={{ color: "success.main", fontSize: 22 }} />;
    case "failed":
      return <ErrorIcon sx={{ color: "error.main", fontSize: 22 }} />;
    case "scraping":
      return <CircularProgress size={18} thickness={5} />;
    case "waiting":
      return (
        <RadioButtonUncheckedIcon
          sx={{ color: "text.disabled", fontSize: 22 }}
        />
      );
  }
}

function detailText(row: PipelineRow): string {
  switch (row.stage) {
    case "success":
      return `${row.articlesFound} found · ${row.articlesNew} new`;
    case "failed":
      return row.errorMessage
        ? row.errorMessage.split("\n")[0].slice(0, 80)
        : "Failed";
    case "scraping":
      return "Scraping…";
    case "waiting":
      return "Waiting";
  }
}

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

  const pipeline = buildPipeline(portals, run);

  const headerIcon = isRunning ? (
    <CircularProgress size={22} sx={{ mr: 1 }} />
  ) : run?.status === "success" ? (
    <CheckCircleIcon sx={{ color: "success.main", mr: 1 }} />
  ) : run?.status === "failed" ? (
    <ErrorIcon sx={{ color: "error.main", mr: 1 }} />
  ) : run?.status === "partial" ? (
    <ErrorIcon sx={{ color: "warning.main", mr: 1 }} />
  ) : (
    <CircularProgress size={22} sx={{ mr: 1 }} />
  );

  const headerText = isRunning
    ? `Scraping portals… ${completed} of ${total}`
    : isDone
      ? "Scrape complete"
      : "Starting scrape…";

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      {/* Gradient accent bar — matches the scrape button */}
      <Box
        sx={{
          height: 4,
          background: `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
        }}
      />

      <DialogTitle sx={{ pb: 1 }}>
        <Box sx={{ display: "flex", alignItems: "center" }}>
          {headerIcon}
          <Typography variant="h6" component="span">
            {headerText}
          </Typography>
        </Box>

        {isDone && run && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            {run.total_articles} new articles from {run.total_portals} portals
            {run.total_errors > 0 && ` (${run.total_errors} errors)`}
          </Typography>
        )}

        <LinearProgress
          variant="determinate"
          value={pct}
          sx={{
            mt: 1.5,
            height: 6,
            borderRadius: 3,
            bgcolor: alpha(theme.palette.primary.main, 0.08),
          }}
        />
      </DialogTitle>

      <DialogContent sx={{ pt: 1 }}>
        {pipeline.length === 0 ? (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        ) : (
          <Box sx={{ pl: 0.5 }}>
            {pipeline.map((row, i) => {
              const isLast = i === pipeline.length - 1;
              return (
                <Box key={row.portalId} sx={{ display: "flex", gap: 1.5 }}>
                  {/* Icon + connector column */}
                  <Box
                    sx={{
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      width: 24,
                      flexShrink: 0,
                    }}
                  >
                    <StageIcon stage={row.stage} />
                    {!isLast && (
                      <Box
                        sx={{
                          width: 2,
                          flex: 1,
                          my: 0.5,
                          borderRadius: 1,
                          bgcolor:
                            row.stage === "success" || row.stage === "failed"
                              ? "divider"
                              : alpha(theme.palette.text.disabled, 0.2),
                        }}
                      />
                    )}
                  </Box>

                  {/* Portal info */}
                  <Box sx={{ pb: isLast ? 0 : 2, minWidth: 0, flex: 1 }}>
                    <Typography
                      variant="body2"
                      sx={{
                        fontWeight: 600,
                        color:
                          row.stage === "waiting"
                            ? "text.disabled"
                            : "text.primary",
                      }}
                    >
                      {row.name}
                    </Typography>
                    <Typography
                      variant="caption"
                      sx={{
                        color:
                          row.stage === "failed"
                            ? "error.main"
                            : "text.secondary",
                      }}
                    >
                      {detailText(row)}
                    </Typography>
                  </Box>
                </Box>
              );
            })}
          </Box>
        )}
      </DialogContent>

      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onClose} variant={isDone ? "contained" : "text"}>
          Close
        </Button>
      </DialogActions>
    </Dialog>
  );
}
