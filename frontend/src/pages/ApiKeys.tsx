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

export default function ApiKeys() {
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
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mb: 3 }}>
        <KeyIcon color="primary" />
        <Box>
          <Typography variant="h4" fontWeight={800}>
            API Keys
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Generate read-only keys for scripts, notebooks, and MCP clients that consume CooNet data.
          </Typography>
        </Box>
      </Stack>

      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      {createdKey && (
        <Alert
          severity="success"
          sx={{ mb: 2 }}
          action={
            <Button color="inherit" size="small" onClick={() => navigator.clipboard?.writeText(createdKey)}>
              Copy
            </Button>
          }
        >
          New read-only API key: <code>{createdKey}</code>. Copy it now; it will not be shown again.
        </Alert>
      )}

      <Card sx={{ mb: 3, borderRadius: 4 }}>
        <CardContent sx={{ p: 3 }}>
          <Typography variant="h6" sx={{ mb: 2 }}>
            Create read-only key
          </Typography>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
            <TextField
              label="Use case"
              placeholder="MCP client, notebook export, dashboard script..."
              value={name}
              onChange={(event) => setName(event.target.value)}
              fullWidth
            />
            <Button
              variant="contained"
              startIcon={busy ? <CircularProgress color="inherit" size={18} /> : <AddIcon />}
              disabled={busy || !name.trim()}
              onClick={handleCreate}
              sx={{ borderRadius: 3, textTransform: "none", px: 3 }}
            >
              Generate
            </Button>
          </Stack>
        </CardContent>
      </Card>

      <Card sx={{ borderRadius: 4 }}>
        <CardContent sx={{ p: 0 }}>
          {loading ? (
            <Box sx={{ p: 4, textAlign: "center" }}>
              <CircularProgress size={24} />
            </Box>
          ) : (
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
                {keys.map((key) => (
                  <TableRow key={key.id} hover>
                    <TableCell>{key.name}</TableCell>
                    <TableCell><code>{key.prefix}</code></TableCell>
                    <TableCell>
                      <Chip
                        label={key.scope === "admin" ? "Admin" : "Read only"}
                        color={key.scope === "admin" ? "primary" : "default"}
                        size="small"
                      />
                    </TableCell>
                    <TableCell>{new Date(key.created_at).toLocaleString()}</TableCell>
                    <TableCell>{key.last_used_at ? new Date(key.last_used_at).toLocaleString() : "Never"}</TableCell>
                    <TableCell align="right">
                      <Tooltip title="Copy prefix">
                        <IconButton onClick={() => navigator.clipboard?.writeText(key.prefix)}>
                          <ContentCopyIcon fontSize="small" />
                        </IconButton>
                      </Tooltip>
                      <Tooltip title={key.is_primary ? "Primary key cannot be revoked here" : "Revoke"}>
                        <span>
                          <IconButton
                            color="error"
                            disabled={busy || key.is_primary}
                            onClick={() => handleRevoke(key)}
                          >
                            <DeleteOutlineIcon fontSize="small" />
                          </IconButton>
                        </span>
                      </Tooltip>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </Box>
  );
}
