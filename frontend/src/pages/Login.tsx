import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  CircularProgress,
  Container,
  Stack,
  TextField,
  Typography,
  useTheme,
} from "@mui/material";
import CooNetLogo from "../components/CooNetLogo";
import { getErrorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export default function Login() {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { key, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";

  const from =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || "/";

  if (key) return <Navigate to={from} replace />;

  const handleSubmit = async () => {
    if (!password) return;
    setBusy(true);
    setError("");
    try {
      await login(password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(getErrorMessage(err, "Login failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box
      sx={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        background: isDark
          ? "radial-gradient(circle at top left, #12324d, #080b12 55%)"
          : "radial-gradient(circle at top left, #dbeafe, #f8fafc 55%)",
      }}
    >
      <Container maxWidth="xs">
        <Card className="animate-in stagger-1">
          <CardContent sx={{ p: 4 }}>
            <Stack
              spacing={3}
              component="form"
              onSubmit={(e) => {
                e.preventDefault();
                handleSubmit();
              }}
              alignItems="stretch"
            >
              <Stack spacing={1.5} alignItems="center">
                <CooNetLogo sx={{ fontSize: 48 }} />
                <Box sx={{ textAlign: "center" }}>
                  <Typography variant="h4">CooNet</Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    Sign in to access the dashboard
                  </Typography>
                </Box>
              </Stack>

              {error && <Alert severity="error">{error}</Alert>}

              <TextField
                label="Admin password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoFocus
                fullWidth
              />

              <Button
                type="submit"
                variant="contained"
                size="large"
                disabled={busy || !password}
                startIcon={busy ? <CircularProgress color="inherit" size={18} /> : undefined}
                sx={{
                  borderRadius: 3,
                  textTransform: "none",
                  px: 3,
                  py: 1.2,
                  background: `linear-gradient(135deg, ${theme.palette.primary.main}, ${theme.palette.secondary.main})`,
                  "&:hover": {
                    background: `linear-gradient(135deg, ${theme.palette.primary.dark}, ${theme.palette.secondary.dark})`,
                  },
                }}
              >
                {busy ? "Signing in…" : "Sign in"}
              </Button>
            </Stack>
          </CardContent>
        </Card>
      </Container>
    </Box>
  );
}
