import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  IconButton,
  InputAdornment,
  Stack,
  TextField,
  Tooltip,
  Typography,
  alpha,
  useTheme,
} from "@mui/material";
import VpnKeyIcon from "@mui/icons-material/VpnKey";
import VisibilityIcon from "@mui/icons-material/Visibility";
import VisibilityOffIcon from "@mui/icons-material/VisibilityOff";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import RefreshIcon from "@mui/icons-material/Refresh";
import LogoutIcon from "@mui/icons-material/Logout";
import AddIcon from "@mui/icons-material/Add";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import {
  type ApiKey,
  clearApiKey,
  createApiKey,
  getApiKey,
  getMyKey,
  listApiKeys,
  revokeApiKey,
  rotatePrimaryKey,
  setApiKey,
} from "../api/client";

interface Props {
  onVerified?: () => void;
}

export default function ApiKeyCard({ onVerified }: Props) {
  const theme = useTheme();
  const [verified, setVerified] = useState<boolean | null>(null); // null = unknown
  const [me, setMe] = useState<ApiKey | null>(null);
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [pasteValue, setPasteValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showCurrent, setShowCurrent] = useState(false);
  const [revealedPlaintext, setRevealedPlaintext] = useState<{
    key: string;
    name: string;
    isPrimary: boolean;
  } | null>(null);
  const [createName, setCreateName] = useState("");
  const [confirmRotate, setConfirmRotate] = useState(false);

  const currentPlaintext = getApiKey();

  useEffect(() => {
    if (!currentPlaintext) {
      setVerified(false);
      return;
    }
    let alive = true;
    getMyKey()
      .then((row) => {
        if (!alive) return;
        setMe(row);
        setVerified(true);
        onVerified?.();
        return listApiKeys();
      })
      .then((rows) => {
        if (alive && rows) setKeys(rows);
      })
      .catch(() => {
        if (!alive) return;
        clearApiKey();
        setVerified(false);
        setError("Stored key was rejected by the server. Enter a valid one.");
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSubmitPasted = async () => {
    if (!pasteValue.trim()) return;
    setBusy(true);
    setError(null);
    setApiKey(pasteValue.trim());
    try {
      const row = await getMyKey();
      setMe(row);
      setVerified(true);
      onVerified?.();
      const rows = await listApiKeys();
      setKeys(rows);
      setPasteValue("");
    } catch {
      clearApiKey();
      setError("That key was rejected by the server. Double-check and try again.");
    } finally {
      setBusy(false);
    }
  };

  const handleRotate = async () => {
    setConfirmRotate(false);
    setBusy(true);
    setError(null);
    try {
      const created = await rotatePrimaryKey();
      setApiKey(created.key);
      setMe(created);
      setRevealedPlaintext({
        key: created.key,
        name: "App key",
        isPrimary: true,
      });
      const rows = await listApiKeys();
      setKeys(rows);
    } catch {
      setError("Rotation failed. Your previous key is still active.");
    } finally {
      setBusy(false);
    }
  };

  const handleForgetOnDevice = () => {
    clearApiKey();
    setVerified(false);
    setMe(null);
    setKeys([]);
  };

  const handleCreateSecondary = async () => {
    if (!createName.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await createApiKey(createName.trim());
      setRevealedPlaintext({
        key: created.key,
        name: created.name,
        isPrimary: false,
      });
      setCreateName("");
      const rows = await listApiKeys();
      setKeys(rows);
    } catch {
      setError("Failed to create key.");
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeSecondary = async (id: number) => {
    setBusy(true);
    setError(null);
    try {
      await revokeApiKey(id);
      const rows = await listApiKeys();
      setKeys(rows);
    } catch {
      setError("Revoke failed.");
    } finally {
      setBusy(false);
    }
  };

  const copyToClipboard = (s: string) => navigator.clipboard?.writeText(s);

  const SectionHeader = ({ title }: { title: string }) => (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 2 }}>
      <Box
        sx={{
          display: "inline-flex",
          p: 0.8,
          borderRadius: 2,
          bgcolor: alpha(theme.palette.primary.main, 0.08),
        }}
      >
        <VpnKeyIcon sx={{ color: "primary.main", fontSize: 20 }} />
      </Box>
      <Typography variant="h6">{title}</Typography>
    </Box>
  );

  // ── Initial loading state
  if (verified === null) {
    return (
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3, display: "flex", justifyContent: "center" }}>
          <CircularProgress size={24} />
        </CardContent>
      </Card>
    );
  }

  // ── No key / invalid key — only show the unlock UI
  if (!verified) {
    return (
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader title="App key" />
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Admin features (settings, curation, runs, key management) require an
            API key. Paste the value of <code>ADMIN_API_KEY</code> from the
            server's <code>.env</code> file. After unlocking, rotate it from
            this page to a fresh value.
          </Typography>
          {error && (
            <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
              {error}
            </Alert>
          )}
          <Stack direction="row" spacing={2}>
            <TextField
              label="Paste API key"
              type="password"
              fullWidth
              value={pasteValue}
              onChange={(e) => setPasteValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleSubmitPasted();
              }}
              autoFocus
            />
            <Button
              variant="contained"
              onClick={handleSubmitPasted}
              disabled={busy || !pasteValue.trim()}
              sx={{ borderRadius: 3, textTransform: "none", px: 3 }}
            >
              {busy ? <CircularProgress size={18} color="inherit" /> : "Unlock"}
            </Button>
          </Stack>
        </CardContent>
      </Card>
    );
  }

  // ── Verified: full UI
  return (
    <>
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader title="App key" />
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            This is the key the SPA uses on this device. Rotate it to mint a
            new value (the old one stops working immediately) or copy it for
            external use.
          </Typography>
          {error && (
            <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>
              {error}
            </Alert>
          )}
          <TextField
            fullWidth
            label="Active key"
            value={currentPlaintext ?? ""}
            type={showCurrent ? "text" : "password"}
            slotProps={{
              input: {
                readOnly: true,
                endAdornment: (
                  <InputAdornment position="end">
                    <Tooltip title={showCurrent ? "Hide" : "Show"}>
                      <IconButton onClick={() => setShowCurrent((v) => !v)}>
                        {showCurrent ? <VisibilityOffIcon /> : <VisibilityIcon />}
                      </IconButton>
                    </Tooltip>
                    <Tooltip title="Copy">
                      <IconButton
                        onClick={() => copyToClipboard(currentPlaintext ?? "")}
                      >
                        <ContentCopyIcon />
                      </IconButton>
                    </Tooltip>
                  </InputAdornment>
                ),
              },
            }}
            sx={{ mb: 2 }}
          />
          <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", mb: 2 }}>
            <Typography variant="caption" color="text.secondary">
              Prefix: <b>{me?.prefix}</b>
            </Typography>
            {me?.created_at && (
              <Typography variant="caption" color="text.secondary">
                · Created {new Date(me.created_at).toLocaleString()}
              </Typography>
            )}
            {me?.last_used_at && (
              <Typography variant="caption" color="text.secondary">
                · Last used {new Date(me.last_used_at).toLocaleString()}
              </Typography>
            )}
          </Box>
          <Stack direction="row" spacing={1} flexWrap="wrap">
            <Button
              variant="contained"
              startIcon={<RefreshIcon />}
              onClick={() => setConfirmRotate(true)}
              disabled={busy}
              sx={{ borderRadius: 3, textTransform: "none" }}
            >
              Regenerate
            </Button>
            <Button
              variant="outlined"
              startIcon={<LogoutIcon />}
              onClick={handleForgetOnDevice}
              disabled={busy}
              sx={{ borderRadius: 3, textTransform: "none" }}
            >
              Forget on this device
            </Button>
          </Stack>
        </CardContent>
      </Card>

      {/* Secondary keys */}
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader title="Additional API keys" />
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Named keys for external use — CLI scripts, MCP clients, scheduled
            jobs. Each grants the same admin access as the app key.
          </Typography>
          <Stack direction="row" spacing={2} sx={{ mb: 2 }}>
            <TextField
              label="Name"
              value={createName}
              onChange={(e) => setCreateName(e.target.value)}
              placeholder="e.g. local-cli"
              size="small"
              sx={{ flex: 1 }}
            />
            <Button
              variant="contained"
              startIcon={<AddIcon />}
              onClick={handleCreateSecondary}
              disabled={busy || !createName.trim()}
              sx={{ borderRadius: 3, textTransform: "none" }}
            >
              Create
            </Button>
          </Stack>
          <Stack spacing={1}>
            {keys
              .filter((k) => !k.is_primary)
              .map((k) => (
                <Box
                  key={k.id}
                  sx={{
                    display: "flex",
                    alignItems: "center",
                    p: 1.5,
                    borderRadius: 2,
                    border: `1px solid ${theme.palette.divider}`,
                  }}
                >
                  <Box sx={{ flex: 1 }}>
                    <Typography variant="subtitle2">{k.name}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {k.prefix}… · created {new Date(k.created_at).toLocaleDateString()}
                      {k.last_used_at
                        ? ` · last used ${new Date(k.last_used_at).toLocaleDateString()}`
                        : " · never used"}
                    </Typography>
                  </Box>
                  <Tooltip title="Revoke">
                    <IconButton
                      onClick={() => handleRevokeSecondary(k.id)}
                      disabled={busy}
                      color="error"
                      size="small"
                    >
                      <DeleteOutlineIcon />
                    </IconButton>
                  </Tooltip>
                </Box>
              ))}
            {keys.filter((k) => !k.is_primary).length === 0 && (
              <Typography variant="body2" color="text.secondary">
                No additional keys yet.
              </Typography>
            )}
          </Stack>
        </CardContent>
      </Card>

      {/* Reveal-once dialog */}
      <Dialog
        open={!!revealedPlaintext}
        onClose={() => setRevealedPlaintext(null)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>{revealedPlaintext?.name} — created</DialogTitle>
        <DialogContent>
          <DialogContentText sx={{ mb: 2 }}>
            Copy this key now. It will not be shown again.
          </DialogContentText>
          <TextField
            fullWidth
            value={revealedPlaintext?.key ?? ""}
            slotProps={{
              input: {
                readOnly: true,
                endAdornment: (
                  <InputAdornment position="end">
                    <Tooltip title="Copy">
                      <IconButton
                        onClick={() =>
                          copyToClipboard(revealedPlaintext?.key ?? "")
                        }
                      >
                        <ContentCopyIcon />
                      </IconButton>
                    </Tooltip>
                  </InputAdornment>
                ),
              },
            }}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRevealedPlaintext(null)}>Done</Button>
        </DialogActions>
      </Dialog>

      {/* Confirm-rotate dialog */}
      <Dialog open={confirmRotate} onClose={() => setConfirmRotate(false)}>
        <DialogTitle>Regenerate the app key?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            The current key will be revoked immediately. Any external script or
            MCP client using it will start getting 403 responses. The SPA on
            this device will switch to the new key automatically.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmRotate(false)}>Cancel</Button>
          <Button color="primary" variant="contained" onClick={handleRotate}>
            Regenerate
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
