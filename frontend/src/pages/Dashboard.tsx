import { useEffect, useState, useCallback, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { useAutoAnimate } from "@formkit/auto-animate/react";
import {
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Typography,
  CircularProgress,
  Alert,
  Skeleton,
  Snackbar,
  Tooltip,
  ToggleButton,
  ToggleButtonGroup,
  alpha,
  useTheme,
} from "@mui/material";
import Grid from "@mui/material/Grid2";
import RssFeedIcon from "@mui/icons-material/RssFeed";
import ArticleIcon from "@mui/icons-material/Article";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import ErrorIcon from "@mui/icons-material/Error";
import ScheduleIcon from "@mui/icons-material/Schedule";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import ArrowDownwardIcon from "@mui/icons-material/ArrowDownward";
import FiberNewIcon from "@mui/icons-material/FiberNew";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip as RTooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
  CartesianGrid,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import {
  getHealth,
  triggerScrape,
  getRuns,
  getArticlesByPortal,
  getArticlesByDay,
  getTopCategories,
  getTrendingEntities,
  type HealthResponse,
  type ScrapeRun,
  type PortalStat,
  type DayStat,
  type CategoryStat,
  type TrendingEntity,
} from "../api/client";
import ScrapeProgressDialog from "../components/ScrapeProgressDialog";
import {
  useSSE,
  type ScrapeStartedData,
  type PortalCompleteData,
  type ScrapeCompleteData,
} from "../hooks/useSSE";

function StatCard({
  icon,
  label,
  value,
  loading,
  color,
  gradient,
}: {
  icon: React.ReactNode;
  label: string;
  value: React.ReactNode;
  loading: boolean;
  color?: string;
  gradient?: string;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  return (
    <Card
      sx={{
        height: "100%",
        position: "relative",
        overflow: "hidden",
        "&::before": gradient
          ? {
              content: '""',
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              height: 3,
              background: gradient,
            }
          : {},
        "&::after": {
          content: '""',
          position: "absolute",
          top: 0,
          right: 0,
          width: "40%",
          height: "100%",
          background: gradient
            ? `linear-gradient(135deg, transparent 0%, ${alpha(theme.palette.primary.main, isDark ? 0.03 : 0.02)} 100%)`
            : "none",
          pointerEvents: "none",
        },
      }}
    >
      <CardContent sx={{ p: 3, position: "relative" }}>
        <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
          <Box>
            <Typography
              variant="caption"
              sx={{
                fontWeight: 600,
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                color: "text.secondary",
                mb: 1,
                display: "block",
              }}
            >
              {label}
            </Typography>
            {loading ? (
              <Skeleton variant="text" width={80} height={52} />
            ) : (
              <Typography
                variant="h3"
                sx={{ fontWeight: 800, color, letterSpacing: "-0.03em", lineHeight: 1.1 }}
              >
                {value}
              </Typography>
            )}
          </Box>
          <Box
            sx={{
              display: "inline-flex",
              p: 1.25,
              borderRadius: 3,
              bgcolor: alpha(theme.palette.primary.main, isDark ? 0.1 : 0.06),
              border: `1px solid ${alpha(theme.palette.primary.main, isDark ? 0.15 : 0.08)}`,
            }}
          >
            {icon}
          </Box>
        </Box>
      </CardContent>
    </Card>
  );
}

/** Rank-change cue for the Trending leaderboard. `delta` is previous rank minus
 *  current rank (positive = climbed); `null` means the entity is newly trending. */
function RankDelta({ delta }: { delta: number | null }) {
  const theme = useTheme();
  if (delta === null) {
    return (
      <Tooltip title="New to trending" arrow>
        <Box sx={{ display: "flex", alignItems: "center", color: "info.main" }}>
          <FiberNewIcon sx={{ fontSize: 18 }} />
        </Box>
      </Tooltip>
    );
  }
  if (delta === 0) {
    return (
      <Box
        sx={{
          width: 18,
          textAlign: "center",
          color: "text.disabled",
          fontWeight: 700,
          fontSize: "0.8rem",
        }}
      >
        –
      </Box>
    );
  }
  const climbed = delta > 0;
  const color = climbed ? theme.palette.success.main : theme.palette.error.main;
  return (
    <Tooltip title={`${climbed ? "Up" : "Down"} ${Math.abs(delta)} since last scrape`} arrow>
      <Box sx={{ display: "flex", alignItems: "center", gap: 0.1, color }}>
        {climbed ? (
          <ArrowUpwardIcon sx={{ fontSize: 14 }} />
        ) : (
          <ArrowDownwardIcon sx={{ fontSize: 14 }} />
        )}
        <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.7rem" }}>
          {Math.abs(delta)}
        </Typography>
      </Box>
    </Tooltip>
  );
}

/** Parse "YYYY-MM-DD" without UTC timezone shift */
function parseDate(v: string) {
  const [y, m, d] = v.split("-").map(Number);
  return { year: y, month: m, day: d };
}

function formatDateTick(v: string, days: number) {
  const { day, month, year } = parseDate(v);
  if (days > 365) return `${month}/${String(year).slice(2)}`;
  if (days > 90) return `${day}/${month}`;
  return `${day}.${month}.`;
}

const PIE_COLORS = [
  "#2563eb", "#db2777", "#16a34a", "#d97706", "#7c3aed",
  "#0891b2", "#dc2626", "#65a30d", "#c026d3", "#ea580c",
];

export default function Dashboard() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [lastRun, setLastRun] = useState<ScrapeRun | null>(null);
  const [scraping, setScraping] = useState(false);
  const [activeRun, setActiveRun] = useState<ScrapeRun | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [snack, setSnack] = useState("");
  const theme = useTheme();

  const [portalStats, setPortalStats] = useState<PortalStat[]>([]);
  const [dayStats, setDayStats] = useState<DayStat[]>([]);
  const [catStats, setCatStats] = useState<CategoryStat[]>([]);
  const [chartsLoading, setChartsLoading] = useState(true);
  const [dayRange, setDayRange] = useState(14);
  const [trending, setTrending] = useState<TrendingEntity[]>([]);
  const [trendingLoading, setTrendingLoading] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);
  const [trendingListRef] = useAutoAnimate<HTMLDivElement>();
  // Rank deltas live in state (not just a ref) so the climb/fall indicators
  // survive unrelated re-renders and only recompute when `trending` changes.
  const [rankDeltas, setRankDeltas] = useState<Map<string, number | null>>(new Map());
  const prevRanks = useRef<Map<string, number>>(new Map());
  const navigate = useNavigate();

  const load = useCallback(async () => {
    try {
      const [h, runs, t] = await Promise.all([
        getHealth(),
        getRuns(1, 1).catch(() => ({ items: [], total: 0, page: 1, page_size: 1 })),
        getTrendingEntities().catch(() => [] as TrendingEntity[]),
      ]);
      setHealth(h);
      setLastRun(runs.items[0] ?? null);
      setTrending(t);
      setError("");
    } catch {
      setError("Failed to load dashboard data. Is the backend running?");
    } finally {
      setLoading(false);
      setTrendingLoading(false);
    }
  }, []);

  const loadCharts = useCallback(async (range: number) => {
    setChartsLoading(true);
    try {
      const [p, d, c] = await Promise.all([
        getArticlesByPortal(),
        getArticlesByDay(range),
        getTopCategories(8),
      ]);
      setPortalStats(p);
      setDayStats(d);
      setCatStats(c);
    } catch (err) {
      console.warn("Failed to load chart data:", err);
    } finally {
      setChartsLoading(false);
    }
  }, []);

  // Load health + last run once on mount
  useEffect(() => {
    load();
  }, [load]);

  // Load charts when day range changes
  useEffect(() => {
    loadCharts(dayRange);
  }, [loadCharts, dayRange]);

  // When the ranking changes, compute how far each entity climbed or fell vs
  // the previous order (like a stock leaderboard), then record the new order.
  useEffect(() => {
    const deltas = new Map<string, number | null>();
    const next = new Map<string, number>();
    trending.forEach((t, i) => {
      const key = `${t.entity_type}-${t.entity_text}`;
      const prev = prevRanks.current.get(key);
      deltas.set(key, prev === undefined ? null : prev - i);
      next.set(key, i);
    });
    setRankDeltas(deltas);
    prevRanks.current = next;
  }, [trending]);

  // SSE: listen for real-time scrape events
  useSSE({
    scrape_started: (data: ScrapeStartedData) => {
      setScraping(true);
      setActiveRun({
        id: data.run_id,
        started_at: new Date().toISOString(),
        finished_at: null,
        status: "running",
        trigger: data.trigger,
        total_portals: data.total_portals,
        total_articles: 0,
        total_errors: 0,
        summary: null,
        portal_results: [],
      });
      // Only auto-open dialog for manual triggers
      if (data.trigger === "manual") {
        setDialogOpen(true);
      }
    },
    portal_complete: (data: PortalCompleteData) => {
      setActiveRun((prev) => {
        if (!prev || prev.id !== data.run_id) return prev;
        return {
          ...prev,
          portal_results: [
            ...prev.portal_results,
            {
              id: 0,
              portal_id: data.portal_id,
              portal_name: data.portal_name,
              status: data.success ? "success" : "failed",
              articles_found: data.articles_new,
              articles_new: data.articles_new,
              content_fetched: 0,
              error_message: null,
              log_output: null,
            },
          ],
        };
      });
    },
    scrape_complete: async (data: ScrapeCompleteData) => {
      setScraping(false);
      setActiveRun((prev) => {
        if (!prev || prev.id !== data.run_id) return prev;
        return {
          ...prev,
          status: data.status,
          total_articles: data.total_articles,
          total_errors: data.total_errors,
          summary: data.summary,
          finished_at: new Date().toISOString(),
        };
      });
      // Refresh all dashboard data, then replay the entry animation once the
      // new data is in state so the dashboard visibly "refreshes".
      await Promise.all([load(), loadCharts(dayRange)]);
      setRefreshKey((k) => k + 1);
    },
  });

  const handleScrape = async () => {
    setScraping(true);
    setActiveRun(null);
    setDialogOpen(true);
    try {
      await triggerScrape();
    } catch {
      setScraping(false);
      setDialogOpen(false);
      setSnack("Failed to start scrape");
    }
  };

  const handleDialogClose = () => {
    setDialogOpen(false);
    setActiveRun(null);
  };

  const statusColor =
    lastRun?.status === "success"
      ? "success.main"
      : lastRun?.status === "failed"
        ? "error.main"
        : "warning.main";

  const statusIcon =
    lastRun?.status === "success" ? (
      <CheckCircleIcon sx={{ color: "success.main" }} />
    ) : lastRun?.status === "failed" ? (
      <ErrorIcon sx={{ color: "error.main" }} />
    ) : (
      <ScheduleIcon sx={{ color: "warning.main" }} />
    );

  const chartText = theme.palette.text.secondary;
  const gridColor = theme.palette.divider;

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
          <Typography variant="h4">Dashboard</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Monitor your news aggregation pipeline
          </Typography>
        </Box>
        <Button
          variant="contained"
          size="large"
          startIcon={
            scraping ? <CircularProgress size={20} color="inherit" /> : <PlayArrowIcon />
          }
          onClick={handleScrape}
          disabled={scraping}
          sx={{
            px: 3,
            py: 1.2,
            background: `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
            "&:hover": {
              background: `linear-gradient(135deg, ${theme.palette.primary.dark}, ${theme.palette.secondary.dark})`,
            },
          }}
        >
          {scraping ? "Scraping…" : "Run Scrape Now"}
        </Button>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 3 }} action={<Button onClick={load}>Retry</Button>}>
          {error}
        </Alert>
      )}

      {/* Stat cards — keyed so they replay the entry animation on scrape end */}
      <Box key={`stats-${refreshKey}`}>
      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid size={{ xs: 12, sm: 6, md: 3 }} className="animate-in stagger-2">
          <StatCard
            icon={<RssFeedIcon sx={{ color: "primary.main" }} />}
            label="Portals"
            value={health?.portals ?? 0}
            loading={loading}
            gradient={`linear-gradient(90deg, ${theme.palette.primary.main}, ${theme.palette.primary.light})`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }} className="animate-in stagger-3">
          <StatCard
            icon={<ArticleIcon sx={{ color: "secondary.main" }} />}
            label="Articles"
            value={health?.articles ?? 0}
            loading={loading}
            gradient={`linear-gradient(90deg, ${theme.palette.secondary.main}, ${theme.palette.secondary.light})`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }} className="animate-in stagger-4">
          <StatCard
            icon={statusIcon}
            label="Last Run Status"
            value={lastRun?.status ?? "No runs"}
            loading={loading}
            color={statusColor}
            gradient={`linear-gradient(90deg, ${theme.palette.success.main}, ${theme.palette.success.light})`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }} className="animate-in stagger-5">
          <Card sx={{ height: "100%", position: "relative", overflow: "hidden" }}>
            <Box
              sx={{
                position: "absolute",
                top: 0,
                left: 0,
                right: 0,
                height: 4,
                background: `linear-gradient(90deg, ${theme.palette.warning.main}, ${theme.palette.warning.light})`,
              }}
            />
            <CardContent sx={{ p: 3 }}>
              <Box
                sx={{
                  display: "inline-flex",
                  p: 1,
                  borderRadius: 2.5,
                  bgcolor: alpha(theme.palette.warning.main, 0.08),
                  mb: 1.5,
                }}
              >
                <ScheduleIcon sx={{ color: "warning.main" }} />
              </Box>
              <Typography
                variant="body2"
                color="text.secondary"
                sx={{ mb: 0.5, fontWeight: 500 }}
              >
                Last Run
              </Typography>
              {loading ? (
                <>
                  <Skeleton variant="text" width="100%" />
                  <Skeleton variant="text" width="60%" />
                </>
              ) : (
                <>
                  <Typography variant="body1" sx={{ fontWeight: 600 }}>
                    {lastRun?.summary ?? "—"}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    {lastRun?.started_at
                      ? new Date(lastRun.started_at).toLocaleString()
                      : ""}
                  </Typography>
                </>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
      </Box>

      {/* Trending Now — stays mounted so the list can animate rank changes */}
      <Card className="animate-in stagger-6" sx={{ mb: 4 }}>
        <CardContent sx={{ p: 3 }}>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1, mb: 0.5 }}>
            <TrendingUpIcon sx={{ color: "warning.main" }} />
            <Typography variant="h6">Trending Now</Typography>
          </Box>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            People and topics getting unusually high attention in the news right now
          </Typography>
          {trendingLoading ? (
            <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
              {Array.from({ length: 3 }).map((_, i) => (
                <Skeleton key={i} variant="rounded" height={44} />
              ))}
            </Box>
          ) : trending.length === 0 ? (
            <Box sx={{ display: "flex", alignItems: "center", gap: 1, py: 2, justifyContent: "center" }}>
              <CheckCircleOutlineIcon sx={{ color: "text.secondary" }} />
              <Typography color="text.secondary">
                All quiet — no unusual spikes in the news right now
              </Typography>
            </Box>
          ) : (
            <Box ref={trendingListRef} sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
              {trending.map((t) => {
                const key = `${t.entity_type}-${t.entity_text}`;
                const delta = rankDeltas.has(key) ? rankDeltas.get(key)! : null;
                return (
                <Box
                  key={key}
                  onClick={() => navigate(`/trends?entity=${encodeURIComponent(t.entity_text)}`)}
                  sx={{
                    display: "flex",
                    alignItems: "center",
                    gap: 1.5,
                    px: 2,
                    py: 1.5,
                    borderRadius: 2,
                    cursor: "pointer",
                    bgcolor: alpha(
                      t.entity_type === "PER"
                        ? theme.palette.primary.main
                        : t.entity_type === "ORG"
                          ? theme.palette.secondary.main
                          : theme.palette.success.main,
                      theme.palette.mode === "dark" ? 0.06 : 0.03
                    ),
                    borderLeft: `3px solid ${
                      t.entity_type === "PER"
                        ? theme.palette.primary.main
                        : t.entity_type === "ORG"
                          ? theme.palette.secondary.main
                          : theme.palette.success.main
                    }`,
                    transition: "all 0.2s ease",
                    "&:hover": {
                      bgcolor: alpha(theme.palette.action.hover, 0.8),
                      transform: "translateX(4px)",
                    },
                  }}
                >
                  <RankDelta delta={delta} />
                  <Typography variant="body2" sx={{ fontWeight: 600, flex: 1 }}>
                    {t.entity_text}
                  </Typography>
                  <Chip
                    label={t.entity_type}
                    size="small"
                    color={
                      t.entity_type === "PER"
                        ? "primary"
                        : t.entity_type === "ORG"
                          ? "secondary"
                          : "success"
                    }
                    variant="outlined"
                    sx={{ fontSize: "0.65rem", fontWeight: 600, height: 22 }}
                  />
                  <Tooltip
                    title={`Mentioned ${t.spike_ratio}x more than average this week`}
                    arrow
                  >
                    <Box
                      sx={{
                        display: "flex",
                        alignItems: "center",
                        gap: 0.25,
                        color: "warning.main",
                      }}
                    >
                      <ArrowUpwardIcon sx={{ fontSize: 16 }} />
                      <Typography variant="body2" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
                        {t.spike_ratio}x
                      </Typography>
                    </Box>
                  </Tooltip>
                </Box>
                );
              })}
            </Box>
          )}
        </CardContent>
      </Card>

      {/* Charts — keyed so they replay their draw-in animation on scrape end */}
      <Box key={`charts-${refreshKey}`}>
      <Grid container spacing={3} className="animate-in stagger-7">
        {/* Articles over time */}
        <Grid size={{ xs: 12, md: 8 }}>
          <Card>
            <CardContent sx={{ p: 3 }}>
              <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 2 }}>
                <Typography variant="h6">
                  Articles Over Time
                </Typography>
                <ToggleButtonGroup
                  value={dayRange}
                  exclusive
                  onChange={(_, v) => v !== null && setDayRange(v)}
                  size="small"
                >
                  {[
                    { value: 7, label: "7d" },
                    { value: 14, label: "14d" },
                    { value: 30, label: "1m" },
                    { value: 180, label: "6m" },
                    { value: 365, label: "1y" },
                    { value: 730, label: "2y" },
                  ].map((r) => (
                    <ToggleButton key={r.value} value={r.value} sx={{ px: 1.5, py: 0.5 }}>
                      {r.label}
                    </ToggleButton>
                  ))}
                </ToggleButtonGroup>
              </Box>
              {chartsLoading ? (
                <Skeleton variant="rounded" height={250} />
              ) : dayStats.length > 0 ? (
                <ResponsiveContainer width="100%" height={250}>
                  <AreaChart data={dayStats}>
                    <defs>
                      <linearGradient id="colorArticles" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor={theme.palette.primary.main} stopOpacity={0.3} />
                        <stop offset="95%" stopColor={theme.palette.primary.main} stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke={gridColor} strokeOpacity={0.5} vertical={false} />
                    <XAxis
                      dataKey="date"
                      tick={{ fill: chartText, fontSize: 12 }}
                      tickFormatter={(v) => formatDateTick(v, dayRange)}
                    />
                    <YAxis tick={{ fill: chartText, fontSize: 12 }} />
                    <RTooltip
                      contentStyle={{
                        backgroundColor: theme.palette.mode === "dark" ? "rgba(30,41,59,0.95)" : "rgba(255,255,255,0.97)",
                        color: theme.palette.text.primary,
                        border: `1px solid ${alpha(theme.palette.divider, 0.3)}`,
                        borderRadius: 10,
                        backdropFilter: "blur(8px)",
                        boxShadow: theme.palette.mode === "dark"
                          ? "0 8px 32px rgba(0,0,0,0.4)"
                          : "0 8px 32px rgba(0,0,0,0.08)",
                        padding: "10px 14px",
                        fontSize: 13,
                        fontFamily: "'DM Sans', sans-serif",
                      }}
                      labelStyle={{ color: theme.palette.text.primary }}
                      itemStyle={{ color: theme.palette.text.secondary }}
                    />
                    <Area
                      type="monotone"
                      dataKey="articles"
                      stroke={theme.palette.primary.main}
                      fill="url(#colorArticles)"
                      strokeWidth={2.5}
                      isAnimationActive={true}
                      animationDuration={1200}
                      animationEasing="ease-out"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <Typography color="text.secondary" sx={{ py: 8, textAlign: "center" }}>
                  No data yet
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* Top categories pie */}
        <Grid size={{ xs: 12, md: 4 }}>
          <Card sx={{ height: "100%" }}>
            <CardContent sx={{ p: 3 }}>
              <Typography variant="h6" sx={{ mb: 2 }}>
                Top Categories
              </Typography>
              {chartsLoading ? (
                <Skeleton variant="circular" width={200} height={200} sx={{ mx: "auto" }} />
              ) : catStats.length > 0 ? (
                <ResponsiveContainer width="100%" height={250}>
                  <PieChart>
                    <Pie
                      data={catStats}
                      dataKey="articles"
                      nameKey="category"
                      cx="50%"
                      cy="50%"
                      outerRadius={75}
                      innerRadius={42}
                      paddingAngle={2}
                      label={({ name, percent }: any) => {
                        const short = (name || "").length > 12 ? (name || "").slice(0, 10) + "…" : (name || "");
                        return `${short} ${((percent ?? 0) * 100).toFixed(0)}%`;
                      }}
                      labelLine={false}
                      style={{ fontSize: 11 }}
                      isAnimationActive={true}
                      animationDuration={1000}
                      animationEasing="ease-out"
                    >
                      {catStats.map((_, i) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <RTooltip
                      contentStyle={{
                        backgroundColor: theme.palette.mode === "dark" ? "rgba(30,41,59,0.95)" : "rgba(255,255,255,0.97)",
                        color: theme.palette.text.primary,
                        border: `1px solid ${alpha(theme.palette.divider, 0.3)}`,
                        borderRadius: 10,
                        backdropFilter: "blur(8px)",
                        boxShadow: theme.palette.mode === "dark"
                          ? "0 8px 32px rgba(0,0,0,0.4)"
                          : "0 8px 32px rgba(0,0,0,0.08)",
                        padding: "10px 14px",
                        fontSize: 13,
                        fontFamily: "'DM Sans', sans-serif",
                      }}
                      labelStyle={{ color: theme.palette.text.primary }}
                      itemStyle={{ color: theme.palette.text.secondary }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <Typography color="text.secondary" sx={{ py: 8, textAlign: "center" }}>
                  No data yet
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* Articles per portal bar chart */}
        <Grid size={{ xs: 12 }}>
          <Card>
            <CardContent sx={{ p: 3 }}>
              <Typography variant="h6" sx={{ mb: 2 }}>
                Articles per Portal
              </Typography>
              {chartsLoading ? (
                <Skeleton variant="rounded" height={300} />
              ) : portalStats.length > 0 ? (
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={portalStats} layout="vertical" margin={{ left: 20 }}>
                    <CartesianGrid stroke={gridColor} strokeOpacity={0.5} vertical={false} />
                    <XAxis type="number" tick={{ fill: chartText, fontSize: 12 }} />
                    <YAxis
                      type="category"
                      dataKey="portal"
                      width={120}
                      tick={{ fill: chartText, fontSize: 12 }}
                    />
                    <RTooltip
                      contentStyle={{
                        backgroundColor: theme.palette.mode === "dark" ? "rgba(30,41,59,0.95)" : "rgba(255,255,255,0.97)",
                        color: theme.palette.text.primary,
                        border: `1px solid ${alpha(theme.palette.divider, 0.3)}`,
                        borderRadius: 10,
                        backdropFilter: "blur(8px)",
                        boxShadow: theme.palette.mode === "dark"
                          ? "0 8px 32px rgba(0,0,0,0.4)"
                          : "0 8px 32px rgba(0,0,0,0.08)",
                        padding: "10px 14px",
                        fontSize: 13,
                        fontFamily: "'DM Sans', sans-serif",
                      }}
                      labelStyle={{ color: theme.palette.text.primary }}
                      itemStyle={{ color: theme.palette.text.secondary }}
                    />
                    <Bar
                      dataKey="articles"
                      radius={[0, 6, 6, 0]}
                      isAnimationActive={true}
                      animationDuration={800}
                      animationEasing="ease-out"
                    >
                      {portalStats.map((_, i) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <Typography color="text.secondary" sx={{ py: 8, textAlign: "center" }}>
                  No data yet
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
      </Box>

      <Snackbar
        open={!!snack}
        autoHideDuration={6000}
        onClose={() => setSnack("")}
        message={snack}
      />

      <ScrapeProgressDialog
        open={dialogOpen}
        run={activeRun}
        onClose={handleDialogClose}
      />
    </Box>
  );
}
