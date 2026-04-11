import React, { useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import {
  AppBar,
  Box,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Typography,
  Tooltip,
  useTheme,
  alpha,
} from "@mui/material";
import MenuIcon from "@mui/icons-material/Menu";
import DashboardIcon from "@mui/icons-material/Dashboard";
import RssFeedIcon from "@mui/icons-material/RssFeed";
import ArticleIcon from "@mui/icons-material/Article";
import HistoryIcon from "@mui/icons-material/History";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import SettingsIcon from "@mui/icons-material/Settings";
import CableIcon from "@mui/icons-material/Cable";
import BubbleChartIcon from "@mui/icons-material/BubbleChart";
import DarkModeIcon from "@mui/icons-material/DarkMode";
import LightModeIcon from "@mui/icons-material/LightMode";
import CooNetLogo from "./CooNetLogo";
import { useThemeMode } from "../theme/ThemeContext";

const DRAWER_WIDTH = 260;

const NAV_ITEMS_TOP = [
  { label: "Dashboard", path: "/", icon: <DashboardIcon /> },
  { label: "Portals", path: "/portals", icon: <RssFeedIcon /> },
  { label: "Articles", path: "/articles", icon: <ArticleIcon /> },
  { label: "Trends", path: "/trends", icon: <TrendingUpIcon /> },
  { label: "Entity Graph", path: "/entity-graph", icon: <BubbleChartIcon /> },
  { label: "Run History", path: "/runs", icon: <HistoryIcon /> },
];

const NAV_ITEMS_BOTTOM = [
  { label: "MCP Connect", path: "/mcp-connect", icon: <CableIcon /> },
  { label: "Settings", path: "/settings", icon: <SettingsIcon /> },
];

export default function Layout({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const { mode, toggleTheme } = useThemeMode();
  const theme = useTheme();
  const isDark = mode === "dark";

  const drawer = (
    <Box sx={{ height: "100%", display: "flex", flexDirection: "column" }}>
      <Toolbar /> {/* spacer to clear the fixed AppBar */}

      <List sx={{ pr: 1, flex: 1 }}>
        {NAV_ITEMS_TOP.map((item) => {
          const selected = location.pathname === item.path;
          return (
            <ListItemButton
              key={item.path}
              selected={selected}
              onClick={() => {
                navigate(item.path);
                setMobileOpen(false);
              }}
              sx={{
                mb: 0.5,
                borderRadius: "0 24px 24px 0",
                "& .MuiListItemIcon-root": {
                  color: selected ? "primary.main" : "text.secondary",
                  minWidth: 40,
                },
              }}
            >
              <ListItemIcon>{item.icon}</ListItemIcon>
              <ListItemText
                primary={item.label}
                primaryTypographyProps={{
                  fontWeight: selected ? 600 : 400,
                  fontSize: 14,
                }}
              />
              {selected && (
                <Box
                  sx={{
                    width: 4,
                    height: 20,
                    borderRadius: 2,
                    bgcolor: "primary.main",
                    position: "absolute",
                    right: 0,
                  }}
                />
              )}
            </ListItemButton>
          );
        })}
      </List>

      <List sx={{ pr: 1 }}>
        {NAV_ITEMS_BOTTOM.map((item) => {
          const selected = location.pathname === item.path;
          return (
            <ListItemButton
              key={item.path}
              selected={selected}
              onClick={() => {
                navigate(item.path);
                setMobileOpen(false);
              }}
              sx={{
                mb: 0.5,
                borderRadius: "0 24px 24px 0",
                "& .MuiListItemIcon-root": {
                  color: selected ? "primary.main" : "text.secondary",
                  minWidth: 40,
                },
              }}
            >
              <ListItemIcon>{item.icon}</ListItemIcon>
              <ListItemText
                primary={item.label}
                primaryTypographyProps={{
                  fontWeight: selected ? 600 : 400,
                  fontSize: 14,
                }}
              />
              {selected && (
                <Box
                  sx={{
                    width: 4,
                    height: 20,
                    borderRadius: 2,
                    bgcolor: "primary.main",
                    position: "absolute",
                    right: 0,
                  }}
                />
              )}
            </ListItemButton>
          );
        })}
      </List>
    </Box>
  );

  return (
    <Box sx={{ display: "flex", minHeight: "100vh" }}>
      <AppBar
        position="fixed"
        elevation={0}
        sx={{ zIndex: (theme) => theme.zIndex.drawer + 1 }}
      >
        <Toolbar>
          <IconButton
            color="inherit"
            edge="start"
            onClick={() => setMobileOpen(!mobileOpen)}
            sx={{ mr: 2, display: { md: "none" } }}
          >
            <MenuIcon />
          </IconButton>
          <CooNetLogo sx={{ fontSize: 26, mr: 1.5, display: { xs: "none", md: "block" } }} />
          <Typography
            variant="h6"
            noWrap
            sx={{ flexGrow: 1, fontWeight: 700, letterSpacing: "-0.02em" }}
          >
            CooNet
          </Typography>
          <Tooltip title={isDark ? "Switch to light mode" : "Switch to dark mode"}>
            <IconButton
              onClick={toggleTheme}
              sx={{
                bgcolor: alpha(theme.palette.primary.main, 0.1),
                "&:hover": { bgcolor: alpha(theme.palette.primary.main, 0.2) },
              }}
            >
              {isDark ? (
                <LightModeIcon sx={{ color: "warning.main", fontSize: 20 }} />
              ) : (
                <DarkModeIcon sx={{ color: "text.secondary", fontSize: 20 }} />
              )}
            </IconButton>
          </Tooltip>
        </Toolbar>
      </AppBar>

      {/* Mobile drawer */}
      <Drawer
        variant="temporary"
        open={mobileOpen}
        onClose={() => setMobileOpen(false)}
        sx={{
          display: { xs: "block", md: "none" },
          "& .MuiDrawer-paper": { width: DRAWER_WIDTH },
        }}
      >
        {drawer}
      </Drawer>

      {/* Desktop drawer */}
      <Drawer
        variant="permanent"
        sx={{
          display: { xs: "none", md: "block" },
          "& .MuiDrawer-paper": {
            width: DRAWER_WIDTH,
            boxSizing: "border-box",
            border: "none",
          },
        }}
        open
      >
        {drawer}
      </Drawer>

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          p: { xs: 2, sm: 3 },
          width: { md: `calc(100% - ${DRAWER_WIDTH}px)` },
          ml: { md: `${DRAWER_WIDTH}px` },
          mt: 8,
        }}
      >
        {children}
      </Box>
    </Box>
  );
}

