import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  IconButton,
  InputAdornment,
  MenuItem,
  Pagination,
  Paper,
  Popover,
  Select,
  Snackbar,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
  alpha,
  useTheme,
} from "@mui/material";
import SearchIcon from "@mui/icons-material/Search";
import ClearIcon from "@mui/icons-material/Clear";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import EditOutlinedIcon from "@mui/icons-material/EditOutlined";
import MergeTypeIcon from "@mui/icons-material/MergeType";
import RestoreIcon from "@mui/icons-material/Restore";
import RefreshIcon from "@mui/icons-material/Refresh";
import InboxOutlinedIcon from "@mui/icons-material/InboxOutlined";
import BoltOutlinedIcon from "@mui/icons-material/BoltOutlined";
import ArticleOutlinedIcon from "@mui/icons-material/ArticleOutlined";
import ChevronLeftIcon from "@mui/icons-material/ChevronLeft";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import TuneOutlinedIcon from "@mui/icons-material/TuneOutlined";
import ArrowDownwardIcon from "@mui/icons-material/ArrowDownward";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import {
  EntityTerm,
  TermAction,
  TermArticle,
  TermSearchResult,
  getCuratedTerms,
  getErrorMessage,
  getSettings,
  getTermArticles,
  getUncuratedTerms,
  patchTerm,
  searchTerms,
} from "../api/client";

const MIN_ARTICLES_FLOOR = 1;
const MIN_ARTICLES_CEILING = 10;
const MIN_ARTICLES_DEFAULT = 2;

type Mode = "uncurated" | "curated";
type SortMode = "mentions" | "suspicion" | "articles";
type SortDir = "asc" | "desc";

const SORT_LABELS: Record<SortMode, string> = {
  suspicion: "Suspicion",
  mentions: "Mentions",
  articles: "Articles",
};


const ENTITY_TYPES = ["PER", "ORG", "LOC"] as const;
const PAGE_SIZE = 50;
const TOTAL_FLAGS = 7;

function entityTypePalette(t: string): "primary" | "secondary" | "success" | "info" {
  if (t === "PER") return "primary";
  if (t === "ORG") return "secondary";
  if (t === "LOC") return "success";
  return "info";
}

const FLAG_META: Record<string, { label: string; hint: string }> = {
  many_tokens: {
    label: "Phrase fragment",
    hint: "5+ tokens — usually a headline or clause fragment, not an entity",
  },
  stopword_inside: {
    label: "Stopword inside",
    hint: "Contains a Croatian stopword (sa/na/od/za/…) between words",
  },
  has_punct: {
    label: "Punctuation",
    hint: "Contains punctuation characters rarely found in proper nouns",
  },
  has_digit: {
    label: "Digit",
    hint: "Contains a digit — often a score, year or product code",
  },
  single_token_per: {
    label: "Single-token person",
    hint: "One-word person. Likely a surname alias (merge) or a demonym (block)",
  },
  lowercase_start: {
    label: "Lowercase start",
    hint: "Starts with a lowercase letter — unlikely to be a proper noun",
  },
  short: {
    label: "Too short",
    hint: "Shorter than 3 characters",
  },
};

const FLAG_ORDER = [
  "many_tokens",
  "stopword_inside",
  "has_punct",
  "has_digit",
  "single_token_per",
  "lowercase_start",
  "short",
];

export default function EntityCuration() {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";

  const [mode, setMode] = useState<Mode>("uncurated");
  const [entityType, setEntityType] = useState<string>("");
  const [sort, setSort] = useState<SortMode>("suspicion");
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [suspiciousOnly, setSuspiciousOnly] = useState(false);
  const [curatedSort, setCuratedSort] = useState<"curated_at" | "mentions" | "articles">("curated_at");
  const [searchInput, setSearchInput] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  // Two distinct numbers: the global setting (read-only here, edited in
  // Settings) and the local preview the operator can dial up or down without
  // changing what the rest of the app sees.
  const [globalMinArticles, setGlobalMinArticles] = useState<number | null>(null);
  const [minArticles, setMinArticlesState] = useState<number>(MIN_ARTICLES_DEFAULT);
  const [page, setPage] = useState(0);

  useEffect(() => {
    let cancelled = false;
    getSettings()
      .then((s) => {
        if (cancelled) return;
        const v = Number(s.entity_min_articles);
        if (Number.isFinite(v)) {
          const clamped = Math.max(
            MIN_ARTICLES_FLOOR,
            Math.min(MIN_ARTICLES_CEILING, v),
          );
          setGlobalMinArticles(clamped);
          setMinArticlesState(clamped);
        }
      })
      .catch(() => {
        /* fall back to default */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const handle = setTimeout(() => {
      setSearch(searchInput.trim());
      setPage(0);
    }, 300);
    return () => clearTimeout(handle);
  }, [searchInput]);

  const [rows, setRows] = useState<EntityTerm[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const [mergeTarget, setMergeTarget] = useState<EntityTerm | null>(null);
  const [retypeTarget, setRetypeTarget] = useState<EntityTerm | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = {
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
        entity_type: entityType || undefined,
        search: search || undefined,
      };
      const res =
        mode === "uncurated"
          ? await getUncuratedTerms({
              ...params,
              min_mentions: 1,
              min_articles: minArticles,
              sort,
              direction: sortDir,
              suspicious_only: suspiciousOnly || undefined,
            })
          : await getCuratedTerms({ ...params, sort: curatedSort });
      setRows(res.items);
      setTotal(res.total);
      setSelectedId(res.items[0]?.id ?? null);
    } catch (e: unknown) {
      setError(getErrorMessage(e, "Failed to load terms"));
    } finally {
      setLoading(false);
    }
  }, [mode, entityType, page, sort, sortDir, suspiciousOnly, curatedSort, search, minArticles]);

  useEffect(() => {
    load();
  }, [load]);

  // Local filter only — does NOT persist the global setting. The global
  // threshold lives in Settings; here it's just a per-session lens that can
  // also dip below the global value to inspect noise.
  const setMinArticles = useCallback((next: number) => {
    const clamped = Math.max(
      MIN_ARTICLES_FLOOR,
      Math.min(MIN_ARTICLES_CEILING, next),
    );
    setMinArticlesState(clamped);
    setPage(0);
  }, []);

  const selected = useMemo(
    () => rows.find((r) => r.id === selectedId) ?? null,
    [rows, selectedId],
  );

  // ── Optimistic action queue ────────────────────────────────────
  // Pending actions are applied to the UI immediately (row disappears,
  // selection advances) and then drained serially against the API so the
  // operator can keep firing B/R/M without waiting for the network.
  type PendingAction = {
    term: EntityTerm;
    action: TermAction;
    extra: { target_type?: string; target_term_id?: number };
  };
  const pendingRef = useRef<PendingAction[]>([]);
  const processingRef = useRef(false);
  const [pendingCount, setPendingCount] = useState(0);

  const processQueue = useCallback(async () => {
    if (processingRef.current) return;
    processingRef.current = true;
    while (pendingRef.current.length > 0) {
      const job = pendingRef.current[0];
      try {
        const result = await patchTerm(job.term.id, { action: job.action, ...job.extra });
        // The backend silently turns a retype into a merge when a typed
        // twin already exists. Surface that to the operator instead of
        // letting the row vanish under the generic "Retyped" toast.
        if (result.applied !== result.requested) {
          const target = result.canonical_text
            ? `existing “${result.canonical_text}”${result.canonical_type ? ` (${result.canonical_type})` : ""}`
            : "an existing term";
          setToast(
            `Retyped — merged “${job.term.entity_text}” into ${target}`,
          );
        }
      } catch (e: unknown) {
        const msg = getErrorMessage(e, "Action failed");
        setError(
          `Failed to ${job.action} “${job.term.entity_text}”: ${msg}`,
        );
      }
      pendingRef.current.shift();
      setPendingCount(pendingRef.current.length);
    }
    processingRef.current = false;
  }, []);

  const enqueueAction = useCallback(
    (
      term: EntityTerm,
      action: TermAction,
      extra: { target_type?: string; target_term_id?: number } = {},
    ) => {
      // Optimistic UI: remove the row and advance selection in one pass so
      // the next render is consistent even under fast repeated presses.
      setRows((prev) => {
        const removedIdx = prev.findIndex((r) => r.id === term.id);
        if (removedIdx === -1) return prev;
        const next = prev[removedIdx + 1] ?? prev[removedIdx - 1] ?? null;
        setSelectedId(next ? next.id : null);
        return prev.filter((r) => r.id !== term.id);
      });
      setTotal((t) => Math.max(0, t - 1));
      setToast(`${actionLabel(action)}: ${term.entity_text}`);

      pendingRef.current.push({ term, action, extra });
      setPendingCount(pendingRef.current.length);
      processQueue();
    },
    [processQueue],
  );

  // Curated-tab undo still uses the await-then-reload path — it's a rare
  // action and the curated list needs a refresh to reflect the revert.
  const applyCuratedAction = useCallback(
    async (
      term: EntityTerm,
      action: TermAction,
      extra: { target_type?: string; target_term_id?: number } = {},
    ) => {
      try {
        const result = await patchTerm(term.id, { action, ...extra });
        if (result.applied !== result.requested && result.canonical_text) {
          setToast(
            `Retyped — merged “${term.entity_text}” into existing “${result.canonical_text}”${result.canonical_type ? ` (${result.canonical_type})` : ""}`,
          );
        } else {
          setToast(`${actionLabel(action)} applied to “${term.entity_text}”`);
        }
        load();
      } catch (e: unknown) {
        setError(getErrorMessage(e, "Action failed"));
      }
    },
    [load],
  );

  // Keyboard shortcuts — only active when no dialog is open and focus isn't in an input.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (mergeTarget || retypeTarget) return;
      const tag = (e.target as HTMLElement | null)?.tagName ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      if (!rows.length) return;
      const idx = rows.findIndex((r) => r.id === selectedId);
      const safeIdx = idx === -1 ? 0 : idx;

      if (e.key === "j" || e.key === "ArrowDown") {
        const next = rows[Math.min(rows.length - 1, safeIdx + 1)];
        if (next) setSelectedId(next.id);
        e.preventDefault();
        return;
      }
      if (e.key === "k" || e.key === "ArrowUp") {
        const prev = rows[Math.max(0, safeIdx - 1)];
        if (prev) setSelectedId(prev.id);
        e.preventDefault();
        return;
      }
      if (!selected) return;
      if (mode === "uncurated") {
        if (e.key === "b" || e.key === "B") {
          enqueueAction(selected, "block");
        } else if (e.key === "r" || e.key === "R") {
          setRetypeTarget(selected);
        } else if (e.key === "m" || e.key === "M") {
          setMergeTarget(selected);
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [rows, selectedId, selected, mode, mergeTarget, retypeTarget, enqueueAction]);

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <Box
      sx={{
        display: "flex",
        flexDirection: "column",
        // Mirror EntityGraph: AppBar 64px + Layout padding top+bottom 48px.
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
          <Typography variant="h4">Entity Curation</Typography>
          <Typography
            variant="body2"
            color="text.secondary"
            sx={{ mt: 0.5, maxWidth: 620 }}
          >
            {mode === "uncurated"
              ? "Review flagged terms one at a time. Use keyboard shortcuts for quick triage."
              : "Terms you've acted on. Open any entry to review or undo."}
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} alignItems="center">
          <ToggleButtonGroup
            value={mode}
            exclusive
            size="small"
            onChange={(_, v) => {
              if (v) {
                setMode(v);
                setPage(0);
                setSelectedId(null);
              }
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
            <ToggleButton value="uncurated">Pending</ToggleButton>
            <ToggleButton value="curated">Curated</ToggleButton>
          </ToggleButtonGroup>
          <Chip
            label={`${total.toLocaleString()} ${mode === "uncurated" ? "pending" : "curated"}`}
            variant="outlined"
            sx={{ fontWeight: 600 }}
          />
          {pendingCount > 0 && (
            <Chip
              icon={<CircularProgress size={12} thickness={6} />}
              label={`Syncing ${pendingCount}`}
              variant="outlined"
              sx={{
                fontWeight: 600,
                color: "primary.main",
                borderColor: alpha(theme.palette.primary.main, 0.4),
                "& .MuiChip-icon": {
                  ml: "8px",
                  color: "primary.main",
                },
              }}
            />
          )}
          <Tooltip title="Reload">
            <IconButton onClick={load} disabled={loading} size="small">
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
          gridTemplateColumns: { xs: "1fr", lg: "minmax(340px, 38%) 1fr" },
          gap: 2.5,
          flex: 1,
          minHeight: 0,
          // Grid items default to min-height:auto which would let children
          // push the row taller than the container. Force them to shrink.
          "& > *": { minHeight: 0 },
        }}
      >
        <QueueList
          className="animate-in stagger-2"
          mode={mode}
          rows={rows}
          loading={loading}
          page={page}
          pageCount={pageCount}
          onPageChange={setPage}
          selectedId={selectedId}
          onSelect={setSelectedId}
          searchInput={searchInput}
          onSearchInput={setSearchInput}
          entityType={entityType}
          onEntityTypeChange={(v) => {
            setEntityType(v);
            setPage(0);
          }}
          sort={sort}
          onSortChange={(v) => {
            setSort(v);
            setPage(0);
          }}
          sortDir={sortDir}
          onSortDirChange={(v) => {
            setSortDir(v);
            setPage(0);
          }}
          suspiciousOnly={suspiciousOnly}
          onSuspiciousOnlyChange={(v) => {
            setSuspiciousOnly(v);
            setPage(0);
          }}
          curatedSort={curatedSort}
          onCuratedSortChange={(v) => {
            setCuratedSort(v);
            setPage(0);
          }}
          minArticles={minArticles}
          globalMinArticles={globalMinArticles}
          onMinArticlesChange={setMinArticles}
        />

        <FocusCard
          className="animate-in stagger-3"
          mode={mode}
          term={selected}
          loading={loading}
          onBlock={(t) => enqueueAction(t, "block")}
          onOpenRetype={setRetypeTarget}
          onOpenMerge={setMergeTarget}
          onUndo={(t) => applyCuratedAction(t, t.blocked ? "unblock" : "unmerge")}
          onNext={() => {
            if (!rows.length) return;
            const idx = rows.findIndex((r) => r.id === selectedId);
            const next = rows[Math.min(rows.length - 1, (idx === -1 ? 0 : idx) + 1)];
            if (next) setSelectedId(next.id);
          }}
        />
      </Box>

      {mergeTarget && (
        <MergeDialog
          term={mergeTarget}
          onClose={() => setMergeTarget(null)}
          onSubmit={(target) => {
            // Curated tab needs an await-then-reload so the new alias
            // appears under its (potentially changed) canonical row;
            // optimistic remove would just drop the row visually.
            if (mode === "curated") {
              applyCuratedAction(mergeTarget, "merge", { target_term_id: target.id });
            } else {
              enqueueAction(mergeTarget, "merge", { target_term_id: target.id });
            }
            setMergeTarget(null);
          }}
        />
      )}

      {retypeTarget && (
        <RetypeDialog
          term={retypeTarget}
          onClose={() => setRetypeTarget(null)}
          onSubmit={(newType) => {
            if (mode === "curated") {
              applyCuratedAction(retypeTarget, "retype", { target_type: newType });
            } else {
              enqueueAction(retypeTarget, "retype", { target_type: newType });
            }
            setRetypeTarget(null);
          }}
        />
      )}

      <Snackbar
        open={!!toast}
        autoHideDuration={3000}
        onClose={() => setToast(null)}
        message={toast}
        anchorOrigin={{ vertical: "bottom", horizontal: "center" }}
      />
    </Box>
  );
}

function actionLabel(action: TermAction): string {
  switch (action) {
    case "block":
      return "Blocked";
    case "unblock":
      return "Unblocked";
    case "merge":
      return "Merged";
    case "unmerge":
      return "Unmerged";
    case "retype":
      return "Retyped";
  }
}

// ── Filter strip (compact, popover-based) ──────────────────────────────

interface FilterStripProps {
  mode: Mode;
  searchInput: string;
  onSearchInput: (v: string) => void;
  entityType: string;
  onEntityTypeChange: (v: string) => void;
  sort: SortMode;
  onSortChange: (v: SortMode) => void;
  sortDir: SortDir;
  onSortDirChange: (v: SortDir) => void;
  suspiciousOnly: boolean;
  onSuspiciousOnlyChange: (v: boolean) => void;
  curatedSort: "curated_at" | "mentions" | "articles";
  onCuratedSortChange: (v: "curated_at" | "mentions" | "articles") => void;
  minArticles: number;
  globalMinArticles: number | null;
  onMinArticlesChange: (v: number) => void;
}

function FilterStrip({
  mode,
  searchInput,
  onSearchInput,
  entityType,
  onEntityTypeChange,
  sort,
  onSortChange,
  sortDir,
  onSortDirChange,
  suspiciousOnly,
  onSuspiciousOnlyChange,
  curatedSort,
  onCuratedSortChange,
  minArticles,
  globalMinArticles,
  onMinArticlesChange,
}: FilterStripProps) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [anchorEl, setAnchorEl] = useState<HTMLElement | null>(null);
  const openFilters = (e: React.MouseEvent<HTMLElement>) =>
    setAnchorEl(e.currentTarget);
  const closeFilters = () => setAnchorEl(null);

  const thresholdDiffers =
    globalMinArticles !== null && minArticles !== globalMinArticles;
  const sortIsDefault =
    mode === "uncurated"
      ? sort === "suspicion" && sortDir === "desc"
      : curatedSort === "curated_at";
  const hasActiveFilters =
    !sortIsDefault ||
    thresholdDiffers ||
    (mode === "uncurated" && suspiciousOnly);

  const summaryParts: string[] = [];
  if (mode === "uncurated") {
    if (!sortIsDefault) {
      summaryParts.push(
        `${SORT_LABELS[sort]} ${sortDir === "asc" ? "↑" : "↓"}`,
      );
    }
    if (thresholdDiffers) summaryParts.push(`≥${minArticles} art`);
    if (suspiciousOnly) summaryParts.push("⚡ on");
  } else if (!sortIsDefault) {
    summaryParts.push(
      curatedSort === "mentions" ? "Mentions ↓" : "Articles ↓",
    );
  }

  return (
    <Box
      sx={{
        p: 2,
        borderBottom: `1px solid ${theme.palette.divider}`,
        display: "flex",
        flexDirection: "column",
        gap: 1.25,
      }}
    >
      <TextField
        size="small"
        placeholder="Search entity text…"
        value={searchInput}
        onChange={(e) => onSearchInput(e.target.value)}
        fullWidth
        slotProps={{
          input: {
            startAdornment: (
              <InputAdornment position="start">
                <SearchIcon fontSize="small" sx={{ color: "text.disabled" }} />
              </InputAdornment>
            ),
            endAdornment: searchInput ? (
              <InputAdornment position="end">
                <IconButton size="small" onClick={() => onSearchInput("")} edge="end">
                  <ClearIcon fontSize="small" />
                </IconButton>
              </InputAdornment>
            ) : null,
          },
        }}
      />

      <Stack
        direction="row"
        spacing={0.75}
        alignItems="center"
        flexWrap="wrap"
        useFlexGap
      >
        <TypeChip
          label="All"
          active={entityType === ""}
          onClick={() => onEntityTypeChange("")}
        />
        {ENTITY_TYPES.map((t) => (
          <TypeChip
            key={t}
            label={t}
            active={entityType === t}
            palette={entityTypePalette(t)}
            onClick={() => onEntityTypeChange(entityType === t ? "" : t)}
          />
        ))}
        <Box sx={{ flex: 1 }} />
        <Button
          size="small"
          variant="outlined"
          onClick={openFilters}
          startIcon={<TuneOutlinedIcon sx={{ fontSize: 16 }} />}
          sx={{
            textTransform: "none",
            fontWeight: 600,
            fontSize: "0.72rem",
            height: 26,
            px: 1.25,
            borderColor: hasActiveFilters
              ? theme.palette.primary.main
              : theme.palette.divider,
            color: hasActiveFilters ? "primary.main" : "text.secondary",
          }}
        >
          Filters
        </Button>
      </Stack>

      {summaryParts.length > 0 && (
        <Box
          component="button"
          onClick={openFilters}
          sx={{
            appearance: "none",
            background: "none",
            border: "none",
            p: 0,
            textAlign: "left",
            cursor: "pointer",
            color: "text.secondary",
            fontSize: "0.7rem",
            fontWeight: 600,
            "&:hover": { color: "primary.main" },
          }}
        >
          Active: {summaryParts.join(" · ")}
        </Box>
      )}

      <Popover
        open={Boolean(anchorEl)}
        anchorEl={anchorEl}
        onClose={closeFilters}
        anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
        transformOrigin={{ vertical: "top", horizontal: "right" }}
        slotProps={{
          paper: {
            sx: {
              mt: 0.5,
              p: 2,
              width: 280,
              display: "flex",
              flexDirection: "column",
              gap: 1.75,
              border: `1px solid ${theme.palette.divider}`,
            },
          },
        }}
      >
        {/* Sort */}
        <Box>
          <Typography
            variant="caption"
            sx={{
              fontWeight: 700,
              color: "text.secondary",
              textTransform: "uppercase",
              letterSpacing: "0.06em",
              fontSize: "0.65rem",
            }}
          >
            Sort by
          </Typography>
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 0.75 }}>
            {mode === "uncurated" ? (
              <FormControl size="small" sx={{ flex: 1 }}>
                <Select
                  value={sort}
                  onChange={(e) => onSortChange(e.target.value as SortMode)}
                  sx={{ fontSize: "0.8rem", fontWeight: 600 }}
                >
                  <MenuItem value="suspicion">Suspicion</MenuItem>
                  <MenuItem value="mentions">Mentions</MenuItem>
                  <MenuItem value="articles">Articles</MenuItem>
                </Select>
              </FormControl>
            ) : (
              <FormControl size="small" sx={{ flex: 1 }}>
                <Select
                  value={curatedSort}
                  onChange={(e) =>
                    onCuratedSortChange(
                      e.target.value as "curated_at" | "mentions" | "articles",
                    )
                  }
                  sx={{ fontSize: "0.8rem", fontWeight: 600 }}
                >
                  <MenuItem value="curated_at">Recently curated</MenuItem>
                  <MenuItem value="mentions">Mentions</MenuItem>
                  <MenuItem value="articles">Articles</MenuItem>
                </Select>
              </FormControl>
            )}
            {mode === "uncurated" && (
              <Tooltip
                title={sortDir === "desc" ? "Descending" : "Ascending"}
                arrow
              >
                <IconButton
                  size="small"
                  onClick={() =>
                    onSortDirChange(sortDir === "desc" ? "asc" : "desc")
                  }
                  sx={{
                    border: `1px solid ${theme.palette.divider}`,
                    borderRadius: 1.5,
                    width: 36,
                    height: 36,
                  }}
                >
                  {sortDir === "desc" ? (
                    <ArrowDownwardIcon sx={{ fontSize: 18 }} />
                  ) : (
                    <ArrowUpwardIcon sx={{ fontSize: 18 }} />
                  )}
                </IconButton>
              </Tooltip>
            )}
          </Stack>
        </Box>

        {mode === "uncurated" && (
          <>
            {/* Suspicious only */}
            <Box>
              <Typography
                variant="caption"
                sx={{
                  fontWeight: 700,
                  color: "text.secondary",
                  textTransform: "uppercase",
                  letterSpacing: "0.06em",
                  fontSize: "0.65rem",
                }}
              >
                Flags
              </Typography>
              <Box sx={{ mt: 0.75 }}>
                <Chip
                  label="Suspicious only"
                  size="small"
                  clickable
                  onClick={() => onSuspiciousOnlyChange(!suspiciousOnly)}
                  color={suspiciousOnly ? "warning" : "default"}
                  variant={suspiciousOnly ? "filled" : "outlined"}
                  icon={<BoltOutlinedIcon sx={{ fontSize: "14px !important" }} />}
                  sx={{ fontWeight: 600, fontSize: "0.72rem" }}
                />
              </Box>
            </Box>

            {/* Threshold */}
            <Box>
              <Box
                sx={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 1,
                }}
              >
                <Typography
                  variant="caption"
                  sx={{
                    fontWeight: 700,
                    color: "text.secondary",
                    textTransform: "uppercase",
                    letterSpacing: "0.06em",
                    fontSize: "0.65rem",
                  }}
                >
                  Entity threshold
                </Typography>
                <Stack direction="row" alignItems="center" spacing={0.5}>
                  <IconButton
                    size="small"
                    aria-label="Decrease threshold"
                    disabled={minArticles <= MIN_ARTICLES_FLOOR}
                    onClick={() => onMinArticlesChange(minArticles - 1)}
                    sx={{
                      border: `1px solid ${theme.palette.divider}`,
                      borderRadius: 1.5,
                      width: 24,
                      height: 24,
                    }}
                  >
                    <Typography sx={{ fontSize: 14, lineHeight: 1, fontWeight: 700 }}>
                      −
                    </Typography>
                  </IconButton>
                  <Box
                    sx={{
                      minWidth: 28,
                      textAlign: "center",
                      fontWeight: 700,
                      fontSize: "0.85rem",
                      color: thresholdDiffers ? "warning.main" : "primary.main",
                      fontVariantNumeric: "tabular-nums",
                    }}
                  >
                    {minArticles}
                  </Box>
                  <IconButton
                    size="small"
                    aria-label="Increase threshold"
                    disabled={minArticles >= MIN_ARTICLES_CEILING}
                    onClick={() => onMinArticlesChange(minArticles + 1)}
                    sx={{
                      border: `1px solid ${theme.palette.divider}`,
                      borderRadius: 1.5,
                      width: 24,
                      height: 24,
                    }}
                  >
                    <Typography sx={{ fontSize: 14, lineHeight: 1, fontWeight: 700 }}>
                      +
                    </Typography>
                  </IconButton>
                </Stack>
              </Box>
              <Typography
                variant="caption"
                sx={{
                  display: "block",
                  mt: 0.75,
                  color: "text.secondary",
                  fontSize: "0.7rem",
                  lineHeight: 1.4,
                }}
              >
                Terms with fewer than{" "}
                <Box component="span" sx={{ fontWeight: 700, color: "text.primary" }}>
                  {minArticles} article{minArticles !== 1 ? "s" : ""}
                </Box>{" "}
                are hidden here (preview only).
              </Typography>
              <Box
                sx={{
                  display: "flex",
                  alignItems: "center",
                  gap: 0.75,
                  mt: 0.75,
                }}
              >
                <Typography
                  variant="caption"
                  sx={{
                    fontSize: "0.68rem",
                    color: thresholdDiffers ? "warning.main" : "text.disabled",
                    fontWeight: 600,
                  }}
                >
                  Global ≥{globalMinArticles ?? "—"}
                </Typography>
                {thresholdDiffers && globalMinArticles !== null && (
                  <Button
                    size="small"
                    variant="text"
                    onClick={() => onMinArticlesChange(globalMinArticles)}
                    sx={{
                      textTransform: "none",
                      fontSize: "0.68rem",
                      fontWeight: 700,
                      minWidth: 0,
                      p: 0,
                      ml: "auto",
                    }}
                  >
                    Reset
                  </Button>
                )}
              </Box>
            </Box>
          </>
        )}

        {/* Only subtle dark-mode hint */}
        {isDark ? null : null}
      </Popover>
    </Box>
  );
}

// ── Queue list ──────────────────────────────────────────────────────────

interface QueueListProps {
  className?: string;
  mode: Mode;
  rows: EntityTerm[];
  loading: boolean;
  page: number;
  pageCount: number;
  onPageChange: (page: number) => void;
  selectedId: number | null;
  onSelect: (id: number) => void;
  searchInput: string;
  onSearchInput: (v: string) => void;
  entityType: string;
  onEntityTypeChange: (v: string) => void;
  sort: SortMode;
  onSortChange: (v: SortMode) => void;
  sortDir: SortDir;
  onSortDirChange: (v: SortDir) => void;
  suspiciousOnly: boolean;
  onSuspiciousOnlyChange: (v: boolean) => void;
  curatedSort: "curated_at" | "mentions" | "articles";
  onCuratedSortChange: (v: "curated_at" | "mentions" | "articles") => void;
  minArticles: number;
  globalMinArticles: number | null;
  onMinArticlesChange: (v: number) => void;
}

function QueueList({
  className,
  mode,
  rows,
  loading,
  page,
  pageCount,
  onPageChange,
  selectedId,
  onSelect,
  searchInput,
  onSearchInput,
  entityType,
  onEntityTypeChange,
  sort,
  onSortChange,
  sortDir,
  onSortDirChange,
  suspiciousOnly,
  onSuspiciousOnlyChange,
  curatedSort,
  onCuratedSortChange,
  minArticles,
  globalMinArticles,
  onMinArticlesChange,
}: QueueListProps) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const listRef = useRef<HTMLDivElement | null>(null);

  // Keep the selected row in view when keyboard navigation changes it.
  useEffect(() => {
    if (!listRef.current || selectedId == null) return;
    const el = listRef.current.querySelector<HTMLElement>(
      `[data-term-id="${selectedId}"]`,
    );
    if (el) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [selectedId]);

  return (
    <Paper
      className={className}
      elevation={0}
      sx={{
        border: `1px solid ${theme.palette.divider}`,
        display: "flex",
        flexDirection: "column",
        height: "100%",
        minHeight: 0,
        overflow: "hidden",
      }}
    >
      <FilterStrip
        mode={mode}
        searchInput={searchInput}
        onSearchInput={onSearchInput}
        entityType={entityType}
        onEntityTypeChange={onEntityTypeChange}
        sort={sort}
        onSortChange={onSortChange}
        sortDir={sortDir}
        onSortDirChange={onSortDirChange}
        suspiciousOnly={suspiciousOnly}
        onSuspiciousOnlyChange={onSuspiciousOnlyChange}
        curatedSort={curatedSort}
        onCuratedSortChange={onCuratedSortChange}
        minArticles={minArticles}
        globalMinArticles={globalMinArticles}
        onMinArticlesChange={onMinArticlesChange}
      />

      {/* Scrollable list */}
      <Box
        ref={listRef}
        sx={{
          flex: 1,
          overflowY: "auto",
          minHeight: 0,
        }}
      >
        {loading && rows.length === 0 && (
          <Stack alignItems="center" sx={{ py: 8 }}>
            <CircularProgress size={24} />
          </Stack>
        )}

        {!loading && rows.length === 0 && (
          <Stack alignItems="center" spacing={1} sx={{ py: 8, px: 3, textAlign: "center" }}>
            <Box
              sx={{
                width: 48,
                height: 48,
                borderRadius: "50%",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                bgcolor: alpha(theme.palette.success.main, isDark ? 0.12 : 0.08),
                color: "success.main",
              }}
            >
              <InboxOutlinedIcon />
            </Box>
            <Typography variant="body2" color="text.secondary" fontWeight={500}>
              {mode === "uncurated" ? "No terms to triage." : "No curated terms yet."}
            </Typography>
          </Stack>
        )}

        {rows.map((term, idx) => (
          <QueueRow
            key={term.id}
            term={term}
            mode={mode}
            selected={term.id === selectedId}
            onClick={() => onSelect(term.id)}
            stagger={Math.min(idx, 6)}
          />
        ))}
      </Box>

      {/* Pagination */}
      {pageCount > 1 && (
        <Box
          sx={{
            borderTop: `1px solid ${theme.palette.divider}`,
            p: 1,
            display: "flex",
            justifyContent: "center",
          }}
        >
          <Pagination
            size="small"
            count={pageCount}
            page={page + 1}
            onChange={(_, p) => onPageChange(p - 1)}
            siblingCount={0}
            boundaryCount={1}
          />
        </Box>
      )}
    </Paper>
  );
}

// ── Queue row ───────────────────────────────────────────────────────────

function QueueRow({
  term,
  mode,
  selected,
  onClick,
  stagger,
}: {
  term: EntityTerm;
  mode: Mode;
  selected: boolean;
  onClick: () => void;
  stagger: number;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const typeKey = entityTypePalette(term.entity_type);
  const typeColor = theme.palette[typeKey].main;
  const suspicion = term.suspicion_score ?? 0;

  return (
    <Box
      data-term-id={term.id}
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
        <Box
          component="span"
          sx={{
            display: "inline-flex",
            alignItems: "center",
            height: 20,
            px: 0.75,
            borderRadius: 0.75,
            fontSize: 9.5,
            fontWeight: 700,
            letterSpacing: "0.08em",
            bgcolor: alpha(typeColor, isDark ? 0.2 : 0.12),
            color: typeColor,
            flexShrink: 0,
          }}
        >
          {term.entity_type}
        </Box>
        <Typography
          variant="body2"
          sx={{
            fontWeight: 600,
            color: "text.primary",
            fontSize: "0.9rem",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
            flex: 1,
            minWidth: 0,
          }}
          title={term.entity_text}
        >
          {term.entity_text}
        </Typography>
        {mode === "uncurated" && <SuspicionMeter score={suspicion} />}
      </Stack>
      <Stack
        direction="row"
        spacing={1.25}
        alignItems="center"
        sx={{ mt: 0.5, ml: 4.5, color: "text.secondary" }}
      >
        <Typography
          variant="caption"
          sx={{ fontVariantNumeric: "tabular-nums", fontWeight: 500 }}
        >
          {term.mention_count.toLocaleString()} mentions
        </Typography>
        <Box
          sx={{
            width: 3,
            height: 3,
            borderRadius: "50%",
            bgcolor: "text.disabled",
          }}
        />
        <Typography
          variant="caption"
          sx={{ fontVariantNumeric: "tabular-nums", fontWeight: 500 }}
        >
          {term.article_count.toLocaleString()} articles
        </Typography>
        {mode === "curated" && <CuratedStateBadge term={term} />}
      </Stack>
    </Box>
  );
}

// ── Suspicion meter (7 dots) ────────────────────────────────────────────

function SuspicionMeter({ score }: { score: number }) {
  const theme = useTheme();
  const active = Math.max(0, Math.min(TOTAL_FLAGS, score));
  const tooltip =
    active === 0
      ? "No suspicion flags"
      : `${active} of ${TOTAL_FLAGS} suspicion flags`;
  return (
    <Tooltip title={tooltip} arrow>
      <Stack
        direction="row"
        spacing={0.375}
        alignItems="center"
        sx={{ flexShrink: 0 }}
      >
        {Array.from({ length: TOTAL_FLAGS }).map((_, i) => (
          <Box
            key={i}
            sx={{
              width: 5,
              height: 5,
              borderRadius: "50%",
              bgcolor:
                i < active
                  ? theme.palette.warning.main
                  : alpha(theme.palette.text.disabled, 0.3),
            }}
          />
        ))}
      </Stack>
    </Tooltip>
  );
}

function CuratedStateBadge({ term }: { term: EntityTerm }) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [label, color] = term.blocked
    ? (["Blocked", theme.palette.error.main] as const)
    : term.canonical_id
      ? (["Merged", theme.palette.info.main] as const)
      : (["Retyped", theme.palette.warning.main] as const);
  return (
    <Box
      component="span"
      sx={{
        display: "inline-flex",
        alignItems: "center",
        height: 16,
        px: 0.75,
        borderRadius: 0.5,
        fontSize: 9.5,
        fontWeight: 700,
        letterSpacing: "0.04em",
        textTransform: "uppercase",
        bgcolor: alpha(color, isDark ? 0.22 : 0.12),
        color,
      }}
    >
      {label}
    </Box>
  );
}

// ── Type chip (filter) ──────────────────────────────────────────────────

function TypeChip({
  label,
  active,
  palette = "primary",
  onClick,
}: {
  label: string;
  active: boolean;
  palette?: "primary" | "secondary" | "success" | "info";
  onClick: () => void;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const color = theme.palette[palette].main;
  return (
    <Box
      component="button"
      onClick={onClick}
      sx={{
        appearance: "none",
        border: `1px solid ${active ? color : theme.palette.divider}`,
        bgcolor: active ? alpha(color, isDark ? 0.2 : 0.12) : "transparent",
        color: active ? color : "text.secondary",
        px: 1.25,
        height: 26,
        borderRadius: 1,
        fontSize: "0.72rem",
        fontWeight: 700,
        letterSpacing: "0.04em",
        cursor: "pointer",
        transition: "all 0.15s ease",
        "&:hover": {
          bgcolor: alpha(color, isDark ? 0.16 : 0.08),
          borderColor: color,
        },
      }}
    >
      {label}
    </Box>
  );
}

// ── Focus card ──────────────────────────────────────────────────────────

interface FocusCardProps {
  className?: string;
  mode: Mode;
  term: EntityTerm | null;
  loading: boolean;
  onBlock: (term: EntityTerm) => void;
  onOpenRetype: (term: EntityTerm) => void;
  onOpenMerge: (term: EntityTerm) => void;
  onUndo: (term: EntityTerm) => void;
  onNext: () => void;
}

function FocusCard({
  className,
  mode,
  term,
  loading,
  onBlock,
  onOpenRetype,
  onOpenMerge,
  onUndo,
  onNext,
}: FocusCardProps) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";

  if (!term) {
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
          <Stack alignItems="center" spacing={2}>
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
              }}
            >
              <InboxOutlinedIcon sx={{ fontSize: 36 }} />
            </Box>
            <Typography variant="h6" fontWeight={700}>
              Inbox zero.
            </Typography>
            <Typography variant="body2" color="text.secondary" textAlign="center">
              No entity selected. Pick one from the queue or adjust the filters.
            </Typography>
          </Stack>
        )}
      </Paper>
    );
  }

  const typeKey = entityTypePalette(term.entity_type);
  const typeColor = theme.palette[typeKey].main;
  const flags = term.flags ?? [];
  const orderedFlags = FLAG_ORDER.filter((f) => flags.includes(f));
  const suspicion = term.suspicion_score ?? 0;
  const isMerged = term.canonical_id !== null;

  return (
    <Paper
      key={term.id}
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
      {/* Type pill + suspicion summary */}
      <Stack direction="row" spacing={1.25} alignItems="center" sx={{ mb: 2 }}>
        <Box
          component="span"
          sx={{
            display: "inline-flex",
            alignItems: "center",
            height: 26,
            px: 1.25,
            borderRadius: 1,
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: "0.1em",
            bgcolor: alpha(typeColor, isDark ? 0.2 : 0.12),
            color: typeColor,
          }}
        >
          {term.entity_type}
        </Box>
        {mode === "uncurated" ? (
          <Stack direction="row" spacing={1} alignItems="center">
            <SuspicionMeter score={suspicion} />
            <Typography
              variant="caption"
              sx={{
                fontWeight: 600,
                color: suspicion > 0 ? "warning.main" : "text.secondary",
              }}
            >
              {suspicion > 0
                ? `${suspicion} / ${TOTAL_FLAGS} suspicion flags`
                : "No suspicion flags"}
            </Typography>
          </Stack>
        ) : (
          <CuratedStateBadge term={term} />
        )}
      </Stack>

      {/* Entity name */}
      <Typography
        variant="h4"
        sx={{ fontSize: { xs: "1.75rem", md: "2.25rem" }, lineHeight: 1.15, mb: 0.5 }}
      >
        {term.entity_text}
      </Typography>

      {isMerged && term.canonical_text && (
        <Typography variant="body2" sx={{ color: "primary.main", fontWeight: 600, mb: 1 }}>
          → {term.canonical_text}
        </Typography>
      )}

      {/* Stats */}
      <Stack direction="row" spacing={3} sx={{ mt: 2, mb: 3 }}>
        <StatBlock label="Mentions" value={term.mention_count.toLocaleString()} />
        <StatBlock label="Articles" value={term.article_count.toLocaleString()} />
        {mode === "uncurated" && (
          <StatBlock
            label="Severity"
            value={`${suspicion}/${TOTAL_FLAGS}`}
            accent={suspicion > 0 ? theme.palette.warning.main : undefined}
          />
        )}
      </Stack>

      {/* Flags */}
      {mode === "uncurated" && (
        <Box sx={{ mb: 3 }}>
          <SectionLabel icon={<BoltOutlinedIcon sx={{ fontSize: 14 }} />}>
            Why it's flagged
          </SectionLabel>
          {orderedFlags.length === 0 ? (
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              No suspicion flags — this term looks clean. It may still need a merge.
            </Typography>
          ) : (
            <Stack spacing={0.75} sx={{ mt: 1.25 }}>
              {orderedFlags.map((f) => {
                const meta = FLAG_META[f] ?? { label: f, hint: f };
                return (
                  <Box
                    key={f}
                    sx={{
                      display: "flex",
                      alignItems: "flex-start",
                      gap: 1,
                      pl: 1.25,
                      borderLeft: `2px solid ${theme.palette.warning.main}`,
                    }}
                  >
                    <Typography
                      variant="body2"
                      sx={{ fontWeight: 600, color: "warning.main", minWidth: 160 }}
                    >
                      {meta.label}
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      {meta.hint}
                    </Typography>
                  </Box>
                );
              })}
            </Stack>
          )}
        </Box>
      )}

      {/* Actions — kept above the article list so their position is stable */}
      {mode === "uncurated" ? (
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
          <Button
            fullWidth
            variant="outlined"
            color="error"
            size="large"
            startIcon={<DeleteOutlineIcon />}
            onClick={() => onBlock(term)}
            sx={{ textTransform: "none", fontWeight: 700, py: 1.25 }}
          >
            Block <KeyHint label="B" />
          </Button>
          <Button
            fullWidth
            variant="outlined"
            color="warning"
            size="large"
            startIcon={<EditOutlinedIcon />}
            onClick={() => onOpenRetype(term)}
            sx={{ textTransform: "none", fontWeight: 700, py: 1.25 }}
          >
            Retype <KeyHint label="R" />
          </Button>
          <Button
            fullWidth
            variant="outlined"
            color="primary"
            size="large"
            startIcon={<MergeTypeIcon />}
            onClick={() => onOpenMerge(term)}
            sx={{ textTransform: "none", fontWeight: 700, py: 1.25 }}
          >
            Merge <KeyHint label="M" />
          </Button>
          <Button
            fullWidth
            variant="text"
            size="large"
            startIcon={<ChevronRightIcon />}
            onClick={onNext}
            sx={{
              textTransform: "none",
              fontWeight: 600,
              color: "text.secondary",
              py: 1.25,
              "&:hover": { color: "text.primary" },
            }}
          >
            Next <KeyHint label="J" />
          </Button>
        </Stack>
      ) : (
        <Box
          sx={{
            pt: 2.5,
            pb: 3,
            borderTop: `1px solid ${theme.palette.divider}`,
            borderBottom: `1px solid ${theme.palette.divider}`,
            mb: 3,
          }}
        >
          {/* Absorbed aliases — surface what was merged into this canonical
              so the operator sees the full graph instead of phantom rows
              going missing from the list. */}
          {term.aliases && term.aliases.length > 0 && (
            <Box sx={{ mb: 2 }}>
              <SectionLabel icon={<MergeTypeIcon sx={{ fontSize: 14 }} />}>
                Absorbed into this canonical
              </SectionLabel>
              <Stack direction="row" spacing={0.75} sx={{ mt: 1, flexWrap: "wrap", rowGap: 0.75 }}>
                {term.aliases.map((a) => (
                  <Chip
                    key={a.id}
                    size="small"
                    label={`${a.entity_text} · ${a.entity_type}`}
                    variant="outlined"
                    sx={{ fontWeight: 600 }}
                  />
                ))}
              </Stack>
            </Box>
          )}
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.25}>
            {!term.blocked && (
              <>
                <Button
                  variant="outlined"
                  color="warning"
                  size="large"
                  startIcon={<EditOutlinedIcon />}
                  onClick={() => onOpenRetype(term)}
                  sx={{ textTransform: "none", fontWeight: 700 }}
                >
                  Retype
                </Button>
                <Button
                  variant="outlined"
                  color="primary"
                  size="large"
                  startIcon={<MergeTypeIcon />}
                  onClick={() => onOpenMerge(term)}
                  sx={{ textTransform: "none", fontWeight: 700 }}
                >
                  Merge
                </Button>
              </>
            )}
            <Button
              variant="outlined"
              size="large"
              startIcon={<RestoreIcon />}
              onClick={() => onUndo(term)}
              sx={{ textTransform: "none", fontWeight: 700 }}
            >
              {term.blocked ? "Unblock" : "Detach"}
            </Button>
          </Stack>
        </Box>
      )}

      {/* Articles mentioning this term */}
      <Box>
        <SectionLabel icon={<ArticleOutlinedIcon sx={{ fontSize: 14 }} />}>
          Articles mentioning this term
        </SectionLabel>
        <Box sx={{ mt: 1.25 }}>
          <TermArticleList termId={term.id} />
        </Box>
      </Box>
    </Paper>
  );
}

// ── Term article list (paginated, 5 per page) ──────────────────────────

const ARTICLES_PER_PAGE = 5;

function TermArticleList({ termId }: { termId: number }) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const [items, setItems] = useState<TermArticle[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Reset to first page whenever we switch to a different term.
  useEffect(() => {
    setPage(0);
  }, [termId]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getTermArticles(termId, page * ARTICLES_PER_PAGE, ARTICLES_PER_PAGE)
      .then((res) => {
        if (cancelled) return;
        setItems(res.items);
        setTotal(res.total);
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setError(getErrorMessage(e, "Failed to load articles"));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [termId, page]);

  const pageCount = Math.max(1, Math.ceil(total / ARTICLES_PER_PAGE));
  const showingFrom = total === 0 ? 0 : page * ARTICLES_PER_PAGE + 1;
  const showingTo = Math.min(total, (page + 1) * ARTICLES_PER_PAGE);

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
        <Typography
          variant="body2"
          color="text.secondary"
          sx={{ p: 2, textAlign: "center" }}
        >
          No articles found for this term.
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
            py: 1.25,
            borderBottom:
              i < items.length - 1 ? `1px solid ${theme.palette.divider}` : "none",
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
              sx={{
                fontWeight: 600,
                lineHeight: 1.4,
                flex: 1,
                minWidth: 0,
                transition: "color 0.15s ease",
              }}
            >
              {a.title}
            </Typography>
            <OpenInNewIcon
              className="article-open"
              sx={{
                fontSize: 14,
                color: "text.disabled",
                opacity: 0,
                transition: "opacity 0.15s ease",
                mt: 0.25,
                flexShrink: 0,
              }}
            />
          </Stack>
          <Stack
            direction="row"
            spacing={1}
            alignItems="center"
            sx={{ mt: 0.5, color: "text.secondary" }}
          >
            {a.portal_name && (
              <Typography variant="caption" sx={{ fontWeight: 600 }}>
                {a.portal_name}
              </Typography>
            )}
            {a.portal_name && a.published && (
              <Box
                sx={{ width: 3, height: 3, borderRadius: "50%", bgcolor: "text.disabled" }}
              />
            )}
            {a.published && (
              <Typography variant="caption">{formatArticleDate(a.published)}</Typography>
            )}
          </Stack>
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
          <Typography
            variant="caption"
            color="text.secondary"
            sx={{ fontVariantNumeric: "tabular-nums" }}
          >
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

function formatArticleDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function StatBlock({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent?: string;
}) {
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
          color: accent ?? "text.primary",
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
}: {
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <Stack direction="row" spacing={0.75} alignItems="center" sx={{ color: "text.secondary" }}>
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

function KeyHint({ label, inverted = false }: { label: string; inverted?: boolean }) {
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
        bgcolor: inverted
          ? alpha("#fff", isDark ? 0.18 : 0.25)
          : alpha(theme.palette.text.primary, isDark ? 0.12 : 0.08),
        color: inverted ? "inherit" : "text.secondary",
      }}
    >
      {label}
    </Box>
  );
}

// ── Merge dialog ────────────────────────────────────────────────────────

function MergeDialog({
  term,
  onClose,
  onSubmit,
}: {
  term: EntityTerm;
  onClose: () => void;
  onSubmit: (target: TermSearchResult) => void;
}) {
  const [options, setOptions] = useState<TermSearchResult[]>([]);
  const [value, setValue] = useState<TermSearchResult | null>(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!input || input.length < 2) {
      setOptions([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    searchTerms(input, term.entity_type, 20)
      .then((items) => {
        if (!cancelled) setOptions(items.filter((i) => i.id !== term.id));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [input, term]);

  return (
    <Dialog open fullWidth maxWidth="sm" onClose={onClose}>
      <DialogTitle sx={{ fontWeight: 700, pb: 1 }}>
        <Stack direction="row" spacing={1.25} alignItems="center">
          <MergeTypeIcon color="primary" fontSize="small" />
          <span>
            Merge &ldquo;<em>{term.entity_text}</em>&rdquo; into…
          </span>
        </Stack>
      </DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
          Every mention of this term will be displayed as the target term. This does not delete
          the alias — it can be undone from the Curated tab.
        </Typography>
        <Autocomplete
          options={options}
          value={value}
          onChange={(_, v) => setValue(v)}
          onInputChange={(_, v) => setInput(v)}
          loading={loading}
          getOptionLabel={(o) => `${o.entity_text} (${o.entity_type})`}
          isOptionEqualToValue={(a, b) => a.id === b.id}
          renderInput={(params) => <TextField {...params} label="Target term" autoFocus />}
        />
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5 }}>
        <Button onClick={onClose} sx={{ textTransform: "none" }}>
          Cancel
        </Button>
        <Button variant="contained" disabled={!value} onClick={() => value && onSubmit(value)}>
          Merge
        </Button>
      </DialogActions>
    </Dialog>
  );
}

// ── Retype dialog ───────────────────────────────────────────────────────

function RetypeDialog({
  term,
  onClose,
  onSubmit,
}: {
  term: EntityTerm;
  onClose: () => void;
  onSubmit: (newType: string) => void;
}) {
  return (
    <Dialog open maxWidth="xs" onClose={onClose}>
      <DialogTitle sx={{ fontWeight: 700, pb: 1 }}>
        <Stack direction="row" spacing={1.25} alignItems="center">
          <EditOutlinedIcon color="warning" fontSize="small" />
          <span>
            Retype &ldquo;<em>{term.entity_text}</em>&rdquo;
          </span>
        </Stack>
      </DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          Current type: <strong>{term.entity_type}</strong>
        </Typography>
        <Stack direction="row" spacing={1}>
          {ENTITY_TYPES.filter((t) => t !== term.entity_type).map((t) => (
            <Button
              key={t}
              variant="outlined"
              onClick={() => onSubmit(t)}
              sx={{ fontWeight: 700, minWidth: 72 }}
            >
              {t}
            </Button>
          ))}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5 }}>
        <Button onClick={onClose} sx={{ textTransform: "none" }}>
          Cancel
        </Button>
      </DialogActions>
    </Dialog>
  );
}
