import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  InputAdornment,
  LinearProgress,
  MenuItem,
  Paper,
  Select,
  Snackbar,
  Stack,
  Step,
  StepLabel,
  Stepper,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
  alpha,
  useTheme,
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import RefreshIcon from "@mui/icons-material/Refresh";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import AutoFixHighOutlinedIcon from "@mui/icons-material/AutoFixHighOutlined";
import ContentCutOutlinedIcon from "@mui/icons-material/ContentCutOutlined";
import HighlightAltOutlinedIcon from "@mui/icons-material/HighlightAltOutlined";
import WarningAmberOutlinedIcon from "@mui/icons-material/WarningAmberOutlined";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import ChevronLeftIcon from "@mui/icons-material/ChevronLeft";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import LightbulbOutlinedIcon from "@mui/icons-material/LightbulbOutlined";
import SearchIcon from "@mui/icons-material/Search";
import VisibilityOutlinedIcon from "@mui/icons-material/VisibilityOutlined";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import SaveOutlinedIcon from "@mui/icons-material/SaveOutlined";
import SwapVertIcon from "@mui/icons-material/SwapVert";
import {
  JunkPattern,
  JunkPatternActionType,
  JunkPatternPreviewItem,
  JunkPatternSuggestion,
  JunkPatternSuggestionsStatus,
  createJunkPattern,
  createJunkPatternsBulk,
  deleteJunkPattern,
  getCurationJobs,
  getErrorMessage,
  getJunkPatternSuggestions,
  getJunkPatterns,
  previewJunkPattern,
  previewJunkPatternByText,
  reapplyJunkPattern,
  refreshJunkPatternSuggestions,
  updateJunkPattern,
} from "../api/client";
import type { Theme } from "@mui/material/styles";

type MuiTheme = Theme;
import {
  JunkReprocessCompleteData,
  JunkReprocessProgressData,
  JunkReprocessStartedData,
  useSSE,
} from "../hooks/useSSE";

const PREVIEW_PAGE_SIZE = 10;

// ── Types ──────────────────────────────────────────────────────────────

type LeftTab = "patterns" | "discover";

type RightPanelState =
  | { kind: "empty" }
  | { kind: "drafting"; text: string; actionType: JunkPatternActionType }
  | { kind: "bulk-review"; lines: string[]; actionType: JunkPatternActionType }
  | { kind: "saved-detail"; patternId: number }
  | {
      kind: "suggestion-preview";
      lines: string[];
      portalName: string;
      articleCount: number;
      actionType: JunkPatternActionType;
      tailPreview: string[];
      midArticleWarning: boolean;
    }
  | { kind: "processing"; patternId: number | null; total: number; processed: number; mode: "apply" | "restore"; phase: "scanning" | "cleaning" | "ner" | "finalizing"; startedAt: number }
  | { kind: "complete"; patternId: number | null; changed: number; total: number; mode: "apply" | "restore" };

// ── Snippet renderer ────────────────────────────────────────────────────

function SnippetText({ snippet }: { snippet: string }) {
  const theme = useTheme();
  const parts = snippet.split(/(<<MATCH>>[\s\S]*?<\/MATCH>>|<<TAIL>>[\s\S]*?<\/TAIL>>)/g);
  return (
    <Typography variant="body2" color="text.secondary" sx={{ lineHeight: 1.6, wordBreak: "break-word" }}>
      {parts.map((part, i) => {
        if (part.startsWith("<<MATCH>>")) {
          const inner = part.replace("<<MATCH>>", "").replace("<</MATCH>>", "");
          return (
            <Box
              key={i}
              component="mark"
              sx={{
                bgcolor: alpha(theme.palette.warning.main, 0.25),
                color: "warning.dark",
                borderRadius: 0.5,
                px: 0.25,
                fontWeight: 700,
              }}
            >
              {inner}
            </Box>
          );
        }
        if (part.startsWith("<<TAIL>>")) {
          const inner = part.replace("<<TAIL>>", "").replace("<</TAIL>>", "");
          return (
            <Box
              key={i}
              component="span"
              sx={{
                bgcolor: alpha(theme.palette.error.main, 0.08),
                color: "text.disabled",
                textDecoration: "line-through",
                textDecorationColor: alpha(theme.palette.error.main, 0.4),
                borderRadius: 0.5,
                px: 0.25,
              }}
            >
              {inner}
            </Box>
          );
        }
        return <span key={i}>{part}</span>;
      })}
    </Typography>
  );
}

const ActionTypeIcon = ({
  actionType,
  size = 14,
}: {
  actionType: JunkPatternActionType;
  size?: number;
}) =>
  actionType === "cut_from_marker" ? (
    <ContentCutOutlinedIcon sx={{ fontSize: size }} />
  ) : (
    <HighlightAltOutlinedIcon sx={{ fontSize: size }} />
  );

const actionLabel = (a: JunkPatternActionType) =>
  a === "cut_from_marker" ? "Cut from marker" : "Literal remove";

// ── Main page ───────────────────────────────────────────────────────────

export default function ArticleCuration() {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";

  const [leftTab, setLeftTab] = useState<LeftTab>("patterns");
  const [patterns, setPatterns] = useState<JunkPattern[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  // Pattern list search & sort
  const [patternSearch, setPatternSearch] = useState("");
  const [patternSort, setPatternSort] = useState<"created" | "pattern" | "articles_cleaned">("created");
  const [patternSortDir, setPatternSortDir] = useState<"asc" | "desc">("desc");

  // Right panel state machine
  const [rightState, setRightState] = useState<RightPanelState>({ kind: "empty" });

  // Dialogs
  const [deleteConfirm, setDeleteConfirm] = useState<JunkPattern | null>(null);
  const [applyConfirm, setApplyConfirm] = useState<{ pattern: JunkPattern; previewTotal: number } | null>(null);

  // Track preview total from the preview list (for the apply confirm dialog)
  const [currentPreviewTotal, setCurrentPreviewTotal] = useState(0);

  const inputRef = useRef<HTMLInputElement>(null);

  const loadPatterns = useCallback(async (
    search?: string,
    sort?: "created" | "pattern" | "articles_cleaned",
    direction?: "asc" | "desc",
  ) => {
    setLoading(true);
    setError(null);
    try {
      const data = await getJunkPatterns({ search: search || undefined, sort, direction });
      setPatterns(data);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to load patterns");
    } finally {
      setLoading(false);
    }
  }, []);

  // Reload patterns when search/sort changes (debounced for search)
  const searchDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    searchDebounceRef.current = setTimeout(
      () => loadPatterns(patternSearch, patternSort, patternSortDir),
      patternSearch ? 300 : 0,
    );
    return () => {
      if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    };
  }, [patternSearch, patternSort, patternSortDir, loadPatterns]);

  // Resolve a job's primary pattern_id (first targeted pattern, or null for restore-without-target)
  const primaryPatternId = useCallback(
    (data: { pattern_ids?: number[]; pattern_id?: number | null }): number | null => {
      if (typeof data.pattern_id === "number") return data.pattern_id;
      if (Array.isArray(data.pattern_ids) && data.pattern_ids.length > 0) {
        return data.pattern_ids[0];
      }
      return null;
    },
    [],
  );

  // Check for an already-running job on mount (handles page refresh)
  useEffect(() => {
    getCurationJobs({ status: "running", limit: 1 })
      .then((res) => {
        const job = res.items[0];
        if (!job) return;
        const mode: "apply" | "restore" =
          job.kind === "restore" ? "restore" : "apply";
        const phase: "scanning" | "cleaning" | "ner" | "finalizing" =
          job.phase === "ner" ? "ner"
          : job.phase === "finalizing" ? "finalizing"
          : job.phase === "scanning" ? "scanning"
          : "cleaning";
        setRightState({
          kind: "processing",
          patternId: job.pattern_ids[0] ?? null,
          total: job.total,
          processed: job.processed,
          mode,
          phase,
          startedAt: Date.now(),
        });
      })
      .catch(() => {});
  }, [loadPatterns]);

  // SSE integration
  useSSE({
    junk_reprocess_started: (data: JunkReprocessStartedData) => {
      const mode = data.mode ?? "apply";
      const pid = primaryPatternId(data);
      setRightState((prev) => {
        if (
          (prev.kind === "saved-detail" && prev.patternId === pid) ||
          prev.kind === "processing" ||
          pid === null
        ) {
          return {
            kind: "processing",
            patternId: pid,
            total: data.total,
            processed: 0,
            mode,
            phase: "scanning",
            startedAt: Date.now(),
          };
        }
        return prev;
      });
    },
    junk_reprocess_progress: (data: JunkReprocessProgressData) => {
      const pid = primaryPatternId(data);
      setRightState((prev) => {
        if (prev.kind !== "processing") {
          return {
            kind: "processing",
            patternId: pid,
            total: data.total,
            processed: data.processed,
            mode: data.mode,
            phase: data.phase ?? "cleaning",
            startedAt: Date.now(),
          };
        }
        return {
          ...prev,
          processed: data.processed,
          total: data.total,
          phase: data.phase ?? prev.phase,
        };
      });
    },
    junk_reprocess_complete: (data: JunkReprocessCompleteData) => {
      const mode = data.mode ?? "apply";
      const pid = primaryPatternId(data);
      setRightState((prev) => {
        if (
          prev.kind === "processing" &&
          (prev.patternId === pid || prev.patternId === null)
        ) {
          return {
            kind: "complete",
            patternId: pid,
            changed: data.changed,
            total: data.total,
            mode,
          };
        }
        return prev;
      });
      loadPatterns(patternSearch, patternSort, patternSortDir);
      const verb = mode === "restore" ? "Restored" : "Cleaned";
      setToast(
        `${verb} ${data.changed.toLocaleString()} article${data.changed !== 1 ? "s" : ""}`,
      );
    },
  });

  const selected = patterns.find((p) => p.id === selectedId) ?? null;

  // Derive processing state for pattern rows
  const isAnyJobRunning = rightState.kind === "processing";
  const processingPatternId = isAnyJobRunning ? rightState.patternId : null;

  const handleAdd = useCallback(
    async (pattern: string, actionType: JunkPatternActionType = "literal_remove") => {
      try {
        const created = await createJunkPattern({ pattern, action_type: actionType });
        setPatterns((prev) => [created, ...prev]);
        setSelectedId(created.id);
        setDraft("");
        setLeftTab("patterns");
        setRightState({ kind: "saved-detail", patternId: created.id });
        setToast("Pattern saved");
      } catch (e: unknown) {
        setError(getErrorMessage(e, "Failed to add pattern"));
      }
    },
    [],
  );

  const handleBulkAdd = useCallback(
    async (lines: string[], actionType: JunkPatternActionType = "literal_remove") => {
    try {
      const result = await createJunkPatternsBulk({
        patterns: lines,
        action_type: actionType,
      });
      if (result.created.length > 0) {
        setPatterns((prev) => [...result.created, ...prev]);
        setSelectedId(result.created[0].id);
        setLeftTab("patterns");
        setRightState({ kind: "saved-detail", patternId: result.created[0].id });
      } else {
        setRightState({ kind: "empty" });
      }
      setDraft("");
      const parts: string[] = [];
      if (result.total_created > 0) parts.push(`Added ${result.total_created} pattern${result.total_created !== 1 ? "s" : ""}`);
      if (result.total_skipped > 0) parts.push(`${result.total_skipped} skipped`);
      setToast(parts.join(" — ") || "No patterns added");
    } catch (e: unknown) {
      setError(getErrorMessage(e, "Failed to add patterns"));
    }
  },
  [],
  );

  const handlePasteMultiLine = useCallback((text: string) => {
    const lines = text.split(/\n/).map((l) => l.trim()).filter((l) => l.length > 0);
    if (lines.length > 1) {
      setDraft(text);
      setSelectedId(null);
      setRightState({ kind: "bulk-review", lines, actionType: "literal_remove" });
      return true;
    }
    return false;
  }, []);

  const handleDeleteRequest = (p: JunkPattern) => {
    setDeleteConfirm(p);
  };

  const handleDeleteConfirm = async () => {
    if (!deleteConfirm) return;
    const id = deleteConfirm.id;
    setDeleteConfirm(null);
    try {
      const { job_id } = await deleteJunkPattern(id);
      setPatterns((prev) => {
        const idx = prev.findIndex((p) => p.id === id);
        const next = prev[idx + 1] ?? prev[idx - 1] ?? null;
        if (next) {
          setSelectedId(next.id);
          setRightState({ kind: "saved-detail", patternId: next.id });
        } else {
          setSelectedId(null);
          setRightState({ kind: "empty" });
        }
        return prev.filter((p) => p.id !== id);
      });
      if (job_id != null) {
        setToast("Pattern deleted — restoring affected articles in background");
      } else {
        setToast("Pattern deleted");
      }
    } catch (e: unknown) {
      setError(getErrorMessage(e, "Failed to delete pattern"));
    }
  };

  const handleApplyRequest = () => {
    if (!selected) return;
    setApplyConfirm({ pattern: selected, previewTotal: currentPreviewTotal });
  };

  const handleApplyConfirm = async () => {
    if (!applyConfirm) return;
    const id = applyConfirm.pattern.id;
    setApplyConfirm(null);
    try {
      await reapplyJunkPattern(id);
    } catch (e: unknown) {
      setError(getErrorMessage(e, "Failed to start reprocessing"));
    }
  };

  const handleDraftChange = (value: string) => {
    setDraft(value);
    // Detect multi-line input
    const lines = value.split(/\n/).map((l) => l.trim()).filter((l) => l.length > 0);
    const carriedAction: JunkPatternActionType =
      rightState.kind === "drafting" || rightState.kind === "bulk-review"
        ? rightState.actionType
        : "literal_remove";
    if (lines.length > 1) {
      setSelectedId(null);
      setRightState({ kind: "bulk-review", lines, actionType: carriedAction });
    } else if (value.trim().length >= 2) {
      setSelectedId(null);
      setRightState({ kind: "drafting", text: value.trim(), actionType: carriedAction });
    } else if (value.trim().length === 0 && (rightState.kind === "drafting" || rightState.kind === "bulk-review")) {
      setRightState({ kind: "empty" });
    }
  };

  const handleSelectPattern = (id: number) => {
    setSelectedId(id);
    setDraft("");
    setRightState({ kind: "saved-detail", patternId: id });
  };

  const handleSuggestionSelect = useCallback((suggestion: JunkPatternSuggestion) => {
    setSelectedId(null);
    setRightState({
      kind: "suggestion-preview",
      lines: suggestion.lines,
      portalName: suggestion.portal_name,
      articleCount: suggestion.article_count,
      actionType: suggestion.suggested_action,
      tailPreview: suggestion.tail_preview ?? [],
      midArticleWarning: suggestion.mid_article_warning ?? false,
    });
  }, []);

  const handleCompletionDismiss = useCallback(() => {
    if (rightState.kind !== "complete") return;
    const pid = rightState.patternId;
    if (pid !== null && patterns.some((p) => p.id === pid)) {
      setRightState({ kind: "saved-detail", patternId: pid });
    } else if (selectedId !== null) {
      setRightState({ kind: "saved-detail", patternId: selectedId });
    } else {
      setRightState({ kind: "empty" });
    }
  }, [rightState, patterns, selectedId]);

  const handleCompletionUndo = useCallback(async () => {
    if (rightState.kind !== "complete" || rightState.patternId === null) return;
    const id = rightState.patternId;
    try {
      await reapplyJunkPattern(id, "restore");
    } catch (e: unknown) {
      setError(getErrorMessage(e, "Failed to start restore"));
    }
  }, [rightState]);

  // Keyboard shortcuts
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (deleteConfirm || applyConfirm) return;
      const tag = (e.target as HTMLElement | null)?.tagName ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      if (e.key === "1") {
        setLeftTab("patterns");
        e.preventDefault();
        return;
      }
      if (e.key === "2") {
        setLeftTab("discover");
        e.preventDefault();
        return;
      }
      if (e.key === "n" || e.key === "N") {
        inputRef.current?.focus();
        e.preventDefault();
        return;
      }

      if (leftTab !== "patterns" || !patterns.length) return;
      const idx = patterns.findIndex((p) => p.id === selectedId);
      const safeIdx = idx === -1 ? 0 : idx;

      if (e.key === "j" || e.key === "ArrowDown") {
        const next = patterns[Math.min(patterns.length - 1, safeIdx + 1)];
        if (next) handleSelectPattern(next.id);
        e.preventDefault();
        return;
      }
      if (e.key === "k" || e.key === "ArrowUp") {
        const prev = patterns[Math.max(0, safeIdx - 1)];
        if (prev) handleSelectPattern(prev.id);
        e.preventDefault();
        return;
      }

      if (!selected) return;
      if (e.key === "a" || e.key === "A") {
        if (!isAnyJobRunning) handleApplyRequest();
        e.preventDefault();
      } else if (e.key === "d" || e.key === "D") {
        handleDeleteRequest(selected);
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patterns, selectedId, selected, leftTab, deleteConfirm, applyConfirm, currentPreviewTotal]);

  return (
    <Box
      sx={{
        display: "flex",
        flexDirection: "column",
        height: "calc(100vh - 64px - 48px)",
        minHeight: 400,
        overflow: "hidden",
      }}
    >
      {/* ── Header ──────────────────────────────────────────────── */}
      <Box
        className="animate-in stagger-1"
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: 2,
          mb: 3,
          flexWrap: "wrap",
          flexShrink: 0,
        }}
      >
        <Box>
          <Typography variant="h4">Article Curation</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, maxWidth: 580 }}>
            {leftTab === "patterns"
              ? "Manage text patterns to strip from article content. Preview before saving, apply when ready."
              : "Discover repeated boilerplate across portals. One click to add as a pattern."}
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} alignItems="center">
          <Box sx={{ display: isAnyJobRunning ? "none" : "contents" }}>
            <ToggleButtonGroup
              value={leftTab}
              exclusive
              size="small"
              onChange={(_, v) => {
                if (v) setLeftTab(v);
              }}
              sx={{
                "& .MuiToggleButton-root": {
                  px: 2,
                  fontWeight: 600,
                  textTransform: "none",
                  border: `1px solid ${theme.palette.divider}`,
                  "&.Mui-selected": {
                    bgcolor: alpha(theme.palette.primary.main, isDark ? 0.18 : 0.1),
                    color: "primary.main",
                    "&:hover": {
                      bgcolor: alpha(theme.palette.primary.main, isDark ? 0.24 : 0.14),
                    },
                  },
                },
              }}
            >
              <ToggleButton value="patterns">My Patterns</ToggleButton>
              <ToggleButton value="discover">Discover</ToggleButton>
            </ToggleButtonGroup>
            <Chip
              label={`${patterns.length} pattern${patterns.length !== 1 ? "s" : ""}`}
              variant="outlined"
              sx={{ fontWeight: 600 }}
            />
          </Box>
          {processingPatternId !== null && (
            <Chip
              icon={<CircularProgress size={12} thickness={6} />}
              label="Processing"
              variant="outlined"
              sx={{
                fontWeight: 600,
                color: "warning.main",
                borderColor: alpha(theme.palette.warning.main, 0.4),
                "& .MuiChip-icon": { ml: "8px", color: "warning.main" },
              }}
            />
          )}
          <Box sx={{ display: isAnyJobRunning ? "none" : "contents" }}>
            <Tooltip title="Reload">
              <IconButton onClick={() => loadPatterns(patternSearch, patternSort, patternSortDir)} disabled={loading} size="small">
                <RefreshIcon
                  fontSize="small"
                  sx={{
                    animation: loading ? "spin 1s linear infinite" : "none",
                    "@keyframes spin": {
                      from: { transform: "rotate(0deg)" },
                      to: { transform: "rotate(360deg)" },
                    },
                  }}
                />
              </IconButton>
            </Tooltip>
          </Box>
        </Stack>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 2, flexShrink: 0 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {/* ── Split workspace ─────────────────────────────────────── */}
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: isAnyJobRunning ? "1fr" : { xs: "1fr", lg: "minmax(300px, 38%) 1fr" },
          transition: "grid-template-columns 240ms ease",
          gap: 2.5,
          flex: 1,
          minHeight: 0,
          "& > *": { minHeight: 0 },
        }}
      >
        <LeftPanel
          className="animate-in stagger-2"
          hidden={isAnyJobRunning}
          tab={leftTab}
          patterns={patterns}
          loading={loading}
          selectedId={selectedId}
          draft={draft}
          inputRef={inputRef}
          processingPatternId={processingPatternId}
          patternSearch={patternSearch}
          patternSort={patternSort}
          patternSortDir={patternSortDir}
          onPatternSearchChange={setPatternSearch}
          onPatternSortChange={(sort, dir) => { setPatternSort(sort); setPatternSortDir(dir); }}
          onDraftChange={handleDraftChange}
          onPasteMultiLine={handlePasteMultiLine}
          onSelect={handleSelectPattern}
          onAdd={handleAdd}
          onBulkAdd={handleBulkAdd}
          onDeleteRequest={handleDeleteRequest}
          onSuggestionSelect={handleSuggestionSelect}
        />

        <RightPanel
          className="animate-in stagger-3"
          state={rightState}
          pattern={selected}
          existingPatterns={patterns}
          draft={draft.trim().length >= 2 && selectedId === null ? draft.trim() : null}
          loading={loading}
          isAnyJobRunning={isAnyJobRunning}
          onSave={async () => {
            const trimmed = draft.trim();
            if (trimmed.length >= 2) await handleAdd(trimmed);
          }}
          onBulkSave={handleBulkAdd}
          onBulkCancel={() => { setDraft(""); setRightState({ kind: "empty" }); }}
          onApply={handleApplyRequest}
          onDelete={() => { if (selected) handleDeleteRequest(selected); }}
          onCompletionDismiss={handleCompletionDismiss}
          onCompletionUndo={rightState.kind === "complete" && rightState.patternId !== null ? handleCompletionUndo : null}
          onPreviewTotalChange={setCurrentPreviewTotal}
          onSuggestionAdd={handleAdd}
          onSuggestionBulkAdd={handleBulkAdd}
          onPatternUpdated={(p) =>
            setPatterns((prev) => prev.map((x) => (x.id === p.id ? p : x)))
          }
        />
      </Box>

      {/* ── Apply confirmation dialog ──────────────────────────── */}
      <Dialog
        open={applyConfirm !== null}
        onClose={() => setApplyConfirm(null)}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle sx={{ fontWeight: 700 }}>Apply pattern?</DialogTitle>
        <DialogContent>
          <Box
            sx={{
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              fontSize: "0.9rem",
              fontWeight: 700,
              bgcolor: alpha(theme.palette.primary.main, isDark ? 0.12 : 0.06),
              border: `1px solid ${alpha(theme.palette.primary.main, 0.2)}`,
              borderRadius: 1.5,
              px: 2,
              py: 1.5,
              mb: 2,
              wordBreak: "break-all",
            }}
          >
            {applyConfirm?.pattern.pattern}
          </Box>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
            This will scan all articles and remove matches of this pattern.{" "}
            <strong>{(applyConfirm?.previewTotal ?? 0).toLocaleString()} articles</strong> currently
            contain this text.
          </Typography>
          {(applyConfirm?.previewTotal ?? 0) > 1000 && (
            <Alert severity="warning" sx={{ mt: 1 }}>
              Large-scale operation affecting over 1,000 articles.
            </Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setApplyConfirm(null)}>Cancel</Button>
          <Button variant="contained" onClick={handleApplyConfirm}>
            Apply Now
          </Button>
        </DialogActions>
      </Dialog>

      {/* ── Delete confirmation dialog ───────────────────────────── */}
      <Dialog
        open={deleteConfirm !== null}
        onClose={() => setDeleteConfirm(null)}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle sx={{ fontWeight: 700 }}>Delete pattern?</DialogTitle>
        <DialogContent>
          <Box
            sx={{
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              fontSize: "0.9rem",
              fontWeight: 700,
              bgcolor: alpha(theme.palette.error.main, isDark ? 0.12 : 0.06),
              border: `1px solid ${alpha(theme.palette.error.main, 0.2)}`,
              borderRadius: 1.5,
              px: 2,
              py: 1.5,
              mb: 2,
              wordBreak: "break-all",
            }}
          >
            {deleteConfirm?.pattern}
          </Box>
          {deleteConfirm && deleteConfirm.articles_cleaned > 0 ? (
            <Typography variant="body2" color="text.secondary">
              A background job will restore this text in up to{" "}
              <strong>{deleteConfirm.articles_cleaned.toLocaleString()} articles</strong> that have
              stored raw content. Articles scraped before raw content tracking was enabled cannot be
              restored.
            </Typography>
          ) : (
            <Typography variant="body2" color="text.secondary">
              This pattern has not been applied yet. It will be removed without reprocessing.
            </Typography>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteConfirm(null)}>Cancel</Button>
          <Button color="error" variant="contained" onClick={handleDeleteConfirm}>
            {deleteConfirm && deleteConfirm.articles_cleaned > 0 ? "Delete & Restore" : "Delete"}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={!!toast}
        autoHideDuration={5000}
        onClose={() => setToast(null)}
        message={toast}
        anchorOrigin={{ vertical: "bottom", horizontal: "center" }}
      />
    </Box>
  );
}

// ── Left panel ─────────────────────────────────────────────────────────

interface LeftPanelProps {
  className?: string;
  hidden?: boolean;
  tab: LeftTab;
  patterns: JunkPattern[];
  loading: boolean;
  selectedId: number | null;
  draft: string;
  inputRef: React.RefObject<HTMLInputElement | null>;
  processingPatternId: number | null;
  patternSearch: string;
  patternSort: "created" | "pattern" | "articles_cleaned";
  patternSortDir: "asc" | "desc";
  onPatternSearchChange: (v: string) => void;
  onPatternSortChange: (sort: "created" | "pattern" | "articles_cleaned", dir: "asc" | "desc") => void;
  onDraftChange: (v: string) => void;
  onPasteMultiLine: (text: string) => boolean;
  onSelect: (id: number) => void;
  onAdd: (pattern: string) => Promise<void>;
  onBulkAdd: (lines: string[]) => Promise<void>;
  onDeleteRequest: (p: JunkPattern) => void;
  onSuggestionSelect: (s: JunkPatternSuggestion) => void;
}

function LeftPanel({
  className,
  hidden,
  tab,
  patterns,
  loading,
  selectedId,
  draft,
  inputRef,
  processingPatternId,
  patternSearch,
  patternSort,
  patternSortDir,
  onPatternSearchChange,
  onPatternSortChange,
  onDraftChange,
  onPasteMultiLine,
  onSelect,
  onAdd,
  onBulkAdd,
  onDeleteRequest,
  onSuggestionSelect,
}: LeftPanelProps) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [adding, setAdding] = useState(false);
  const listRef = useRef<HTMLDivElement | null>(null);

  const handleSubmit = async () => {
    const trimmed = draft.trim();
    if (trimmed.length < 2) return;
    setAdding(true);
    try {
      await onAdd(trimmed);
    } finally {
      setAdding(false);
    }
  };

  // Keep selected row in view
  useEffect(() => {
    if (!listRef.current || selectedId == null) return;
    const el = listRef.current.querySelector<HTMLElement>(`[data-pattern-id="${selectedId}"]`);
    if (el) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [selectedId]);

  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        display: hidden ? "none" : "flex",
        flexDirection: "column",
        height: "100%",
        minHeight: 0,
        overflow: "hidden",
      }}
    >
      {/* Input */}
      <Box sx={{ p: 2, borderBottom: `1px solid ${theme.palette.divider}` }}>
        <TextField
          inputRef={inputRef}
          size="small"
          fullWidth
          multiline
          maxRows={6}
          placeholder={tab === "patterns" ? "Type or paste a phrase to preview & save..." : "Filter suggestions..."}
          value={draft}
          onChange={(e) => onDraftChange(e.target.value)}
          onPaste={(e) => {
            if (tab !== "patterns") return;
            const text = e.clipboardData.getData("text/plain");
            if (text.includes("\n") && onPasteMultiLine(text)) {
              e.preventDefault();
            }
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && tab === "patterns") {
              e.preventDefault();
              handleSubmit();
            }
          }}
          slotProps={{
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon fontSize="small" sx={{ color: "text.disabled" }} />
                </InputAdornment>
              ),
              endAdornment: tab === "patterns" && draft.trim().length >= 2 ? (
                <InputAdornment position="end">
                  <Tooltip title="Save pattern">
                    <span>
                      <IconButton
                        size="small"
                        onClick={handleSubmit}
                        disabled={adding}
                        edge="end"
                        color="primary"
                      >
                        {adding ? <CircularProgress size={16} /> : <AddIcon fontSize="small" />}
                      </IconButton>
                    </span>
                  </Tooltip>
                </InputAdornment>
              ) : undefined,
            },
          }}
        />
      </Box>

      {/* Search & sort toolbar (patterns tab only) */}
      {tab === "patterns" && (
        <Stack
          direction="row"
          spacing={1}
          alignItems="center"
          sx={{
            px: 1.5,
            py: 0.75,
            borderBottom: `1px solid ${theme.palette.divider}`,
            bgcolor: alpha(theme.palette.action.hover, 0.3),
          }}
        >
          <TextField
            size="small"
            placeholder="Search patterns…"
            value={patternSearch}
            onChange={(e) => onPatternSearchChange(e.target.value)}
            sx={{ flex: 1 }}
            slotProps={{
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon sx={{ fontSize: 14, color: "text.disabled" }} />
                  </InputAdornment>
                ),
                sx: { fontSize: "0.8rem", height: 28 },
              },
            }}
          />
          <Tooltip title="Toggle sort direction">
            <IconButton
              size="small"
              onClick={() => onPatternSortChange(patternSort, patternSortDir === "asc" ? "desc" : "asc")}
              sx={{ flexShrink: 0 }}
            >
              <SwapVertIcon sx={{ fontSize: 16 }} />
            </IconButton>
          </Tooltip>
          <Select
            size="small"
            value={patternSort}
            onChange={(e) => onPatternSortChange(e.target.value as typeof patternSort, patternSortDir)}
            sx={{ fontSize: "0.75rem", height: 28, ".MuiSelect-select": { py: 0.25, px: 1 } }}
          >
            <MenuItem value="created" sx={{ fontSize: "0.8rem" }}>Date added</MenuItem>
            <MenuItem value="pattern" sx={{ fontSize: "0.8rem" }}>Alphabetical</MenuItem>
            <MenuItem value="articles_cleaned" sx={{ fontSize: "0.8rem" }}>Articles cleaned</MenuItem>
          </Select>
        </Stack>
      )}

      {/* Content based on tab */}
      <Box ref={listRef} sx={{ flex: 1, overflowY: "auto", minHeight: 0 }}>
        {tab === "patterns" ? (
          <PatternQueue
            patterns={patterns}
            loading={loading}
            selectedId={selectedId}
            processingPatternId={processingPatternId}
            onSelect={onSelect}
            onDeleteRequest={onDeleteRequest}
            isDark={isDark}
            theme={theme}
          />
        ) : (
          <SuggestionsQueue
            existingPatterns={patterns}
            searchFilter={draft}
            onAdd={onAdd}
            onBulkAdd={onBulkAdd}
            onSelect={onSuggestionSelect}
            isDark={isDark}
            theme={theme}
          />
        )}
      </Box>
    </Paper>
  );
}

// ── Pattern queue (My Patterns tab) ────────────────────────────────────

function PatternQueue({
  patterns,
  loading,
  selectedId,
  processingPatternId,
  onSelect,
  onDeleteRequest,
  isDark,
  theme,
}: {
  patterns: JunkPattern[];
  loading: boolean;
  selectedId: number | null;
  processingPatternId: number | null;
  onSelect: (id: number) => void;
  onDeleteRequest: (p: JunkPattern) => void;
  isDark: boolean;
  theme: MuiTheme;
}) {
  if (loading && patterns.length === 0) {
    return (
      <Stack alignItems="center" sx={{ py: 8 }}>
        <CircularProgress size={24} />
      </Stack>
    );
  }

  if (!loading && patterns.length === 0) {
    return (
      <Stack alignItems="center" spacing={1} sx={{ py: 8, px: 3, textAlign: "center" }}>
        <Box
          sx={{
            width: 48,
            height: 48,
            borderRadius: "50%",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            bgcolor: alpha(theme.palette.primary.main, isDark ? 0.12 : 0.08),
            color: "primary.main",
          }}
        >
          <AutoFixHighOutlinedIcon />
        </Box>
        <Typography variant="body2" color="text.secondary" fontWeight={500}>
          No patterns yet. Type a junk phrase above to get started.
        </Typography>
      </Stack>
    );
  }

  return (
    <>
      {patterns.map((p, idx) => (
        <PatternRow
          key={p.id}
          pattern={p}
          selected={p.id === selectedId}
          isProcessing={p.id === processingPatternId}
          onClick={() => onSelect(p.id)}
          onDelete={() => onDeleteRequest(p)}
          stagger={Math.min(idx, 6)}
          isDark={isDark}
          theme={theme}
        />
      ))}
    </>
  );
}

// ── Pattern row ─────────────────────────────────────────────────────────

function PatternRow({
  pattern,
  selected,
  isProcessing,
  onClick,
  onDelete,
  stagger,
  isDark,
  theme,
}: {
  pattern: JunkPattern;
  selected: boolean;
  isProcessing: boolean;
  onClick: () => void;
  onDelete: () => void;
  stagger: number;
  isDark: boolean;
  theme: MuiTheme;
}) {
  const hasApplied = pattern.last_applied_at !== null;

  return (
    <Box
      data-pattern-id={pattern.id}
      onClick={onClick}
      className={`animate-in stagger-${stagger + 1}`}
      sx={{
        px: 2,
        py: 1.5,
        cursor: "pointer",
        borderLeft: "3px solid transparent",
        borderBottom: `1px solid ${alpha(theme.palette.divider, 0.6)}`,
        transition: "background-color 0.15s ease, border-color 0.15s ease",
        bgcolor: selected
          ? alpha(theme.palette.primary.main, isDark ? 0.14 : 0.07)
          : "transparent",
        borderLeftColor: selected ? theme.palette.primary.main : "transparent",
        "&:hover": {
          bgcolor: selected
            ? alpha(theme.palette.primary.main, isDark ? 0.18 : 0.1)
            : alpha(theme.palette.action.hover, 1),
        },
      }}
    >
      <Stack direction="row" spacing={1} alignItems="center">
        <Tooltip title={actionLabel(pattern.action_type)}>
          <Box sx={{ display: "inline-flex", color: "text.secondary", flexShrink: 0 }}>
            <ActionTypeIcon actionType={pattern.action_type} size={14} />
          </Box>
        </Tooltip>
        <Typography
          variant="body2"
          sx={{
            fontWeight: 700,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: "0.85rem",
            flex: 1,
            minWidth: 0,
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
            color: "text.primary",
          }}
          title={pattern.pattern}
        >
          {pattern.pattern}
        </Typography>

        {/* Status chip */}
        {isProcessing ? (
          <Chip
            icon={<CircularProgress size={10} thickness={6} />}
            label="Processing"
            size="small"
            sx={{
              height: 20,
              fontSize: "0.6rem",
              fontWeight: 700,
              color: "warning.main",
              borderColor: alpha(theme.palette.warning.main, 0.4),
              "& .MuiChip-icon": { ml: "4px", color: "warning.main" },
              "& .MuiChip-label": { px: 0.75 },
            }}
            variant="outlined"
          />
        ) : hasApplied ? (
          <StatusChip label="Applied" color={theme.palette.success.main} isDark={isDark} />
        ) : (
          <StatusChip label="Pending" color={theme.palette.warning.main} isDark={isDark} />
        )}

        {/* Article count badge */}
        {pattern.articles_cleaned > 0 && (
          <Box
            sx={{
              display: "inline-flex",
              alignItems: "center",
              height: 20,
              px: 0.75,
              borderRadius: 1,
              fontSize: "0.7rem",
              fontWeight: 700,
              fontVariantNumeric: "tabular-nums",
              bgcolor: alpha(theme.palette.primary.main, isDark ? 0.16 : 0.08),
              color: "primary.main",
              flexShrink: 0,
            }}
          >
            {pattern.articles_cleaned.toLocaleString()}
          </Box>
        )}

        {!isProcessing && (
          <Tooltip title="Delete pattern">
            <IconButton
              size="small"
              onClick={(e) => {
                e.stopPropagation();
                onDelete();
              }}
              sx={{ opacity: 0.4, "&:hover": { opacity: 1, color: "error.main" } }}
            >
              <DeleteOutlineIcon sx={{ fontSize: 16 }} />
            </IconButton>
          </Tooltip>
        )}
      </Stack>

      {/* Meta line */}
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 0.5, color: "text.secondary" }}>
        <Typography variant="caption" sx={{ fontVariantNumeric: "tabular-nums", fontWeight: 500 }}>
          {pattern.articles_cleaned.toLocaleString()} cleaned
        </Typography>
        <Dot />
        <Typography variant="caption">
          {pattern.last_applied_at ? formatRelativeDate(pattern.last_applied_at) : "Never applied"}
        </Typography>
      </Stack>
    </Box>
  );
}

// ── Status chip ─────────────────────────────────────────────────────────

function StatusChip({ label, color, isDark }: { label: string; color: string; isDark: boolean }) {
  return (
    <Box
      component="span"
      sx={{
        display: "inline-flex",
        alignItems: "center",
        height: 18,
        px: 0.75,
        borderRadius: 0.5,
        fontSize: "0.6rem",
        fontWeight: 700,
        letterSpacing: "0.04em",
        textTransform: "uppercase",
        bgcolor: alpha(color, isDark ? 0.22 : 0.12),
        color,
        flexShrink: 0,
      }}
    >
      {label}
    </Box>
  );
}

// ── Suggestions queue (Discover tab) ───────────────────────────────────

function SuggestionsQueue({
  existingPatterns,
  searchFilter,
  onAdd,
  onBulkAdd,
  onSelect,
  isDark,
  theme,
}: {
  existingPatterns: JunkPattern[];
  searchFilter: string;
  onAdd: (pattern: string, actionType: JunkPatternActionType) => Promise<void>;
  onBulkAdd: (lines: string[], actionType: JunkPatternActionType) => Promise<void>;
  onSelect: (s: JunkPatternSuggestion) => void;
  isDark: boolean;
  theme: MuiTheme;
}) {
  const [suggestions, setSuggestions] = useState<JunkPatternSuggestion[]>([]);
  const [loading, setLoading] = useState(false);
  const [addingIdx, setAddingIdx] = useState<number | null>(null);
  const [status, setStatus] = useState<JunkPatternSuggestionsStatus>("idle");
  const [computedAt, setComputedAt] = useState<string | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const loaded = useRef(false);
  const pollTimer = useRef<number | null>(null);

  const fetchOnce = useCallback(async () => {
    try {
      const res = await getJunkPatternSuggestions();
      setSuggestions(res.suggestions);
      setStatus(res.status);
      setComputedAt(res.computed_at);
      setLastError(res.last_error);
      return res.status;
    } catch {
      return null;
    }
  }, []);

  // Poll while a recompute is running, stop when it's done.
  const startPolling = useCallback(() => {
    if (pollTimer.current != null) return;
    pollTimer.current = window.setInterval(async () => {
      const s = await fetchOnce();
      if (s !== "running") {
        if (pollTimer.current != null) {
          window.clearInterval(pollTimer.current);
          pollTimer.current = null;
        }
        setRefreshing(false);
      }
    }, 3000);
  }, [fetchOnce]);

  useEffect(() => {
    if (!loaded.current) {
      loaded.current = true;
      setLoading(true);
      fetchOnce()
        .then((s) => {
          if (s === "running") {
            setRefreshing(true);
            startPolling();
          }
        })
        .finally(() => setLoading(false));
    }
    return () => {
      if (pollTimer.current != null) {
        window.clearInterval(pollTimer.current);
        pollTimer.current = null;
      }
    };
  }, [fetchOnce, startPolling]);

  const handleRefresh = useCallback(async () => {
    if (refreshing) return;
    setRefreshing(true);
    setStatus("running");
    setLastError(null);
    try {
      await refreshJunkPatternSuggestions();
      startPolling();
    } catch (err) {
      setRefreshing(false);
      setStatus("failed");
      setLastError(getErrorMessage(err, "Failed to refresh suggestions"));
    }
  }, [refreshing, startPolling]);

  const existingTexts = useMemo(
    () => new Set(existingPatterns.map((p) => p.pattern.toLowerCase())),
    [existingPatterns],
  );

  const filtered = useMemo(() => {
    const lowerFilter = searchFilter.trim().toLowerCase();
    return suggestions
      .filter((s) => {
        // Hide chunks where ALL lines are already saved
        const newLines = s.lines.filter((l) => !existingTexts.has(l.toLowerCase()));
        return newLines.length > 0;
      })
      .filter((s) =>
        !lowerFilter ||
        s.lines.some((l) => l.toLowerCase().includes(lowerFilter)) ||
        s.portal_name.toLowerCase().includes(lowerFilter),
      );
  }, [suggestions, existingTexts, searchFilter]);

  // Split by suggested_action
  const tailItems = useMemo(
    () =>
      filtered
        .filter((s) => s.suggested_action === "cut_from_marker")
        .sort((a, b) => b.score - a.score),
    [filtered],
  );
  const inlineItems = useMemo(
    () =>
      filtered
        .filter((s) => s.suggested_action !== "cut_from_marker")
        .sort((a, b) => b.score - a.score),
    [filtered],
  );

  const groupByPortal = (items: JunkPatternSuggestion[]) => {
    const map = new Map<string, JunkPatternSuggestion[]>();
    for (const s of items) {
      const group = map.get(s.portal_name) ?? [];
      group.push(s);
      map.set(s.portal_name, group);
    }
    return Array.from(map.entries()).sort((a, b) => {
      const scoreA = Math.max(...a[1].map((s) => s.score));
      const scoreB = Math.max(...b[1].map((s) => s.score));
      return scoreB - scoreA;
    });
  };

  const tailGrouped = useMemo(() => groupByPortal(tailItems), [tailItems]);
  const inlineGrouped = useMemo(() => groupByPortal(inlineItems), [inlineItems]);
  const totalCount = tailItems.length + inlineItems.length;

  const handleAddChunk = async (idx: number, s: JunkPatternSuggestion) => {
    setAddingIdx(idx);
    try {
      if (s.lines.length === 1) {
        await onAdd(s.lines[0], s.suggested_action);
      } else {
        await onBulkAdd(s.lines, s.suggested_action);
      }
      setSuggestions((prev) => prev.filter((item) => item !== s));
    } finally {
      setAddingIdx(null);
    }
  };

  const freshnessLabel = computedAt
    ? `Updated ${formatRelativeDate(computedAt)}`
    : "Not yet computed";

  const header = (
    <Stack
      direction="row"
      alignItems="center"
      spacing={1}
      sx={{
        px: 2,
        py: 1,
        borderBottom: `1px solid ${alpha(theme.palette.divider, 0.5)}`,
        bgcolor: alpha(theme.palette.background.default, isDark ? 0.4 : 0.6),
      }}
    >
      <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>
        {status === "running" ? "Recomputing suggestions…" : freshnessLabel}
      </Typography>
      {status === "failed" && lastError && (
        <Tooltip title={lastError}>
          <WarningAmberOutlinedIcon
            color="error"
            sx={{ fontSize: 16 }}
          />
        </Tooltip>
      )}
      <Tooltip title="Recompute suggestions from latest articles">
        <span>
          <Button
            size="small"
            onClick={handleRefresh}
            disabled={refreshing || status === "running"}
            startIcon={
              refreshing || status === "running" ? (
                <CircularProgress size={12} />
              ) : (
                <RefreshIcon sx={{ fontSize: 16 }} />
              )
            }
            sx={{
              fontSize: "0.7rem",
              textTransform: "none",
              minWidth: 0,
              px: 1.25,
              py: 0.25,
            }}
          >
            Refresh
          </Button>
        </span>
      </Tooltip>
    </Stack>
  );

  if (loading) {
    return (
      <>
        {header}
        <Stack alignItems="center" sx={{ py: 8 }}>
          <CircularProgress size={24} />
        </Stack>
      </>
    );
  }

  if (totalCount === 0) {
    const isRunning = status === "running";
    const neverComputed = !computedAt;
    return (
      <>
        {header}
        <Stack alignItems="center" spacing={1} sx={{ py: 8, px: 3, textAlign: "center" }}>
          <Box
            sx={{
              width: 48,
              height: 48,
              borderRadius: "50%",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              bgcolor: alpha(
                isRunning
                  ? theme.palette.info.main
                  : theme.palette.warning.main,
                isDark ? 0.12 : 0.08,
              ),
              color: isRunning ? "info.main" : "warning.main",
            }}
          >
            {isRunning ? <CircularProgress size={20} /> : <LightbulbOutlinedIcon />}
          </Box>
          <Typography variant="body2" color="text.secondary" fontWeight={500}>
            {isRunning
              ? "Scanning articles for boilerplate…"
              : neverComputed
                ? "Click Refresh to scan for boilerplate."
                : "No repeated boilerplate detected across portals."}
          </Typography>
        </Stack>
      </>
    );
  }

  let globalIdx = 0;

  const renderRow = (s: JunkPatternSuggestion) => {
    const myIdx = globalIdx++;
    const isChunk = s.lines.length > 1;
    const isCut = s.suggested_action === "cut_from_marker";
    return (
      <Box
        key={myIdx}
        onClick={() => onSelect(s)}
        sx={{
          px: 2,
          py: 1.25,
          borderBottom: `1px solid ${alpha(theme.palette.divider, 0.5)}`,
          display: "flex",
          alignItems: "flex-start",
          gap: 1,
          cursor: "pointer",
          transition: "background-color 0.15s ease",
          "&:hover": { bgcolor: alpha(theme.palette.action.hover, 1) },
        }}
      >
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Stack direction="row" spacing={0.5} alignItems="center" sx={{ mb: 0.5 }}>
            {isChunk && (
              <Chip
                label={`${s.lines.length} lines`}
                size="small"
                color="info"
                variant="outlined"
                sx={{ fontSize: "0.6rem", height: 18, fontWeight: 700 }}
              />
            )}
            {isCut && (
              <Chip
                icon={<ContentCutOutlinedIcon sx={{ fontSize: 11 }} />}
                label="Cut tail"
                size="small"
                color="error"
                variant="outlined"
                sx={{ fontSize: "0.6rem", height: 18, fontWeight: 700 }}
              />
            )}
            {s.mid_article_warning && (
              <Tooltip title="Marker also appears mid-article in some samples — verify before applying">
                <Chip
                  icon={<WarningAmberOutlinedIcon sx={{ fontSize: 11 }} />}
                  label="Mid-article"
                  size="small"
                  color="warning"
                  variant="outlined"
                  sx={{ fontSize: "0.6rem", height: 18, fontWeight: 700 }}
                />
              </Tooltip>
            )}
          </Stack>
          {s.lines.map((line, li) => (
            <Typography
              key={li}
              variant="body2"
              sx={{
                fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                fontSize: "0.8rem",
                wordBreak: "break-word",
                color: existingTexts.has(line.toLowerCase()) ? "text.disabled" : "text.primary",
                fontWeight: 600,
                textDecoration: existingTexts.has(line.toLowerCase()) ? "line-through" : "none",
                lineHeight: 1.5,
              }}
            >
              {line}
            </Typography>
          ))}
          {isCut && s.tail_preview.length > 0 && (
            <Box
              sx={{
                mt: 0.75,
                pl: 1,
                borderLeft: `2px solid ${alpha(theme.palette.error.main, 0.4)}`,
                opacity: 0.6,
              }}
            >
              {s.tail_preview.slice(0, 5).map((tl, ti) => (
                <Typography
                  key={ti}
                  variant="caption"
                  sx={{
                    display: "block",
                    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                    fontSize: "0.7rem",
                    textDecoration: "line-through",
                    textDecorationColor: alpha(theme.palette.error.main, 0.4),
                    lineHeight: 1.4,
                    wordBreak: "break-word",
                  }}
                >
                  {tl}
                </Typography>
              ))}
            </Box>
          )}
          <Stack direction="row" spacing={0.75} sx={{ mt: 0.5 }}>
            <Box
              sx={{
                display: "inline-flex",
                alignItems: "center",
                height: 18,
                px: 0.75,
                borderRadius: 0.5,
                fontSize: "0.65rem",
                fontWeight: 700,
                fontVariantNumeric: "tabular-nums",
                bgcolor: alpha(theme.palette.warning.main, isDark ? 0.18 : 0.1),
                color: "warning.main",
              }}
            >
              {s.article_count} articles
            </Box>
          </Stack>
        </Box>
        <Tooltip title={isCut ? "Add as cut-from-marker" : isChunk ? "Add all lines as patterns" : "Add as pattern"}>
          <span>
            <IconButton
              size="small"
              color="primary"
              disabled={addingIdx === myIdx}
              onClick={(e) => { e.stopPropagation(); handleAddChunk(myIdx, s); }}
              sx={{ flexShrink: 0 }}
            >
              {addingIdx === myIdx ? (
                <CircularProgress size={14} />
              ) : (
                <AddIcon sx={{ fontSize: 16 }} />
              )}
            </IconButton>
          </span>
        </Tooltip>
      </Box>
    );
  };

  return (
    <>
      {header}
      {tailGrouped.length > 0 && (
        <Box>
          <SectionLabel
            icon={<ContentCutOutlinedIcon sx={{ fontSize: 12 }} />}
            sx={{ px: 2, pt: 1.5, pb: 0.5, color: "error.main" }}
          >
            Tail boilerplate ({tailItems.length})
          </SectionLabel>
          {tailGrouped.map(([portalName, items]) => (
            <Box key={`tail-${portalName}`}>
              <SectionLabel icon={<LightbulbOutlinedIcon sx={{ fontSize: 12 }} />} sx={{ px: 2, pt: 1.25, pb: 0.5 }}>
                {portalName} ({items.length})
              </SectionLabel>
              {items.map(renderRow)}
            </Box>
          ))}
        </Box>
      )}
      {inlineGrouped.length > 0 && (
        <Box>
          <SectionLabel
            icon={<HighlightAltOutlinedIcon sx={{ fontSize: 12 }} />}
            sx={{ px: 2, pt: 1.5, pb: 0.5 }}
          >
            Inline noise ({inlineItems.length})
          </SectionLabel>
          {inlineGrouped.map(([portalName, items]) => (
            <Box key={`inline-${portalName}`}>
              <SectionLabel icon={<LightbulbOutlinedIcon sx={{ fontSize: 12 }} />} sx={{ px: 2, pt: 1.25, pb: 0.5 }}>
                {portalName} ({items.length})
              </SectionLabel>
              {items.map(renderRow)}
            </Box>
          ))}
        </Box>
      )}
    </>
  );
}

// ── Right panel ─────────────────────────────────────────────────────────

interface RightPanelProps {
  className?: string;
  state: RightPanelState;
  pattern: JunkPattern | null;
  existingPatterns: JunkPattern[];
  draft: string | null;
  loading: boolean;
  isAnyJobRunning: boolean;
  onSave: (actionType: JunkPatternActionType) => Promise<void>;
  onBulkSave: (lines: string[], actionType: JunkPatternActionType) => Promise<void>;
  onBulkCancel: () => void;
  onApply: () => void;
  onDelete: () => void;
  onCompletionDismiss: () => void;
  onCompletionUndo: (() => void) | null;
  onPreviewTotalChange: (total: number) => void;
  onSuggestionAdd: (pattern: string, actionType: JunkPatternActionType) => Promise<void>;
  onSuggestionBulkAdd: (lines: string[], actionType: JunkPatternActionType) => Promise<void>;
  onPatternUpdated: (p: JunkPattern) => void;
}

function RightPanel({
  className,
  state,
  pattern,
  existingPatterns,
  draft,
  loading,
  isAnyJobRunning,
  onSave,
  onBulkSave,
  onBulkCancel,
  onApply,
  onDelete,
  onCompletionDismiss,
  onCompletionUndo,
  onPreviewTotalChange,
  onSuggestionAdd,
  onSuggestionBulkAdd,
  onPatternUpdated,
}: RightPanelProps) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";

  // Processing view
  if (state.kind === "processing") {
    return (
      <ProcessingPanel
        className={className}
        patternText={pattern?.pattern ?? "..."}
        processed={state.processed}
        total={state.total}
        mode={state.mode}
        phase={state.phase}
        startedAt={state.startedAt}
      />
    );
  }

  // Completion view
  if (state.kind === "complete") {
    return (
      <CompletionSummary
        className={className}
        changed={state.changed}
        total={state.total}
        mode={state.mode}
        onDismiss={onCompletionDismiss}
        onUndo={state.mode === "apply" ? onCompletionUndo : null}
      />
    );
  }

  // Bulk review mode
  if (state.kind === "bulk-review") {
    return (
      <BulkReviewPanel
        className={className}
        lines={state.lines}
        existingPatterns={existingPatterns}
        actionType={state.actionType}
        onSave={onBulkSave}
        onCancel={onBulkCancel}
      />
    );
  }

  // Suggestion preview mode (Discover tab click)
  if (state.kind === "suggestion-preview") {
    return (
      <SuggestionPreview
        className={className}
        lines={state.lines}
        portalName={state.portalName}
        actionType={state.actionType}
        tailPreview={state.tailPreview}
        midArticleWarning={state.midArticleWarning}
        onAdd={onSuggestionAdd}
        onBulkAdd={onSuggestionBulkAdd}
      />
    );
  }

  // Draft preview mode
  if (draft && state.kind === "drafting") {
    return (
      <DraftPreview
        className={className}
        draftText={draft}
        actionType={state.actionType}
        onSave={onSave}
        onPreviewTotalChange={onPreviewTotalChange}
      />
    );
  }

  // Saved pattern detail
  if (pattern && state.kind === "saved-detail") {
    return (
      <PatternDetail
        className={className}
        pattern={pattern}
        isAnyJobRunning={isAnyJobRunning}
        onApply={onApply}
        onDelete={onDelete}
        onPreviewTotalChange={onPreviewTotalChange}
        onPatternUpdated={onPatternUpdated}
      />
    );
  }

  // Empty state
  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        height: "100%",
        minHeight: { xs: 320, lg: 0 },
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        px: 3,
      }}
    >
      {loading ? (
        <CircularProgress size={28} />
      ) : (
        <EmptyState isDark={isDark} theme={theme} />
      )}
    </Paper>
  );
}

// ── Empty state (3-step onboarding) ─────────────────────────────────────

function EmptyState({ isDark, theme }: { isDark: boolean; theme: any }) { // eslint-disable-line @typescript-eslint/no-explicit-any
  const steps = [
    { icon: <SearchIcon />, title: "Search or discover", desc: "Type a phrase or browse the Discover tab for suggestions" },
    { icon: <VisibilityOutlinedIcon />, title: "Preview impact", desc: "See exactly which articles match before committing" },
    { icon: <PlayArrowIcon />, title: "Apply when ready", desc: "Save the pattern, then apply to clean articles on your terms" },
  ];

  return (
    <Stack spacing={3} sx={{ maxWidth: 360 }}>
      <Typography variant="h6" fontWeight={700} textAlign="center" sx={{ mb: 1 }}>
        How it works
      </Typography>
      {steps.map((step, i) => (
        <Stack
          key={i}
          direction="row"
          spacing={2}
          alignItems="flex-start"
          className={`animate-in stagger-${i + 1}`}
        >
          <Box
            sx={{
              width: 44,
              height: 44,
              borderRadius: "50%",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              bgcolor: alpha(theme.palette.primary.main, isDark ? 0.14 : 0.08),
              color: "primary.main",
              flexShrink: 0,
            }}
          >
            {step.icon}
          </Box>
          <Box>
            <Typography variant="body2" fontWeight={700}>
              {i + 1}. {step.title}
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 0.25 }}>
              {step.desc}
            </Typography>
          </Box>
        </Stack>
      ))}
    </Stack>
  );
}

// ── Bulk review panel (right panel, multi-line paste) ────────────────────

function BulkReviewPanel({
  className,
  lines,
  existingPatterns,
  actionType: initialActionType,
  onSave,
  onCancel,
}: {
  className?: string;
  lines: string[];
  existingPatterns: JunkPattern[];
  actionType: JunkPatternActionType;
  onSave: (lines: string[], actionType: JunkPatternActionType) => Promise<void>;
  onCancel: () => void;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [removedIndices, setRemovedIndices] = useState<Set<number>>(new Set());
  const [saving, setSaving] = useState(false);
  const [actionType, setActionType] = useState<JunkPatternActionType>(initialActionType);

  const existingLower = useMemo(
    () => new Set(existingPatterns.map((p) => p.pattern.toLowerCase())),
    [existingPatterns],
  );

  type LineStatus = "ok" | "too_short" | "duplicate";

  const lineStatuses: LineStatus[] = useMemo(
    () =>
      lines.map((line) => {
        if (line.length < 2) return "too_short";
        if (existingLower.has(line.toLowerCase())) return "duplicate";
        return "ok";
      }),
    [lines, existingLower],
  );

  // Auto-exclude invalid lines on mount
  useEffect(() => {
    const initial = new Set<number>();
    lineStatuses.forEach((s, i) => {
      if (s !== "ok") initial.add(i);
    });
    setRemovedIndices(initial);
  }, [lineStatuses]);

  const toggleLine = (idx: number) => {
    setRemovedIndices((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  };

  const validLines = lines.filter((_, i) => !removedIndices.has(i));

  const handleSave = async () => {
    if (validLines.length === 0) return;
    setSaving(true);
    try {
      await onSave(validLines, actionType);
    } finally {
      setSaving(false);
    }
  };

  const statusColor = (s: LineStatus) => {
    if (s === "too_short") return "error";
    if (s === "duplicate") return "warning";
    return "default";
  };

  const statusLabel = (s: LineStatus) => {
    if (s === "too_short") return "Too short";
    if (s === "duplicate") return "Already exists";
    return null;
  };

  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        p: { xs: 2.5, md: 3.5 },
        height: { lg: "100%" },
        minHeight: 0,
        display: "flex",
        flexDirection: "column",
        overflow: "hidden",
        animation: "focusFade 0.25s ease",
        "@keyframes focusFade": {
          from: { opacity: 0, transform: "translateY(4px)" },
          to: { opacity: 1, transform: "translateY(0)" },
        },
      }}
    >
      <Chip
        label="Bulk Add"
        size="small"
        color="info"
        variant="outlined"
        sx={{ fontWeight: 700, fontSize: "0.7rem", mb: 1, alignSelf: "flex-start" }}
      />

      <Typography variant="h6" sx={{ mb: 0.5, fontWeight: 700 }}>
        {lines.length} lines detected
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        Each line will be saved as a separate pattern. Remove lines you don't want.
      </Typography>

      <ToggleButtonGroup
        value={actionType}
        exclusive
        size="small"
        onChange={(_, v) => { if (v) setActionType(v as JunkPatternActionType); }}
        sx={{ mb: 2, alignSelf: "flex-start" }}
      >
        <ToggleButton value="literal_remove" sx={{ textTransform: "none", fontSize: "0.75rem", px: 1.5 }}>
          <HighlightAltOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
          Literal remove
        </ToggleButton>
        <ToggleButton value="cut_from_marker" sx={{ textTransform: "none", fontSize: "0.75rem", px: 1.5 }}>
          <ContentCutOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
          Cut from marker
        </ToggleButton>
      </ToggleButtonGroup>

      {/* Scrollable line list */}
      <Box
        sx={{
          flex: 1,
          overflowY: "auto",
          minHeight: 0,
          mb: 2,
          border: `1px solid ${theme.palette.divider}`,
          borderRadius: 1.5,
        }}
      >
        {lines.map((line, i) => {
          const removed = removedIndices.has(i);
          const status = lineStatuses[i];
          const label = statusLabel(status);
          return (
            <Box
              key={i}
              onClick={() => toggleLine(i)}
              sx={{
                display: "flex",
                alignItems: "center",
                gap: 1.5,
                px: 2,
                py: 1,
                cursor: "pointer",
                borderBottom: i < lines.length - 1 ? `1px solid ${theme.palette.divider}` : undefined,
                opacity: removed ? 0.4 : 1,
                textDecoration: removed ? "line-through" : "none",
                bgcolor: removed || status === "ok"
                  ? "transparent"
                  : alpha(
                      status === "too_short" ? theme.palette.error.main : theme.palette.warning.main,
                      isDark ? 0.06 : 0.04,
                    ),
                "&:hover": {
                  bgcolor: alpha(theme.palette.primary.main, isDark ? 0.08 : 0.04),
                },
                transition: "all 0.15s ease",
              }}
            >
              <Box
                sx={{
                  width: 20,
                  height: 20,
                  borderRadius: "4px",
                  border: `2px solid ${removed ? theme.palette.text.disabled : theme.palette.primary.main}`,
                  bgcolor: removed ? "transparent" : theme.palette.primary.main,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  flexShrink: 0,
                  transition: "all 0.15s ease",
                }}
              >
                {!removed && (
                  <CheckCircleOutlineIcon sx={{ fontSize: 14, color: "#fff" }} />
                )}
              </Box>
              <Typography
                variant="body2"
                sx={{
                  fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                  fontSize: "0.8rem",
                  flex: 1,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
                title={line}
              >
                {line}
              </Typography>
              {label && (
                <Chip
                  label={label}
                  size="small"
                  color={statusColor(status) as "error" | "warning"}
                  variant="outlined"
                  sx={{ fontSize: "0.65rem", height: 20, flexShrink: 0 }}
                />
              )}
            </Box>
          );
        })}
      </Box>

      {/* Footer buttons */}
      <Stack direction="row" spacing={1.5}>
        <Button
          variant="contained"
          size="large"
          fullWidth
          startIcon={saving ? <CircularProgress size={18} color="inherit" /> : <AddIcon />}
          disabled={saving || validLines.length === 0}
          onClick={handleSave}
          sx={{ textTransform: "none", fontWeight: 700, py: 1.25 }}
        >
          {validLines.length > 0
            ? `Add ${validLines.length} Pattern${validLines.length !== 1 ? "s" : ""}`
            : "No valid lines"}
        </Button>
        <Button
          variant="outlined"
          size="large"
          onClick={onCancel}
          disabled={saving}
          sx={{ textTransform: "none", fontWeight: 600, flexShrink: 0 }}
        >
          Cancel
        </Button>
      </Stack>
    </Paper>
  );
}


// ── Suggestion preview (right panel, discover tab click) ────────────────

function SuggestionPreview({
  className,
  lines,
  portalName,
  actionType: initialActionType,
  tailPreview,
  midArticleWarning,
  onAdd,
  onBulkAdd,
}: {
  className?: string;
  lines: string[];
  portalName: string;
  actionType: JunkPatternActionType;
  tailPreview: string[];
  midArticleWarning: boolean;
  onAdd: (pattern: string, actionType: JunkPatternActionType) => Promise<void>;
  onBulkAdd: (lines: string[], actionType: JunkPatternActionType) => Promise<void>;
}) {
  const theme = useTheme();
  const [saving, setSaving] = useState(false);
  const [actionType, setActionType] = useState<JunkPatternActionType>(initialActionType);
  const isChunk = lines.length > 1;
  const previewText = lines[0];

  const handleAdd = async () => {
    setSaving(true);
    try {
      if (isChunk) {
        await onBulkAdd(lines, actionType);
      } else {
        await onAdd(lines[0], actionType);
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        p: { xs: 2.5, md: 3.5 },
        height: { lg: "100%" },
        minHeight: 0,
        overflowY: { lg: "auto" },
        animation: "focusFade 0.25s ease",
        "@keyframes focusFade": {
          from: { opacity: 0, transform: "translateY(4px)" },
          to: { opacity: 1, transform: "translateY(0)" },
        },
      }}
    >
      <Stack direction="row" spacing={1} sx={{ mb: 1 }} flexWrap="wrap" useFlexGap>
        <Chip
          label="Suggestion"
          size="small"
          color="info"
          variant="outlined"
          sx={{ fontWeight: 700, fontSize: "0.7rem" }}
        />
        <Chip
          label={portalName}
          size="small"
          variant="outlined"
          sx={{ fontWeight: 600, fontSize: "0.7rem" }}
        />
        {midArticleWarning && (
          <Chip
            icon={<WarningAmberOutlinedIcon sx={{ fontSize: 14 }} />}
            label="Marker also appears mid-article"
            size="small"
            color="warning"
            variant="outlined"
            sx={{ fontWeight: 600, fontSize: "0.7rem" }}
          />
        )}
      </Stack>

      {lines.map((line, i) => (
        <Typography
          key={i}
          variant="h6"
          sx={{
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: "0.95rem",
            lineHeight: 1.5,
            wordBreak: "break-word",
            color: "info.main",
          }}
        >
          {line}
        </Typography>
      ))}

      {actionType === "cut_from_marker" && tailPreview.length > 0 && (
        <Box
          sx={{
            mt: 1.5,
            pl: 1.5,
            borderLeft: `2px solid ${alpha(theme.palette.error.main, 0.4)}`,
            opacity: 0.6,
          }}
        >
          {tailPreview.map((tl, i) => (
            <Typography
              key={i}
              variant="body2"
              sx={{
                fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                fontSize: "0.78rem",
                textDecoration: "line-through",
                color: "text.disabled",
                lineHeight: 1.4,
              }}
            >
              {tl}
            </Typography>
          ))}
          <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 0.5 }}>
            …everything from the marker to end of article will be cut
          </Typography>
        </Box>
      )}

      {/* Action-type toggle */}
      <Box sx={{ mt: 2.5 }}>
        <SectionLabel icon={<HighlightAltOutlinedIcon sx={{ fontSize: 14 }} />}>Action</SectionLabel>
        <ToggleButtonGroup
          exclusive
          size="small"
          value={actionType}
          onChange={(_, v) => v && setActionType(v)}
          sx={{ mt: 0.5 }}
        >
          <ToggleButton value="literal_remove" sx={{ textTransform: "none", fontWeight: 600 }}>
            <HighlightAltOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
            Literal remove
          </ToggleButton>
          <ToggleButton value="cut_from_marker" sx={{ textTransform: "none", fontWeight: 600 }}>
            <ContentCutOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
            Cut from marker
          </ToggleButton>
        </ToggleButtonGroup>
      </Box>

      {/* Preview per first line */}
      <Box sx={{ mt: 3 }}>
        <SectionLabel icon={<AutoFixHighOutlinedIcon sx={{ fontSize: 14 }} />}>
          Matching articles {isChunk && <Typography component="span" variant="caption" color="text.secondary">(previewing first line)</Typography>}
        </SectionLabel>
        <Box sx={{ mt: 1.25, mb: 2.5 }}>
          <PatternPreviewList
            patternId={null}
            draftText={previewText}
            actionType={actionType}
          />
        </Box>
      </Box>

      {/* Add button */}
      <Button
        variant="contained"
        size="large"
        fullWidth
        startIcon={saving ? <CircularProgress size={18} color="inherit" /> : <AddIcon />}
        disabled={saving}
        onClick={handleAdd}
        sx={{ textTransform: "none", fontWeight: 700, py: 1.25 }}
      >
        {isChunk
          ? `Add ${lines.length} Patterns`
          : actionType === "cut_from_marker"
          ? "Add as Cut Marker"
          : "Add as Pattern"}
      </Button>
    </Paper>
  );
}


// ── Draft preview (right panel, drafting state) ─────────────────────────

function DraftPreview({
  className,
  draftText,
  actionType: initialActionType,
  onSave,
  onPreviewTotalChange,
}: {
  className?: string;
  draftText: string;
  actionType: JunkPatternActionType;
  onSave: (actionType: JunkPatternActionType) => Promise<void>;
  onPreviewTotalChange: (total: number) => void;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [saving, setSaving] = useState(false);
  const [previewTotal, setPreviewTotal] = useState<number | null>(null);
  const [actionType, setActionType] = useState<JunkPatternActionType>(initialActionType);

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave(actionType);
    } finally {
      setSaving(false);
    }
  };

  const handleTotalChange = useCallback((total: number) => {
    setPreviewTotal(total);
    onPreviewTotalChange(total);
  }, [onPreviewTotalChange]);

  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        p: { xs: 2.5, md: 3.5 },
        height: { lg: "100%" },
        minHeight: 0,
        overflowY: { lg: "auto" },
        animation: "focusFade 0.25s ease",
        "@keyframes focusFade": {
          from: { opacity: 0, transform: "translateY(4px)" },
          to: { opacity: 1, transform: "translateY(0)" },
        },
      }}
    >
      <Chip
        label="Draft"
        size="small"
        color="warning"
        variant="outlined"
        sx={{ fontWeight: 700, fontSize: "0.7rem", mb: 1 }}
      />

      <Typography
        variant="h6"
        sx={{
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
          fontSize: "0.95rem",
          lineHeight: 1.5,
          mb: 1.5,
          wordBreak: "break-word",
          maxHeight: 120,
          overflowY: "auto",
          color: "warning.main",
        }}
      >
        {draftText}
      </Typography>

      <ToggleButtonGroup
        value={actionType}
        exclusive
        size="small"
        onChange={(_, v) => { if (v) setActionType(v as JunkPatternActionType); }}
        sx={{ mb: 2 }}
      >
        <ToggleButton value="literal_remove" sx={{ textTransform: "none", fontSize: "0.75rem", px: 1.5 }}>
          <HighlightAltOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
          Literal remove
        </ToggleButton>
        <ToggleButton value="cut_from_marker" sx={{ textTransform: "none", fontSize: "0.75rem", px: 1.5 }}>
          <ContentCutOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
          Cut from marker
        </ToggleButton>
      </ToggleButtonGroup>

      {/* Impact banner */}
      <Box
        sx={{
          bgcolor: alpha(theme.palette.warning.main, isDark ? 0.1 : 0.06),
          borderLeft: `4px solid ${theme.palette.warning.main}`,
          borderRadius: 1.5,
          px: 2.5,
          py: 2,
          mb: 3,
        }}
      >
        <Typography
          variant="h3"
          sx={{
            fontWeight: 800,
            fontVariantNumeric: "tabular-nums",
            color: "warning.main",
            lineHeight: 1,
            animation: previewTotal !== null ? "scaleIn 0.4s cubic-bezier(0.16, 1, 0.3, 1)" : "none",
            "@keyframes scaleIn": {
              from: { opacity: 0, transform: "scale(0.96)" },
              to: { opacity: 1, transform: "scale(1)" },
            },
          }}
        >
          {previewTotal !== null ? previewTotal.toLocaleString() : "..."}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          articles contain this pattern
        </Typography>
      </Box>

      {/* Save button */}
      <Button
        variant="contained"
        size="large"
        fullWidth
        startIcon={saving ? <CircularProgress size={18} color="inherit" /> : <SaveOutlinedIcon />}
        disabled={saving || previewTotal === 0 || previewTotal === null}
        onClick={handleSave}
        sx={{ textTransform: "none", fontWeight: 700, mb: 3, py: 1.25 }}
      >
        {previewTotal !== null
          ? `Save Pattern (affects ${previewTotal.toLocaleString()} articles)`
          : "Loading preview..."}
      </Button>

      {/* Preview list */}
      <SectionLabel icon={<AutoFixHighOutlinedIcon sx={{ fontSize: 14 }} />}>
        Matching articles
      </SectionLabel>
      <Box sx={{ mt: 1.25 }}>
        <PatternPreviewList
          patternId={null}
          draftText={draftText}
          onTotalChange={handleTotalChange}
        />
      </Box>
    </Paper>
  );
}

// ── Pattern detail (right panel, saved-detail state) ────────────────────

function PatternDetail({
  className,
  pattern,
  isAnyJobRunning,
  onApply,
  onDelete,
  onPreviewTotalChange,
  onPatternUpdated,
}: {
  className?: string;
  pattern: JunkPattern;
  isAnyJobRunning: boolean;
  onApply: () => void;
  onDelete: () => void;
  onPreviewTotalChange: (total: number) => void;
  onPatternUpdated: (p: JunkPattern) => void;
}) {
  const theme = useTheme();
  const [previewTotal, setPreviewTotal] = useState(0);
  const [savingAction, setSavingAction] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const handleTotalChange = useCallback((total: number) => {
    setPreviewTotal(total);
    onPreviewTotalChange(total);
  }, [onPreviewTotalChange]);

  const handleActionChange = async (next: JunkPatternActionType) => {
    if (next === pattern.action_type) return;
    setSavingAction(true);
    setActionError(null);
    try {
      const updated = await updateJunkPattern(pattern.id, { action_type: next });
      onPatternUpdated(updated);
    } catch (e: unknown) {
      setActionError(e instanceof Error ? e.message : "Failed to update");
    } finally {
      setSavingAction(false);
    }
  };

  const hasApplied = pattern.last_applied_at !== null;

  return (
    <Paper
      key={pattern.id}
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        p: { xs: 2.5, md: 3.5 },
        height: { lg: "100%" },
        minHeight: 0,
        overflowY: { lg: "auto" },
        animation: "focusFade 0.25s ease",
        "@keyframes focusFade": {
          from: { opacity: 0, transform: "translateY(4px)" },
          to: { opacity: 1, transform: "translateY(0)" },
        },
      }}
    >
      {/* Status chip */}
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
        {hasApplied ? (
          <StatusChip label="Applied" color={theme.palette.success.main} isDark={theme.palette.mode === "dark"} />
        ) : (
          <StatusChip label="Pending" color={theme.palette.warning.main} isDark={theme.palette.mode === "dark"} />
        )}
        <Chip
          icon={
            pattern.action_type === "cut_from_marker" ? (
              <ContentCutOutlinedIcon sx={{ fontSize: 14 }} />
            ) : (
              <HighlightAltOutlinedIcon sx={{ fontSize: 14 }} />
            )
          }
          label={actionLabel(pattern.action_type)}
          size="small"
          variant="outlined"
          sx={{ fontSize: "0.7rem", fontWeight: 600 }}
        />
      </Stack>

      {/* Action-type toggle (edit) */}
      <Box sx={{ mb: 2 }}>
        <ToggleButtonGroup
          exclusive
          size="small"
          value={pattern.action_type}
          onChange={(_, v) => v && handleActionChange(v as JunkPatternActionType)}
          disabled={savingAction || isAnyJobRunning}
        >
          <ToggleButton value="literal_remove" sx={{ textTransform: "none", fontSize: "0.75rem", px: 1.5 }}>
            <HighlightAltOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
            Literal remove
          </ToggleButton>
          <ToggleButton value="cut_from_marker" sx={{ textTransform: "none", fontSize: "0.75rem", px: 1.5 }}>
            <ContentCutOutlinedIcon sx={{ fontSize: 14, mr: 0.5 }} />
            Cut from marker
          </ToggleButton>
        </ToggleButtonGroup>
        {actionError && (
          <Typography variant="caption" color="error.main" sx={{ display: "block", mt: 0.5 }}>
            {actionError}
          </Typography>
        )}
      </Box>

      {/* Pattern text */}
      <Typography
        variant="h6"
        sx={{
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
          fontSize: "0.95rem",
          lineHeight: 1.5,
          mb: 0.5,
          wordBreak: "break-word",
          maxHeight: 120,
          overflowY: "auto",
        }}
      >
        {pattern.pattern}
      </Typography>
      {pattern.description && (
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {pattern.description}
        </Typography>
      )}

      {/* Stats */}
      <Stack direction="row" spacing={3} sx={{ mt: 2, mb: 3 }}>
        <StatBlock
          label="Articles Cleaned"
          value={pattern.articles_cleaned.toLocaleString()}
          accent={pattern.articles_cleaned > 0 ? theme.palette.primary.main : undefined}
        />
        <StatBlock
          label="Current Matches"
          value={previewTotal.toLocaleString()}
          accent={previewTotal > 0 ? theme.palette.warning.main : undefined}
        />
        <StatBlock
          label="Last Applied"
          value={pattern.last_applied_at ? formatRelativeDate(pattern.last_applied_at) : "Never"}
          muted={!pattern.last_applied_at}
        />
      </Stack>

      {/* Actions */}
      <Stack
        direction={{ xs: "column", sm: "row" }}
        spacing={1.25}
        sx={{
          pt: 2.5,
          pb: 3,
          borderTop: `1px solid ${theme.palette.divider}`,
          borderBottom: `1px solid ${theme.palette.divider}`,
          mb: 3,
        }}
      >
        <Tooltip title={isAnyJobRunning ? "A reprocessing job is already running" : ""}>
          <span style={{ flex: 1 }}>
            <Button
              variant="outlined"
              size="large"
              fullWidth
              startIcon={<PlayArrowIcon />}
              onClick={onApply}
              disabled={isAnyJobRunning}
              sx={{ textTransform: "none", fontWeight: 700, py: 1.25 }}
            >
              {isAnyJobRunning ? "Job Running..." : <>Apply to All Articles <KeyHint label="A" /></>}
            </Button>
          </span>
        </Tooltip>
        <Button
          variant="outlined"
          color="error"
          size="large"
          startIcon={<DeleteOutlineIcon />}
          onClick={onDelete}
          sx={{ textTransform: "none", fontWeight: 700, py: 1.25, flex: 1 }}
        >
          Delete Pattern <KeyHint label="D" />
        </Button>
      </Stack>

      {/* Preview */}
      <SectionLabel icon={<AutoFixHighOutlinedIcon sx={{ fontSize: 14 }} />}>
        Articles still containing this pattern
      </SectionLabel>
      <Box sx={{ mt: 1.25 }}>
        <PatternPreviewList
          patternId={pattern.id}
          draftText={null}
          actionType={pattern.action_type}
          onTotalChange={handleTotalChange}
        />
      </Box>
    </Paper>
  );
}

// ── Completion summary (right panel, complete state) ────────────────────

// ── Elapsed time hook ──────────────────────────────────────────────────

function useElapsed(startedAt: number) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    setElapsed(Math.floor((Date.now() - startedAt) / 1000));
    const id = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => clearInterval(id);
  }, [startedAt]);
  return elapsed;
}

function formatElapsed(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  if (m === 0) return `${s}s`;
  return `${m}m ${s}s`;
}

// ── Processing panel (right panel, processing state) ──────────────────

const PIPELINE_PHASES = ["scanning", "cleaning", "ner", "finalizing"] as const;

function getStepLabel(step: string, mode: "apply" | "restore"): string {
  if (step === "scanning") return "Scanning";
  if (step === "cleaning") return mode === "restore" ? "Restoring" : "Cleaning";
  if (step === "ner") return "Re-running NER";
  if (step === "finalizing") return "Finalizing";
  return step;
}

function ProcessingPanel({
  className,
  patternText,
  processed,
  total,
  mode,
  phase,
  startedAt,
}: {
  className?: string;
  patternText: string;
  processed: number;
  total: number;
  mode: "apply" | "restore";
  phase: "scanning" | "cleaning" | "ner" | "finalizing";
  startedAt: number;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const elapsed = useElapsed(startedAt);
  const pct = total > 0 ? Math.min(100, (processed / total) * 100) : 0;
  const activeIndex = PIPELINE_PHASES.indexOf(phase as typeof PIPELINE_PHASES[number]);
  const showProgress = phase === "cleaning" || phase === "ner";

  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        p: { xs: 2.5, md: 3.5 },
        height: { lg: "100%" },
        minHeight: 0,
        overflowY: { lg: "auto" },
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        animation: "focusFade 0.25s ease",
        "@keyframes focusFade": {
          from: { opacity: 0, transform: "translateY(4px)" },
          to: { opacity: 1, transform: "translateY(0)" },
        },
      }}
    >
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 2 }}>
        <Chip
          icon={<CircularProgress size={12} thickness={6} />}
          label="Processing"
          size="small"
          color="warning"
          variant="outlined"
          sx={{ fontWeight: 700, fontSize: "0.7rem" }}
        />
        <Chip
          label={formatElapsed(elapsed)}
          size="small"
          variant="outlined"
          sx={{
            fontWeight: 700,
            fontSize: "0.7rem",
            fontVariantNumeric: "tabular-nums",
            borderColor: alpha(theme.palette.text.secondary, 0.3),
          }}
        />
      </Stack>

      <Typography
        variant="h5"
        sx={{
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
          fontSize: "1.25rem",
          mb: 3,
          wordBreak: "break-all",
          textAlign: "center",
        }}
      >
        {patternText}
      </Typography>

      {/* Horizontal pipeline stepper */}
      <Box sx={{ width: "100%", maxWidth: 560, mb: 3 }}>
        <Stepper activeStep={activeIndex} alternativeLabel>
          {PIPELINE_PHASES.map((step) => (
            <Step key={step}>
              <StepLabel
                sx={{
                  "& .MuiStepLabel-label": { fontSize: "0.72rem", fontWeight: 600 },
                  "& .MuiStepIcon-root.Mui-active": {
                    color: mode === "restore" ? "error.main" : "primary.main",
                  },
                  "& .MuiStepIcon-root.Mui-completed": {
                    color: mode === "restore" ? "error.main" : "primary.main",
                  },
                }}
              >
                {getStepLabel(step, mode)}
              </StepLabel>
            </Step>
          ))}
        </Stepper>
      </Box>

      {/* Per-step progress — only shown for cleaning and ner phases */}
      {showProgress && (
        <>
          <Typography
            variant="caption"
            sx={{
              textTransform: "uppercase",
              letterSpacing: "0.08em",
              fontWeight: 700,
              color: "text.secondary",
              mb: 1,
            }}
          >
            {getStepLabel(phase, mode)}
          </Typography>

          <Box sx={{ width: "100%", maxWidth: 400, mb: 1 }}>
            <LinearProgress
              variant={total > 0 ? "determinate" : "indeterminate"}
              value={pct}
              color={mode === "restore" ? "error" : "primary"}
              sx={{ borderRadius: 1, height: 8 }}
            />
          </Box>

          <Stack direction="row" spacing={1} alignItems="baseline" sx={{ mb: 1 }}>
            <Typography
              variant="h4"
              sx={{
                fontWeight: 800,
                fontVariantNumeric: "tabular-nums",
                color: mode === "restore" ? "error.main" : "primary.main",
              }}
            >
              {Math.round(pct)}%
            </Typography>
          </Stack>
          <Typography variant="body2" color="text.secondary" textAlign="center" sx={{ fontVariantNumeric: "tabular-nums" }}>
            {processed.toLocaleString()} / {total.toLocaleString()} articles
          </Typography>
        </>
      )}

      {/* Indeterminate indicator for scanning / finalizing */}
      {!showProgress && (
        <Box sx={{ width: "100%", maxWidth: 400, mb: 1 }}>
          <LinearProgress
            variant="indeterminate"
            color={mode === "restore" ? "error" : "primary"}
            sx={{ borderRadius: 1, height: 8 }}
          />
        </Box>
      )}

      {/* Warning that other jobs are blocked */}
      <Box
        sx={{
          mt: 3,
          px: 2,
          py: 1.5,
          borderRadius: 1.5,
          bgcolor: alpha(theme.palette.warning.main, isDark ? 0.1 : 0.06),
          border: `1px solid ${alpha(theme.palette.warning.main, 0.3)}`,
          maxWidth: 400,
          width: "100%",
        }}
      >
        <Typography variant="caption" color="warning.main" sx={{ fontWeight: 600 }}>
          Other apply/restore jobs are blocked until this one finishes.
        </Typography>
      </Box>
    </Paper>
  );
}

// ── Completion summary (right panel, complete state) ────────────────────

const COMPLETION_DISMISS_MS = 8000;

function CompletionSummary({
  className,
  changed,
  total,
  mode,
  onDismiss,
  onUndo,
}: {
  className?: string;
  changed: number;
  total: number;
  mode: "apply" | "restore";
  onDismiss: () => void;
  onUndo: (() => void) | null;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [kept, setKept] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const startRef = useRef(Date.now());

  useEffect(() => {
    if (kept) return;
    startRef.current = Date.now();
    setElapsed(0);

    const tick = setInterval(() => {
      const ms = Date.now() - startRef.current;
      setElapsed(ms);
      if (ms >= COMPLETION_DISMISS_MS) {
        clearInterval(tick);
        onDismiss();
      }
    }, 50);

    return () => clearInterval(tick);
  }, [kept, onDismiss]);

  const progress = Math.min(100, (elapsed / COMPLETION_DISMISS_MS) * 100);

  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        height: { lg: "100%" },
        minHeight: { xs: 320, lg: 0 },
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        px: 3,
        position: "relative",
        animation: "focusFade 0.25s ease",
        "@keyframes focusFade": {
          from: { opacity: 0, transform: "translateY(4px)" },
          to: { opacity: 1, transform: "translateY(0)" },
        },
      }}
    >
      {/* Countdown bar at the top */}
      {!kept && (
        <LinearProgress
          variant="determinate"
          value={100 - progress}
          sx={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: 3,
            borderRadius: 0,
            bgcolor: alpha(theme.palette.success.main, 0.12),
            "& .MuiLinearProgress-bar": { bgcolor: "success.main" },
          }}
        />
      )}

      <Box
        sx={{
          width: 72,
          height: 72,
          borderRadius: "50%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          bgcolor: alpha(theme.palette.success.main, isDark ? 0.14 : 0.09),
          color: "success.main",
          mb: 2.5,
          animation: "scaleIn 0.4s cubic-bezier(0.16, 1, 0.3, 1)",
          "@keyframes scaleIn": {
            from: { opacity: 0, transform: "scale(0.96)" },
            to: { opacity: 1, transform: "scale(1)" },
          },
        }}
      >
        <CheckCircleOutlineIcon sx={{ fontSize: 36 }} />
      </Box>
      <Typography variant="h5" fontWeight={700} textAlign="center">
        {mode === "restore" ? "Restored" : "Cleaned"} {changed.toLocaleString()} articles
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 3 }}>
        out of {total.toLocaleString()} scanned
      </Typography>
      <Stack direction="row" spacing={1}>
        {onUndo && (
          <Button
            variant="outlined"
            color="warning"
            size="small"
            onClick={() => { setKept(true); onUndo(); }}
            sx={{ textTransform: "none", fontWeight: 600 }}
          >
            Undo (Restore)
          </Button>
        )}
        <Button
          variant="text"
          size="small"
          onClick={onDismiss}
          sx={{ textTransform: "none", fontWeight: 600 }}
        >
          Continue
        </Button>
        {!kept && (
          <Button
            variant="text"
            size="small"
            color="inherit"
            onClick={() => setKept(true)}
            sx={{ textTransform: "none", fontWeight: 500, color: "text.secondary" }}
          >
            Keep open
          </Button>
        )}
      </Stack>
    </Paper>
  );
}

// ── Preview article list ────────────────────────────────────────────────

function PatternPreviewList({
  patternId,
  draftText,
  actionType = "literal_remove",
  onTotalChange,
}: {
  patternId: number | null;
  draftText: string | null;
  actionType?: JunkPatternActionType;
  onTotalChange?: (total: number) => void;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [items, setItems] = useState<JunkPatternPreviewItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Debounce draftText for live preview
  const [debouncedDraft, setDebouncedDraft] = useState(draftText);
  useEffect(() => {
    if (draftText === null) {
      setDebouncedDraft(null);
      return;
    }
    const t = setTimeout(() => setDebouncedDraft(draftText), 350);
    return () => clearTimeout(t);
  }, [draftText]);

  // Reset page when source changes
  useEffect(() => {
    setPage(0);
  }, [patternId, debouncedDraft, actionType]);

  useEffect(() => {
    const key = patternId ?? debouncedDraft;
    if (key === null) return;

    let cancelled = false;
    setLoading(true);
    setError(null);

    const fetch =
      patternId !== null
        ? previewJunkPattern(patternId, page * PREVIEW_PAGE_SIZE, PREVIEW_PAGE_SIZE)
        : previewJunkPatternByText(debouncedDraft!, page * PREVIEW_PAGE_SIZE, PREVIEW_PAGE_SIZE, actionType);

    fetch
      .then((res) => {
        if (cancelled) return;
        setItems(res.items);
        setTotal(res.total);
        onTotalChange?.(res.total);
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Failed to load preview");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [patternId, debouncedDraft, page, actionType, onTotalChange]);

  const pageCount = Math.max(1, Math.ceil(total / PREVIEW_PAGE_SIZE));
  const showingFrom = total === 0 ? 0 : page * PREVIEW_PAGE_SIZE + 1;
  const showingTo = Math.min(total, (page + 1) * PREVIEW_PAGE_SIZE);

  return (
    <Box
      sx={{
        borderRadius: 1.5,
        border: `1px solid ${theme.palette.divider}`,
        overflow: "hidden",
      }}
    >
      {loading && items.length === 0 && (
        <Stack alignItems="center" sx={{ py: 4 }}>
          <CircularProgress size={20} />
        </Stack>
      )}

      {!loading && !error && items.length === 0 && (
        <Typography variant="body2" color="text.secondary" sx={{ p: 2, textAlign: "center" }}>
          No articles currently contain this pattern.
        </Typography>
      )}

      {error && (
        <Typography variant="body2" color="error.main" sx={{ p: 2 }}>
          {error}
        </Typography>
      )}

      {items.map((a, i) => (
        <Box
          key={a.id}
          component="a"
          href={a.url}
          target="_blank"
          rel="noopener noreferrer"
          sx={{
            display: "block",
            textDecoration: "none",
            color: "inherit",
            px: 2,
            py: 1.5,
            borderBottom: i < items.length - 1 ? `1px solid ${theme.palette.divider}` : "none",
            transition: "background-color 0.15s ease",
            "&:hover": {
              bgcolor: alpha(theme.palette.primary.main, isDark ? 0.1 : 0.05),
              "& .article-title": { color: "primary.main" },
              "& .article-open": { opacity: 1 },
            },
          }}
        >
          <Stack direction="row" spacing={1} alignItems="flex-start">
            <Typography
              variant="body2"
              className="article-title"
              sx={{ fontWeight: 600, lineHeight: 1.4, flex: 1, minWidth: 0, transition: "color 0.15s ease" }}
            >
              {a.title}
            </Typography>
            <OpenInNewIcon
              className="article-open"
              sx={{ fontSize: 14, color: "text.disabled", opacity: 0, transition: "opacity 0.15s ease", mt: 0.25, flexShrink: 0 }}
            />
          </Stack>
          <Stack
            direction="row"
            spacing={1}
            alignItems="center"
            sx={{ mt: 0.25, mb: 0.75, color: "text.secondary" }}
          >
            {a.portal_name && (
              <Typography variant="caption" sx={{ fontWeight: 600 }}>
                {a.portal_name}
              </Typography>
            )}
            {a.portal_name && a.published && <Dot />}
            {a.published && (
              <Typography variant="caption">{formatArticleDate(a.published)}</Typography>
            )}
          </Stack>
          <SnippetText snippet={a.snippet} />
        </Box>
      ))}

      {pageCount > 1 && (
        <Stack
          direction="row"
          alignItems="center"
          justifyContent="space-between"
          sx={{
            px: 1.5,
            py: 0.75,
            borderTop: `1px solid ${theme.palette.divider}`,
            bgcolor: alpha(theme.palette.action.hover, 0.4),
          }}
        >
          <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: "tabular-nums" }}>
            {showingFrom}–{showingTo} of {total.toLocaleString()}
          </Typography>
          <Stack direction="row" spacing={0.5}>
            <IconButton
              size="small"
              disabled={page === 0 || loading}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
            >
              <ChevronLeftIcon fontSize="small" />
            </IconButton>
            <IconButton
              size="small"
              disabled={page >= pageCount - 1 || loading}
              onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
            >
              <ChevronRightIcon fontSize="small" />
            </IconButton>
          </Stack>
        </Stack>
      )}
    </Box>
  );
}

// ── Utility components ──────────────────────────────────────────────────

function StatBlock({ label, value, muted, accent }: { label: string; value: string; muted?: boolean; accent?: string }) {
  return (
    <Box>
      <Typography
        variant="caption"
        sx={{
          textTransform: "uppercase",
          letterSpacing: "0.1em",
          fontSize: "0.65rem",
          fontWeight: 700,
          color: "text.secondary",
          display: "block",
        }}
      >
        {label}
      </Typography>
      <Typography
        variant="h6"
        sx={{
          fontWeight: 700,
          fontVariantNumeric: "tabular-nums",
          color: accent ?? (muted ? "text.secondary" : "text.primary"),
          mt: 0.25,
        }}
      >
        {value}
      </Typography>
    </Box>
  );
}

function SectionLabel({
  icon,
  children,
  sx: sxProp,
}: {
  icon: React.ReactNode;
  children: React.ReactNode;
  sx?: object;
}) {
  return (
    <Stack direction="row" spacing={0.75} alignItems="center" sx={{ color: "text.secondary", ...sxProp }}>
      {icon}
      <Typography
        variant="caption"
        sx={{
          textTransform: "uppercase",
          letterSpacing: "0.1em",
          fontSize: "0.65rem",
          fontWeight: 700,
        }}
      >
        {children}
      </Typography>
    </Stack>
  );
}

function KeyHint({ label }: { label: string }) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  return (
    <Box
      component="span"
      sx={{
        ml: 0.75,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        minWidth: 18,
        height: 18,
        px: 0.5,
        borderRadius: 0.5,
        fontSize: 10,
        fontWeight: 700,
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
        bgcolor: alpha(theme.palette.text.primary, isDark ? 0.12 : 0.08),
        color: "text.secondary",
      }}
    >
      {label}
    </Box>
  );
}

function Dot() {
  return <Box sx={{ width: 3, height: 3, borderRadius: "50%", bgcolor: "text.disabled" }} />;
}

// ── Date helpers ────────────────────────────────────────────────────────

function formatRelativeDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const diff = Date.now() - d.getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 30) return `${days}d ago`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function formatArticleDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
