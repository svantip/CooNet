import { useEffect, useLayoutEffect, useState, useRef, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import {
  Box,
  Card,
  CardContent,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
  Skeleton,
  useTheme,
  Chip,
  Button,
  Tooltip,
  IconButton,
  CircularProgress,
  alpha,
} from "@mui/material";
import Grid from "@mui/material/Grid2";
import PersonIcon from "@mui/icons-material/Person";
import BusinessIcon from "@mui/icons-material/Business";
import PlaceIcon from "@mui/icons-material/Place";
import LabelIcon from "@mui/icons-material/Label";
import RestartAltIcon from "@mui/icons-material/RestartAlt";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import CloseIcon from "@mui/icons-material/Close";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import ArticleIcon from "@mui/icons-material/Article";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import {
  getEntityGraph,
  getEntityCoOccurrences,
  getArticles,
  type GraphNode,
  type EntityGraphData,
  type Article,
} from "../api/client";

/* ── constants ────────────────────────────────────── */

const ENTITY_TYPES = [
  { value: "", label: "All", icon: <LabelIcon fontSize="small" /> },
  { value: "PER", label: "People", icon: <PersonIcon fontSize="small" /> },
  { value: "ORG", label: "Orgs", icon: <BusinessIcon fontSize="small" /> },
  { value: "LOC", label: "Locations", icon: <PlaceIcon fontSize="small" /> },
];

const TIME_RANGES = [
  { value: 7, label: "7d" },
  { value: 14, label: "14d" },
  { value: 30, label: "1m" },
  { value: 180, label: "6m" },
];

const LIMIT_OPTIONS = [15, 30, 50];

/* ── types ────────────────────────────────────────── */

interface GNode extends GraphNode {
  x?: number;
  y?: number;
  fx?: number | null;
  fy?: number | null;
  __neighbours?: Set<string>;
}

interface GLink {
  source: string | GNode;
  target: string | GNode;
  shared_articles: number;
}

interface GraphData {
  nodes: GNode[];
  links: GLink[];
}

/* ── helpers ──────────────────────────────────────── */

function nodeId(n: string | GNode): string {
  return typeof n === "object" ? n.id : n;
}

function nodeRadius(articleCount: number): number {
  return Math.max(6, Math.min(22, 4 + Math.log2(Math.max(1, articleCount))));
}

/** Resolve entity type → theme palette color */
function useTypeColors() {
  const theme = useTheme();
  return {
    PER: theme.palette.primary.main,     // blue
    ORG: theme.palette.secondary.main,   // pink
    LOC: theme.palette.success.main,     // green
    fallback: theme.palette.text.disabled,
  };
}

/** Pre-compute neighbour sets for highlight logic */
function buildNeighbours(data: GraphData) {
  const map = new Map<string, Set<string>>();
  for (const n of data.nodes) map.set(n.id, new Set());
  for (const l of data.links) {
    const s = nodeId(l.source);
    const t = nodeId(l.target);
    map.get(s)?.add(t);
    map.get(t)?.add(s);
  }
  for (const n of data.nodes) n.__neighbours = map.get(n.id);
  return data;
}

/* ── component ────────────────────────────────────── */

export default function EntityGraph() {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const typeColors = useTypeColors();
  const typeColor = (t: string) => typeColors[t as keyof typeof typeColors] ?? typeColors.fallback;

  const [entityType, setEntityType] = useState("");
  const [days, setDays] = useState(30);
  const [limit, setLimit] = useState(30);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [graphData, setGraphData] = useState<GraphData>({ nodes: [], links: [] });
  const [initialData, setInitialData] = useState<GraphData>({ nodes: [], links: [] });
  const [hoveredNode, setHoveredNode] = useState<string | null>(null);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<{ source: GNode; target: GNode; shared_articles: number } | null>(null);
  const [expanding, setExpanding] = useState(false);
  const [panelArticles, setPanelArticles] = useState<Article[]>([]);
  const [panelLoading, setPanelLoading] = useState(false);
  const navigate = useNavigate();

  // Derived: is the detail panel open?
  const panelOpen = selectedNode !== null || selectedEdge !== null;

  const containerRef = useRef<HTMLDivElement>(null);
  const fgRef = useRef<ForceGraphMethods | undefined>(undefined);
  const [dimensions, setDimensions] = useState<{ width: number; height: number } | null>(null);

  // The "active" node whose edges we highlight (hovered takes priority)
  const activeId = hoveredNode ?? selectedNode?.id ?? null;
  // For edge selection, both endpoints stay highlighted
  const activeEdgeIds = selectedEdge
    ? new Set([selectedEdge.source.id, selectedEdge.target.id])
    : null;
  const PANEL_MIN_WIDTH = 280;
  const PANEL_MAX_FRACTION = 0.6; // never wider than 60% of container
  const [panelWidth, setPanelWidth] = useState<number | null>(null); // null = use CSS default (33%)
  const isDragging = useRef(false);
  const cardRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  // Drag-to-resize handler
  const handleDragStart = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    isDragging.current = true;
    const startX = e.clientX;
    // Read actual rendered width of the panel at drag start
    const startWidth = panelRef.current?.getBoundingClientRect().width ?? 360;

    const onMouseMove = (ev: MouseEvent) => {
      if (!isDragging.current) return;
      const delta = startX - ev.clientX; // dragging left = wider panel
      const containerW = cardRef.current?.getBoundingClientRect().width ?? 1200;
      const maxW = containerW * PANEL_MAX_FRACTION;
      const newWidth = Math.max(PANEL_MIN_WIDTH, Math.min(startWidth + delta, maxW));
      setPanelWidth(newWidth);
    };

    const onMouseUp = () => {
      isDragging.current = false;
      document.removeEventListener("mousemove", onMouseMove);
      document.removeEventListener("mouseup", onMouseUp);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    };

    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    document.addEventListener("mousemove", onMouseMove);
    document.addEventListener("mouseup", onMouseUp);
  }, []);

  /* ── resize observer ─────────────────────────────── */
  useLayoutEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const measure = () => {
      const { width, height } = el.getBoundingClientRect();
      setDimensions((prev) => {
        const w = Math.floor(width);
        const h = Math.floor(height);
        if (prev && prev.width === w && prev.height === h) return prev;
        return { width: w, height: h };
      });
    };
    measure();
    const ro = new ResizeObserver(() => measure());
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  /* ── recenter on resize ─────────────────────────── */
  useEffect(() => {
    if (dimensions && fgRef.current) {
      fgRef.current.zoomToFit(400, 30);
    }
  }, [dimensions]);

  /* ── configure forces ────────────────────────────── */
  useEffect(() => {
    const fg = fgRef.current;
    if (!fg) return;
    fg.d3Force("charge")?.strength(-350);
    fg.d3Force("link")?.distance(90);
  });

  /* ── load graph data ─────────────────────────────── */
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setSelectedNode(null);
    setHoveredNode(null);
    getEntityGraph(days, entityType || undefined, limit)
      .then((data: EntityGraphData) => {
        if (cancelled) return;
        const gd = buildNeighbours({
          nodes: data.nodes,
          links: data.edges.map((e) => ({ ...e })),
        });
        setGraphData(gd);
        setInitialData(gd);
        setLoading(false);
        setTimeout(() => fgRef.current?.zoomToFit(400, 30), 300);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err?.message || "Failed to load graph");
        setLoading(false);
      });
    return () => { cancelled = true; };
  }, [days, entityType, limit]);

  /* ── fetch articles for detail panel ─────────────── */
  useEffect(() => {
    if (selectedEdge) {
      setPanelLoading(true);
      getArticles({
        entity_text: selectedEdge.source.entity_text,
        entity_text_2: selectedEdge.target.entity_text,
        page_size: 8,
      })
        .then((res) => setPanelArticles(res.items))
        .catch(() => setPanelArticles([]))
        .finally(() => setPanelLoading(false));
    } else if (selectedNode) {
      setPanelLoading(true);
      getArticles({
        entity_text: selectedNode.entity_text,
        entity_type: selectedNode.entity_type,
        page_size: 8,
      })
        .then((res) => setPanelArticles(res.items))
        .catch(() => setPanelArticles([]))
        .finally(() => setPanelLoading(false));
    } else {
      setPanelArticles([]);
    }
  }, [selectedNode, selectedEdge]);

  /* ── node click → expand ─────────────────────────── */
  const handleNodeClick = useCallback(
    (node: any) => {
      const gn = node as GNode;
      setSelectedNode(gn);
      setSelectedEdge(null);
      if (expanding) return;
      setExpanding(true);
      getEntityCoOccurrences(gn.entity_text, undefined, 10, days)
        .then((resp) => {
          setGraphData((prev) => {
            const existingIds = new Set(prev.nodes.map((n) => n.id));
            const existingEdges = new Set(prev.links.map((l) => {
              const s = nodeId(l.source);
              const t = nodeId(l.target);
              return [s, t].sort().join("||");
            }));

            const newNodes: GNode[] = [];
            const newLinks: GLink[] = [];

            for (const co of resp.co_occurrences) {
              const coId = `${co.entity_type}::${co.entity_text}`;
              if (!existingIds.has(coId)) {
                // Position new nodes near the clicked node so they ease in smoothly
                const angle = Math.random() * 2 * Math.PI;
                const dist = 40 + Math.random() * 30;
                newNodes.push({
                  id: coId,
                  entity_text: co.entity_text,
                  entity_type: co.entity_type,
                  article_count: co.article_count,
                  x: (gn.x ?? 0) + Math.cos(angle) * dist,
                  y: (gn.y ?? 0) + Math.sin(angle) * dist,
                });
                existingIds.add(coId);
              }
              const edgeKey = [gn.id, coId].sort().join("||");
              if (!existingEdges.has(edgeKey)) {
                const [s, t] = [gn.id, coId].sort();
                newLinks.push({ source: s, target: t, shared_articles: co.shared_articles });
                existingEdges.add(edgeKey);
              }
            }

            if (newNodes.length === 0 && newLinks.length === 0) return prev;

            return buildNeighbours({
              nodes: [...prev.nodes, ...newNodes],
              links: [...prev.links, ...newLinks],
            });
          });
        })
        .catch(() => {})
        .finally(() => setExpanding(false));
    },
    [days, expanding],
  );

  const handleEdgeClick = useCallback((link: any) => {
    const l = link as GLink;
    const source = (typeof l.source === "object" ? l.source : graphData.nodes.find((n) => n.id === l.source)) as GNode;
    const target = (typeof l.target === "object" ? l.target : graphData.nodes.find((n) => n.id === l.target)) as GNode;
    if (source && target) {
      setSelectedEdge({ source, target, shared_articles: l.shared_articles });
      setSelectedNode(null);
    }
  }, [graphData.nodes]);

  const handleClosePanel = () => {
    setSelectedNode(null);
    setSelectedEdge(null);
    setPanelWidth(null); // reset to default 1/3 for next open
  };

  const handleReset = () => {
    setGraphData(buildNeighbours({ ...initialData, nodes: [...initialData.nodes], links: [...initialData.links] }));
    setSelectedNode(null);
    setSelectedEdge(null);
    setHoveredNode(null);
    setTimeout(() => fgRef.current?.zoomToFit(400, 60), 100);
  };

  /* ── custom node paint ───────────────────────────── */
  const paintNode = useCallback(
    (node: any, ctx: CanvasRenderingContext2D, globalScale: number) => {
      const n = node as GNode;
      if (n.x == null || n.y == null) return;
      const r = nodeRadius(n.article_count);
      const color = typeColor(n.entity_type);
      const isEdgeEndpoint = activeEdgeIds?.has(n.id) ?? false;
      const isActive = activeId === n.id || isEdgeEndpoint;
      const isNeighbour = activeId ? (n.__neighbours?.has(activeId) || false) : false;
      const hasHighlight = activeId !== null || activeEdgeIds !== null;
      const dimmed = hasHighlight && !isActive && !isNeighbour;
      const nodeAlpha = dimmed ? 0.15 : 1;

      ctx.globalAlpha = nodeAlpha;

      // Outer glow for active/neighbour nodes
      if (isActive || isNeighbour) {
        ctx.save();
        ctx.shadowColor = color;
        ctx.shadowBlur = isActive ? 20 : 10;
        ctx.beginPath();
        ctx.arc(n.x!, n.y!, r + (isActive ? 3 : 1), 0, 2 * Math.PI);
        ctx.fillStyle = alpha(color, isActive ? 0.2 : 0.1);
        ctx.fill();
        ctx.restore();
      }

      // Main circle with gradient fill
      const grad = ctx.createRadialGradient(
        n.x! - r * 0.3, n.y! - r * 0.3, 0,
        n.x!, n.y!, r,
      );
      grad.addColorStop(0, alpha(color, 0.9));
      grad.addColorStop(1, color);
      ctx.beginPath();
      ctx.arc(n.x!, n.y!, r, 0, 2 * Math.PI);
      ctx.fillStyle = grad;
      ctx.fill();

      // Subtle inner highlight (top-left shine)
      ctx.beginPath();
      ctx.arc(n.x! - r * 0.25, n.y! - r * 0.25, r * 0.4, 0, 2 * Math.PI);
      ctx.fillStyle = "rgba(255,255,255,0.2)";
      ctx.fill();

      // Border
      ctx.beginPath();
      ctx.arc(n.x!, n.y!, r, 0, 2 * Math.PI);
      ctx.strokeStyle = isDark ? alpha(color, 0.5) : alpha(color, 0.3);
      ctx.lineWidth = isActive ? 2.5 : 1;
      ctx.stroke();

      // Label with background pill
      const fontSize = Math.max(3.5, Math.min(5, 14 / globalScale));
      ctx.font = `600 ${fontSize}px "Inter", "Roboto", sans-serif`;
      const label = n.entity_text;
      const textWidth = ctx.measureText(label).width;
      const labelY = n.y! + r + fontSize * 0.4 + 2;
      const padX = fontSize * 0.4;
      const padY = fontSize * 0.25;

      // Pill background
      const bgAlpha = dimmed ? 0.05 : (isDark ? 0.75 : 0.85);
      ctx.fillStyle = isDark
        ? `rgba(15, 23, 42, ${bgAlpha})`   // matches dark bg #0f172a
        : `rgba(255, 255, 255, ${bgAlpha})`;
      const pillW = textWidth + padX * 2;
      const pillH = fontSize + padY * 2;
      const pillR = pillH / 2;
      ctx.beginPath();
      ctx.roundRect(
        n.x! - pillW / 2, labelY - padY,
        pillW, pillH,
        pillR,
      );
      ctx.fill();

      // Text — uses theme-matching colors
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillStyle = dimmed
        ? (isDark ? "rgba(241,245,249,0.15)" : "rgba(30,41,59,0.15)")
        : (isDark ? "#f1f5f9" : "#1e293b");  // matches theme text colors
      ctx.fillText(label, n.x!, labelY);

      ctx.globalAlpha = 1;
    },
    [activeId, activeEdgeIds, isDark, typeColor],
  );

  /* ── custom link paint ───────────────────────────── */
  const paintLink = useCallback(
    (link: any, ctx: CanvasRenderingContext2D) => {
      const s = link.source as GNode;
      const t = link.target as GNode;
      if (s.x == null || s.y == null || t.x == null || t.y == null) return;

      const sId = s.id;
      const tId = t.id;
      const isNodeHighlighted = activeId !== null && (sId === activeId || tId === activeId);
      const isEdgeHighlighted = activeEdgeIds !== null && activeEdgeIds.has(sId) && activeEdgeIds.has(tId);

      if (!isNodeHighlighted && !isEdgeHighlighted) return;

      const width = Math.max(1.5, Math.min(5, Math.sqrt(link.shared_articles) * 0.7));
      const sourceColor = typeColor(sId === activeId ? s.entity_type : t.entity_type);
      const targetColor = typeColor(tId === activeId ? t.entity_type : s.entity_type);

      // Gradient edge between source and target type colors
      const grad = ctx.createLinearGradient(s.x, s.y!, t.x, t.y!);
      grad.addColorStop(0, alpha(sourceColor, 0.5));
      grad.addColorStop(1, alpha(targetColor, 0.5));

      ctx.beginPath();
      ctx.moveTo(s.x, s.y!);
      ctx.lineTo(t.x, t.y!);
      ctx.strokeStyle = grad;
      ctx.lineWidth = width;
      ctx.lineCap = "round";
      ctx.stroke();

      // Shared article count badge on edge
      if (link.shared_articles > 5) {
        const midX = (s.x + t.x) / 2;
        const midY = (s.y! + t.y!) / 2;
        const fontSize = 3;
        ctx.font = `600 ${fontSize}px "Inter", sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = isDark ? "rgba(241,245,249,0.5)" : "rgba(30,41,59,0.4)";
        ctx.fillText(String(link.shared_articles), midX, midY);
      }
    },
    [activeId, activeEdgeIds, isDark, typeColor],
  );

  const isExpanded = graphData.nodes.length > initialData.nodes.length;

  return (
    <Box sx={{ display: "flex", flexDirection: "column", height: "calc(100vh - 64px - 48px)", minHeight: 400 }}>
      {/* Header */}
      <Box className="animate-in stagger-1" sx={{ mb: 3 }}>
        <Typography variant="h5" fontWeight={700}>
          Entity Graph
        </Typography>
        <Typography variant="body2" color="text.secondary">
          Co-occurrence network — hover over a node to see its connections
        </Typography>
      </Box>

      {/* Filters */}
      <Grid container spacing={2} sx={{ mb: 3 }} alignItems="center">
        <Grid>
          <ToggleButtonGroup
            size="small"
            exclusive
            value={entityType}
            onChange={(_, v) => v !== null && setEntityType(v)}
          >
            {ENTITY_TYPES.map((t) => (
              <ToggleButton key={t.value} value={t.value}>
                {t.icon}&nbsp;{t.label}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Grid>
        <Grid>
          <ToggleButtonGroup
            size="small"
            exclusive
            value={days}
            onChange={(_, v) => v !== null && setDays(v)}
          >
            {TIME_RANGES.map((t) => (
              <ToggleButton key={t.value} value={t.value}>
                {t.label}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Grid>
        <Grid>
          <ToggleButtonGroup
            size="small"
            exclusive
            value={limit}
            onChange={(_, v) => v !== null && setLimit(v)}
          >
            {LIMIT_OPTIONS.map((l) => (
              <ToggleButton key={l} value={l}>
                {l}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </Grid>
        {isExpanded && (
          <Grid>
            <Button size="small" variant="outlined" startIcon={<RestartAltIcon />} onClick={handleReset}>
              Reset
            </Button>
          </Grid>
        )}
      </Grid>

      {/* Graph */}
      <Card ref={cardRef} className="animate-in stagger-2" sx={{ position: "relative", overflow: "hidden", flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
        {/* Gradient accent strip — matches Dashboard stat cards */}
        <Box
          sx={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: 4,
            background: `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
            zIndex: 1,
          }}
        />
        <CardContent sx={{ p: 0, "&:last-child": { pb: 0 }, flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
          <Box sx={{ display: "flex", flex: 1, minHeight: 0, overflow: "hidden" }}>
          {/* Graph area */}
          <Box
            ref={containerRef}
            sx={{
              flex: 1,
              minWidth: 0,
              height: "100%",
              position: "relative",
              overflow: "hidden",
              "& > div:first-child": { width: "100%", height: "100%" },
              "& canvas": { display: "block" },
              transition: "flex 0.3s ease",
              backgroundImage: isDark
                ? `radial-gradient(ellipse at 30% 40%, ${alpha(theme.palette.primary.main, 0.06)} 0%, transparent 60%), radial-gradient(ellipse at 70% 70%, ${alpha(theme.palette.secondary.main, 0.04)} 0%, transparent 60%)`
                : `radial-gradient(ellipse at 30% 40%, ${alpha(theme.palette.primary.main, 0.04)} 0%, transparent 60%), radial-gradient(ellipse at 70% 70%, ${alpha(theme.palette.secondary.main, 0.03)} 0%, transparent 60%)`,
            }}
          >
            {loading ? (
              <Skeleton variant="rounded" sx={{ width: "100%", height: "100%" }} />
            ) : error ? (
              <Box sx={{ p: 4, textAlign: "center" }}>
                <Typography color="error">{error}</Typography>
              </Box>
            ) : graphData.nodes.length === 0 ? (
              <Box sx={{ p: 4, textAlign: "center" }}>
                <Typography color="text.secondary">No entities found for the selected filters.</Typography>
              </Box>
            ) : dimensions && (
              <>
                <ForceGraph2D
                  ref={fgRef as any}
                  graphData={graphData}
                  width={dimensions.width}
                  height={dimensions.height}
                  backgroundColor="transparent"
                  nodeCanvasObject={paintNode}
                  nodePointerAreaPaint={(node: any, color, ctx) => {
                    const r = nodeRadius(node.article_count) + 6;
                    ctx.beginPath();
                    ctx.arc(node.x, node.y, r, 0, 2 * Math.PI);
                    ctx.fillStyle = color;
                    ctx.fill();
                  }}
                  linkCanvasObject={paintLink}
                  linkPointerAreaPaint={(link: any, color, ctx) => {
                    const s = link.source as GNode;
                    const t = link.target as GNode;
                    if (s.x == null || s.y == null || t.x == null || t.y == null) return;
                    // Only make highlighted (visible) edges clickable
                    const sId = s.id;
                    const tId = t.id;
                    const visible = (activeId !== null && (sId === activeId || tId === activeId))
                      || (activeEdgeIds !== null && activeEdgeIds.has(sId) && activeEdgeIds.has(tId));
                    if (!visible) return;
                    ctx.beginPath();
                    ctx.moveTo(s.x, s.y);
                    ctx.lineTo(t.x, t.y);
                    ctx.strokeStyle = color;
                    ctx.lineWidth = 8;
                    ctx.stroke();
                  }}
                  onNodeClick={handleNodeClick}
                  onLinkClick={handleEdgeClick}
                  onNodeHover={(node: any) => setHoveredNode(node ? node.id : null)}
                  onBackgroundClick={() => { handleClosePanel(); setHoveredNode(null); }}
                  nodeLabel=""
                  cooldownTicks={200}
                  d3AlphaDecay={0.025}
                  d3VelocityDecay={0.35}
                  onEngineStop={() => fgRef.current?.zoomToFit(400, 50)}
                />

                {/* Legend */}
                <Box
                  sx={{
                    position: "absolute",
                    bottom: 16,
                    left: 16,
                    display: "flex",
                    gap: 0.75,
                    bgcolor: alpha(theme.palette.background.paper, 0.92),
                    backdropFilter: "blur(12px)",
                    borderRadius: 3,
                    px: 2,
                    py: 0.75,
                    border: `1px solid ${theme.palette.divider}`,
                    boxShadow: isDark
                      ? "0 2px 8px rgba(0,0,0,0.3)"
                      : "0 2px 8px rgba(0,0,0,0.06)",
                  }}
                >
                  {[
                    { type: "PER", label: "Person" },
                    { type: "ORG", label: "Organization" },
                    { type: "LOC", label: "Location" },
                  ].map((l) => (
                    <Chip
                      key={l.type}
                      size="small"
                      label={l.label}
                      icon={
                        <Box
                          component="span"
                          sx={{
                            width: 8,
                            height: 8,
                            borderRadius: "50%",
                            bgcolor: typeColor(l.type),
                            display: "inline-block",
                            ml: 0.5,
                          }}
                        />
                      }
                      sx={{
                        bgcolor: alpha(typeColor(l.type), 0.08),
                        color: "text.secondary",
                        fontWeight: 500,
                        fontSize: 11,
                        height: 24,
                      }}
                    />
                  ))}
                </Box>

                {/* Hover tooltip */}
                {hoveredNode && (() => {
                  const n = graphData.nodes.find((nd) => nd.id === hoveredNode);
                  if (!n) return null;
                  const neighbours = n.__neighbours?.size ?? 0;
                  const nColor = typeColor(n.entity_type);
                  return (
                    <Box
                      sx={{
                        position: "absolute",
                        top: 12,
                        left: 16,
                        bgcolor: alpha(theme.palette.background.paper, 0.95),
                        backdropFilter: "blur(12px)",
                        borderRadius: 3,
                        px: 2,
                        py: 1.25,
                        border: `1px solid ${theme.palette.divider}`,
                        borderLeft: `3px solid ${nColor}`,
                        pointerEvents: "none",
                        minWidth: 180,
                        boxShadow: isDark
                          ? "0 4px 12px rgba(0,0,0,0.4)"
                          : "0 4px 12px rgba(0,0,0,0.08)",
                      }}
                    >
                      <Box sx={{ display: "flex", alignItems: "center", gap: 1, mb: 0.25 }}>
                        <Typography variant="subtitle2" fontWeight={700}>{n.entity_text}</Typography>
                        <Chip
                          label={n.entity_type}
                          size="small"
                          sx={{ height: 18, fontSize: 10, fontWeight: 700, bgcolor: alpha(nColor, 0.12), color: nColor }}
                        />
                      </Box>
                      <Typography variant="caption" color="text.secondary" component="div">
                        {n.article_count.toLocaleString()} articles &middot; {neighbours} connections
                      </Typography>
                    </Box>
                  );
                })()}

                {/* Hint */}
                {!panelOpen && (
                  <Box sx={{ position: "absolute", top: 12, right: 16 }}>
                    <Tooltip title="Hover to highlight connections. Click a node to see articles.">
                      <InfoOutlinedIcon sx={{ color: "text.disabled", fontSize: 18 }} />
                    </Tooltip>
                  </Box>
                )}
              </>
            )}
          </Box>

          {/* ── Detail panel (flex sibling) ──────────── */}
          {panelOpen && (<>
            {/* Drag handle */}
            <Box
              onMouseDown={handleDragStart}
              sx={{
                width: 6,
                flexShrink: 0,
                cursor: "col-resize",
                bgcolor: "transparent",
                position: "relative",
                zIndex: 2,
                "&:hover, &:active": {
                  "& > div": { opacity: 1 },
                },
              }}
            >
              <Box
                sx={{
                  position: "absolute",
                  top: 0,
                  bottom: 0,
                  left: 2,
                  width: 2,
                  bgcolor: theme.palette.primary.main,
                  borderRadius: 1,
                  opacity: 0,
                  transition: "opacity 0.15s",
                }}
              />
            </Box>
            <Box
              ref={panelRef}
              sx={{
                width: panelWidth !== null ? panelWidth : "33%",
                minWidth: PANEL_MIN_WIDTH,
                maxWidth: `${PANEL_MAX_FRACTION * 100}%`,
                flexShrink: 0,
                height: "100%",
                bgcolor: theme.palette.background.paper,
                borderLeft: `1px solid ${theme.palette.divider}`,
                display: "flex",
                flexDirection: "column",
                overflow: "hidden",
              }}
            >
                    {/* Panel header */}
                    <Box sx={{ px: 2, py: 1.5, borderBottom: `1px solid ${theme.palette.divider}`, display: "flex", alignItems: "center", gap: 1 }}>
                      {selectedEdge ? (
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                          <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexWrap: "wrap" }}>
                            <Chip label={selectedEdge.source.entity_text} size="small" sx={{ fontWeight: 700, bgcolor: alpha(typeColor(selectedEdge.source.entity_type), 0.12), color: typeColor(selectedEdge.source.entity_type) }} />
                            <Typography variant="caption" color="text.secondary">&amp;</Typography>
                            <Chip label={selectedEdge.target.entity_text} size="small" sx={{ fontWeight: 700, bgcolor: alpha(typeColor(selectedEdge.target.entity_type), 0.12), color: typeColor(selectedEdge.target.entity_type) }} />
                          </Box>
                          <Typography variant="caption" color="text.secondary">
                            {selectedEdge.shared_articles} shared articles
                          </Typography>
                        </Box>
                      ) : selectedNode ? (
                        <Box sx={{ flex: 1, minWidth: 0 }}>
                          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                            <Typography variant="subtitle2" fontWeight={700} noWrap>{selectedNode.entity_text}</Typography>
                            <Chip label={selectedNode.entity_type} size="small" sx={{ height: 18, fontSize: 10, fontWeight: 700, bgcolor: alpha(typeColor(selectedNode.entity_type), 0.12), color: typeColor(selectedNode.entity_type) }} />
                          </Box>
                          <Typography variant="caption" color="text.secondary">
                            {selectedNode.article_count.toLocaleString()} articles
                          </Typography>
                        </Box>
                      ) : null}
                      <IconButton size="small" onClick={handleClosePanel} sx={{ ml: "auto" }}>
                        <CloseIcon fontSize="small" />
                      </IconButton>
                    </Box>

                    {/* Action links */}
                    {selectedNode && !selectedEdge && (
                      <Box sx={{ px: 2, py: 1, display: "flex", gap: 1, borderBottom: `1px solid ${theme.palette.divider}` }}>
                        <Button
                          size="small"
                          startIcon={<ArticleIcon />}
                          onClick={() => navigate(`/articles?entity_text=${encodeURIComponent(selectedNode.entity_text)}&entity_type=${selectedNode.entity_type}`)}
                          sx={{ fontSize: 12 }}
                        >
                          All articles
                        </Button>
                        <Button
                          size="small"
                          startIcon={<TrendingUpIcon />}
                          onClick={() => navigate("/trends")}
                          sx={{ fontSize: 12 }}
                        >
                          Trends
                        </Button>
                      </Box>
                    )}
                    {selectedEdge && (
                      <Box sx={{ px: 2, py: 1, display: "flex", gap: 1, borderBottom: `1px solid ${theme.palette.divider}` }}>
                        <Button
                          size="small"
                          startIcon={<ArticleIcon />}
                          onClick={() => navigate(`/articles?entity_text=${encodeURIComponent(selectedEdge.source.entity_text)}`)}
                          sx={{ fontSize: 12 }}
                        >
                          {selectedEdge.source.entity_text}
                        </Button>
                        <Button
                          size="small"
                          startIcon={<ArticleIcon />}
                          onClick={() => navigate(`/articles?entity_text=${encodeURIComponent(selectedEdge.target.entity_text)}`)}
                          sx={{ fontSize: 12 }}
                        >
                          {selectedEdge.target.entity_text}
                        </Button>
                      </Box>
                    )}

                    {/* Article list */}
                    <Box sx={{ flex: 1, overflow: "auto", px: 2, py: 1 }}>
                      {panelLoading ? (
                        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
                          <CircularProgress size={24} />
                        </Box>
                      ) : panelArticles.length === 0 ? (
                        <Typography variant="body2" color="text.secondary" sx={{ py: 3, textAlign: "center" }}>
                          No articles found
                        </Typography>
                      ) : (
                        panelArticles.map((article) => (
                          <Box
                            key={article.id}
                            sx={{
                              py: 1.25,
                              borderBottom: `1px solid ${theme.palette.divider}`,
                              "&:last-child": { borderBottom: "none" },
                            }}
                          >
                            <Typography
                              variant="body2"
                              component="a"
                              href={article.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              sx={{
                                color: "text.primary",
                                textDecoration: "none",
                                fontWeight: 600,
                                fontSize: 13,
                                lineHeight: 1.4,
                                display: "block",
                                "&:hover": { color: "primary.main", textDecoration: "underline" },
                              }}
                            >
                              {article.title}
                              <OpenInNewIcon sx={{ fontSize: 12, ml: 0.5, verticalAlign: "middle", opacity: 0.5 }} />
                            </Typography>
                            <Box sx={{ display: "flex", alignItems: "center", gap: 1, mt: 0.5 }}>
                              {article.portal_name && (
                                <Chip label={article.portal_name} size="small" sx={{ height: 18, fontSize: 10, fontWeight: 600 }} />
                              )}
                              {article.published && (
                                <Typography variant="caption" color="text.secondary">
                                  {new Date(article.published).toLocaleDateString("hr-HR", { day: "numeric", month: "short", year: "numeric" })}
                                </Typography>
                              )}
                            </Box>
                          </Box>
                        ))
                      )}
                    </Box>
            </Box>
          </>)}
          </Box>
        </CardContent>
      </Card>

    </Box>
  );
}
