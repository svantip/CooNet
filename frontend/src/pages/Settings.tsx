import { useEffect, useState } from "react";
import {
  Box,
  Button,
  Card,
  CardContent,
  TextField,
  Typography,
  Alert,
  Switch,
  CircularProgress,
  Snackbar,
  alpha,
  useTheme,
} from "@mui/material";
import DarkModeIcon from "@mui/icons-material/DarkMode";
import LightModeIcon from "@mui/icons-material/LightMode";
import NotificationsIcon from "@mui/icons-material/Notifications";
import EmailIcon from "@mui/icons-material/Email";
import ScheduleIcon from "@mui/icons-material/Schedule";
import PaletteIcon from "@mui/icons-material/Palette";
import SaveIcon from "@mui/icons-material/Save";
import SendIcon from "@mui/icons-material/Send";
import { useThemeMode } from "../theme/ThemeContext";
import {
  getSettings,
  updateSettings,
  testDiscord,
  testEmail,
  type AppSettings,
  type TestResult,
} from "../api/client";

export default function SettingsPage() {
  const [form, setForm] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testingDiscord, setTestingDiscord] = useState(false);
  const [testingEmail, setTestingEmail] = useState(false);
  const [discordResult, setDiscordResult] = useState<TestResult | null>(null);
  const [emailResult, setEmailResult] = useState<TestResult | null>(null);
  const [toast, setToast] = useState<{ msg: string; severity: "success" | "error" } | null>(null);
  const { mode, toggleTheme } = useThemeMode();
  const theme = useTheme();

  useEffect(() => {
    getSettings()
      .then(setForm)
      .catch(() => setToast({ msg: "Failed to load settings", severity: "error" }))
      .finally(() => setLoading(false));
  }, []);

  const handleChange = (key: keyof AppSettings) => (e: React.ChangeEvent<HTMLInputElement>) => {
    if (form) setForm({ ...form, [key]: e.target.value });
  };

  const handleSave = async () => {
    if (!form) return;
    setSaving(true);
    try {
      const updated = await updateSettings(form);
      setForm(updated);
      setToast({ msg: "Settings saved successfully", severity: "success" });
    } catch {
      setToast({ msg: "Failed to save settings", severity: "error" });
    } finally {
      setSaving(false);
    }
  };

  const handleTestDiscord = async () => {
    setTestingDiscord(true);
    setDiscordResult(null);
    try {
      const result = await testDiscord(form?.discord_webhook_url);
      setDiscordResult(result);
    } catch {
      setDiscordResult({ ok: false, message: "Network error — could not reach the server." });
    } finally {
      setTestingDiscord(false);
    }
  };

  const handleTestEmail = async () => {
    setTestingEmail(true);
    setEmailResult(null);
    try {
      const result = await testEmail(form ? {
        smtp_email: form.smtp_email,
        smtp_password: form.smtp_password,
        smtp_to: form.smtp_to,
      } : undefined);
      setEmailResult(result);
    } catch {
      setEmailResult({ ok: false, message: "Network error — could not reach the server." });
    } finally {
      setTestingEmail(false);
    }
  };

  const SectionHeader = ({ icon, title }: { icon: React.ReactNode; title: string }) => (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 2 }}>
      <Box
        sx={{
          display: "inline-flex",
          p: 0.8,
          borderRadius: 2,
          bgcolor: alpha(theme.palette.primary.main, 0.08),
        }}
      >
        {icon}
      </Box>
      <Typography variant="h6">{title}</Typography>
    </Box>
  );

  if (loading) {
    return (
      <Box sx={{ display: "flex", justifyContent: "center", mt: 8 }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 4 }}>
        <Box>
          <Typography variant="h4">Settings</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Configure scraping, notifications, and appearance
          </Typography>
        </Box>
        <Button
          variant="contained"
          startIcon={saving ? <CircularProgress size={18} color="inherit" /> : <SaveIcon />}
          onClick={handleSave}
          disabled={saving || !form}
          sx={{ borderRadius: 3, textTransform: "none", px: 3 }}
        >
          {saving ? "Saving…" : "Save Changes"}
        </Button>
      </Box>

      {/* Appearance */}
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader
            icon={<PaletteIcon sx={{ color: "primary.main", fontSize: 20 }} />}
            title="Appearance"
          />
          <Box
            sx={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              p: 2,
              borderRadius: 3,
              bgcolor: alpha(theme.palette.text.primary, 0.03),
              border: `1px solid ${theme.palette.divider}`,
            }}
          >
            <Box sx={{ display: "flex", alignItems: "center", gap: 2 }}>
              {mode === "dark" ? (
                <DarkModeIcon sx={{ color: "primary.main" }} />
              ) : (
                <LightModeIcon sx={{ color: "warning.main" }} />
              )}
              <Box>
                <Typography variant="subtitle2">
                  {mode === "dark" ? "Dark Mode" : "Light Mode"}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  {mode === "dark"
                    ? "Easy on the eyes in low-light environments"
                    : "Classic bright interface for well-lit spaces"}
                </Typography>
              </Box>
            </Box>
            <Switch checked={mode === "dark"} onChange={toggleTheme} color="primary" />
          </Box>
        </CardContent>
      </Card>

      {/* Scrape Schedule */}
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader
            icon={<ScheduleIcon sx={{ color: "primary.main", fontSize: 20 }} />}
            title="Scrape Schedule"
          />
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            APScheduler cron expression. Changes apply immediately without restart.
          </Typography>
          <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
            <TextField
              label="Cron Hour"
              value={form?.scrape_cron_hour ?? ""}
              onChange={handleChange("scrape_cron_hour")}
              helperText='e.g. "*/1" = every hour, "8" = 8 AM'
              sx={{ flex: 1, minWidth: 180 }}
            />
            <TextField
              label="Cron Minute"
              value={form?.scrape_cron_minute ?? ""}
              onChange={handleChange("scrape_cron_minute")}
              helperText='e.g. "0" = at :00, "*/30" = every 30 min'
              sx={{ flex: 1, minWidth: 180 }}
            />
          </Box>
          <Box
            sx={{
              mt: 2,
              p: 1.5,
              borderRadius: 2,
              bgcolor: alpha(theme.palette.info.main, 0.06),
              border: `1px solid ${alpha(theme.palette.info.main, 0.2)}`,
              fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
              fontSize: 13,
              color: "text.secondary",
            }}
          >
            Schedule: hour=<b>{form?.scrape_cron_hour || "—"}</b>, minute=
            <b>{form?.scrape_cron_minute || "—"}</b>
          </Box>
        </CardContent>
      </Card>

      {/* Discord */}
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader
            icon={<NotificationsIcon sx={{ color: "primary.main", fontSize: 20 }} />}
            title="Discord Notifications"
          />
          <TextField
            fullWidth
            label="Webhook URL"
            placeholder="https://discord.com/api/webhooks/..."
            value={form?.discord_webhook_url ?? ""}
            onChange={handleChange("discord_webhook_url")}
            helperText="Notifications are sent on scrape failure or partial success"
            sx={{ mb: 2 }}
          />
          {discordResult && (
            <Alert severity={discordResult.ok ? "success" : "error"} sx={{ mb: 2 }} onClose={() => setDiscordResult(null)}>
              {discordResult.message}
            </Alert>
          )}
          <Button
            variant="outlined"
            startIcon={testingDiscord ? <CircularProgress size={16} color="inherit" /> : <SendIcon />}
            onClick={handleTestDiscord}
            disabled={testingDiscord}
            sx={{ borderRadius: 3, textTransform: "none" }}
          >
            {testingDiscord ? "Sending…" : "Send Test Message"}
          </Button>
        </CardContent>
      </Card>

      {/* Email / SMTP */}
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader
            icon={<EmailIcon sx={{ color: "primary.main", fontSize: 20 }} />}
            title="Email Notifications"
          />
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            SMTP server is auto-detected from your email provider (Gmail, Outlook, Yahoo, etc.)
          </Typography>
          <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
            <TextField
              label="Sender Email"
              value={form?.smtp_email ?? ""}
              onChange={handleChange("smtp_email")}
              placeholder="coonet@gmail.com"
              sx={{ flex: 1, minWidth: 250 }}
            />
            <TextField
              label="App Password"
              type="password"
              value={form?.smtp_password ?? ""}
              onChange={handleChange("smtp_password")}
              placeholder="xxxx xxxx xxxx xxxx"
              helperText="Gmail: generate at myaccount.google.com/apppasswords"
              sx={{ flex: 1, minWidth: 250 }}
            />
          </Box>
          <Box sx={{ mt: 2 }}>
            <TextField
              label="Notify To"
              value={form?.smtp_to ?? ""}
              onChange={handleChange("smtp_to")}
              placeholder="you@example.com"
              helperText="Where to send failure/partial scrape alerts"
              sx={{ minWidth: 300 }}
            />
          </Box>
          {emailResult && (
            <Alert severity={emailResult.ok ? "success" : "error"} sx={{ mt: 2 }} onClose={() => setEmailResult(null)}>
              {emailResult.message}
            </Alert>
          )}
          <Box sx={{ mt: 2 }}>
            <Button
              variant="outlined"
              startIcon={testingEmail ? <CircularProgress size={16} color="inherit" /> : <SendIcon />}
              onClick={handleTestEmail}
              disabled={testingEmail}
              sx={{ borderRadius: 3, textTransform: "none" }}
            >
              {testingEmail ? "Sending…" : "Send Test Email"}
            </Button>
          </Box>
        </CardContent>
      </Card>

      <Snackbar
        open={!!toast}
        autoHideDuration={3000}
        onClose={() => setToast(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "center" }}
      >
        <Alert severity={toast?.severity} variant="filled" onClose={() => setToast(null)}>
          {toast?.msg}
        </Alert>
      </Snackbar>
    </Box>
  );
}
