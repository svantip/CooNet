import { useEffect, useState, useCallback } from "react";
import {
  Box,
  Card,
  CardContent,
  Chip,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
  CircularProgress,
  Skeleton,
  alpha,
  useTheme,
} from "@mui/material";
import Grid from "@mui/material/Grid2";
import PersonIcon from "@mui/icons-material/Person";
import BusinessIcon from "@mui/icons-material/Business";
import PlaceIcon from "@mui/icons-material/Place";
import LabelIcon from "@mui/icons-material/Label";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip as RTooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from "recharts";
import {
  getEntityTrends,
  getEntityFacets,
  type EntityTrends,
  type EntityFacet,
} from "../api/client";

const ENTITY_TYPES = [
  { value: "", label: "All", icon: <LabelIcon fontSize="small" /> },
  { value: "PER", label: "People", icon: <PersonIcon fontSize="small" /> },
  { value: "ORG", label: "Organizations", icon: <BusinessIcon fontSize="small" /> },
  { value: "LOC", label: "Locations", icon: <PlaceIcon fontSize="small" /> },
];

const TIME_RANGES = [
  { value: 7, label: "7d" },
  { value: 14, label: "14d" },
  { value: 30, label: "30d" },
  { value: 60, label: "60d" },
];

const LINE_COLORS = [
  "#2563eb", "#db2777", "#16a34a", "#d97706", "#7c3aed",
  "#0891b2", "#dc2626", "#65a30d",
];

export default function Trends() {
  const theme = useTheme();
  const [entityType, setEntityType] = useState("");
  const [days, setDays] = useState(30);
  const [trends, setTrends] = useState<EntityTrends | null>(null);
  const [topEntities, setTopEntities] = useState<EntityFacet[]>([]);
  const [loading, setLoading] = useState(true);
  const [hidden, setHidden] = useState<Set<string>>(new Set());

  const chartText = theme.palette.text.secondary;
  const gridColor = theme.palette.divider;

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [t, facets] = await Promise.all([
        getEntityTrends(days, entityType || undefined, 8),
        getEntityFacets(entityType || undefined, 20),
      ]);
      setTrends(t);
      setTopEntities(facets);
      setHidden(new Set());
    } catch {
      // non-critical
    } finally {
      setLoading(false);
    }
  }, [days, entityType]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const toggleEntity = (name: string) => {
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  };

  const entityTypeIcon = (type: string) => {
    switch (type) {
      case "PER": return <PersonIcon sx={{ fontSize: 16 }} />;
      case "ORG": return <BusinessIcon sx={{ fontSize: 16 }} />;
      case "LOC": return <PlaceIcon sx={{ fontSize: 16 }} />;
      default: return <LabelIcon sx={{ fontSize: 16 }} />;
    }
  };

  const entityTypeColor = (type: string) => {
    switch (type) {
      case "PER": return "primary" as const;
      case "ORG": return "secondary" as const;
      case "LOC": return "success" as const;
      default: return "default" as const;
    }
  };

  return (
    <Box>
      {/* Header */}
      <Box sx={{ mb: 4 }}>
        <Typography variant="h4">Entity Trends</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          Track how people, organizations, and places trend in the news
        </Typography>
      </Box>

      {/* Filters */}
      <Box sx={{ display: "flex", gap: 2, mb: 3, flexWrap: "wrap" }}>
        <ToggleButtonGroup
          value={entityType}
          exclusive
          onChange={(_, v) => v !== null && setEntityType(v)}
          size="small"
        >
          {ENTITY_TYPES.map((t) => (
            <ToggleButton key={t.value} value={t.value} sx={{ px: 2, gap: 0.5 }}>
              {t.icon} {t.label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>

        <ToggleButtonGroup
          value={days}
          exclusive
          onChange={(_, v) => v !== null && setDays(v)}
          size="small"
        >
          {TIME_RANGES.map((r) => (
            <ToggleButton key={r.value} value={r.value} sx={{ px: 2 }}>
              {r.label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
      </Box>

      <Grid container spacing={3}>
        {/* Trend chart */}
        <Grid size={{ xs: 12, md: 8 }}>
          <Card>
            <CardContent sx={{ p: 3 }}>
              <Typography variant="h6" sx={{ mb: 2 }}>
                Mentions Over Time
              </Typography>
              {loading ? (
                <Skeleton variant="rounded" height={350} />
              ) : trends && trends.series.length > 0 ? (
                <>
                  {/* Entity toggle chips */}
                  <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.5, mb: 2 }}>
                    {trends.entities.map((name, i) => (
                      <Chip
                        key={name}
                        label={name}
                        size="small"
                        variant={hidden.has(name) ? "outlined" : "filled"}
                        onClick={() => toggleEntity(name)}
                        sx={{
                          bgcolor: hidden.has(name)
                            ? "transparent"
                            : alpha(LINE_COLORS[i % LINE_COLORS.length], 0.15),
                          borderColor: LINE_COLORS[i % LINE_COLORS.length],
                          color: hidden.has(name)
                            ? "text.disabled"
                            : "text.primary",
                          "&:hover": {
                            bgcolor: alpha(LINE_COLORS[i % LINE_COLORS.length], 0.25),
                          },
                        }}
                      />
                    ))}
                  </Box>

                  <ResponsiveContainer width="100%" height={350}>
                    <LineChart data={trends.series}>
                      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                      <XAxis
                        dataKey="date"
                        tick={{ fill: chartText, fontSize: 12 }}
                        tickFormatter={(v) => {
                          const d = new Date(v);
                          return `${d.getDate()}/${d.getMonth() + 1}`;
                        }}
                      />
                      <YAxis
                        tick={{ fill: chartText, fontSize: 12 }}
                        allowDecimals={false}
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
                      <Legend
                        wrapperStyle={{ fontSize: 12, color: chartText }}
                      />
                      {trends.entities
                        .filter((name) => !hidden.has(name))
                        .map((name, i) => {
                          const originalIndex = trends.entities.indexOf(name);
                          return (
                            <Line
                              key={name}
                              type="monotone"
                              dataKey={name}
                              stroke={LINE_COLORS[originalIndex % LINE_COLORS.length]}
                              strokeWidth={2}
                              dot={false}
                              activeDot={{ r: 4 }}
                            />
                          );
                        })}
                    </LineChart>
                  </ResponsiveContainer>
                </>
              ) : (
                <Typography color="text.secondary" sx={{ py: 8, textAlign: "center" }}>
                  No entity data for this period
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* Top entities sidebar */}
        <Grid size={{ xs: 12, md: 4 }}>
          <Card sx={{ height: "100%" }}>
            <CardContent sx={{ p: 3 }}>
              <Typography variant="h6" sx={{ mb: 2 }}>
                Most Mentioned
              </Typography>
              {loading ? (
                Array.from({ length: 8 }).map((_, i) => (
                  <Skeleton key={i} variant="rounded" height={36} sx={{ mb: 1 }} />
                ))
              ) : topEntities.length > 0 ? (
                <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
                  {topEntities.map((e, i) => (
                    <Box
                      key={`${e.entity_type}-${e.entity_text}`}
                      sx={{
                        display: "flex",
                        alignItems: "center",
                        gap: 1,
                        p: 1,
                        borderRadius: 2,
                        bgcolor: alpha(theme.palette.primary.main, i < 3 ? 0.06 : 0.02),
                      }}
                    >
                      <Typography
                        variant="caption"
                        sx={{
                          width: 22,
                          fontWeight: 700,
                          color: i < 3 ? "primary.main" : "text.disabled",
                          textAlign: "center",
                        }}
                      >
                        {i + 1}
                      </Typography>
                      <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography
                          variant="body2"
                          sx={{
                            fontWeight: 600,
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {e.entity_text}
                        </Typography>
                      </Box>
                      <Chip
                        icon={entityTypeIcon(e.entity_type)}
                        label={e.entity_type}
                        size="small"
                        color={entityTypeColor(e.entity_type)}
                        variant="outlined"
                        sx={{ minWidth: 65 }}
                      />
                      <Typography
                        variant="caption"
                        sx={{ fontWeight: 700, minWidth: 28, textAlign: "right" }}
                      >
                        {e.count}
                      </Typography>
                    </Box>
                  ))}
                </Box>
              ) : (
                <Typography color="text.secondary" sx={{ py: 4, textAlign: "center" }}>
                  No entities found
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
}
