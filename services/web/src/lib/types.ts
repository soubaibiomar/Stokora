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
  components?: { snapshot: string; database: string } | null;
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
  avg_coverage_days: number | null;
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

export interface RiskAlertResponse extends ProvenanceEnvelope {
  pagination: PaginationMeta;
  items: {
    site_id: string;
    product_id: string;
    alert_type: "rupture" | "risque_rupture" | "surstock";
    priority: number;
    observed_date: string;
    explanation: string;
    data_quality_warnings: string[];
  }[];
}

export interface StockoutEpisodesResponse extends ProvenanceEnvelope {
  period_end: string | null;
  summary: {
    stockout_episodes: number;
    cumulative_stockout_days: number;
    avg_episode_days: number | null;
    max_episode_days: number | null;
  };
}

export interface DecisionKpisResponse {
  pending: number;
  examined: number;
  accepted: number;
  modified: number;
  rejected: number;
  median_time_to_decision_s: number | null;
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
  products: string[];
  exp: number;
  auth_mode: "isolated_demo";
}

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
  };
}


/* ---------------- STEP 09 / STEP 10: Forecasts (P01/P02) & Decisions (D01) ---------------- */

export interface ForecastMetadataResponse {
  dataset: string;
  tenant_id: string;
  snapshot_id: string;
  source_snapshot_id: string;
  publish_attempt_id: string;
  p01_mlflow_run_id: string;
  p02_mlflow_run_id: string;
  feature_contract_version: string;
  forecast_target_type: string;
  is_simulated: boolean;
  published_at: string;
  available_sites: string[];
  latest_complete_origins: string[];
  mart_counts: Record<string, number>;
  experimental_assumptions: Record<string, string>;
  cache_hit?: boolean;
}

export interface ForecastDailyItem {
  dataset: string;
  tenant_id: string;
  site_id: string;
  product_id: string;
  category_id: string;
  forecast_origin: string;
  horizon_day: number;
  target_date: string;
  predicted_quantity: number;
  forecast_target_type: string;
  model_name: string;
  mlflow_run_id: string;
  snapshot_id: string;
  available_at: string;
  is_simulated: boolean;
}

export interface ForecastDailyResponse {
  dataset: string;
  snapshot_id: string;
  is_simulated: boolean;
  total_count: number;
  limit: number;
  offset: number;
  items: ForecastDailyItem[];
}

export interface ForecastWeeklyItem {
  dataset: string;
  tenant_id: string;
  site_id: string;
  product_id: string;
  category_id: string;
  forecast_origin: string;
  horizon_days: number;
  horizon_days_present: number;
  horizon_completeness: string;
  predicted_7d_quantity: number;
  forecast_target_type: string;
  model_name: string;
  mlflow_run_id: string;
  snapshot_id: string;
  eligibility_status: string;
  available_at: string;
  is_simulated: boolean;
}

export interface ForecastWeeklyResponse {
  dataset: string;
  snapshot_id: string;
  is_simulated: boolean;
  total_count: number;
  limit: number;
  offset: number;
  items: ForecastWeeklyItem[];
}

export interface ForecastSeasonalItem {
  dataset: string;
  tenant_id: string;
  site_id: string;
  product_id: string;
  category_id: string;
  target_year: number;
  target_season: string;
  reference_demand_daily: number | null;
  predicted_seasonal_demand_daily: number | null;
  predicted_seasonal_uplift_pct: number | null;
  experimental_threshold_pct: number;
  regression_model_name: string;
  regression_mlflow_run_id: string;
  regression_derived_increase_flag: boolean;
  classification_model_name: string | null;
  classification_mlflow_run_id: string | null;
  classification_increase_flag: boolean | null;
  classification_raw_score: number | null;
  probability_calibrated: boolean;
  models_agree: boolean | null;
  disagreement_note: string | null;
  snapshot_id: string;
  is_simulated: boolean;
}

export interface ForecastSeasonalResponse {
  dataset: string;
  snapshot_id: string;
  is_simulated: boolean;
  experimental_threshold_pct: number;
  annual_cycles_limitation: string;
  total_count: number;
  limit: number;
  offset: number;
  items: ForecastSeasonalItem[];
}

export interface ForecastModelMetricItem {
  business_requirement: string;
  model_name: string;
  model_role: string;
  baseline_mae?: number | null;
  sample_count?: number;
  split: string;
  mae: number | null;
  rmse: number | null;
  wape: number | null;
  mase: number | null;
  bias: number | null;
  f1: number | null;
  pr_auc: number | null;
  mlflow_run_id: string;
  snapshot_id: string;
  evaluation_note: string;
  is_simulated: boolean;
}

export interface ForecastModelsResponse {
  dataset: string;
  snapshot_id: string;
  is_simulated: boolean;
  items: ForecastModelMetricItem[];
}

export interface OperationalProductInput {
  product_id: string;
  unit_acquisition_cost: string;
  currency: string;
  available_inventory: number;
  expected_receipts: number;
  reserved_units: number;
  safety_stock_units: number;
  lead_time_days: number;
  moq_units: number;
  order_multiple: number;
  product_priority_tier: "A" | "B" | "C";
  is_eligible: boolean;
}

export interface CreateScenarioPayload {
  site_id: string;
  dataset?: string;
  forecast_origin: string;
  budget_cap: string;
  budget_allocation_key: string;
  currency: string;
  decision_timestamp: string;
  max_forecast_age_days: number;
  time_limit_s: number;
  products: OperationalProductInput[];
}

export interface ScenarioResponse {
  scenario_id: string;
  tenant_id: string;
  site_id: string;
  dataset: string;
  forecast_snapshot_id: string;
  budget_allocation_key: string;
  budget_cap_minor: number;
  currency: string;
  decision_timestamp: string;
  is_simulated: boolean;
  created_by: string;
  created_at: string;
}

export interface ProductRecommendationItem {
  product_id: string;
  tenant_id: string;
  site_id: string;
  priority_tier: string;
  priority_weight: number;
  priority_rank: number;
  forecast_demand_units: number;
  available_inventory: number;
  expected_receipts: number;
  safety_stock_units: number;
  net_requirement_units: number;
  recommended_order_qty: number;
  recommended_order_date?: string | null;
  order_urgency?: string;
  reserved_units?: number;
  stock_position_units?: number;
  reference_reorder_qty?: number;
  warnings?: string[];
  remaining_uncovered_units: number;
  unit_acquisition_cost: string;
  estimated_line_cost: string;
  currency: string;
  lead_time_days: number;
  moq_units: number;
  order_multiple: number;
  constraint_explanations: string[];
  approval_status: string;
  earliest_arrival_day: number | null;
  pre_arrival_unpreventable_shortage: number;
  post_arrival_net_requirement: number;
  projected_ending_inventory: number;
  moq_overstock_units: number;
  forecast_eligibility_status: string;
  censoring_warning: boolean;
}

export interface OptimizationResultPayload {
  scenario_id: string;
  dataset: string;
  snapshot_id: string;
  tenant_id: string;
  site_id: string;
  currency: string;
  forecast_source: string;
  horizon_days: number;
  is_simulated: boolean;
  status: string;
  approval_status: string;
  model_version: string;
  solver_name: string;
  total_budget: string;
  total_expenditure: string;
  remaining_budget: string;
  total_net_requirement_units: number;
  total_recommended_units: number;
  total_remaining_uncovered_units: number;
  objective_value: number | null;
  optimality_gap: number | null;
  optimality_gap_unit?: string;
  has_feasible_incumbent: boolean;
  num_products: number;
  num_variables: number;
  num_constraints: number;
  solve_time_ms: number;
  recommendations: ProductRecommendationItem[];
  excluded_products?: Array<{ product_id: string; reason: string }>;
  assumptions: Record<string, unknown>;
  error_message: string | null;
}

export interface OptimizeDecisionResponse {
  decision_id: string;
  scenario_id: string;
  approval_status: string;
  idempotent_replay: boolean;
  input_digest: string;
  recommendation_digest: string;
  created_at: string;
  correlation_id: string;
  result: OptimizationResultPayload;
}

export interface DecisionListItem {
  decision_id: string;
  scenario_id: string;
  tenant_id: string;
  site_id: string;
  dataset: string;
  forecast_snapshot_id: string;
  budget_allocation_key: string;
  approval_status: string;
  solver_status: string;
  total_budget_minor: number;
  total_expenditure_minor: number;
  total_recommended_units: number;
  created_by: string;
  created_at: string;
  decided_by: string | null;
  decided_at: string | null;
  final_expenditure_minor: number | null;
}

export interface DecisionListResponse {
  total_count: number;
  limit: number;
  offset: number;
  items: DecisionListItem[];
}

export interface DecisionDetailResponse {
  decision_id: string;
  scenario_id: string;
  tenant_id: string;
  site_id: string;
  dataset: string;
  forecast_snapshot_id: string;
  forecast_model_identity: string;
  solver_model_version: string;
  budget_allocation_key: string;
  input_digest: string;
  recommendation_digest: string;
  approval_status: string;
  solver_status: string;
  total_budget_minor: number;
  total_expenditure_minor: number;
  remaining_budget_minor: number;
  total_recommended_units: number;
  total_uncovered_units: number;
  optimality_gap: number | null;
  solve_time_ms: number;
  has_feasible_incumbent: boolean;
  created_by: string;
  created_at: string;
  decided_by: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  result: OptimizationResultPayload;
  row_version: number;
  final_expenditure_minor: number | null;
}

export interface DecisionModification {
  product_id: string;
  original_qty: number;
  modified_qty: number;
  modified_line_cost_minor: number;
  currency: string;
  actor_sub: string;
  reason: string;
  created_at: string;
}

export interface DecisionTransitionResponse {
  decision_id: string;
  scenario_id: string;
  previous_status: string;
  approval_status: string;
  decided_by: string;
  decided_at: string;
  reason: string;
  correlation_id: string;
  no_automatic_orders: boolean;
}

export interface DecisionAuditItem {
  audit_id: number;
  decision_id: string;
  scenario_id: string;
  tenant_id: string;
  site_id: string;
  previous_status: string | null;
  new_status: string;
  actor_sub: string;
  actor_roles: string[];
  reason: string | null;
  input_digest: string;
  recommendation_digest: string;
  correlation_id: string;
  created_at: string;
}

export interface DecisionAuditResponse {
  decision_id: string;
  count: number;
  items: DecisionAuditItem[];
}

/* ---------------- UI-REDESIGN: narrow aggregate endpoints (full authorized filtered population) ---------------- */

export interface SalesAggregateRow {
  year?: number;
  season_label?: string;
  category_id?: string;
  site_id?: string;
  product_id?: string;
  units_sold_total: number;
  revenue_total: string;
  observed_sku_days: number;
  avg_daily_units: number | null;
}

export interface SalesSummaryResponse extends ProvenanceEnvelope {
  currency: string;
  calendar_source_type: string;
  source_row_count: number;
  totals: {
    units_sold_total: number;
    revenue_total: string;
    observed_sku_days: number;
    avg_daily_units: number | null;
  };
  by_period: SalesAggregateRow[];
  by_year: SalesAggregateRow[];
  by_category: SalesAggregateRow[];
  by_site: SalesAggregateRow[];
  top_products_by_revenue: SalesAggregateRow[];
}

export interface InventoryTrendItem {
  period_month: string;
  total_sku_days: number;
  observed_sku_days: number;
  stockout_days: number;
  overstock_days: number;
  stockout_rate: number | null;
  overstock_rate: number | null;
  availability_rate: number | null;
  units_sold_total: number;
  total_immobilized_value_overstock: string;
  total_avg_inventory_value_at_cost: string;
}

export interface InventoryTrendResponse extends ProvenanceEnvelope {
  currency: string;
  items: InventoryTrendItem[];
}

export type InventorySortKey =
  | "period_month"
  | "product_id"
  | "site_id"
  | "stockout_rate"
  | "overstock_rate"
  | "availability_rate"
  | "inventory_turnover"
  | "avg_inventory_value_at_cost"
  | "units_sold_total"
  | "completeness_rate";
