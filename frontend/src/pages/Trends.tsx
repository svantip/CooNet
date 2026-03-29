import { useEffect, useState, useCallback, useRef } from "react";
import {
  Box,
  Card,
  CardContent,

  ToggleButton,
  ToggleButtonGroup,
  Typography,
  Skeleton,
  alpha,
  useTheme,
  TextField,
  InputAdornment,
  IconButton,
  Tooltip,
  Button,
} from "@mui/material";
import SearchIcon from "@mui/icons-material/Search";
import ClearIcon from "@mui/icons-material/Clear";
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

const MAX_SELECTED = 8;

export default function Trends() {
  const theme = useTheme();
  const [entityType, setEntityType] = useState("");
  const [days, setDays] = useState(30);
  const [trends, setTrends] = useState<EntityTrends | null>(null);
  const [sidebarEntities, setSidebarEntities] = useState<EntityFacet[]>([]);
  const [selectedEntities, setSelectedEntities] = useState<string[]>([]);
  const [chartLoading, setChartLoading] = useState(true);
  const [sidebarLoading, setSidebarLoading] = useState(true);
  const [entitySearch, setEntitySearch] = useState("");
  const searchDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const chartText = theme.palette.text.secondary;
  const gridColor = theme.palette.divider;

  // Map entity name → stable color index (based on selection order)
  const colorMap = useRef<Map<string, number>>(new Map());
  const getColor = (name: string) => {
    if (!colorMap.current.has(name)) {
      colorMap.current.set(name, colorMap.current.size % LINE_COLORS.length);
    }
    return LINE_COLORS[colorMap.current.get(name)!];
  };

  // Load sidebar entities (top or search results)
  const loadSidebar = useCallback(async (search: string, type: string) => {
    setSidebarLoading(true);
    try {
      const facets = await getEntityFacets(type || undefined, 30, search || undefined);
      setSidebarEntities(facets);
    } catch {
      // non-critical
    } finally {
      setSidebarLoading(false);
    }
  }, []);

  // Load chart data for the currently selected entities (or top 8 if none)
  const loadChart = useCallback(async (
    selected: string[],
    d: number,
    type: string,
  ) => {
    setChartLoading(true);
    try {
      const t = await getEntityTrends(
        d,
        type || undefined,
        MAX_SELECTED,
        selected.length > 0 ? selected : undefined,
      );
      setTrends(t);
    } catch {
      // non-critical
    } finally {
      setChartLoading(false);
    }
  }, []);

  // On mount and when type/days change: reload sidebar + chart
  useEffect(() => {
    setEntitySearch("");
    setSelectedEntities([]);
    colorMap.current.clear();
    loadSidebar("", entityType);
    loadChart([], days, entityType);
  }, [entityType, days, loadSidebar, loadChart]);

  // Debounced search → reload sidebar only
  useEffect(() => {
    if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    searchDebounceRef.current = setTimeout(() => {
      loadSidebar(entitySearch, entityType);
    }, 300);
    return () => {
      if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    };
  }, [entitySearch, entityType, loadSidebar]);

  const toggleEntity = (name: string) => {
    setSelectedEntities((prev) => {
      let next: string[];
      if (prev.includes(name)) {
        next = prev.filter((n) => n !== name);
      } else {
        if (prev.length >= MAX_SELECTED) return prev; // cap at 8
        // Assign color on first selection
        getColor(name);
        next = [...prev, name];
      }
      loadChart(next, days, entityType);
      return next;
    });
  };

  const entityTypeIcon = (type: string) => {
    switch (type) {
      case "PER": return <PersonIcon sx={{ fontSize: 14 }} />;
      case "ORG": return <BusinessIcon sx={{ fontSize: 14 }} />;
      case "LOC": return <PlaceIcon sx={{ fontSize: 14 }} />;
      default: return <LabelIcon sx={{ fontSize: 14 }} />;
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

  // The entity names actually shown in the chart
  const chartEntities = trends?.entities ?? [];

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
                {selectedEntities.length > 0 && (
                  <Typography component="span" variant="body2" color="text.secondary" sx={{ ml: 1 }}>
                    — {selectedEntities.length} selected
                  </Typography>
                )}
              </Typography>
              {chartLoading ? (
                <Skeleton variant="rounded" height={350} />
              ) : trends && trends.series.length > 0 ? (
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
                    <Legend wrapperStyle={{ fontSize: 12, color: chartText }} />
                    {chartEntities.map((name) => (
                      <Line
                        key={name}
                        type="monotone"
                        dataKey={name}
                        stroke={getColor(name)}
                        strokeWidth={2}
                        dot={false}
                        activeDot={{ r: 4 }}
                      />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              ) : (
                <Typography color="text.secondary" sx={{ py: 8, textAlign: "center" }}>
                  No entity data for this period
                </Typography>
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* Entity sidebar */}
        <Grid size={{ xs: 12, md: 4 }}>
          <Card sx={{ height: "100%" }}>
            <CardContent sx={{ p: 3 }}>
              <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", mb: 2 }}>
                <Typography variant="h6">Entities</Typography>
                {selectedEntities.length > 0 && (
                  <Typography variant="caption" color="text.secondary">
                    {selectedEntities.length}/{MAX_SELECTED} in chart
                  </Typography>
                )}
              </Box>

              {/* Search */}
              <TextField
                size="small"
                fullWidth
                placeholder="Search all entities…"
                value={entitySearch}
                onChange={(e) => setEntitySearch(e.target.value)}
                sx={{ mb: 2 }}
                slotProps={{
                  input: {
                    startAdornment: (
                      <InputAdornment position="start">
                        <SearchIcon fontSize="small" />
                      </InputAdornment>
                    ),
                    endAdornment: entitySearch ? (
                      <InputAdornment position="end">
                        <IconButton size="small" onClick={() => setEntitySearch("")}>
                          <ClearIcon fontSize="small" />
                        </IconButton>
                      </InputAdornment>
                    ) : null,
                  },
                }}
              />

              {sidebarLoading ? (
                <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
                  {Array.from({ length: 5 }).map((_, i) => (
                    <Skeleton key={i} variant="rounded" height={40} />
                  ))}
                </Box>
              ) : sidebarEntities.length === 0 ? (
                <Typography color="text.secondary" sx={{ py: 4, textAlign: "center" }}>
                  {entitySearch ? "No entities match your search" : "No entities found"}
                </Typography>
              ) : (
                <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
                  {sidebarEntities.slice(0, 5).map((e) => {
                    const isSelected = selectedEntities.includes(e.entity_text);
                    const isAtMax = selectedEntities.length >= MAX_SELECTED && !isSelected;
                    const color = isSelected ? getColor(e.entity_text) : undefined;

                    return (
                      <Tooltip
                        key={`${e.entity_type}-${e.entity_text}`}
                        title={isAtMax ? `Max ${MAX_SELECTED} entities in chart` : ""}
                        placement="left"
                      >
                        <Box
                          onClick={() => !isAtMax && toggleEntity(e.entity_text)}
                          sx={{
                            display: "flex",
                            alignItems: "center",
                            gap: 1.5,
                            px: 1.5,
                            py: 1.25,
                            borderRadius: 1,
                            cursor: isAtMax ? "default" : "pointer",
                            border: "1px solid",
                            borderColor: isSelected
                              ? color!
                              : theme.palette.divider,
                            bgcolor: isSelected
                              ? alpha(color!, 0.08)
                              : "transparent",
                            transition: "border-color 0.15s, background-color 0.15s",
                            "&:hover": !isAtMax ? {
                              borderColor: isSelected ? color! : theme.palette.text.disabled,
                              bgcolor: isSelected
                                ? alpha(color!, 0.13)
                                : alpha(theme.palette.action.hover, 0.6),
                            } : {},
                          }}
                        >
                          {/* Color indicator bar */}
                          <Box
                            sx={{
                              width: 3,
                              height: 28,
                              borderRadius: 0.5,
                              flexShrink: 0,
                              bgcolor: isSelected ? color! : theme.palette.divider,
                              transition: "background-color 0.15s",
                            }}
                          />

                          {/* Name */}
                          <Typography
                            variant="body2"
                            sx={{
                              flex: 1,
                              fontWeight: isSelected ? 600 : 400,
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                              color: isAtMax
                                ? "text.disabled"
                                : isSelected
                                ? "text.primary"
                                : "text.secondary",
                            }}
                          >
                            {e.entity_text}
                          </Typography>

                          {/* Type badge */}
                          <Typography
                            variant="caption"
                            sx={{
                              px: 0.75,
                              py: 0.25,
                              borderRadius: 0.5,
                              fontWeight: 600,
                              fontSize: "0.65rem",
                              letterSpacing: 0.5,
                              color: isAtMax ? "text.disabled" : entityTypeColor(e.entity_type) === "primary"
                                ? "primary.main"
                                : entityTypeColor(e.entity_type) === "secondary"
                                ? "secondary.main"
                                : "success.main",
                              bgcolor: isAtMax ? "transparent" : entityTypeColor(e.entity_type) === "primary"
                                ? alpha(theme.palette.primary.main, 0.1)
                                : entityTypeColor(e.entity_type) === "secondary"
                                ? alpha(theme.palette.secondary.main, 0.1)
                                : alpha(theme.palette.success.main, 0.1),
                            }}
                          >
                            {e.entity_type}
                          </Typography>

                          {/* Count */}
                          <Typography
                            variant="caption"
                            sx={{
                              fontWeight: 600,
                              minWidth: 30,
                              textAlign: "right",
                              color: isAtMax ? "text.disabled" : "text.secondary",
                            }}
                          >
                            {e.count.toLocaleString()}
                          </Typography>
                        </Box>
                      </Tooltip>
                    );
                  })}
                </Box>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
}
