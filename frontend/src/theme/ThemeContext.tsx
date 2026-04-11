import { createContext, useContext, useState, useEffect, useMemo, type ReactNode } from "react";
import { ThemeProvider, CssBaseline, createTheme } from "@mui/material";

type Mode = "light" | "dark";

interface ThemeContextType {
  mode: Mode;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextType>({
  mode: "light",
  toggleTheme: () => {},
});

export const useThemeMode = () => useContext(ThemeContext);

const STORAGE_KEY = "coonet-theme-mode";

const sharedComponents = {
  MuiCard: {
    styleOverrides: {
      root: {
        borderRadius: 16,
        transition: "box-shadow 0.2s ease, transform 0.15s ease",
      },
    },
  },
  MuiPaper: {
    styleOverrides: {
      root: { borderRadius: 16 },
    },
  },
  MuiButton: {
    styleOverrides: {
      root: { borderRadius: 10, textTransform: "none" as const, fontWeight: 600 },
    },
  },
  MuiChip: {
    styleOverrides: {
      root: { borderRadius: 8, fontWeight: 500 },
    },
  },
  MuiDialog: {
    styleOverrides: {
      paper: { borderRadius: 20 },
    },
  },
  MuiTextField: {
    styleOverrides: {
      root: { "& .MuiOutlinedInput-root": { borderRadius: 10 } },
    },
  },
  MuiSelect: {
    styleOverrides: {
      root: { borderRadius: 10 },
    },
  },
  MuiAlert: {
    styleOverrides: {
      root: { borderRadius: 12 },
    },
  },
  MuiSkeleton: {
    styleOverrides: {
      root: { borderRadius: 12 },
    },
  },
  MuiTooltip: {
    styleOverrides: {
      tooltip: { borderRadius: 8 },
    },
  },
};

const sharedTypography = {
  fontFamily: "'Plus Jakarta Sans', 'Helvetica Neue', 'Arial', sans-serif",
  h3: {
    fontWeight: 800,
    letterSpacing: "-0.03em",
  },
  h4: {
    fontWeight: 700,
    letterSpacing: "-0.02em",
    fontSize: "2rem",
  },
  h5: {
    fontWeight: 700,
    letterSpacing: "-0.01em",
  },
  h6: {
    fontWeight: 600,
    letterSpacing: "-0.01em",
  },
  subtitle2: { fontWeight: 600 },
  body2: { letterSpacing: "0.01em" },
  caption: { letterSpacing: "0.03em" },
};

function buildTheme(mode: Mode) {
  const isDark = mode === "dark";

  return createTheme({
    palette: {
      mode,
      primary: { main: isDark ? "#60a5fa" : "#2563eb" },
      secondary: { main: isDark ? "#f472b6" : "#db2777" },
      success: { main: isDark ? "#34d399" : "#16a34a" },
      warning: { main: isDark ? "#fbbf24" : "#d97706" },
      error: { main: isDark ? "#f87171" : "#dc2626" },
      background: {
        default: isDark ? "#0f172a" : "#f8f9fb",
        paper: isDark ? "#1e293b" : "#ffffff",
      },
      divider: isDark ? "rgba(148,163,184,0.12)" : "rgba(0,0,0,0.08)",
    },
    typography: sharedTypography,
    shape: { borderRadius: 12 },
    components: {
      ...sharedComponents,
      MuiCssBaseline: {
        styleOverrides: {
          "@keyframes fadeInUp": {
            from: { opacity: 0, transform: "translateY(12px)" },
            to: { opacity: 1, transform: "translateY(0)" },
          },
          "@keyframes fadeIn": {
            from: { opacity: 0 },
            to: { opacity: 1 },
          },
          "@keyframes scaleIn": {
            from: { opacity: 0, transform: "scale(0.96)" },
            to: { opacity: 1, transform: "scale(1)" },
          },
          ".animate-in": {
            animation: "fadeInUp 0.5s cubic-bezier(0.16, 1, 0.3, 1) both",
          },
          ".animate-fade": {
            animation: "fadeIn 0.4s ease both",
          },
          ".animate-scale": {
            animation: "scaleIn 0.4s cubic-bezier(0.16, 1, 0.3, 1) both",
          },
          ...Object.fromEntries(
            Array.from({ length: 8 }, (_, i) => [
              `.stagger-${i + 1}`,
              { animationDelay: `${(i + 1) * 60}ms` },
            ])
          ),
          body: {
            backgroundImage: isDark
              ? "radial-gradient(ellipse at 15% 50%, rgba(56,189,248,0.06) 0%, transparent 50%), radial-gradient(ellipse at 85% 15%, rgba(139,92,246,0.05) 0%, transparent 50%), radial-gradient(circle, rgba(148,163,184,0.03) 1px, transparent 1px)"
              : "radial-gradient(ellipse at 15% 50%, rgba(37,99,235,0.04) 0%, transparent 50%), radial-gradient(ellipse at 85% 15%, rgba(219,39,119,0.03) 0%, transparent 50%), radial-gradient(circle, rgba(0,0,0,0.015) 1px, transparent 1px)",
            backgroundSize: "100% 100%, 100% 100%, 24px 24px",
          },
          "*::-webkit-scrollbar": {
            width: 6,
            height: 6,
          },
          "*::-webkit-scrollbar-track": {
            background: "transparent",
          },
          "*::-webkit-scrollbar-thumb": {
            background: isDark ? "rgba(148,163,184,0.2)" : "rgba(0,0,0,0.12)",
            borderRadius: 3,
          },
          "*::-webkit-scrollbar-thumb:hover": {
            background: isDark ? "rgba(148,163,184,0.35)" : "rgba(0,0,0,0.2)",
          },
        },
      },
      MuiCard: {
        ...sharedComponents.MuiCard,
        styleOverrides: {
          ...sharedComponents.MuiCard.styleOverrides,
          root: {
            ...sharedComponents.MuiCard.styleOverrides.root,
            boxShadow: isDark
              ? "0 1px 3px rgba(0,0,0,0.4), 0 1px 2px rgba(0,0,0,0.3)"
              : "0 1px 2px rgba(0,0,0,0.04), 0 4px 16px rgba(0,0,0,0.04), 0 0 0 1px rgba(0,0,0,0.02)",
            border: isDark ? "1px solid rgba(148,163,184,0.08)" : "1px solid rgba(0,0,0,0.04)",
            "&:hover": {
              boxShadow: isDark
                ? "0 8px 25px rgba(0,0,0,0.4)"
                : "0 8px 25px rgba(0,0,0,0.08)",
            },
          },
        },
      },
      MuiDrawer: {
        styleOverrides: {
          paper: {
            backgroundColor: isDark ? "#1e293b" : "#ffffff",
            borderRight: isDark ? "1px solid rgba(148,163,184,0.08)" : "1px solid rgba(0,0,0,0.06)",
          },
        },
      },
      MuiAppBar: {
        styleOverrides: {
          root: {
            backgroundColor: isDark ? "rgba(15,23,42,0.8)" : "rgba(255,255,255,0.8)",
            backdropFilter: "blur(12px)",
            color: isDark ? "#f1f5f9" : "#1e293b",
            boxShadow: isDark
              ? "0 1px 0 rgba(148,163,184,0.08)"
              : "0 1px 0 rgba(0,0,0,0.06)",
          },
        },
      },
      MuiListItemButton: {
        styleOverrides: {
          root: {
            borderRadius: "0 24px 24px 0",
            marginRight: 8,
            "&.Mui-selected": {
              backgroundColor: isDark ? "rgba(96,165,250,0.12)" : "rgba(37,99,235,0.08)",
              "&:hover": {
                backgroundColor: isDark ? "rgba(96,165,250,0.18)" : "rgba(37,99,235,0.12)",
              },
            },
          },
        },
      },
    },
  });
}

export function AppThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>(() => {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "dark" || stored === "light") return stored;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, mode);
  }, [mode]);

  const toggleTheme = () => setMode((prev) => (prev === "light" ? "dark" : "light"));

  const theme = useMemo(() => buildTheme(mode), [mode]);

  return (
    <ThemeContext.Provider value={{ mode, toggleTheme }}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        {children}
      </ThemeProvider>
    </ThemeContext.Provider>
  );
}
