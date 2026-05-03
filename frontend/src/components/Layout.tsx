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
import ChevronLeftIcon from "@mui/icons-material/ChevronLeft";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import DashboardIcon from "@mui/icons-material/Dashboard";
import RssFeedIcon from "@mui/icons-material/RssFeed";
import ArticleIcon from "@mui/icons-material/Article";
import HistoryIcon from "@mui/icons-material/History";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import SettingsIcon from "@mui/icons-material/Settings";
import KeyIcon from "@mui/icons-material/Key";
import LogoutIcon from "@mui/icons-material/Logout";
import CableIcon from "@mui/icons-material/Cable";
import BubbleChartIcon from "@mui/icons-material/BubbleChart";
import FactCheckOutlinedIcon from "@mui/icons-material/FactCheckOutlined";
import FilterAltOutlinedIcon from "@mui/icons-material/FilterAltOutlined";
import UploadFileIcon from "@mui/icons-material/UploadFile";
import DarkModeIcon from "@mui/icons-material/DarkMode";
import LightModeIcon from "@mui/icons-material/LightMode";
import CooNetLogo from "./CooNetLogo";
import { useAuth } from "../auth/AuthContext";
import { useThemeMode } from "../theme/ThemeContext";

const DRAWER_WIDTH = 260;
const DRAWER_WIDTH_COLLAPSED = 72;

const NAV_ITEMS_TOP = [
  { label: "Dashboard", path: "/", icon: <DashboardIcon /> },
  { label: "Portals", path: "/portals", icon: <RssFeedIcon /> },
  { label: "Articles", path: "/articles", icon: <ArticleIcon /> },
  { label: "Import", path: "/import", icon: <UploadFileIcon /> },
  { label: "Article Curation", path: "/curation/articles", icon: <FilterAltOutlinedIcon /> },
  { label: "Trends", path: "/trends", icon: <TrendingUpIcon /> },
  { label: "Entity Graph", path: "/entity-graph", icon: <BubbleChartIcon /> },
  { label: "Entity Curation", path: "/curation", icon: <FactCheckOutlinedIcon /> },
  { label: "Run History", path: "/runs", icon: <HistoryIcon /> },
];

const NAV_ITEMS_BOTTOM = [
  { label: "MCP Connect", path: "/mcp-connect", icon: <CableIcon /> },
  { label: "API Keys", path: "/api-keys", icon: <KeyIcon /> },
  { label: "Settings", path: "/settings", icon: <SettingsIcon /> },
];

export default function Layout({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const { mode, toggleTheme } = useThemeMode();
  const { logout } = useAuth();
  const theme = useTheme();
  const isDark = mode === "dark";

  const currentWidth = collapsed ? DRAWER_WIDTH_COLLAPSED : DRAWER_WIDTH;

  const renderNavItems = (items: typeof NAV_ITEMS_TOP, isMobile = false) =>
    items.map((item) => {
      const selected = location.pathname === item.path;
      return (
        <Tooltip
          key={item.path}
          title={collapsed && !isMobile ? item.label : ""}
          placement="right"
          arrow
        >
          <ListItemButton
            selected={selected}
            onClick={() => {
              navigate(item.path);
              setMobileOpen(false);
            }}
            sx={{
              mb: 0.5,
              borderRadius: collapsed && !isMobile ? 2 : "0 24px 24px 0",
              mx: collapsed && !isMobile ? 1 : 0,
              px: collapsed && !isMobile ? 1.5 : 2,
              justifyContent: collapsed && !isMobile ? "center" : "flex-start",
              "& .MuiListItemIcon-root": {
                color: selected ? "primary.main" : "text.secondary",
                minWidth: collapsed && !isMobile ? 0 : 40,
                justifyContent: "center",
              },
            }}
          >
            <ListItemIcon>{item.icon}</ListItemIcon>
            {(!collapsed || isMobile) && (
              <ListItemText
                primary={item.label}
                primaryTypographyProps={{
                  fontWeight: selected ? 600 : 400,
                  fontSize: 14,
                }}
              />
            )}
            {selected && (
              <Box
                sx={{
                  position: "absolute",
                  left: 0,
                  top: "50%",
                  transform: "translateY(-50%)",
                  width: 3,
                  height: "60%",
                  borderRadius: "0 2px 2px 0",
                  bgcolor: "primary.main",
                  boxShadow: (theme) =>
                    `4px 0 12px ${alpha(theme.palette.primary.main, 0.3)}`,
                }}
              />
            )}
          </ListItemButton>
        </Tooltip>
      );
    });

  const desktopDrawer = (
    <Box sx={{ height: "100%", display: "flex", flexDirection: "column" }}>
      <Toolbar /> {/* spacer to clear the fixed AppBar */}

      {!collapsed && (
        <Box sx={{ px: 2, pb: 1.5 }}>
          <Typography
            variant="caption"
            sx={{
              fontWeight: 600,
              textTransform: "uppercase",
              letterSpacing: "0.1em",
              color: "text.disabled",
              fontSize: "0.65rem",
            }}
          >
            Navigation
          </Typography>
        </Box>
      )}

      <List sx={{ pr: collapsed ? 0 : 1, flex: 1 }}>
        {renderNavItems(NAV_ITEMS_TOP)}
      </List>

      {!collapsed ? (
        <Box sx={{ px: 2, pb: 0.5 }}>
          <Box sx={{ borderTop: 1, borderColor: "divider", mb: 1.5 }} />
          <Typography
            variant="caption"
            sx={{
              fontWeight: 600,
              textTransform: "uppercase",
              letterSpacing: "0.1em",
              color: "text.disabled",
              fontSize: "0.65rem",
            }}
          >
            System
          </Typography>
        </Box>
      ) : (
        <Box sx={{ mx: 1, mb: 0.5 }}>
          <Box sx={{ borderTop: 1, borderColor: "divider" }} />
        </Box>
      )}

      <List sx={{ pr: collapsed ? 0 : 1 }}>
        {renderNavItems(NAV_ITEMS_BOTTOM)}
      </List>

      {/* Collapse toggle */}
      <Box
        sx={{
          borderTop: 1,
          borderColor: "divider",
          display: "flex",
          justifyContent: collapsed ? "center" : "flex-end",
          p: 1,
        }}
      >
        <Tooltip title={collapsed ? "Expand sidebar" : "Collapse sidebar"} placement="right">
          <IconButton
            onClick={() => setCollapsed((prev) => !prev)}
            size="small"
            sx={{ color: "text.secondary" }}
          >
            {collapsed ? <ChevronRightIcon /> : <ChevronLeftIcon />}
          </IconButton>
        </Tooltip>
      </Box>
    </Box>
  );

  const mobileDrawer = (
    <Box sx={{ height: "100%", display: "flex", flexDirection: "column" }}>
      <Toolbar />

      <Box sx={{ px: 2, pb: 1.5 }}>
        <Typography
          variant="caption"
          sx={{
            fontWeight: 600,
            textTransform: "uppercase",
            letterSpacing: "0.1em",
            color: "text.disabled",
            fontSize: "0.65rem",
          }}
        >
          Navigation
        </Typography>
      </Box>

      <List sx={{ pr: 1, flex: 1 }}>
        {renderNavItems(NAV_ITEMS_TOP, true)}
      </List>

      <Box sx={{ px: 2, pb: 0.5 }}>
        <Box sx={{ borderTop: 1, borderColor: "divider", mb: 1.5 }} />
        <Typography
          variant="caption"
          sx={{
            fontWeight: 600,
            textTransform: "uppercase",
            letterSpacing: "0.1em",
            color: "text.disabled",
            fontSize: "0.65rem",
          }}
        >
          System
        </Typography>
      </Box>

      <List sx={{ pr: 1 }}>
        {renderNavItems(NAV_ITEMS_BOTTOM, true)}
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
            sx={{
              flexGrow: 1,
              fontWeight: 700,
              letterSpacing: "-0.02em",
            }}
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
          <Tooltip title="Sign out">
            <IconButton
              onClick={() => logout()}
              sx={{
                color: "text.secondary",
                "&:hover": {
                  bgcolor: alpha(theme.palette.error.main, 0.08),
                  color: "error.main",
                },
              }}
            >
              <LogoutIcon />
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
        {mobileDrawer}
      </Drawer>

      {/* Desktop drawer */}
      <Drawer
        variant="permanent"
        sx={{
          display: { xs: "none", md: "block" },
          "& .MuiDrawer-paper": {
            width: currentWidth,
            boxSizing: "border-box",
            border: "none",
            backgroundImage: isDark
              ? "linear-gradient(180deg, rgba(30,41,59,1) 0%, rgba(15,23,42,0.95) 100%)"
              : "linear-gradient(180deg, rgba(255,255,255,1) 0%, rgba(241,245,249,0.6) 100%)",
            transition: "width 0.2s ease",
            overflowX: "hidden",
          },
        }}
        open
      >
        {desktopDrawer}
      </Drawer>

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          p: { xs: 2, sm: 3 },
          width: { md: `calc(100% - ${currentWidth}px)` },
          ml: { md: `${currentWidth}px` },
          mt: 8,
          transition: "margin-left 0.2s ease, width 0.2s ease",
        }}
      >
        {children}
      </Box>
    </Box>
  );
}
