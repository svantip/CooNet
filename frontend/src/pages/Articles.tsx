import { useEffect, useState, useCallback, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Box,
  Chip,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  TextField,
  Typography,
  Paper,
  Alert,
  InputAdornment,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  IconButton,
  useTheme,
} from "@mui/material";
import { DatePicker } from "@mui/x-date-pickers/DatePicker";
import dayjs, { type Dayjs } from "dayjs";
import { DataGrid, type GridColDef } from "@mui/x-data-grid";
import SearchIcon from "@mui/icons-material/Search";
import CloseIcon from "@mui/icons-material/Close";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import FilterListOffIcon from "@mui/icons-material/FilterListOff";
import {
  getArticles,
  getPortals,
  getCategories,
  getEntityFacets,
  type Article,
  type Portal,
  type EntityFacet,
} from "../api/client";

export default function Articles() {
  const [searchParams] = useSearchParams();

  const [articles, setArticles] = useState<Article[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [portalId, setPortalId] = useState<number | "">("");
  const [category, setCategory] = useState("");
  const [selectedEntity, setSelectedEntity] = useState<EntityFacet | null>(
    () => {
      const et = searchParams.get("entity_text");
      const etype = searchParams.get("entity_type");
      if (et) return { entity_text: et, entity_type: etype || "", count: 0 };
      return null;
    },
  );
  const [dateFrom, setDateFrom] = useState(() => searchParams.get("date_from") || "");
  const [dateTo, setDateTo] = useState(() => searchParams.get("date_to") || "");

  const [portals, setPortals] = useState<Portal[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [facets, setFacets] = useState<EntityFacet[]>([]);
  const [filtersLoading, setFiltersLoading] = useState(true);

  const [previewArticle, setPreviewArticle] = useState<Article | null>(null);

  const theme = useTheme();

  const debounceRef = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  const handleSearchInput = (value: string) => {
    setSearchInput(value);
    clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      setSearchQuery(value);
      setPage(0);
    }, 400);
  };

  const loadArticles = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await getArticles({
        page: page + 1,
        page_size: pageSize,
        portal_id: portalId || undefined,
        search: searchQuery || undefined,
        category: category || undefined,
        entity_type: selectedEntity?.entity_type || undefined,
        entity_text: selectedEntity?.entity_text,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      setArticles(data.items);
      setTotal(data.total);
    } catch {
      setError("Failed to load articles");
    } finally {
      setLoading(false);
    }
  }, [page, pageSize, portalId, searchQuery, category, selectedEntity, dateFrom, dateTo]);

  useEffect(() => {
    loadArticles();
  }, [loadArticles]);

  useEffect(() => {
    Promise.all([getPortals(), getCategories(), getEntityFacets()])
      .then(([p, c, f]) => {
        setPortals(p);
        setCategories(c);
        setFacets(f);
      })
      .catch(() => {})
      .finally(() => setFiltersLoading(false));
  }, []);

  const clearFilters = () => {
    setSearchInput("");
    setSearchQuery("");
    setPortalId("");
    setCategory("");
    setSelectedEntity(null);
    setDateFrom("");
    setDateTo("");
    setPage(0);
  };

  const hasFilters = searchQuery || portalId || category || selectedEntity || dateFrom || dateTo;

  const entityColor = (type: string) => {
    switch (type) {
      case "PER":
        return "primary" as const;
      case "ORG":
        return "secondary" as const;
      case "LOC":
        return "success" as const;
      default:
        return "default" as const;
    }
  };

  const columns: GridColDef[] = [
    {
      field: "published",
      headerName: "Date",
      width: 150,
      valueFormatter: (value: string) =>
        value
          ? new Date(value).toLocaleDateString("hr-HR", {
              day: "2-digit",
              month: "short",
              year: "numeric",
              hour: "2-digit",
              minute: "2-digit",
            })
          : "—",
    },
    { field: "portal_name", headerName: "Portal", width: 120 },
    {
      field: "title",
      headerName: "Title",
      flex: 1,
      minWidth: 300,
      renderCell: (params) => (
        <Box
          sx={{
            cursor: "pointer",
            fontWeight: 500,
            "&:hover": { color: "primary.main" },
            overflow: "hidden",
            textOverflow: "ellipsis",
            transition: "color 0.15s",
          }}
          onClick={() => setPreviewArticle(params.row)}
        >
          {params.value}
        </Box>
      ),
    },
    { field: "normalized_category", headerName: "Category", width: 130 },
    {
      field: "entities",
      headerName: "Entities",
      width: 520,
      sortable: false,
      renderCell: (params) => (
        <Box
          sx={{
            display: "flex",
            gap: 0.5,
            flexWrap: "nowrap",
            py: 0.5,
            overflow: "hidden",
          }}
        >
          {(params.value as Article["entities"])?.slice(0, 4).map((e) => (
            <Chip
              key={`${e.entity_type}::${e.entity_text}`}
              label={e.entity_text}
              size="small"
              color={entityColor(e.entity_type)}
              variant="outlined"
              onClick={(ev) => {
                ev.stopPropagation();
                setSelectedEntity({
                  entity_type: e.entity_type,
                  entity_text: e.entity_text,
                  count: 0,
                });
                setPage(0);
              }}
              sx={{ maxWidth: 140, flexShrink: 0 }}
            />
          ))}
          {(params.value as Article["entities"])?.length > 4 && (
            <Chip
              label={`+${(params.value as Article["entities"]).length - 4}`}
              size="small"
              variant="outlined"
              sx={{ flexShrink: 0 }}
            />
          )}
        </Box>
      ),
    },
  ];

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
          <Typography variant="h4">Articles</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Browse and search scraped news articles
          </Typography>
        </Box>
        <Chip
          label={`${total.toLocaleString()} article${total !== 1 ? "s" : ""}`}
          variant="outlined"
          sx={{ fontWeight: 600 }}
        />
      </Box>

      {error && (
        <Alert
          severity="error"
          sx={{ mb: 2 }}
          action={<Button onClick={loadArticles}>Retry</Button>}
        >
          {error}
        </Alert>
      )}

      {/* Filters */}
      <Paper
        className="animate-in stagger-2"
        sx={{
          p: 2.5,
          mb: 3,
          border: `1px solid ${theme.palette.divider}`,
        }}
        elevation={0}
      >
        <Box
          sx={{
            display: "flex",
            gap: 2,
            flexWrap: "wrap",
            alignItems: "center",
          }}
        >
          <TextField
            label="Search articles"
            size="small"
            value={searchInput}
            onChange={(e) => handleSearchInput(e.target.value)}
            sx={{ minWidth: 220, flex: 1 }}
            slotProps={{
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon fontSize="small" />
                  </InputAdornment>
                ),
              },
            }}
          />
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>Portal</InputLabel>
            <Select
              value={portalId}
              label="Portal"
              onChange={(e) => {
                setPortalId(e.target.value as number | "");
                setPage(0);
              }}
              disabled={filtersLoading}
            >
              <MenuItem value="">All portals</MenuItem>
              {portals.map((p) => (
                <MenuItem key={p.id} value={p.id}>
                  {p.name}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>Category</InputLabel>
            <Select
              value={category}
              label="Category"
              onChange={(e) => {
                setCategory(e.target.value);
                setPage(0);
              }}
              disabled={filtersLoading}
            >
              <MenuItem value="">All categories</MenuItem>
              {categories.map((c) => (
                <MenuItem key={c} value={c}>
                  {c}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <DatePicker
            label="From"
            value={dateFrom ? dayjs(dateFrom) : null}
            onChange={(v: Dayjs | null) => {
              setDateFrom(v ? v.format("YYYY-MM-DD") : "");
              setPage(0);
            }}
            slotProps={{ textField: { size: "small", sx: { minWidth: 160 } } }}
          />
          <DatePicker
            label="To"
            value={dateTo ? dayjs(dateTo) : null}
            onChange={(v: Dayjs | null) => {
              setDateTo(v ? v.format("YYYY-MM-DD") : "");
              setPage(0);
            }}
            slotProps={{ textField: { size: "small", sx: { minWidth: 160 } } }}
          />
          {hasFilters && (
            <Button
              size="small"
              onClick={clearFilters}
              startIcon={<FilterListOffIcon />}
              sx={{ whiteSpace: "nowrap" }}
            >
              Clear filters
            </Button>
          )}
        </Box>

        {selectedEntity && (
          <Box sx={{ mt: 1.5 }}>
            <Chip
              label={`Filtered by: ${selectedEntity.entity_text}${selectedEntity.entity_type ? ` (${selectedEntity.entity_type})` : ""}`}
              onDelete={() => {
                setSelectedEntity(null);
                setPage(0);
              }}
              color="primary"
            />
          </Box>
        )}

        {facets.length > 0 && !selectedEntity && (
          <Box
            sx={{
              mt: 2,
              display: "flex",
              gap: 0.5,
              flexWrap: "wrap",
              alignItems: "center",
            }}
          >
            <Typography
              variant="caption"
              color="text.secondary"
              sx={{ mr: 0.5 }}
            >
              Top entities:
            </Typography>
            {facets.slice(0, 12).map((f) => (
              <Chip
                key={`${f.entity_type}-${f.entity_text}`}
                label={`${f.entity_text} (${f.count})`}
                size="small"
                variant="outlined"
                color={entityColor(f.entity_type)}
                onClick={() => {
                  setSelectedEntity(f);
                  setPage(0);
                }}
                sx={{ cursor: "pointer" }}
              />
            ))}
          </Box>
        )}
      </Paper>

      {/* Data grid */}
      <Paper
        className="animate-in stagger-3"
        elevation={0}
        sx={{ border: `1px solid ${theme.palette.divider}` }}
      >
        <DataGrid
          rows={articles}
          columns={columns}
          rowCount={total}
          loading={loading}
          pageSizeOptions={[10, 25, 50]}
          paginationModel={{ page, pageSize }}
          paginationMode="server"
          onPaginationModelChange={(m) => {
            setPage(m.page);
            setPageSize(m.pageSize);
          }}
          rowHeight={52}
          autoHeight
          disableRowSelectionOnClick
          disableColumnMenu
          sx={{
            border: "none",
            "& .MuiDataGrid-columnHeaders": {
              bgcolor: (t) =>
                t.palette.mode === "dark"
                  ? "rgba(30,41,59,0.8)"
                  : "rgba(241,245,249,0.8)",
            },
            "& .MuiDataGrid-cell": {
              cursor: "pointer",
              borderColor: "divider",
            },
            "& .MuiDataGrid-row:hover": {
              bgcolor: (t) =>
                t.palette.mode === "dark"
                  ? "rgba(96,165,250,0.06)"
                  : "rgba(37,99,235,0.03)",
            },
          }}
          slotProps={{
            noRowsOverlay: { children: "No articles found" },
          }}
        />
      </Paper>

      {/* Article preview dialog */}
      <Dialog
        open={!!previewArticle}
        onClose={() => setPreviewArticle(null)}
        maxWidth="md"
        fullWidth
        scroll="paper"
      >
        {previewArticle && (
          <>
            <DialogTitle sx={{ pr: 6, pb: 1 }}>
              <Typography
                variant="h5"
                sx={{ fontWeight: 700, lineHeight: 1.3 }}
              >
                {previewArticle.title}
              </Typography>
              <IconButton
                onClick={() => setPreviewArticle(null)}
                sx={{ position: "absolute", right: 12, top: 12 }}
              >
                <CloseIcon />
              </IconButton>
            </DialogTitle>
            <DialogContent dividers>
              <Box
                sx={{
                  display: "flex",
                  gap: 1,
                  mb: 2.5,
                  flexWrap: "wrap",
                  alignItems: "center",
                }}
              >
                <Chip
                  label={previewArticle.portal_name}
                  size="small"
                  color="primary"
                />
                {previewArticle.normalized_category && (
                  <Chip
                    label={previewArticle.normalized_category}
                    size="small"
                    variant="outlined"
                  />
                )}
                <Typography variant="caption" color="text.secondary">
                  {previewArticle.published
                    ? new Date(previewArticle.published).toLocaleString()
                    : ""}
                </Typography>
              </Box>
              {previewArticle.entities?.length > 0 && (
                <Box
                  sx={{ display: "flex", gap: 0.5, mb: 2.5, flexWrap: "wrap" }}
                >
                  {previewArticle.entities.map((e) => (
                    <Chip
                      key={`${e.entity_type}::${e.entity_text}`}
                      label={e.entity_text}
                      size="small"
                      color={entityColor(e.entity_type)}
                      variant="outlined"
                    />
                  ))}
                </Box>
              )}
              <Typography
                variant="body1"
                sx={{
                  whiteSpace: "pre-wrap",
                  lineHeight: 1.8,
                  color: "text.primary",
                }}
              >
                {previewArticle.content ||
                  previewArticle.summary ||
                  "No content available."}
              </Typography>
            </DialogContent>
            <DialogActions sx={{ px: 3, py: 2 }}>
              <Button
                href={previewArticle.url}
                target="_blank"
                rel="noopener"
                startIcon={<OpenInNewIcon />}
                variant="outlined"
              >
                Open Original
              </Button>
              <Button
                onClick={() => setPreviewArticle(null)}
                variant="contained"
              >
                Close
              </Button>
            </DialogActions>
          </>
        )}
      </Dialog>
    </Box>
  );
}
