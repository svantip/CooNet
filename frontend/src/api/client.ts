import axios, { AxiosError } from "axios";

const API_BASE = "/api";
const API_KEY_STORAGE = "coonet_api_key";
// Header tag used to distinguish the session-validation call from regular
// API requests. Only a 401/403 on a tagged request means the stored key is
// actually invalid — for everything else, a permission error on one action
// must not log the user out of the whole app.
const AUTH_PROBE_HEADER = "X-Auth-Probe";

const api = axios.create({ baseURL: API_BASE });

api.interceptors.request.use((config) => {
  const key = localStorage.getItem(API_KEY_STORAGE);
  if (key) config.headers["X-API-Key"] = key;
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error instanceof AxiosError) {
      const status = error.response?.status ?? 0;
      const wasProbe = error.config?.headers?.[AUTH_PROBE_HEADER] === "1";
      if (wasProbe && [401, 403].includes(status)) {
        localStorage.removeItem(API_KEY_STORAGE);
      }
    }
    return Promise.reject(error);
  },
);

export const setApiKey = (k: string) => localStorage.setItem(API_KEY_STORAGE, k);
export const getApiKey = () => localStorage.getItem(API_KEY_STORAGE);
export const clearApiKey = () => localStorage.removeItem(API_KEY_STORAGE);

export const login = (password: string) =>
  api
    .post<{ api_key: string; key: ApiKey }>("/auth/login", { password })
    .then((r) => {
      setApiKey(r.data.api_key);
      return r.data.key;
    });

export const logout = () => api.post("/auth/logout").finally(clearApiKey);

/**
 * Extracts a human-readable message from an error, preferring the server's
 * `detail` field (FastAPI standard) over the generic Axios status message.
 */
export function getErrorMessage(e: unknown, fallback: string): string {
  if (e instanceof AxiosError) {
    const detail = e.response?.data?.detail;
    if (typeof detail === "string" && detail.length > 0) return detail;
  }
  if (e instanceof Error && e.message) return e.message;
  return fallback;
}

// ── API Keys ────────────────────────────────────────

export interface ApiKey {
  id: number;
  name: string;
  prefix: string;
  scope: "admin" | "read";
  is_primary: boolean;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface ApiKeyWithPlaintext extends ApiKey {
  key: string;
}

export const getMyKey = () =>
  api
    .get<ApiKey>("/api-keys/me", { headers: { [AUTH_PROBE_HEADER]: "1" } })
    .then((r) => r.data);
export const listApiKeys = () => api.get<ApiKey[]>("/api-keys").then((r) => r.data);
export const rotatePrimaryKey = () =>
  api.post<ApiKeyWithPlaintext>("/api-keys/rotate-primary").then((r) => r.data);
export const createApiKey = (name: string) =>
  api.post<ApiKeyWithPlaintext>("/api-keys", { name }).then((r) => r.data);
export const revokeApiKey = (id: number) => api.delete(`/api-keys/${id}`);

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
  entity_min_articles: number;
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

// ── Entity curation ─────────────────────────────────

export interface EntityTerm {
  id: number;
  entity_type: string;
  entity_text: string;
  canonical_id: number | null;
  canonical_text: string | null;
  blocked: boolean;
  mention_count: number;
  article_count: number;
  curated_at: string | null;
  flags: string[];
  suspicion_score: number;
  sample_title: string | null;
  // Only populated on the curated tab — terms that were merged into this
  // canonical. Empty/undefined elsewhere.
  aliases?: CuratedAlias[];
}

export interface TermListResponse {
  items: EntityTerm[];
  total: number;
}

export interface TermSearchResult {
  id: number;
  entity_type: string;
  entity_text: string;
}

export interface CuratedAlias {
  id: number;
  entity_type: string;
  entity_text: string;
}

export interface CuratedGroup {
  id: number;
  entity_type: string;
  entity_text: string;
  blocked: boolean;
  mention_count: number;
  article_count: number;
  curated_at: string | null;
  aliases: CuratedAlias[];
}

export interface CuratedGroupListResponse {
  items: CuratedGroup[];
  total: number;
}

export const getUncuratedTerms = (params: {
  limit?: number;
  offset?: number;
  min_mentions?: number;
  min_articles?: number;
  entity_type?: string;
  search?: string;
  sort?: "mentions" | "suspicion" | "articles";
  direction?: "asc" | "desc";
  suspicious_only?: boolean;
} = {}) =>
  api.get<TermListResponse>("/entities/terms/uncurated", { params }).then((r) => r.data);

export const getCuratedTerms = (params: {
  limit?: number;
  offset?: number;
  entity_type?: string;
  search?: string;
  sort?: "curated_at" | "mentions" | "articles";
} = {}): Promise<TermListResponse> =>
  api
    .get<CuratedGroupListResponse>("/entities/terms/curated", { params })
    .then((r) => ({
      // Adapt the canonical-grouped response back into the EntityTerm shape
      // the curation UI consumes. Fields the curated tab doesn't use
      // (canonical_id/canonical_text, suspicion flags, sample_title) get
      // harmless defaults; aliases carries the absorbed terms.
      items: r.data.items.map((g): EntityTerm => ({
        id: g.id,
        entity_type: g.entity_type,
        entity_text: g.entity_text,
        canonical_id: null,
        canonical_text: null,
        blocked: g.blocked,
        mention_count: g.mention_count,
        article_count: g.article_count,
        curated_at: g.curated_at,
        flags: [],
        suspicion_score: 0,
        sample_title: null,
        aliases: g.aliases,
      })),
      total: r.data.total,
    }));

export const searchTerms = (search: string, entity_type?: string, limit = 20) =>
  api
    .get<{ items: TermSearchResult[] }>("/entities/terms", {
      params: { search, entity_type, limit },
    })
    .then((r) => r.data.items);

export type TermAction = "block" | "unblock" | "retype" | "merge" | "unmerge";

export interface PatchTermBody {
  action: TermAction;
  target_type?: string;
  target_term_id?: number;
}

export interface PatchTermResult {
  ok: boolean;
  id: number;
  requested: TermAction;
  applied: TermAction;
  canonical_id: number | null;
  canonical_text: string | null;
  canonical_type: string | null;
}

export const patchTerm = (id: number, body: PatchTermBody) =>
  api.patch<PatchTermResult>(`/entities/terms/${id}`, body).then((r) => r.data);

export interface TermArticle {
  id: number;
  title: string;
  url: string;
  published: string | null;
  portal_name: string | null;
}

export interface TermArticleListResponse {
  items: TermArticle[];
  total: number;
}

export const getTermArticles = (id: number, offset = 0, limit = 5) =>
  api
    .get<TermArticleListResponse>(`/entities/terms/${id}/articles`, {
      params: { offset, limit },
    })
    .then((r) => r.data);

// ── Junk patterns ────────────────────────────────────

export type JunkPatternActionType = "literal_remove" | "cut_from_marker";

export interface JunkPattern {
  id: number;
  pattern: string;
  description: string | null;
  action_type: JunkPatternActionType;
  created_at: string;
  last_applied_at: string | null;
  articles_cleaned: number;
}

export interface JunkPatternPreviewItem {
  id: number;
  title: string;
  url: string;
  portal_name: string | null;
  published: string | null;
  snippet: string;
}

export interface JunkPatternPreview {
  total: number;
  items: JunkPatternPreviewItem[];
}

export const getJunkPatterns = (params?: {
  search?: string;
  sort?: "created" | "pattern" | "articles_cleaned";
  direction?: "asc" | "desc";
}) => api.get<JunkPattern[]>("/junk-patterns", { params }).then((r) => r.data);

export const createJunkPattern = (data: {
  pattern: string;
  description?: string;
  action_type?: JunkPatternActionType;
}) => api.post<JunkPattern>("/junk-patterns", data).then((r) => r.data);

export interface BulkCreateResultItem {
  pattern: string;
  status: "created" | "duplicate" | "too_short";
  id: number | null;
}

export interface BulkCreateResult {
  created: JunkPattern[];
  skipped: BulkCreateResultItem[];
  total_created: number;
  total_skipped: number;
}

export const createJunkPatternsBulk = (data: {
  patterns: string[];
  description?: string;
  action_type?: JunkPatternActionType;
}) => api.post<BulkCreateResult>("/junk-patterns/bulk", data).then((r) => r.data);

export interface CurationJobAck {
  job_id: number | null;
}

export const deleteJunkPattern = (id: number) =>
  api.delete<CurationJobAck>(`/junk-patterns/${id}`).then((r) => r.data);

export const reapplyJunkPattern = (id: number, mode: "apply" | "restore" = "apply") =>
  api
    .post<CurationJobAck>(`/junk-patterns/${id}/apply`, null, { params: { mode } })
    .then((r) => r.data);

export const applyJunkPatternsBulk = (pattern_ids: number[]) =>
  api
    .post<CurationJobAck>("/junk-patterns/apply-bulk", { pattern_ids })
    .then((r) => r.data);

export const updateJunkPattern = (
  id: number,
  data: {
    pattern?: string;
    description?: string | null;
    action_type?: JunkPatternActionType;
  },
) => api.patch<JunkPattern>(`/junk-patterns/${id}`, data).then((r) => r.data);

export type CurationJobKind = "apply" | "restore" | "bulk_apply";
export type CurationJobStatus =
  | "queued"
  | "running"
  | "complete"
  | "failed"
  | "cancelled";
export type CurationJobPhase = "scanning" | "cleaning" | "ner" | "finalizing" | "done";

export interface CurationJob {
  id: number;
  kind: CurationJobKind;
  pattern_ids: number[];
  status: CurationJobStatus;
  phase: CurationJobPhase | null;
  processed: number;
  total: number;
  changed_article_count: number;
  new_entity_count: number;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface CurationJobList {
  items: CurationJob[];
  total: number;
}

export const getCurationJobs = (params?: {
  status?: CurationJobStatus;
  offset?: number;
  limit?: number;
}) =>
  api
    .get<CurationJobList>("/curation-jobs", { params })
    .then((r) => r.data);

export const getCurationJob = (id: number) =>
  api.get<CurationJob>(`/curation-jobs/${id}`).then((r) => r.data);

export const cancelCurationJob = (id: number) =>
  api.post(`/curation-jobs/${id}/cancel`).then((r) => r.data);

export interface CurationApplication {
  id: number;
  job_id: number;
  article_id: number;
  article_title: string | null;
  article_url: string | null;
  portal_name: string | null;
  pattern_id: number | null;
  pattern_version_id: number | null;
  pattern_text_at_apply: string | null;
  action_type_at_apply: JunkPatternActionType | null;
  content_before: string;
  content_after: string;
  bytes_removed: number;
  created_at: string;
}

export interface CurationApplicationList {
  items: CurationApplication[];
  total: number;
}

export const getPatternApplications = (
  pattern_id: number,
  offset = 0,
  limit = 20,
) =>
  api
    .get<CurationApplicationList>(`/junk-patterns/${pattern_id}/applications`, {
      params: { offset, limit },
    })
    .then((r) => r.data);

export const revertApplication = (application_id: number) =>
  api
    .post<{ application_id: number; article_id: number }>(
      `/junk-patterns/applications/${application_id}/revert`,
    )
    .then((r) => r.data);

export const previewJunkPattern = (id: number, offset = 0, limit = 10) =>
  api
    .get<JunkPatternPreview>(`/junk-patterns/${id}/preview`, {
      params: { offset, limit },
    })
    .then((r) => r.data);

export const previewJunkPatternByText = (
  pattern: string,
  offset = 0,
  limit = 10,
  action_type: JunkPatternActionType = "literal_remove",
) =>
  api
    .get<JunkPatternPreview>("/junk-patterns/preview", {
      params: { pattern, offset, limit, action_type },
    })
    .then((r) => r.data);

export interface JunkPatternSuggestion {
  portal_name: string;
  lines: string[];
  article_count: number;
  score: number;
  avg_position: number;
  suggested_action: JunkPatternActionType;
  tail_preview: string[];
  mid_article_warning: boolean;
}

export type JunkPatternSuggestionsStatus = "idle" | "running" | "failed";

export interface JunkPatternSuggestionsResponse {
  suggestions: JunkPatternSuggestion[];
  computed_at: string | null;
  status: JunkPatternSuggestionsStatus;
  count: number;
  last_error: string | null;
}

export const getJunkPatternSuggestions = () =>
  api
    .get<JunkPatternSuggestionsResponse>("/junk-patterns/suggestions")
    .then((r) => r.data);

export const refreshJunkPatternSuggestions = () =>
  api
    .post<{ status: JunkPatternSuggestionsStatus }>(
      "/junk-patterns/suggestions/refresh",
    )
    .then((r) => r.data);

// ── Article imports ──────────────────────────────────

export type ImportRowSeverity = "error" | "warning";

export interface ImportRowIssue {
  line_number: number;
  severity: ImportRowSeverity;
  reason: string;
  url: string | null;
}

export interface ValidationReport {
  file_token: string;
  total_rows: number;
  valid_rows: number;
  duplicate_count: number;
  error_count: number;
  warning_count: number;
  error_sample: ImportRowIssue[];
}

export type ImportJobStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled";
export type ImportJobPhase = "parsing" | "inserting" | "ner" | "finished";

export interface ImportJob {
  id: number;
  portal_id: number;
  status: ImportJobStatus;
  phase: ImportJobPhase | null;
  total_rows: number;
  processed: number;
  inserted: number;
  skipped_duplicates: number;
  error_count: number;
  new_entity_count: number;
  error_sample: ImportRowIssue[];
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ImportJobList {
  items: ImportJob[];
  total: number;
}

export const validateImport = (
  file: File,
  portal_id: number,
  onUploadProgress?: (loaded: number, total: number) => void,
) => {
  const form = new FormData();
  form.append("file", file);
  form.append("portal_id", String(portal_id));
  return api
    .post<ValidationReport>("/imports/validate", form, {
      onUploadProgress: (event) => {
        if (onUploadProgress && event.total) {
          onUploadProgress(event.loaded, event.total);
        }
      },
    })
    .then((r) => r.data);
};

export const startImport = (file_token: string, portal_id: number) =>
  api
    .post<{ job_id: number }>("/imports", { file_token, portal_id })
    .then((r) => r.data);

export const getImportJob = (id: number) =>
  api.get<ImportJob>(`/imports/${id}`).then((r) => r.data);

export const listImportJobs = (offset = 0, limit = 20) =>
  api
    .get<ImportJobList>("/imports", { params: { offset, limit } })
    .then((r) => r.data);

export const cancelImportJob = (id: number) =>
  api.post(`/imports/${id}/cancel`).then((r) => r.data);
