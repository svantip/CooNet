import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  IconButton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
  alpha,
  useTheme,
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import KeyIcon from "@mui/icons-material/Key";
import {
  type ApiKey,
  createApiKey,
  getErrorMessage,
  listApiKeys,
  revokeApiKey,
} from "../api/client";
import { useAuth } from "../auth/AuthContext";

export default function ApiKeys() {
  const theme = useTheme();
  const { key: currentSession } = useAuth();
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [name, setName] = useState("");
  const [createdKey, setCreatedKey] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      setKeys(await listApiKeys());
    } catch (err) {
      setError(getErrorMessage(err, "Failed to load API keys"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async () => {
    if (!name.trim()) return;
    setBusy(true);
    setError("");
    setCreatedKey("");
    try {
      const created = await createApiKey(name.trim());
      setCreatedKey(created.key);
      setName("");
      await load();
    } catch (err) {
      setError(getErrorMessage(err, "Failed to create API key"));
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async (key: ApiKey) => {
    if (!confirm(`Revoke API key "${key.name}"?`)) return;
    setBusy(true);
    setError("");
    try {
      await revokeApiKey(key.id);
      await load();
    } catch (err) {
      setError(getErrorMessage(err, "Failed to revoke API key"));
    } finally {
      setBusy(false);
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
          <Typography variant="h4">API Keys</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Generate read-only keys for scripts and notebooks that consume CooNet data over HTTP
          </Typography>
        </Box>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError("")}>
          {error}
        </Alert>
      )}

      {createdKey && (
        <Alert
          severity="success"
          sx={{ mb: 3 }}
          action={
            <Button
              color="inherit"
              size="small"
              onClick={() => navigator.clipboard?.writeText(createdKey)}
            >
              Copy
            </Button>
          }
          onClose={() => setCreatedKey("")}
        >
          <Typography variant="subtitle2" sx={{ mb: 1 }}>
            New read-only API key — copy it now, it will not be shown again.
          </Typography>
          <Box
            component="code"
            sx={{
              display: "block",
              p: 1.5,
              bgcolor: alpha(theme.palette.text.primary, 0.04),
              borderRadius: 2,
              border: `1px solid ${theme.palette.divider}`,
              fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
              fontSize: 13,
              wordBreak: "break-all",
              color: "text.primary",
            }}
          >
            {createdKey}
          </Box>
        </Alert>
      )}

      <Card className="animate-in stagger-2" sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 2 }}>
            <Box
              sx={{
                display: "inline-flex",
                p: 0.8,
                borderRadius: 2,
                bgcolor: alpha(theme.palette.primary.main, 0.08),
              }}
            >
              <KeyIcon sx={{ color: "primary.main", fontSize: 20 }} />
            </Box>
            <Typography variant="h6">Create read-only key</Typography>
          </Box>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Give the key a name describing where it will be used. The plaintext key is shown
            once on creation — store it somewhere safe.
          </Typography>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
            <TextField
              label="Use case"
              placeholder="MCP client, notebook export, dashboard script…"
              value={name}
              onChange={(event) => setName(event.target.value)}
              fullWidth
            />
            <Button
              variant="contained"
              startIcon={busy ? <CircularProgress color="inherit" size={18} /> : <AddIcon />}
              disabled={busy || !name.trim()}
              onClick={handleCreate}
              sx={{
                borderRadius: 3,
                textTransform: "none",
                px: 3,
                background: `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
                "&:hover": {
                  background: `linear-gradient(135deg, ${theme.palette.primary.dark}, ${theme.palette.secondary.dark})`,
                },
              }}
            >
              Generate
            </Button>
          </Stack>
        </CardContent>
      </Card>

      {loading ? (
        <Box sx={{ display: "flex", justifyContent: "center", mt: 4 }}>
          <CircularProgress />
        </Box>
      ) : keys.length === 0 ? (
        <Card className="animate-in stagger-3" sx={{ textAlign: "center", py: 6 }}>
          <CardContent>
            <KeyIcon sx={{ fontSize: 48, color: "text.disabled", mb: 2 }} />
            <Typography variant="h6" color="text.secondary">
              No managed keys yet
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Generate one above to get started.
            </Typography>
          </CardContent>
        </Card>
      ) : (
        <Card className="animate-in stagger-3">
          <CardContent sx={{ p: 0, "&:last-child": { pb: 0 } }}>
            <Table>
              <TableHead>
                <TableRow>
                  <TableCell>Name</TableCell>
                  <TableCell>Prefix</TableCell>
                  <TableCell>Scope</TableCell>
                  <TableCell>Created</TableCell>
                  <TableCell>Last used</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {keys.map((key) => {
                  const isMine = currentSession?.id === key.id;
                  const revokeDisabled = busy || key.is_primary || isMine;
                  const tooltipTitle = key.is_primary
                    ? "Primary key — use rotate-primary instead"
                    : isMine
                      ? "You can't revoke the key you're using — sign out instead"
                      : "Revoke";
                  return (
                    <TableRow key={key.id} hover>
                      <TableCell>{key.name}</TableCell>
                      <TableCell>
                        <Box
                          component="code"
                          sx={{
                            fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                            fontSize: 13,
                          }}
                        >
                          {key.prefix}
                        </Box>
                      </TableCell>
                      <TableCell>
                        <Chip
                          label={key.scope === "admin" ? "Admin" : "Read only"}
                          color={key.scope === "admin" ? "primary" : "default"}
                          size="small"
                        />
                      </TableCell>
                      <TableCell>{new Date(key.created_at).toLocaleString()}</TableCell>
                      <TableCell>
                        {key.last_used_at
                          ? new Date(key.last_used_at).toLocaleString()
                          : "Never"}
                      </TableCell>
                      <TableCell align="right">
                        <Tooltip title="Copy prefix">
                          <IconButton
                            onClick={() => navigator.clipboard?.writeText(key.prefix)}
                          >
                            <ContentCopyIcon fontSize="small" />
                          </IconButton>
                        </Tooltip>
                        <Tooltip title={tooltipTitle}>
                          <span>
                            <IconButton
                              disabled={revokeDisabled}
                              onClick={() => handleRevoke(key)}
                              sx={{
                                color: "text.secondary",
                                "&:hover": {
                                  color: "error.main",
                                  bgcolor: alpha(theme.palette.error.main, 0.08),
                                },
                              }}
                            >
                              <DeleteOutlineIcon fontSize="small" />
                            </IconButton>
                          </span>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </Box>
  );
}
