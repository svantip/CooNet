import axios from "axios";

const API_BASE = "/api";

const api = axios.create({ baseURL: API_BASE });

// ── Portals ─────────────────────────────────────────

export interface Portal {
  id: number;
  name: string;
  base_url: string;
  feed_url: string | null;
  sitemap_url: string | null;
  feed_type: string;
  is_active: boolean;
  last_scraped: string | null;
  created_at: string;
}

export const getPortals = () => api.get<Portal[]>("/portals").then((r) => r.data);

export const addPortal = (url: string) =>
  api.post<Portal>("/portals", { url }).then((r) => r.data);

export const togglePortal = (id: number, is_active: boolean) =>
  api.patch<Portal>(`/portals/${id}`, { is_active }).then((r) => r.data);

export const deletePortal = (id: number) => api.delete(`/portals/${id}`);

// ── Articles ────────────────────────────────────────

export interface Entity {
  id: number;
  entity_type: string;
  entity_text: string;
}

export interface Article {
  id: number;
  portal_id: number;
  portal_name: string | null;
  title: string;
  url: string;
  published: string | null;
  category: string | null;
  normalized_category: string | null;
  summary: string | null;
  content: string | null;
  scraped_at: string;
  entities: Entity[];
}

export interface ArticleList {
  items: Article[];
  total: number;
  page: number;
  page_size: number;
}

export interface ArticleFilters {
  page?: number;
  page_size?: number;
  portal_id?: number;
  search?: string;
  category?: string;
  entity_type?: string;
  entity_text?: string;
  entity_text_2?: string;
  date_from?: string;
  date_to?: string;
}

export const getArticles = (filters: ArticleFilters = {}) =>
  api.get<ArticleList>("/articles", { params: filters }).then((r) => r.data);

export const getCategories = () =>
  api.get<string[]>("/articles/categories").then((r) => r.data);

// ── Entity facets ───────────────────────────────────

export interface EntityFacet {
  entity_type: string;
  entity_text: string;
  count: number;
}

export const getEntityFacets = (entity_type?: string, limit = 10, search?: string) =>
  api
    .get<{ facets: EntityFacet[] }>("/articles/entities/facets", {
      params: { entity_type, limit, search },
    })
    .then((r) => r.data.facets);

// ── Scrape runs ─────────────────────────────────────

export interface ScrapeRunPortal {
  id: number;
  portal_id: number;
  portal_name: string | null;
  status: string | null;
  articles_found: number;
  articles_new: number;
  content_fetched: number;
  error_message: string | null;
  log_output: string | null;
}

export interface ScrapeRun {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: string;
  trigger: string;
  total_portals: number;
  total_articles: number;
  total_errors: number;
  summary: string | null;
  portal_results: ScrapeRunPortal[];
}

export interface ScrapeRunList {
  items: ScrapeRun[];
  total: number;
  page: number;
  page_size: number;
}

export const getRuns = (page = 1, page_size = 20) =>
  api.get<ScrapeRunList>("/runs", { params: { page, page_size } }).then((r) => r.data);

export const getRun = (id: number) =>
  api.get<ScrapeRun>(`/runs/${id}`).then((r) => r.data);

// ── System ──────────────────────────────────────────

export interface HealthResponse {
  status: string;
  portals: number;
  articles: number;
}

export const getHealth = () =>
  api.get<HealthResponse>("/health").then((r) => r.data);

export const triggerScrape = (portal_name?: string, fetch_all = false) =>
  api.post("/scrape", { portal_name, fetch_all }).then((r) => r.data);

// ── Stats ───────────────────────────────────────────

export interface PortalStat {
  portal: string;
  articles: number;
}

export interface DayStat {
  date: string;
  articles: number;
}

export interface CategoryStat {
  category: string;
  articles: number;
}

export const getArticlesByPortal = () =>
  api.get<PortalStat[]>("/stats/articles-by-portal").then((r) => r.data);

export const getArticlesByDay = (days = 7) =>
  api.get<DayStat[]>("/stats/articles-by-day", { params: { days } }).then((r) => r.data);

export const getTopCategories = (limit = 10) =>
  api.get<CategoryStat[]>("/stats/categories-top", { params: { limit } }).then((r) => r.data);

// ── Entity Trends ───────────────────────────────────

export interface EntityTrends {
  entities: string[];
  series: Record<string, string | number>[];
  mode?: "mentions" | "share_of_voice";
}

export const getEntityTrends = (
  days = 30,
  entity_type?: string,
  limit = 8,
  entities?: string[],
  mode: "mentions" | "share_of_voice" = "mentions",
) =>
  api
    .get<EntityTrends>("/stats/entity-trends", {
      params: { days, entity_type, limit, entities: entities?.join(","), mode },
    })
    .then((r) => r.data);

// ── Trending Entities ───────────────────────────────

export interface TrendingEntity {
  entity_text: string;
  entity_type: string;
  recent_count: number;
  avg_daily: number;
  spike_ratio: number;
}

export const getTrendingEntities = (limit = 5) =>
  api
    .get<{ trending: TrendingEntity[] }>("/stats/trending-entities", {
      params: { limit },
    })
    .then((r) => r.data.trending);

// ── Entity Portal Matrix ────────────────────────────

export interface EntityPortalMatrix {
  entities: string[];
  portals: string[];
  matrix: Record<string, string | number>[];
}

export const getEntityPortalMatrix = (days = 30, entity_type?: string, limit = 10) =>
  api
    .get<EntityPortalMatrix>("/stats/entity-portal-matrix", {
      params: { days, entity_type, limit },
    })
    .then((r) => r.data);

// ── Entity Graph ────────────────────────────────────

export interface GraphNode {
  id: string;
  entity_text: string;
  entity_type: string;
  article_count: number;
}

export interface GraphEdge {
  source: string;
  target: string;
  shared_articles: number;
}

export interface EntityGraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface CoOccurrence {
  entity_text: string;
  entity_type: string;
  shared_articles: number;
  article_count: number;
}

export const getEntityGraph = (days = 30, entity_type?: string, limit = 30) =>
  api
    .get<EntityGraphData>("/stats/entity-graph", {
      params: { days, entity_type, limit },
    })
    .then((r) => r.data);

export const getEntityCoOccurrences = (
  entity_text: string,
  entity_type?: string,
  limit = 15,
  days = 30,
) =>
  api
    .get<{ seed: { entity_text: string; entity_type: string }; co_occurrences: CoOccurrence[] }>(
      "/stats/entity-co-occurrences",
      { params: { entity_text, entity_type, limit, days } },
    )
    .then((r) => r.data);

// ── Settings ────────────────────────────────────────

export interface AppSettings {
  scrape_cron_hour: string;
  scrape_cron_minute: string;
  discord_webhook_url: string;
  smtp_email: string;
  smtp_password: string;
  smtp_to: string;
}

export const getSettings = () =>
  api.get<AppSettings>("/settings").then((r) => r.data);

export const updateSettings = (data: Partial<AppSettings>) =>
  api.put<AppSettings>("/settings", data).then((r) => r.data);

export interface TestResult {
  ok: boolean;
  message: string;
}

export const testDiscord = (webhook_url?: string) =>
  api.post<TestResult>("/settings/test-discord", { webhook_url }).then((r) => r.data);

export const testEmail = (params?: Partial<AppSettings>) =>
  api.post<TestResult>("/settings/test-email", {
    smtp_email: params?.smtp_email,
    smtp_password: params?.smtp_password,
    smtp_to: params?.smtp_to,
  }).then((r) => r.data);
