import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Box } from "@mui/material";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Portals from "./pages/Portals";
import Articles from "./pages/Articles";
import Trends from "./pages/Trends";
import RunHistory from "./pages/RunHistory";
import Settings from "./pages/Settings";
import McpConnect from "./pages/McpConnect";

export default function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/portals" element={<Portals />} />
          <Route path="/articles" element={<Articles />} />
          <Route path="/trends" element={<Trends />} />
          <Route path="/runs" element={<RunHistory />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/mcp-connect" element={<McpConnect />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
