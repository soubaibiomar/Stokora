/**
 * Typed contracts matching docs/api/openapi.json (API-01 v1.0.0) 1:1.
 * Do not add invented fields not present in the verified FastAPI OpenAPI schema.
 */

export interface SnapshotMeta {
  dataset: string;
  snapshot_id: string;
  publish_attempt_id: string;
  kpi_version: string;
  is_simulated: boolean;
  published_at: string;
  processing_mode: string;
  mode_reason: string;
}

export interface ProvenanceEnvelope {
  dataset: string;
  tenant_id: string;
  snapshot_id: string;
  publish_attempt_id: string;
  kpi_version: string;
  is_simulated: boolean;
  unit: string;
  cache_hit: boolean;
}

export interface PaginationMeta {
  limit: number;
  offset: number;
  total_count: number;
}

export interface HealthResponse {
  status: string;
  service: string;
  snapshot_ready: boolean | null;
}

export interface FilterMetadataResponse extends ProvenanceEnvelope {
  sites: string[];
  categories: string[];
  products: string[];
  seasons: string[];
  event_types: string[];
  period_months: string[];
}

export interface InventoryPeriodRow {
  site_id: string;
  product_id: string;
  category_id: string;
  period_month: string;
  total_days: number;
  observed_days: number;
  missing_days: number;
  completeness_rate: number;
  units_sold_total: number;
  stockout_days: number;
  overstock_days: number;
  zero_closing_days: number;
  stockout_rate: number;
  overstock_rate: number;
  availability_rate: number;
  avg_inventory_units: number;
  inventory_turnover: number | null;
  avg_coverage_days: number;
  avg_inventory_value_at_cost: string;
  immobilized_value_overstock: string;
  currency: string;
  kpi_status: string;
}

export interface InventoryMetricsResponse extends ProvenanceEnvelope {
  pagination: PaginationMeta;
  items: InventoryPeriodRow[];
}

export interface StockRiskRow {
  site_id: string;
  product_id: string;
  category_id: string;
  total_days: number;
  stockout_days: number;
  overstock_days: number;
  units_sold_total: number;
  stockout_rate: number;
  overstock_rate: number;
  availability_rate: number;
  avg_inventory_units: number;
  avg_inventory_value_at_cost: string;
  immobilized_value_overstock: string;
  currency: string;
  stockout_rank: number;
  overstock_rank: number;
}

export interface StockRiskResponse extends ProvenanceEnvelope {
  ranking_dimension: string;
  pagination: PaginationMeta;
  items: StockRiskRow[];
}

export interface SeasonalSalesRow {
  site_id: string;
  product_id: string;
  category_id: string;
  year: number;
  season_label: string;
  observed_days: number;
  units_sold_total: number;
  revenue_total: string;
  avg_daily_units: number;
  avg_daily_revenue: string;
  seasonal_demand_index: number | null;
  yoy_growth_pct: number | null;
  currency: string;
  calendar_source_type: string;
}

export interface SeasonalSalesResponse extends ProvenanceEnvelope {
  pagination: PaginationMeta;
  items: SeasonalSalesRow[];
}

export interface EventSalesRow {
  site_id: string;
  category_id: string;
  event_type: string;
  event_name: string;
  event_days: number;
  observed_sku_days: number;
  raw_units_total: number;
  raw_revenue_total: string;
  avg_daily_units: number;
  regular_avg_daily_units: number | null;
  comparable_uplift_pct: number | null;
  currency: string;
  calendar_source_type: string;
  association_label: string;
}

export interface EventSalesResponse extends ProvenanceEnvelope {
  pagination: PaginationMeta;
  items: EventSalesRow[];
}

export interface ProductSeasonalRankingRow {
  season_label: string;
  product_id: string;
  category_id: string;
  units_sold_total: number;
  revenue_total: string;
  avg_daily_units: number;
  seasonal_demand_index: number | null;
  seasonal_rank: number;
  currency: string;
  calendar_source_type: string;
}

export interface ProductRankingsResponse extends ProvenanceEnvelope {
  pagination: PaginationMeta;
  items: ProductSeasonalRankingRow[];
}

export interface DashboardOverviewResponse extends ProvenanceEnvelope {
  currency: string;
  total_sku_days: number;
  observed_sku_days: number;
  completeness_rate: number;
  total_units_sold: number;
  aggregate_stockout_rate: number | null;
  aggregate_overstock_rate: number | null;
  aggregate_availability_rate: number | null;
  total_avg_inventory_value_at_cost: string;
  total_immobilized_value_overstock: string;
  top_stockout_products: StockRiskRow[];
  top_overstock_products: StockRiskRow[];
  event_associations: EventSalesRow[];
  calendar_source_type: string;
  association_label: string;
}

export interface SessionInfo {
  authenticated: boolean;
  sub: string;
  tenant_id: string;
  roles: string[];
  sites: string[];
  datasets: string[];
  exp: number;
  auth_mode: "isolated_demo";
}

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
  };
}
