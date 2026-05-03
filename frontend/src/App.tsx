import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { LocalizationProvider } from "@mui/x-date-pickers/LocalizationProvider";
import { AdapterDayjs } from "@mui/x-date-pickers/AdapterDayjs";
import Layout from "./components/Layout";
import ErrorBoundary from "./components/ErrorBoundary";
import Dashboard from "./pages/Dashboard";
import Portals from "./pages/Portals";
import Articles from "./pages/Articles";
import Trends from "./pages/Trends";
import RunHistory from "./pages/RunHistory";
import Settings from "./pages/Settings";
import McpConnect from "./pages/McpConnect";
import EntityGraph from "./pages/EntityGraph";
import EntityCuration from "./pages/EntityCuration";
import ArticleCuration from "./pages/ArticleCuration";
import Login from "./pages/Login";
import ApiKeys from "./pages/ApiKeys";
import ArticleImport from "./pages/ArticleImport";
import { AuthProvider, RequireAuth } from "./auth/AuthContext";

export default function App() {
  return (
    <LocalizationProvider dateAdapter={AdapterDayjs}>
      <BrowserRouter>
        <AuthProvider>
          <ErrorBoundary>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route
                path="*"
                element={
                  <RequireAuth>
                    <Layout>
                      <Routes>
                        <Route path="/" element={<Dashboard />} />
                        <Route path="/portals" element={<Portals />} />
                        <Route path="/articles" element={<Articles />} />
                        <Route path="/import" element={<ArticleImport />} />
                        <Route path="/trends" element={<Trends />} />
                        <Route path="/entity-graph" element={<EntityGraph />} />
                        <Route path="/curation" element={<EntityCuration />} />
                        <Route path="/curation/articles" element={<ArticleCuration />} />
                        <Route path="/runs" element={<RunHistory />} />
                        <Route path="/api-keys" element={<ApiKeys />} />
                        <Route path="/settings" element={<Settings />} />
                        <Route path="/mcp-connect" element={<McpConnect />} />
                        <Route path="*" element={<Navigate to="/" />} />
                      </Routes>
                    </Layout>
                  </RequireAuth>
                }
              />
            </Routes>
          </ErrorBoundary>
        </AuthProvider>
      </BrowserRouter>
    </LocalizationProvider>
  );
}
