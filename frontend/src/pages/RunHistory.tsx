import { useEffect, useState, useCallback } from "react";
import {
  Box,
  Card,
  CardContent,
  Chip,
  Collapse,
  IconButton,
  Typography,
  Pagination,
  Alert,
  Button,
  Skeleton,
  Tooltip,
  alpha,
  useTheme,
} from "@mui/material";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import RefreshIcon from "@mui/icons-material/Refresh";
import { getRuns, type ScrapeRun } from "../api/client";

const statusColor = (status: string) => {
  switch (status) {
    case "success": return "success" as const;
    case "failed": return "error" as const;
    case "partial": return "warning" as const;
    case "running": return "info" as const;
    default: return "default" as const;
  }
};

function formatDuration(start: string, end: string | null) {
  if (!end) return "running…";
  const ms = new Date(end).getTime() - new Date(start).getTime();
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export default function RunHistory() {
  const [runs, setRuns] = useState<ScrapeRun[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expandedRun, setExpandedRun] = useState<number | null>(null);
  const [expandedPortal, setExpandedPortal] = useState<number | null>(null);
  const theme = useTheme();

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await getRuns(page, 10);
      setRuns(data.items);
      setTotal(data.total);
    } catch {
      setError("Failed to load run history");
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <Box>
      <Box
        className="animate-in stagger-1"
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          mb: 4,
        }}
      >
        <Box>
          <Typography variant="h4">Run History</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            View past scrape operations and logs
          </Typography>
        </Box>
        <Tooltip title="Refresh">
          <IconButton onClick={load}>
            <RefreshIcon />
          </IconButton>
        </Tooltip>
      </Box>

      {error && (
        <Alert
          severity="error"
          sx={{ mb: 2 }}
          action={<Button onClick={load}>Retry</Button>}
        >
          {error}
        </Alert>
      )}

      {loading ? (
        <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} variant="rounded" height={100} sx={{ borderRadius: 4 }} />
          ))}
        </Box>
      ) : runs.length === 0 ? (
        <Alert severity="info">
          No scrape runs yet. Trigger a scrape from the Dashboard.
        </Alert>
      ) : (
        runs.map((run) => (
          <Card key={run.id} sx={{ mb: 2 }}>
            <CardContent
              sx={{ pb: expandedRun === run.id ? 2 : "16px !important" }}
            >
              <Box
                sx={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  cursor: "pointer",
                }}
                onClick={() =>
                  setExpandedRun(expandedRun === run.id ? null : run.id)
                }
              >
                <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                  <Chip
                    label={run.status}
                    color={statusColor(run.status)}
                    size="small"
                  />
                  <Typography variant="h6" sx={{ fontWeight: 700 }}>
                    Run #{run.id}
                  </Typography>
                  <Chip label={run.trigger} variant="outlined" size="small" />
                  <Typography variant="caption" color="text.secondary">
                    {formatDuration(run.started_at, run.finished_at)}
                  </Typography>
                </Box>
                <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                  <Typography variant="body2" color="text.secondary">
                    {new Date(run.started_at).toLocaleString()}
                  </Typography>
                  <ExpandMoreIcon
                    sx={{
                      transform:
                        expandedRun === run.id
                          ? "rotate(180deg)"
                          : "rotate(0deg)",
                      transition: "transform 0.2s",
                    }}
                  />
                </Box>
              </Box>

              <Typography variant="body2" sx={{ mt: 1 }} color="text.secondary">
                {run.summary}
              </Typography>

              <Collapse in={expandedRun === run.id}>
                <Box
                  sx={{ mt: 2, display: "flex", flexDirection: "column", gap: 1 }}
                >
                  {run.portal_results.map((rp) => (
                    <Card key={rp.id} variant="outlined" sx={{ borderRadius: 3 }}>
                      <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                        <Box
                          sx={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            cursor: rp.log_output ? "pointer" : "default",
                          }}
                          onClick={() =>
                            rp.log_output &&
                            setExpandedPortal(
                              expandedPortal === rp.id ? null : rp.id
                            )
                          }
                        >
                          <Box
                            sx={{
                              display: "flex",
                              alignItems: "center",
                              gap: 1,
                            }}
                          >
                            <Chip
                              label={rp.status ?? "—"}
                              color={statusColor(rp.status ?? "")}
                              size="small"
                            />
                            <Typography variant="subtitle2">
                              {rp.portal_name ?? `Portal #${rp.portal_id}`}
                            </Typography>
                            <Typography variant="caption" color="text.secondary">
                              {rp.articles_new} new · {rp.articles_found} found ·{" "}
                              {rp.content_fetched} content
                            </Typography>
                          </Box>
                          {rp.log_output && (
                            <ExpandMoreIcon
                              sx={{
                                transform:
                                  expandedPortal === rp.id
                                    ? "rotate(180deg)"
                                    : "rotate(0deg)",
                                transition: "transform 0.2s",
                                fontSize: 18,
                              }}
                            />
                          )}
                        </Box>
                        {rp.error_message && (
                          <Typography
                            variant="body2"
                            color="error"
                            sx={{ mt: 0.5 }}
                          >
                            {rp.error_message}
                          </Typography>
                        )}
                        <Collapse in={expandedPortal === rp.id}>
                          <Box
                            component="pre"
                            sx={{
                              mt: 1,
                              p: 2,
                              bgcolor: alpha(theme.palette.text.primary, 0.04),
                              borderRadius: 2,
                              fontSize: 12,
                              fontFamily:
                                "'JetBrains Mono', 'Fira Code', monospace",
                              overflow: "auto",
                              maxHeight: 300,
                              whiteSpace: "pre-wrap",
                              border: `1px solid ${theme.palette.divider}`,
                              color: "text.secondary",
                            }}
                          >
                            {rp.log_output}
                          </Box>
                        </Collapse>
                      </CardContent>
                    </Card>
                  ))}
                </Box>
              </Collapse>
            </CardContent>
          </Card>
        ))
      )}

      {total > 10 && (
        <Box sx={{ display: "flex", justifyContent: "center", mt: 3 }}>
          <Pagination
            count={Math.ceil(total / 10)}
            page={page}
            onChange={(_, p) => setPage(p)}
            color="primary"
            shape="rounded"
          />
        </Box>
      )}
    </Box>
  );
}
