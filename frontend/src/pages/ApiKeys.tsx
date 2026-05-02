import { useEffect, useMemo, useState } from "react";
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
import HubIcon from "@mui/icons-material/Hub";
import {
  type ApiKey,
  createApiKey,
  getErrorMessage,
  listApiKeys,
  revokeApiKey,
} from "../api/client";
import { useAuth } from "../auth/AuthContext";

const MCP_CONFIG_SNIPPET = `{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "env": {
        "DATABASE_URL": "postgresql+asyncpg://coonet:PASSWORD@HOST:5432/coonet"
      }
    }
  }
}`;

function SectionCard({
  children,
  gradient,
}: {
  children: React.ReactNode;
  gradient?: string;
}) {
  return (
    <Card
      sx={{
        position: "relative",
        overflow: "hidden",
        borderRadius: 4,
        ...(gradient && {
          "&::before": {
            content: '""',
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: 3,
            background: gradient,
          },
        }),
      }}
    >
      {children}
    </Card>
  );
}

function IconChip({ children }: { children: React.ReactNode }) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  return (
    <Box
      sx={{
        display: "inline-flex",
        p: 1.25,
        borderRadius: 3,
        bgcolor: alpha(theme.palette.primary.main, isDark ? 0.1 : 0.06),
        border: `1px solid ${alpha(theme.palette.primary.main, isDark ? 0.15 : 0.08)}`,
      }}
    >
      {children}
    </Box>
  );
}

function CaptionLabel({ children }: { children: React.ReactNode }) {
  return (
    <Typography
      variant="caption"
      sx={{
        fontWeight: 600,
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        color: "text.secondary",
        display: "block",
        lineHeight: 1.2,
      }}
    >
      {children}
    </Typography>
  );
}

export default function ApiKeys() {
  const theme = useTheme();
  const { key: currentSession } = useAuth();
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [name, setName] = useState("");
  const [createdKey, setCreatedKey] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [snippetCopied, setSnippetCopied] = useState(false);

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

  const handleCopySnippet = () => {
    navigator.clipboard?.writeText(MCP_CONFIG_SNIPPET);
    setSnippetCopied(true);
    window.setTimeout(() => setSnippetCopied(false), 2000);
  };

  const primaryGradient = useMemo(
    () => `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
    [theme.palette.primary.main, theme.palette.secondary.main],
  );

  const mcpGradient = useMemo(
    () => `linear-gradient(135deg, ${theme.palette.success.main}, ${theme.palette.primary.main})`,
    [theme.palette.success.main, theme.palette.primary.main],
  );

  return (
    <Box>
      <Stack direction="row" spacing={2} alignItems="center" sx={{ mb: 3 }}>
        <IconChip>
          <KeyIcon color="primary" />
        </IconChip>
        <Box sx={{ flex: 1 }}>
          <CaptionLabel>Authentication</CaptionLabel>
          <Typography variant="h4" sx={{ fontWeight: 800, letterSpacing: "-0.02em" }}>
            API Keys
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Generate read-only keys for scripts and notebooks that consume CooNet data over HTTP.
          </Typography>
        </Box>
      </Stack>

      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      {createdKey && (
        <Alert
          severity="success"
          sx={{ mb: 3, alignItems: "flex-start" }}
          action={
            <Button
              color="inherit"
              size="small"
              onClick={() => navigator.clipboard?.writeText(createdKey)}
            >
              Copy
            </Button>
          }
        >
          <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.5 }}>
            New read-only API key
          </Typography>
          <Box
            component="code"
            sx={{
              display: "block",
              p: 1.25,
              borderRadius: 1.5,
              bgcolor: alpha(theme.palette.common.black, theme.palette.mode === "dark" ? 0.35 : 0.06),
              fontSize: "0.85rem",
              wordBreak: "break-all",
            }}
          >
            {createdKey}
          </Box>
          <Typography variant="caption" sx={{ display: "block", mt: 1 }}>
            Copy it now — it will not be shown again.
          </Typography>
        </Alert>
      )}

      <Stack spacing={3}>
        <SectionCard gradient={primaryGradient}>
          <CardContent sx={{ p: 3 }}>
            <Typography variant="h6" sx={{ fontWeight: 700, mb: 2 }}>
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
        </SectionCard>

        <SectionCard gradient={mcpGradient}>
          <CardContent sx={{ p: 3 }}>
            <Stack direction="row" spacing={2} alignItems="flex-start" sx={{ mb: 2 }}>
              <IconChip>
                <HubIcon color="primary" />
              </IconChip>
              <Box sx={{ flex: 1 }}>
                <CaptionLabel>LLM integration</CaptionLabel>
                <Typography variant="h6" sx={{ fontWeight: 700 }}>
                  Connect via MCP
                </Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                  The MCP server is the standalone <code>coonet-mcp</code> package. Install with{" "}
                  <code>pip install coonet-mcp</code> and configure your client to launch it over
                  stdio with a <code>DATABASE_URL</code>. API keys are not used here — Postgres
                  access (over Tailscale in production) is the access boundary.
                </Typography>
              </Box>
            </Stack>
            <Box
              component="pre"
              sx={{
                m: 0,
                p: 2,
                borderRadius: 2,
                bgcolor: alpha(theme.palette.common.black, theme.palette.mode === "dark" ? 0.35 : 0.06),
                fontSize: "0.82rem",
                overflowX: "auto",
                fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              }}
            >
              {MCP_CONFIG_SNIPPET}
            </Box>
            <Stack direction="row" spacing={1} sx={{ mt: 1.5 }}>
              <Button
                size="small"
                variant="outlined"
                startIcon={<ContentCopyIcon fontSize="small" />}
                onClick={handleCopySnippet}
                sx={{ borderRadius: 2, textTransform: "none" }}
              >
                {snippetCopied ? "Copied" : "Copy config"}
              </Button>
            </Stack>
          </CardContent>
        </SectionCard>

        <SectionCard gradient={primaryGradient}>
          <CardContent sx={{ p: 0 }}>
            {loading ? (
              <Box sx={{ p: 4, textAlign: "center" }}>
                <CircularProgress size={24} />
              </Box>
            ) : keys.length === 0 ? (
              <Box sx={{ p: 6, textAlign: "center" }}>
                <KeyIcon sx={{ fontSize: 36, color: "text.secondary", opacity: 0.4, mb: 1 }} />
                <Typography variant="body2" color="text.secondary">
                  No managed keys yet — generate one above.
                </Typography>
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
                        <TableCell><code>{key.prefix}</code></TableCell>
                        <TableCell>
                          <Chip
                            label={key.scope === "admin" ? "Admin" : "Read only"}
                            color={key.scope === "admin" ? "primary" : "default"}
                            size="small"
                          />
                        </TableCell>
                        <TableCell>{new Date(key.created_at).toLocaleString()}</TableCell>
                        <TableCell>
                          {key.last_used_at ? new Date(key.last_used_at).toLocaleString() : "Never"}
                        </TableCell>
                        <TableCell align="right">
                          <Tooltip title="Copy prefix">
                            <IconButton onClick={() => navigator.clipboard?.writeText(key.prefix)}>
                              <ContentCopyIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title={tooltipTitle}>
                            <span>
                              <IconButton
                                color="error"
                                disabled={revokeDisabled}
                                onClick={() => handleRevoke(key)}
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
            )}
          </CardContent>
        </SectionCard>
      </Stack>
    </Box>
  );
}
