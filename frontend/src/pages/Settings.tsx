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
import FactCheckOutlinedIcon from "@mui/icons-material/FactCheckOutlined";
import SaveIcon from "@mui/icons-material/Save";
import SendIcon from "@mui/icons-material/Send";
import { useThemeMode } from "../theme/ThemeContext";
import ApiKeyCard from "../components/ApiKeyCard";
import {
  getApiKey,
  getSettings,
  updateSettings,
  testDiscord,
  testEmail,
  type AppSettings,
  type TestResult,
} from "../api/client";

// Convert friendly "every N hours / M minutes" to cron fields
function intervalToCron(
  hours: number,
  minutes: number,
): { hour: string; minute: string } {
  if (hours > 0 && minutes > 0) {
    return { hour: `*/${hours}`, minute: `*/${minutes}` };
  }
  if (hours > 0) {
    return { hour: `*/${hours}`, minute: "0" };
  }
  if (minutes > 0) {
    return { hour: "*", minute: `*/${minutes}` };
  }
  // fallback: every hour
  return { hour: "*/1", minute: "0" };
}

// Parse cron fields back to friendly numbers
function cronToInterval(
  hour: string,
  minute: string,
): { hours: number; minutes: number } {
  let h = 0;
  let m = 0;
  if (hour.startsWith("*/")) h = parseInt(hour.slice(2), 10) || 0;
  else if (hour !== "*") h = 0; // fixed hour, not an interval
  if (minute.startsWith("*/")) m = parseInt(minute.slice(2), 10) || 0;
  return { hours: h, minutes: m };
}

// Human-readable description of the interval
function describeInterval(hours: number, minutes: number): string {
  const parts: string[] = [];
  if (hours > 0) parts.push(`${hours} hour${hours > 1 ? "s" : ""}`);
  if (minutes > 0) parts.push(`${minutes} minute${minutes > 1 ? "s" : ""}`);
  if (parts.length === 0) return "every hour (default)";
  return `every ${parts.join(" and ")}`;
}

export default function SettingsPage() {
  const [form, setForm] = useState<AppSettings | null>(null);
  const [intervalHours, setIntervalHours] = useState(1);
  const [intervalMinutes, setIntervalMinutes] = useState(0);
  const [keyVerified, setKeyVerified] = useState<boolean>(!!getApiKey());
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testingDiscord, setTestingDiscord] = useState(false);
  const [testingEmail, setTestingEmail] = useState(false);
  const [discordResult, setDiscordResult] = useState<TestResult | null>(null);
  const [emailResult, setEmailResult] = useState<TestResult | null>(null);
  const [toast, setToast] = useState<{
    msg: string;
    severity: "success" | "error";
  } | null>(null);
  const { mode, toggleTheme } = useThemeMode();
  const theme = useTheme();

  useEffect(() => {
    if (!keyVerified) return;
    setLoading(true);
    getSettings()
      .then((s) => {
        setForm(s);
        const { hours, minutes } = cronToInterval(
          s.scrape_cron_hour,
          s.scrape_cron_minute,
        );
        setIntervalHours(hours || (minutes > 0 ? 0 : 1));
        setIntervalMinutes(minutes);
      })
      .catch(() =>
        setToast({ msg: "Failed to load settings", severity: "error" }),
      )
      .finally(() => setLoading(false));
  }, [keyVerified]);

  const handleChange =
    (key: keyof AppSettings) => (e: React.ChangeEvent<HTMLInputElement>) => {
      if (form) setForm({ ...form, [key]: e.target.value });
    };

  const handleSave = async () => {
    if (!form) return;
    if (intervalHours === 0 && intervalMinutes === 0) {
      setToast({
        msg: "Set at least one of hours or minutes",
        severity: "error",
      });
      return;
    }
    setSaving(true);
    const cron = intervalToCron(intervalHours, intervalMinutes);
    try {
      const updated = await updateSettings({
        ...form,
        scrape_cron_hour: cron.hour,
        scrape_cron_minute: cron.minute,
      });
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
      setDiscordResult({
        ok: false,
        message: "Network error — could not reach the server.",
      });
    } finally {
      setTestingDiscord(false);
    }
  };

  const handleTestEmail = async () => {
    setTestingEmail(true);
    setEmailResult(null);
    try {
      const result = await testEmail(
        form
          ? {
              smtp_email: form.smtp_email,
              smtp_password: form.smtp_password,
              smtp_to: form.smtp_to,
            }
          : undefined,
      );
      setEmailResult(result);
    } catch {
      setEmailResult({
        ok: false,
        message: "Network error — could not reach the server.",
      });
    } finally {
      setTestingEmail(false);
    }
  };

  const SectionHeader = ({
    icon,
    title,
  }: {
    icon: React.ReactNode;
    title: string;
  }) => (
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
          <Typography variant="h4">Settings</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Configure scraping, notifications, and appearance
          </Typography>
        </Box>
        {keyVerified && (
          <Button
            variant="contained"
            startIcon={
              saving ? (
                <CircularProgress size={18} color="inherit" />
              ) : (
                <SaveIcon />
              )
            }
            onClick={handleSave}
            disabled={saving || !form}
            sx={{ borderRadius: 3, textTransform: "none", px: 3 }}
          >
            {saving ? "Saving…" : "Save Changes"}
          </Button>
        )}
      </Box>

      <ApiKeyCard onVerified={() => setKeyVerified(true)} />

      {keyVerified && loading && (
        <Box sx={{ display: "flex", justifyContent: "center", mt: 4 }}>
          <CircularProgress />
        </Box>
      )}

      {keyVerified && !loading && (<>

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
            <Switch
              checked={mode === "dark"}
              onChange={toggleTheme}
              color="primary"
            />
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
            Set how often the scraper runs. Changes apply immediately without
            restart.
          </Typography>
          <Box
            sx={{
              display: "flex",
              gap: 2,
              flexWrap: "wrap",
              alignItems: "center",
            }}
          >
            <TextField
              label="Hours"
              type="number"
              value={intervalHours}
              onChange={(e) =>
                setIntervalHours(
                  Math.max(0, Math.min(23, parseInt(e.target.value) || 0)),
                )
              }
              slotProps={{ htmlInput: { min: 0, max: 23 } }}
              sx={{ width: 140 }}
            />
            <TextField
              label="Minutes"
              type="number"
              value={intervalMinutes}
              onChange={(e) =>
                setIntervalMinutes(
                  Math.max(0, Math.min(59, parseInt(e.target.value) || 0)),
                )
              }
              slotProps={{ htmlInput: { min: 0, max: 59 } }}
              sx={{ width: 140 }}
            />
          </Box>
          <Box
            sx={{
              mt: 2,
              p: 1.5,
              borderRadius: 2,
              bgcolor: alpha(theme.palette.info.main, 0.06),
              border: `1px solid ${alpha(theme.palette.info.main, 0.2)}`,
              fontSize: 14,
              color: "text.secondary",
            }}
          >
            Scrapes <b>{describeInterval(intervalHours, intervalMinutes)}</b>
          </Box>
        </CardContent>
      </Card>

      {/* Entity threshold */}
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader
            icon={
              <FactCheckOutlinedIcon
                sx={{ color: "primary.main", fontSize: 20 }}
              />
            }
            title="Entity Threshold"
          />
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            A term must appear in at least this many distinct articles before it
            counts as an entity. Sub-threshold terms are hidden everywhere
            (Articles, Trends, Entity Graph, Curation queue, MCP) so the
            curation backlog stays manageable.
          </Typography>
          <TextField
            label="Minimum articles per entity"
            type="number"
            value={form?.entity_min_articles ?? 2}
            onChange={(e) => {
              if (!form) return;
              const v = parseInt(e.target.value, 10);
              if (Number.isFinite(v)) {
                setForm({
                  ...form,
                  entity_min_articles: Math.max(1, Math.min(10, v)),
                });
              }
            }}
            slotProps={{ htmlInput: { min: 1, max: 10 } }}
            sx={{ width: 220 }}
            helperText="Range: 1–10. Saving refreshes the entity view immediately."
          />
        </CardContent>
      </Card>

      {/* Discord */}
      <Card sx={{ mb: 3 }}>
        <CardContent sx={{ p: 3 }}>
          <SectionHeader
            icon={
              <NotificationsIcon sx={{ color: "primary.main", fontSize: 20 }} />
            }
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
            <Alert
              severity={discordResult.ok ? "success" : "error"}
              sx={{ mb: 2 }}
              onClose={() => setDiscordResult(null)}
            >
              {discordResult.message}
            </Alert>
          )}
          <Button
            variant="outlined"
            startIcon={
              testingDiscord ? (
                <CircularProgress size={16} color="inherit" />
              ) : (
                <SendIcon />
              )
            }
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
            SMTP server is auto-detected from your email provider (Gmail,
            Outlook, Yahoo, etc.)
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
            <Alert
              severity={emailResult.ok ? "success" : "error"}
              sx={{ mt: 2 }}
              onClose={() => setEmailResult(null)}
            >
              {emailResult.message}
            </Alert>
          )}
          <Box sx={{ mt: 2 }}>
            <Button
              variant="outlined"
              startIcon={
                testingEmail ? (
                  <CircularProgress size={16} color="inherit" />
                ) : (
                  <SendIcon />
                )
              }
              onClick={handleTestEmail}
              disabled={testingEmail}
              sx={{ borderRadius: 3, textTransform: "none" }}
            >
              {testingEmail ? "Sending…" : "Send Test Email"}
            </Button>
          </Box>
        </CardContent>
      </Card>

      </>)}

      <Snackbar
        open={!!toast}
        autoHideDuration={3000}
        onClose={() => setToast(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "center" }}
      >
        <Alert
          severity={toast?.severity}
          variant="filled"
          onClose={() => setToast(null)}
        >
          {toast?.msg}
        </Alert>
      </Snackbar>
    </Box>
  );
}
