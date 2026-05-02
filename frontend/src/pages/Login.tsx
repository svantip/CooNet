import { FormEvent, useState } from "react";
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
  alpha,
  useTheme,
} from "@mui/material";
import LockOutlinedIcon from "@mui/icons-material/LockOutlined";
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

  const from =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || "/";

  if (key) return <Navigate to={from} replace />;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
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
        background:
          theme.palette.mode === "dark"
            ? "radial-gradient(circle at top left, #12324d, #080b12 55%)"
            : "radial-gradient(circle at top left, #dbeafe, #f8fafc 55%)",
      }}
    >
      <Container maxWidth="xs">
        <Card
          sx={{
            borderRadius: 5,
            border: `1px solid ${alpha(theme.palette.primary.main, 0.18)}`,
            boxShadow: `0 24px 70px ${alpha(theme.palette.common.black, 0.22)}`,
          }}
        >
          <CardContent sx={{ p: 4 }}>
            <Stack spacing={3} component="form" onSubmit={handleSubmit}>
              <Stack spacing={1.5} alignItems="center">
                <CooNetLogo sx={{ fontSize: 54 }} />
                <Typography variant="h4" fontWeight={800}>
                  CooNet Admin
                </Typography>
                <Typography variant="body2" color="text.secondary" textAlign="center">
                  Enter the admin password to unlock the application.
                </Typography>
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
                startIcon={busy ? <CircularProgress color="inherit" size={18} /> : <LockOutlinedIcon />}
                sx={{ borderRadius: 3, textTransform: "none", py: 1.2 }}
              >
                Sign in
              </Button>
            </Stack>
          </CardContent>
        </Card>
      </Container>
    </Box>
  );
}
