import { useEffect, useState, useCallback, useRef, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import {
  Box,
  Card,
  CardContent,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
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
  Chip,
} from "@mui/material";
import SearchIcon from "@mui/icons-material/Search";
import ClearIcon from "@mui/icons-material/Clear";
import CloseIcon from "@mui/icons-material/Close";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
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
  getEntityPortalMatrix,
  type EntityTrends,
  type EntityFacet,
  type EntityPortalMatrix,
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
  { value: 30, label: "1m" },
  { value: 180, label: "6m" },
  { value: 365, label: "1y" },
  { value: 730, label: "2y" },
];

const LINE_COLORS = [
  "#2563eb", "#db2777", "#16a34a", "#d97706", "#7c3aed",
  "#0891b2", "#dc2626", "#65a30d",
];

const MAX_SELECTED = 8;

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

export default function Trends() {
  const theme = useTheme();
  const navigate = useNavigate();
  const [entityType, setEntityType] = useState("");
  const [days, setDays] = useState(30);
  const [mode, setMode] = useState<"mentions" | "share_of_voice">("mentions");
  const [trends, setTrends] = useState<EntityTrends | null>(null);
  const [sidebarEntities, setSidebarEntities] = useState<EntityFacet[]>([]);
  const [selectedEntities, setSelectedEntities] = useState<string[]>(() => {
    const entity = new URLSearchParams(window.location.search).get("entity");
    return entity ? [entity] : [];
  });
  const [chartLoading, setChartLoading] = useState(true);
  const [chartError, setChartError] = useState<string | null>(null);
  const [sidebarLoading, setSidebarLoading] = useState(true);
  const [entitySearch, setEntitySearch] = useState("");
  const [heatmap, setHeatmap] = useState<EntityPortalMatrix | null>(null);
  const [heatmapLoading, setHeatmapLoading] = useState(true);
  const chartRequestId = useRef(0);
  const sidebarRequestId = useRef(0);

  const chartText = theme.palette.text.secondary;
  const gridColor = theme.palette.divider;

  // Map entity name → stable color index (based on selection order)
  const colorMap = useRef<Map<string, number>>(new Map());
  const getColor = useCallback((name: string) => {
    if (!colorMap.current.has(name)) {
      colorMap.current.set(name, colorMap.current.size % LINE_COLORS.length);
    }
    return LINE_COLORS[colorMap.current.get(name)!];
  }, []);

  // ── Effect 1: Reset state when entity type changes ──
  // No API calls here — downstream effects handle loading.
  // Track previous value so we only reset on actual user-driven changes, not on mount.
  const prevEntityType = useRef(entityType);
  useEffect(() => {
    if (prevEntityType.current === entityType) return;
    prevEntityType.current = entityType;
    setEntitySearch("");
    setSelectedEntities([]);
    setTrends(null);
    colorMap.current.clear();
  }, [entityType]);

  // ── Effect 2: Load chart (single source of truth) ──
  // Fires when selection, days, or entityType changes.
  // On entityType change, React 18 batches the reset from Effect 1,
  // so this may fire twice (once stale, once correct) — requestId deduplicates.
  useEffect(() => {
    const requestId = ++chartRequestId.current;
    setChartLoading(true);

    setChartError(null);

    getEntityTrends(
      days,
      entityType || undefined,
      MAX_SELECTED,
      selectedEntities.length > 0 ? selectedEntities : undefined,
      mode,
    )
      .then((t) => {
        if (requestId !== chartRequestId.current) return;
        setTrends(t);
        setChartLoading(false);
      })
      .catch((err) => {
        if (requestId !== chartRequestId.current) return;
        console.warn("Failed to load chart data:", err);
        setTrends(null);
        setChartError("Failed to load trend data. Try a shorter time range.");
        setChartLoading(false);
      });
  }, [selectedEntities, days, entityType, mode]);

  // ── Effect 3: Load sidebar (debounced search + entityType) ──
  // Immediate when search is empty (covers entityType resets), debounced otherwise.
  useEffect(() => {
    const requestId = ++sidebarRequestId.current;
    const delay = entitySearch ? 300 : 0;

    const timer = setTimeout(() => {
      setSidebarLoading(true);
      getEntityFacets(entityType || undefined, 30, entitySearch || undefined)
        .then((facets) => {
          if (requestId !== sidebarRequestId.current) return;
          setSidebarEntities(facets);
          setSidebarLoading(false);
        })
        .catch((err) => {
          if (requestId !== sidebarRequestId.current) return;
          console.warn("Failed to load sidebar entities:", err);
          setSidebarLoading(false);
        });
    }, delay);

    return () => clearTimeout(timer);
  }, [entitySearch, entityType]);

  // ── Effect 4: Load heatmap data ──
  useEffect(() => {
    setHeatmapLoading(true);
    getEntityPortalMatrix(days, entityType || undefined, 10)
      .then((data) => {
        setHeatmap(data);
        setHeatmapLoading(false);
      })
      .catch(() => {
        setHeatmap(null);
        setHeatmapLoading(false);
      });
  }, [days, entityType]);

  const toggleEntity = useCallback((name: string) => {
    setSelectedEntities((prev) => {
      if (prev.includes(name)) return prev.filter((n) => n !== name);
      if (prev.length >= MAX_SELECTED) return prev;
      return [...prev, name];
    });
  }, []);

  const entityTypeColor = (type: string) => {
    switch (type) {
      case "PER": return "primary" as const;
      case "ORG": return "secondary" as const;
      case "LOC": return "success" as const;
      default: return "default" as const;
    }
  };

  // Entity names to render in the chart — verified against actual series keys.
  const chartEntities = useMemo(() => {
    if (!trends || trends.series.length === 0) return [];
    const candidates = selectedEntities.length > 0
      ? selectedEntities
      : (trends.entities ?? []);
    // Check all rows, not just the first — an entity may have zero mentions
    // on day 1 but data on later days.
    const allKeys = new Set(trends.series.flatMap((row) => Object.keys(row)));
    return candidates.filter((name) => allKeys.has(name));
  }, [selectedEntities, trends]);

  return (
    <Box>
      {/* Header */}
      <Box className="animate-in stagger-1" sx={{ mb: 4 }}>
        <Typography variant="h4">Entity Trends</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          Track how people, organizations, and places trend in the news
        </Typography>
      </Box>

      {/* Filters */}
      <Box className="animate-in stagger-2" sx={{ display: "flex", gap: 2, mb: 3, flexWrap: "wrap", alignItems: "center" }}>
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

        <ToggleButtonGroup
          value={mode}
          exclusive
          onChange={(_, v) => v !== null && setMode(v)}
          size="small"
        >
          <ToggleButton value="mentions" sx={{ px: 2 }}>
            Mentions
          </ToggleButton>
          <ToggleButton value="share_of_voice" sx={{ px: 2 }}>
            Share of Voice
          </ToggleButton>
        </ToggleButtonGroup>

        <Tooltip
          title="Share of Voice shows what percentage of all news articles mention each entity. This helps compare attention fairly — even on days with more or less news overall."
          arrow
          placement="right"
        >
          <InfoOutlinedIcon fontSize="small" sx={{ color: "text.secondary", cursor: "help" }} />
        </Tooltip>
      </Box>

      <Grid container spacing={3} className="animate-in stagger-3">
        {/* Trend chart */}
        <Grid size={{ xs: 12, md: 8 }}>
          <Card>
            <CardContent sx={{ p: 3 }}>
              <Typography variant="h6" sx={{ mb: 2 }}>
                {mode === "share_of_voice" ? "Share of Voice Over Time" : "Mentions Over Time"}
                {selectedEntities.length > 0 && (
                  <Typography component="span" variant="body2" color="text.secondary" sx={{ ml: 1 }}>
                    — {selectedEntities.length} selected
                  </Typography>
                )}
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 2, mt: -1 }}>
                {mode === "share_of_voice"
                  ? "Percentage of all news articles that mention each entity per day"
                  : "How many times each entity was mentioned in the news per day"}
              </Typography>
              {chartError ? (
                <Typography color="error" sx={{ py: 8, textAlign: "center" }}>
                  {chartError}
                </Typography>
              ) : !trends ? (
                <Skeleton variant="rounded" height={350} />
              ) : trends.series.length > 0 ? (
                <Box sx={{ position: "relative" }}>
                  {chartLoading && (
                    <Skeleton
                      variant="rounded"
                      height={350}
                      sx={{ position: "absolute", inset: 0, opacity: 0.5, zIndex: 1 }}
                    />
                  )}
                  <ResponsiveContainer width="100%" height={350}>
                    <LineChart data={trends.series}>
                      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                      <XAxis
                        dataKey="date"
                        tick={{ fill: chartText, fontSize: 12 }}
                        tickFormatter={(v) => formatDateTick(v, days)}
                      />
                      <YAxis
                        tick={{ fill: chartText, fontSize: 12 }}
                        allowDecimals={mode === "share_of_voice"}
                        label={
                          mode === "share_of_voice"
                            ? { value: "% of articles", angle: -90, position: "insideLeft", style: { fill: chartText, fontSize: 12 } }
                            : undefined
                        }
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
                        formatter={((value: number | string | undefined) =>
                          mode === "share_of_voice" ? `${value}%` : value
                        ) as never}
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
                          activeDot={{
                            r: 5,
                            cursor: "pointer",
                            // eslint-disable-next-line @typescript-eslint/no-explicit-any
                            onClick: (_: any, payload: any) => {
                              const date = payload?.payload?.date as string | undefined;
                              if (!date) return;
                              const resolvedType = entityType
                                || sidebarEntities.find(
                                  (e) => e.entity_text === name,
                                )?.entity_type
                                || "";
                              const params = new URLSearchParams({
                                entity_text: name,
                                ...(resolvedType && { entity_type: resolvedType }),
                                date_from: date,
                                date_to: date,
                              });
                              navigate(`/articles?${params.toString()}`);
                            },
                          }}
                        />
                      ))}
                    </LineChart>
                  </ResponsiveContainer>
                </Box>
              ) : chartLoading ? (
                <Skeleton variant="rounded" height={350} />
              ) : (
                <Typography color="text.secondary" sx={{ py: 8, textAlign: "center" }}>
                  No entity data for this period
                </Typography>
              )}
            </CardContent>
          </Card>

          {/* Selected entities chips */}
          {selectedEntities.length > 0 && (
            <Box sx={{ mt: 2, display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1 }}>
              <Typography variant="caption" color="text.secondary" sx={{ mr: 0.5 }}>
                Selected:
              </Typography>
              {selectedEntities.map((name) => (
                <Chip
                  key={name}
                  label={name}
                  size="small"
                  onDelete={() => toggleEntity(name)}
                  deleteIcon={<CloseIcon sx={{ fontSize: 14 }} />}
                  sx={{
                    borderLeft: `3px solid ${getColor(name)}`,
                    fontWeight: 500,
                  }}
                />
              ))}
              {selectedEntities.length > 1 && (
                <Chip
                  label="Clear all"
                  size="small"
                  variant="outlined"
                  onClick={() => {
                    setSelectedEntities([]);
                    colorMap.current.clear();
                  }}
                  sx={{ ml: 0.5 }}
                />
              )}
            </Box>
          )}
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

      {/* Portal Coverage Heatmap */}
      <Card sx={{ mt: 4 }}>
        <CardContent sx={{ p: 3 }}>
          <Typography variant="h6" sx={{ mb: 0.5 }}>
            Portal Coverage
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Which news portals write the most about each person or topic. Highlighted cells mean more coverage.
          </Typography>
          {heatmapLoading ? (
            <Skeleton variant="rounded" height={300} />
          ) : !heatmap || heatmap.matrix.length === 0 ? (
            <Typography color="text.secondary" sx={{ py: 6, textAlign: "center" }}>
              No entity data for this period
            </Typography>
          ) : (
            <Box sx={{ overflowX: "auto" }}>
              <Table size="small" sx={{ minWidth: 400 }}>
                <TableHead>
                  <TableRow>
                    <TableCell
                      sx={{
                        fontWeight: 700,
                        position: "sticky",
                        left: 0,
                        bgcolor: "background.paper",
                        zIndex: 1,
                      }}
                    >
                      Entity
                    </TableCell>
                    {heatmap.portals.map((portal) => (
                      <TableCell
                        key={portal}
                        align="center"
                        sx={{
                          fontWeight: 600,
                          fontSize: "0.75rem",
                          whiteSpace: "nowrap",
                          px: 1.5,
                        }}
                      >
                        {portal}
                      </TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {(() => {
                    const globalMax = Math.max(
                      ...heatmap.matrix.flatMap((row) =>
                        heatmap.portals.map((p) => (row[p] as number) || 0)
                      ),
                      1,
                    );
                    return heatmap.matrix.map((row) => {
                    const entity = row.entity as string;

                    return (
                      <TableRow key={entity}>
                        <TableCell
                          sx={{
                            fontWeight: 600,
                            fontSize: "0.85rem",
                            whiteSpace: "nowrap",
                            position: "sticky",
                            left: 0,
                            bgcolor: "background.paper",
                            zIndex: 1,
                          }}
                        >
                          {entity}
                        </TableCell>
                        {heatmap.portals.map((portal) => {
                          const value = (row[portal] as number) || 0;
                          const intensity = value / globalMax;
                          return (
                            <TableCell
                              key={portal}
                              align="center"
                              sx={{
                                bgcolor: value > 0
                                  ? alpha(theme.palette.primary.main, intensity * 0.4)
                                  : "transparent",
                                fontWeight: value > 0 ? 600 : 400,
                                fontSize: "0.8rem",
                                color: value > 0 ? "text.primary" : "text.disabled",
                                px: 1.5,
                                transition: "background-color 0.2s",
                              }}
                            >
                              {value > 0 ? value : "—"}
                            </TableCell>
                          );
                        })}
                      </TableRow>
                    );
                  });
                  })()}
                </TableBody>
              </Table>
            </Box>
          )}
        </CardContent>
      </Card>
    </Box>
  );
}
