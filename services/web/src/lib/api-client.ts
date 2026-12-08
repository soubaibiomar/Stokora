/**
 * Typed client-side API fetcher talking exclusively to the Next.js server-side BFF proxy (/api/proxy/*).
 * Includes:
 * - AbortController request cancellation for stale filter changes
 * - In-flight deduplication
 * - Identity-scoped in-memory cache cleared completely on logout or tenant change
 */

import type {
  DashboardOverviewResponse,
  EventSalesResponse,
  FilterMetadataResponse,
  HealthResponse,
  InventoryMetricsResponse,
  ProductRankingsResponse,
  SeasonalSalesResponse,
  SessionInfo,
  SnapshotMeta,
  StockRiskResponse,
} from "./types";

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
const responseCache = new Map<string, CacheEntry>();
const inflightMap = new Map<string, Promise<unknown>>();
const CACHE_TTL_MS = 15_000;

export function setClientCacheScope(tenantId: string, sub: string): void {
  const nextKey = `${tenantId}:${sub}`;
  if (activeScopeKey && activeScopeKey !== nextKey) {
    clearClientCache();
  }
  activeScopeKey = nextKey;
}

export function clearClientCache(): void {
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
  const cacheKey = `${activeScopeKey}|${url}`;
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
    if (!bypass) {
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
    },
    signal?: AbortSignal
  ): Promise<InventoryMetricsResponse> {
    return fetchJson<InventoryMetricsResponse>(
      `/api/proxy/api/v1/inventory/metrics${buildQuery(params)}`,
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
};
