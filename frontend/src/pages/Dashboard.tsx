import { useEffect, useState, useCallback, useRef } from "react";
import {
  Box,
  Button,
  Card,
  CardContent,
  Typography,
  CircularProgress,
  Alert,
  Skeleton,
  Snackbar,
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
import ErrorIcon from "@mui/icons-material/Error";
import ScheduleIcon from "@mui/icons-material/Schedule";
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
  type HealthResponse,
  type ScrapeRun,
  type PortalStat,
  type DayStat,
  type CategoryStat,
} from "../api/client";
import ScrapeProgressDialog from "../components/ScrapeProgressDialog";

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
  return (
    <Card sx={{ height: "100%", position: "relative", overflow: "hidden" }}>
      {gradient && (
        <Box
          sx={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: 4,
            background: gradient,
          }}
        />
      )}
      <CardContent sx={{ p: 3 }}>
        <Box
          sx={{
            display: "inline-flex",
            p: 1,
            borderRadius: 2.5,
            bgcolor: alpha(theme.palette.primary.main, 0.08),
            mb: 1.5,
          }}
        >
          {icon}
        </Box>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 0.5, fontWeight: 500 }}>
          {label}
        </Typography>
        {loading ? (
          <Skeleton variant="text" width={80} height={48} />
        ) : (
          <Typography variant="h3" sx={{ fontWeight: 800, color, letterSpacing: "-0.03em" }}>
            {value}
          </Typography>
        )}
      </CardContent>
    </Card>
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

  const pollRef = useRef<ReturnType<typeof setInterval>>(undefined);
  const timeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (timeoutRef.current) clearTimeout(timeoutRef.current);
    };
  }, []);

  const load = useCallback(async () => {
    try {
      const [h, runs] = await Promise.all([getHealth(), getRuns(1, 1)]);
      setHealth(h);
      setLastRun(runs.items[0] ?? null);
      setError("");
    } catch {
      setError("Failed to load dashboard data. Is the backend running?");
    } finally {
      setLoading(false);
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

  const handleScrape = async () => {
    setScraping(true);
    setActiveRun(null);
    setDialogOpen(true);
    try {
      await triggerScrape();
      let sawRunning = false;
      if (pollRef.current) clearInterval(pollRef.current);
      if (timeoutRef.current) clearTimeout(timeoutRef.current);
      pollRef.current = setInterval(async () => {
        try {
          const runs = await getRuns(1, 1);
          const latest = runs.items[0];
          if (!latest) return;
          if (latest.status === "running") {
            sawRunning = true;
            setActiveRun(latest);
          } else if (sawRunning) {
            clearInterval(pollRef.current);
            pollRef.current = undefined;
            setActiveRun(latest);
            setScraping(false);
            load();
            loadCharts(dayRange);
          }
        } catch {
          /* retry on next tick */
        }
      }, 3000);
      timeoutRef.current = setTimeout(() => {
        clearInterval(pollRef.current);
        pollRef.current = undefined;
        setScraping(false);
      }, 300_000);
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

      {/* Stat cards */}
      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            icon={<RssFeedIcon sx={{ color: "primary.main" }} />}
            label="Portals"
            value={health?.portals ?? 0}
            loading={loading}
            gradient={`linear-gradient(90deg, ${theme.palette.primary.main}, ${theme.palette.primary.light})`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            icon={<ArticleIcon sx={{ color: "secondary.main" }} />}
            label="Articles"
            value={health?.articles ?? 0}
            loading={loading}
            gradient={`linear-gradient(90deg, ${theme.palette.secondary.main}, ${theme.palette.secondary.light})`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            icon={statusIcon}
            label="Last Run Status"
            value={lastRun?.status ?? "No runs"}
            loading={loading}
            color={statusColor}
            gradient={`linear-gradient(90deg, ${theme.palette.success.main}, ${theme.palette.success.light})`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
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

      {/* Charts */}
      <Grid container spacing={3}>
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
                    <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                    <XAxis
                      dataKey="date"
                      tick={{ fill: chartText, fontSize: 12 }}
                      tickFormatter={(v) => formatDateTick(v, dayRange)}
                    />
                    <YAxis tick={{ fill: chartText, fontSize: 12 }} />
                    <RTooltip
                      contentStyle={{
                        backgroundColor: theme.palette.background.paper,
                        color: theme.palette.text.primary,
                        border: `1px solid ${gridColor}`,
                        borderRadius: 8,
                      }}
                      labelStyle={{ color: theme.palette.text.primary }}
                      itemStyle={{ color: theme.palette.text.secondary }}
                    />
                    <Area
                      type="monotone"
                      dataKey="articles"
                      stroke={theme.palette.primary.main}
                      fill="url(#colorArticles)"
                      strokeWidth={2}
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
                    >
                      {catStats.map((_, i) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <RTooltip
                      contentStyle={{
                        backgroundColor: theme.palette.background.paper,
                        color: theme.palette.text.primary,
                        border: `1px solid ${gridColor}`,
                        borderRadius: 8,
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
                    <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                    <XAxis type="number" tick={{ fill: chartText, fontSize: 12 }} />
                    <YAxis
                      type="category"
                      dataKey="portal"
                      width={120}
                      tick={{ fill: chartText, fontSize: 12 }}
                    />
                    <RTooltip
                      contentStyle={{
                        backgroundColor: theme.palette.background.paper,
                        color: theme.palette.text.primary,
                        border: `1px solid ${gridColor}`,
                        borderRadius: 8,
                      }}
                      labelStyle={{ color: theme.palette.text.primary }}
                      itemStyle={{ color: theme.palette.text.secondary }}
                    />
                    <Bar dataKey="articles" radius={[0, 6, 6, 0]}>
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
