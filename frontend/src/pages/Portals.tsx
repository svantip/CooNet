import { useEffect, useState, useCallback } from "react";
import {
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  ListItemText,
  Switch,
  TextField,
  Typography,
  CircularProgress,
  Alert,
  Skeleton,
  Snackbar,
  Tooltip,
  alpha,
  useTheme,
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/Delete";
import RefreshIcon from "@mui/icons-material/Refresh";
import LinkIcon from "@mui/icons-material/Link";
import RssFeedIcon from "@mui/icons-material/RssFeed";
import MapIcon from "@mui/icons-material/Map";
import {
  getPortals,
  addPortal,
  togglePortal,
  deletePortal,
  type Portal,
} from "../api/client";

export default function Portals() {
  const [portals, setPortals] = useState<Portal[]>([]);
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [newUrl, setNewUrl] = useState("");
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [togglingId, setTogglingId] = useState<number | null>(null);
  const [snack, setSnack] = useState("");
  const theme = useTheme();

  const load = useCallback(async () => {
    try {
      setPortals(await getPortals());
      setError("");
    } catch {
      setError("Failed to load portals");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleAdd = async () => {
    setAdding(true);
    setError("");
    try {
      const p = await addPortal(newUrl);
      setDialogOpen(false);
      setNewUrl("");
      setSnack(`Added ${p.name} (${p.feed_type === "sitemap" ? "sitemap" : "RSS"})`);
      await load();
    } catch (e: any) {
      setError(
        e.response?.data?.detail || "Failed to add portal. Check the URL and try again."
      );
    } finally {
      setAdding(false);
    }
  };

  const handleToggle = async (portal: Portal) => {
    setTogglingId(portal.id);
    try {
      const updated = await togglePortal(portal.id, !portal.is_active);
      setPortals((prev) => prev.map((p) => (p.id === portal.id ? updated : p)));
    } catch {
      setSnack("Failed to toggle portal");
    } finally {
      setTogglingId(null);
    }
  };

  const handleDelete = async (portal: Portal) => {
    if (!confirm(`Delete ${portal.name}? This cannot be undone.`)) return;
    try {
      await deletePortal(portal.id);
      setPortals((prev) => prev.filter((p) => p.id !== portal.id));
      setSnack(`Deleted ${portal.name}`);
    } catch {
      setSnack("Failed to delete portal");
    }
  };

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
          <Typography variant="h4">Portals</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Manage your news feed sources
          </Typography>
        </Box>
        <Box sx={{ display: "flex", gap: 1 }}>
          <Tooltip title="Refresh">
            <IconButton onClick={load}>
              <RefreshIcon />
            </IconButton>
          </Tooltip>
          <Button
            variant="contained"
            startIcon={<AddIcon />}
            onClick={() => {
              setDialogOpen(true);
              setError("");
            }}
            sx={{
              px: 2.5,
              background: `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
              "&:hover": {
                background: `linear-gradient(135deg, ${theme.palette.primary.dark}, ${theme.palette.secondary.dark})`,
              },
            }}
          >
            Add Portal
          </Button>
        </Box>
      </Box>

      {error && !dialogOpen && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      {loading ? (
        <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} variant="rounded" height={88} sx={{ borderRadius: 4 }} />
          ))}
        </Box>
      ) : portals.length === 0 ? (
        <Card sx={{ textAlign: "center", py: 6 }}>
          <CardContent>
            <LinkIcon sx={{ fontSize: 48, color: "text.disabled", mb: 2 }} />
            <Typography variant="h6" color="text.secondary">
              No portals configured
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
              Add your first news portal to get started
            </Typography>
            <Button
              variant="outlined"
              startIcon={<AddIcon />}
              onClick={() => setDialogOpen(true)}
            >
              Add Portal
            </Button>
          </CardContent>
        </Card>
      ) : (
        portals.map((p, index) => (
          <Card
            key={p.id}
            className={`animate-in stagger-${Math.min(index + 2, 8)}`}
            sx={{
              mb: 2,
              transition: "all 0.25s cubic-bezier(0.16, 1, 0.3, 1)",
              "&:hover": {
                transform: "translateY(-1px)",
                boxShadow: theme.palette.mode === "dark"
                  ? "0 8px 30px rgba(0,0,0,0.4)"
                  : "0 8px 30px rgba(0,0,0,0.08)",
              },
            }}
          >
            <CardContent
              sx={{
                display: "flex",
                alignItems: "center",
                gap: 2,
                py: 2,
                "&:last-child": { pb: 2 },
              }}
            >
              <Box
                sx={{
                  width: 44,
                  height: 44,
                  borderRadius: 2.5,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  bgcolor: p.is_active
                    ? alpha(theme.palette.success.main, 0.1)
                    : alpha(theme.palette.action.disabled, 0.1),
                  border: `1px solid ${p.is_active
                    ? alpha(theme.palette.success.main, 0.2)
                    : alpha(theme.palette.action.disabled, 0.15)}`,
                  flexShrink: 0,
                }}
              >
                <Typography
                  sx={{
                    fontWeight: 700,
                    fontSize: "1.1rem",
                    color: p.is_active ? "success.main" : "text.disabled",
                  }}
                >
                  {(p.name.match(/[a-zA-Z]/)?.[0] ?? p.name.charAt(0)).toUpperCase()}
                </Typography>
              </Box>
              <Switch
                checked={p.is_active}
                onChange={() => handleToggle(p)}
                disabled={togglingId === p.id}
                color="success"
              />
              <ListItemText
                primary={
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                    <Typography variant="h6">{p.name}</Typography>
                    <Chip
                      label={p.is_active ? "Active" : "Inactive"}
                      color={p.is_active ? "success" : "default"}
                      size="small"
                      variant={p.is_active ? "filled" : "outlined"}
                    />
                    <Chip
                      icon={p.feed_type === "sitemap" ? <MapIcon /> : <RssFeedIcon />}
                      label={p.feed_type === "sitemap" ? "Sitemap" : "RSS"}
                      color={p.feed_type === "sitemap" ? "info" : "warning"}
                      size="small"
                      variant="outlined"
                    />
                  </Box>
                }
                secondary={
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    {p.feed_type === "sitemap"
                      ? `Sitemap: ${p.sitemap_url ?? "Not discovered"}`
                      : `Feed: ${p.feed_url ?? "Not discovered"}`}
                    {" · "}Last scraped:{" "}
                    {p.last_scraped ? new Date(p.last_scraped).toLocaleString() : "Never"}
                  </Typography>
                }
              />
              <Tooltip title="Delete portal">
                <IconButton
                  onClick={() => handleDelete(p)}
                  sx={{
                    color: "text.secondary",
                    "&:hover": {
                      color: "error.main",
                      bgcolor: alpha(theme.palette.error.main, 0.08),
                    },
                  }}
                >
                  <DeleteIcon />
                </IconButton>
              </Tooltip>
            </CardContent>
          </Card>
        ))
      )}

      {/* Add portal dialog */}
      <Dialog
        open={dialogOpen}
        onClose={() => !adding && setDialogOpen(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle sx={{ fontWeight: 700 }}>Add News Portal</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Enter the portal URL. A news sitemap or RSS feed will be discovered automatically.
          </Typography>
          <TextField
            autoFocus
            fullWidth
            label="Portal URL"
            placeholder="https://www.example.hr"
            value={newUrl}
            onChange={(e) => setNewUrl(e.target.value)}
            disabled={adding}
            onKeyDown={(e) => e.key === "Enter" && newUrl && !adding && handleAdd()}
          />
          {error && dialogOpen && (
            <Alert severity="error" sx={{ mt: 2 }}>
              {error}
            </Alert>
          )}
          {adding && (
            <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mt: 2 }}>
              <CircularProgress size={20} />
              <Typography variant="body2" color="text.secondary">
                Discovering feed sources…
              </Typography>
            </Box>
          )}
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button onClick={() => setDialogOpen(false)} disabled={adding}>
            Cancel
          </Button>
          <Button variant="contained" onClick={handleAdd} disabled={adding || !newUrl}>
            {adding ? "Discovering..." : "Add"}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={!!snack}
        autoHideDuration={4000}
        onClose={() => setSnack("")}
        message={snack}
      />
    </Box>
  );
}
