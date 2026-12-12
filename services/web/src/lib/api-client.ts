/**
 * Typed client-side API fetcher talking exclusively to the Next.js server-side BFF proxy (/api/proxy/*).
 * Includes:
 * - AbortController request cancellation for stale filter changes
 * - In-flight deduplication
 * - Identity-scoped in-memory cache cleared completely on logout or tenant change
 */

import type {
  CreateScenarioPayload,
  DashboardOverviewResponse,
  DecisionAuditResponse,
  DecisionDetailResponse,
  DecisionKpisResponse,
  DecisionListResponse,
  DecisionTransitionResponse,
  EventSalesResponse,
  FilterMetadataResponse,
  ForecastDailyResponse,
  ForecastMetadataResponse,
  ForecastModelsResponse,
  ForecastSeasonalResponse,
  ForecastWeeklyResponse,
  HealthResponse,
  InventoryMetricsResponse,
  InventorySortKey,
  InventoryTrendResponse,
  SalesSummaryResponse,
  OptimizeDecisionResponse,
  ProductRankingsResponse,
  RiskAlertResponse,
  ScenarioResponse,
  SeasonalSalesResponse,
  SessionInfo,
  SnapshotMeta,
  StockRiskResponse,
  StockoutEpisodesResponse,
} from "./types";
import type { DatasetCatalogue, FrnDaily, FrnForecasts, FrnOverview, FrnRankings } from "./frn-types";

export class ApiClientError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

interface CacheEntry {
  data: unknown;
  cachedAt: number;
}

let activeScopeKey = "";
let cacheGeneration = 0;
const responseCache = new Map<string, CacheEntry>();
const inflightMap = new Map<string, Promise<unknown>>();
const CACHE_TTL_MS = 15_000;

export function setClientCacheScope(session: SessionInfo): void {
  const nextKey = JSON.stringify([
    session.tenant_id, session.sub, session.roles, session.sites, session.datasets, session.products, session.exp,
  ]);
  if (activeScopeKey && activeScopeKey !== nextKey) {
    clearClientCache();
  }
  activeScopeKey = nextKey;
}

export function clearClientCache(): void {
  cacheGeneration += 1;
  responseCache.clear();
  inflightMap.clear();
  activeScopeKey = "";
}

function buildQuery(params: Record<string, string | number | null | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

async function fetchJson<T>(
  url: string,
  options?: { signal?: AbortSignal; bypassCache?: boolean }
): Promise<T> {
  const bypass = options?.bypassCache ?? false;
  const generation = cacheGeneration;
  const cacheKey = `${generation}|${url}`;
  const now = Date.now();

  if (!bypass) {
    const cached = responseCache.get(cacheKey);
    if (cached && now - cached.cachedAt < CACHE_TTL_MS) {
      return cached.data as T;
    }
    const existing = inflightMap.get(cacheKey);
    if (existing) {
      return (await existing) as T;
    }
  }

  const reqPromise = (async () => {
    const res = await fetch(url, {
      method: "GET",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
      signal: options?.signal,
    });
    const text = await res.text();
    let body: unknown = null;
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      body = null;
    }
    if (!res.ok) {
      const errObj = (body as { error?: { code?: string; message?: string } } | null)?.error;
      throw new ApiClientError(
        res.status,
        errObj?.code ?? `http_${res.status}`,
        errObj?.message ?? `Erreur API (${res.status})`
      );
    }
    if (!bypass && generation === cacheGeneration) {
      responseCache.set(cacheKey, { data: body, cachedAt: Date.now() });
      if (responseCache.size > 64) {
        const oldest = responseCache.keys().next().value;
        if (oldest) responseCache.delete(oldest);
      }
    }
    return body as T;
  })();

  if (!bypass) {
    inflightMap.set(cacheKey, reqPromise);
  }
  try {
    return await reqPromise;
  } finally {
    inflightMap.delete(cacheKey);
  }
}

function readCsrfCookie(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|; )stokora_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function postJson<T>(
  url: string,
  payload: unknown,
  options?: { idempotencyKey?: string; correlationId?: string; signal?: AbortSignal }
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Content-Type": "application/json",
  };
  const csrf = readCsrfCookie();
  if (csrf) headers["x-stokora-csrf"] = csrf;
  if (options?.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
  if (options?.correlationId) headers["X-Correlation-ID"] = options.correlationId;

  const res = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers,
    body: JSON.stringify(payload),
    signal: options?.signal,
  });
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!res.ok) {
    const errObj = (body as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiClientError(
      res.status,
      errObj?.code ?? `http_${res.status}`,
      errObj?.message ?? `Erreur API (${res.status})`
    );
  }
  // Invalidate cached decision lists after state-changing mutations
  for (const k of Array.from(responseCache.keys())) {
    if (k.includes("/api/v1/decisions")) responseCache.delete(k);
  }
  return body as T;
}

export const apiClient = {
  getSession(signal?: AbortSignal): Promise<SessionInfo> {
    return fetchJson<SessionInfo>("/api/auth/session", { signal, bypassCache: true });
  },

  getHealthLive(signal?: AbortSignal): Promise<HealthResponse> {
    return fetchJson<HealthResponse>("/api/proxy/health/live", { signal, bypassCache: true });
  },

  getHealthReady(signal?: AbortSignal): Promise<HealthResponse> {
    return fetchJson<HealthResponse>("/api/proxy/health/ready", { signal, bypassCache: true });
  },

  getCurrentSnapshot(dataset?: string, signal?: AbortSignal): Promise<SnapshotMeta> {
    return fetchJson<SnapshotMeta>(
      `/api/proxy/api/v1/snapshots/current${buildQuery({ dataset })}`,
      { signal, bypassCache: true }
    );
  },

  getFilters(dataset?: string, signal?: AbortSignal): Promise<FilterMetadataResponse> {
    return fetchJson<FilterMetadataResponse>(
      `/api/proxy/api/v1/metadata/filters${buildQuery({ dataset })}`,
      { signal }
    );
  },

  getDashboardOverview(
    params: { dataset?: string; site_id?: string; category_id?: string },
    signal?: AbortSignal
  ): Promise<DashboardOverviewResponse> {
    return fetchJson<DashboardOverviewResponse>(
      `/api/proxy/api/v1/dashboard/overview${buildQuery(params)}`,
      { signal }
    );
  },

  getInventoryMetrics(
    params: {
      dataset?: string;
      site_id?: string;
      product_id?: string;
      category_id?: string;
      period_month?: string;
      month_from?: string;
      month_to?: string;
      limit?: number;
      offset?: number;
      sort_by?: InventorySortKey;
      sort_dir?: "asc" | "desc";
    },
    signal?: AbortSignal
  ): Promise<InventoryMetricsResponse> {
    return fetchJson<InventoryMetricsResponse>(
      `/api/proxy/api/v1/inventory/metrics${buildQuery(params)}`,
      { signal }
    );
  },

  getInventoryTrend(
    params: { dataset?: string; site_id?: string; category_id?: string; month_from?: string; month_to?: string },
    signal?: AbortSignal
  ): Promise<InventoryTrendResponse> {
    return fetchJson<InventoryTrendResponse>(
      `/api/proxy/api/v1/inventory/trend${buildQuery(params)}`,
      { signal }
    );
  },

  getSalesSummary(
    params: { dataset?: string; site_id?: string; category_id?: string; season_label?: string },
    signal?: AbortSignal
  ): Promise<SalesSummaryResponse> {
    return fetchJson<SalesSummaryResponse>(
      `/api/proxy/api/v1/sales/summary${buildQuery(params)}`,
      { signal }
    );
  },

  getStockouts(
    params: { dataset?: string; site_id?: string; category_id?: string; limit?: number; offset?: number },
    signal?: AbortSignal
  ): Promise<StockRiskResponse> {
    return fetchJson<StockRiskResponse>(
      `/api/proxy/api/v1/inventory/stockouts${buildQuery(params)}`,
      { signal }
    );
  },

  getRiskAlerts(
    params: { dataset?: string; site_id?: string; category_id?: string; alert_type?: string; limit?: number },
    signal?: AbortSignal
  ): Promise<RiskAlertResponse> {
    return fetchJson(`/api/proxy/api/v1/alerts${buildQuery(params)}`, { signal });
  },

  getStockoutEpisodes(
    params: { dataset?: string; site_id?: string; category_id?: string; limit?: number },
    signal?: AbortSignal
  ): Promise<StockoutEpisodesResponse> {
    return fetchJson(`/api/proxy/api/v1/kpis/stockout-episodes${buildQuery(params)}`, { signal });
  },

  getOverstock(
    params: { dataset?: string; site_id?: string; category_id?: string; limit?: number; offset?: number },
    signal?: AbortSignal
  ): Promise<StockRiskResponse> {
    return fetchJson<StockRiskResponse>(
      `/api/proxy/api/v1/inventory/overstock${buildQuery(params)}`,
      { signal }
    );
  },

  getSeasonality(
    params: {
      dataset?: string;
      site_id?: string;
      product_id?: string;
      category_id?: string;
      season_label?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal
  ): Promise<SeasonalSalesResponse> {
    return fetchJson<SeasonalSalesResponse>(
      `/api/proxy/api/v1/sales/seasonality${buildQuery(params)}`,
      { signal }
    );
  },

  getEvents(
    params: {
      dataset?: string;
      site_id?: string;
      category_id?: string;
      event_type?: string;
      event_name?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal
  ): Promise<EventSalesResponse> {
    return fetchJson<EventSalesResponse>(
      `/api/proxy/api/v1/sales/events${buildQuery(params)}`,
      { signal }
    );
  },

  getProductRankings(
    params: { dataset?: string; season_label?: string; category_id?: string; limit?: number; offset?: number },
    signal?: AbortSignal
  ): Promise<ProductRankingsResponse> {
    return fetchJson<ProductRankingsResponse>(
      `/api/proxy/api/v1/products/rankings${buildQuery(params)}`,
      { signal }
    );
  },

  /* ---- STEP 09 / STEP 10: Forecasts (P01/P02) & Decisions (D01) ---- */
  getForecastMetadata(dataset?: string, signal?: AbortSignal): Promise<ForecastMetadataResponse> {
    return fetchJson<ForecastMetadataResponse>(
      `/api/proxy/api/v1/forecasts/metadata${buildQuery({ dataset })}`,
      { signal }
    );
  },

  getForecastsDaily(
    params: { dataset?: string; site_id?: string; product_id?: string; forecast_origin?: string; limit?: number; offset?: number },
    signal?: AbortSignal
  ): Promise<ForecastDailyResponse> {
    return fetchJson<ForecastDailyResponse>(
      `/api/proxy/api/v1/forecasts/daily${buildQuery(params)}`,
      { signal }
    );
  },

  getForecastsWeekly(
    params: { dataset?: string; site_id?: string; product_id?: string; forecast_origin?: string; limit?: number; offset?: number },
    signal?: AbortSignal
  ): Promise<ForecastWeeklyResponse> {
    return fetchJson<ForecastWeeklyResponse>(
      `/api/proxy/api/v1/forecasts/weekly${buildQuery(params)}`,
      { signal }
    );
  },

  getForecastsSeasonal(
    params: { dataset?: string; site_id?: string; product_id?: string; target_season?: string; target_year?: number; limit?: number; offset?: number },
    signal?: AbortSignal
  ): Promise<ForecastSeasonalResponse> {
    return fetchJson<ForecastSeasonalResponse>(
      `/api/proxy/api/v1/forecasts/seasonal${buildQuery(params)}`,
      { signal }
    );
  },

  getForecastModels(dataset?: string, signal?: AbortSignal): Promise<ForecastModelsResponse> {
    return fetchJson<ForecastModelsResponse>(
      `/api/proxy/api/v1/forecasts/models${buildQuery({ dataset })}`,
      { signal }
    );
  },

  createDecisionScenario(payload: CreateScenarioPayload): Promise<ScenarioResponse> {
    return postJson<ScenarioResponse>("/api/proxy/api/v1/decisions/scenarios", payload);
  },

  optimizeDecision(
    scenarioId: string,
    options?: { idempotencyKey?: string; correlationId?: string }
  ): Promise<OptimizeDecisionResponse> {
    return postJson<OptimizeDecisionResponse>(
      "/api/proxy/api/v1/decisions/optimize",
      { scenario_id: scenarioId },
      options
    );
  },

  listDecisions(
    params: { site_id?: string; status?: string; limit?: number; offset?: number },
    signal?: AbortSignal
  ): Promise<DecisionListResponse> {
    return fetchJson<DecisionListResponse>(
      `/api/proxy/api/v1/decisions${buildQuery(params)}`,
      { signal, bypassCache: true }
    );
  },

  getDecision(decisionId: string, signal?: AbortSignal): Promise<DecisionDetailResponse> {
    return fetchJson<DecisionDetailResponse>(
      `/api/proxy/api/v1/decisions/${encodeURIComponent(decisionId)}`,
      { signal, bypassCache: true }
    );
  },

  getDecisionKpis(signal?: AbortSignal): Promise<DecisionKpisResponse> {
    return fetchJson("/api/proxy/api/v1/kpis/decisions", { signal, bypassCache: true });
  },

  approveDecision(
    decisionId: string,
    payload: { reason: string; expected_recommendation_digest?: string },
    options?: { correlationId?: string }
  ): Promise<DecisionTransitionResponse> {
    return postJson<DecisionTransitionResponse>(
      `/api/proxy/api/v1/decisions/${encodeURIComponent(decisionId)}/approve`,
      payload,
      options
    );
  },

  rejectDecision(
    decisionId: string,
    payload: { reason: string; expected_recommendation_digest?: string },
    options?: { correlationId?: string }
  ): Promise<DecisionTransitionResponse> {
    return postJson<DecisionTransitionResponse>(
      `/api/proxy/api/v1/decisions/${encodeURIComponent(decisionId)}/reject`,
      payload,
      options
    );
  },

  modifyDecision(decisionId: string, payload: {
    reason: string;
    expected_recommendation_digest: string;
    expected_row_version: number;
    lines: { product_id: string; quantity: number }[];
  }): Promise<DecisionTransitionResponse> {
    return postJson<DecisionTransitionResponse>(
      `/api/proxy/api/v1/decisions/${encodeURIComponent(decisionId)}/modify`, payload
    );
  },

  getDecisionModifications(decisionId: string, signal?: AbortSignal) {
    return fetchJson<{ items: import("./types").DecisionModification[] }>(
      `/api/proxy/api/v1/decisions/${encodeURIComponent(decisionId)}/modifications`, { signal, bypassCache: true }
    );
  },

  getDecisionAudit(decisionId: string, signal?: AbortSignal): Promise<DecisionAuditResponse> {
    return fetchJson<DecisionAuditResponse>(
      `/api/proxy/api/v1/decisions/${encodeURIComponent(decisionId)}/audit`,
      { signal, bypassCache: true }
    );
  },

  /* FreshRetailNet-LT (real data): server-gated, hash-pinned Gold snapshot */
  getFrnOverview(signal?: AbortSignal): Promise<FrnOverview> {
    return fetchJson<FrnOverview>("/api/proxy/api/v1/frn/overview", { signal });
  },

  getFrnDaily(filter: { first_category_id?: number | null; city_id?: number | null }, signal?: AbortSignal): Promise<FrnDaily> {
    return fetchJson<FrnDaily>(`/api/proxy/api/v1/frn/sales/daily${buildQuery(filter)}`, { signal });
  },

  getFrnRankings(signal?: AbortSignal): Promise<FrnRankings> {
    return fetchJson<FrnRankings>("/api/proxy/api/v1/frn/rankings", { signal });
  },

  getFrnForecasts(signal?: AbortSignal): Promise<FrnForecasts> {
    return fetchJson<FrnForecasts>("/api/proxy/api/v1/frn/forecasts", { signal });
  },

  getDatasetCatalogue(signal?: AbortSignal): Promise<DatasetCatalogue> {
    return fetchJson<DatasetCatalogue>("/api/proxy/api/v1/datasets/capabilities", { signal, bypassCache: true });
  },
};
