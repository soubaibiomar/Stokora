"""Typed Pydantic v2 response models for STOKORA Business Analytics API (v1)."""

from pydantic import BaseModel, Field


class SnapshotMeta(BaseModel):
    dataset: str
    snapshot_id: str
    publish_attempt_id: str
    kpi_version: str
    is_simulated: bool
    published_at: str
    processing_mode: str
    mode_reason: str


class ProvenanceEnvelope(BaseModel):
    dataset: str
    tenant_id: str
    snapshot_id: str
    publish_attempt_id: str
    kpi_version: str
    is_simulated: bool
    unit: str = "each"
    cache_hit: bool = False


class PaginationMeta(BaseModel):
    limit: int
    offset: int
    total_count: int


class HealthResponse(BaseModel):
    status: str
    service: str = "stokora-business-api"
    snapshot_ready: bool | None = None
    components: dict[str, str] | None = None


class FilterMetadataResponse(ProvenanceEnvelope):
    sites: list[str]
    categories: list[str]
    products: list[str]
    seasons: list[str]
    event_types: list[str]
    period_months: list[str]


class InventoryPeriodRow(BaseModel):
    site_id: str
    product_id: str
    category_id: str
    period_month: str
    total_days: int
    observed_days: int
    missing_days: int
    completeness_rate: float
    units_sold_total: int
    stockout_days: int
    overstock_days: int
    zero_closing_days: int
    stockout_rate: float
    overstock_rate: float
    availability_rate: float
    avg_inventory_units: float
    inventory_turnover: float | None
    avg_coverage_days: float | None
    avg_inventory_value_at_cost: str
    immobilized_value_overstock: str
    currency: str
    kpi_status: str


class InventoryMetricsResponse(ProvenanceEnvelope):
    pagination: PaginationMeta
    items: list[InventoryPeriodRow]


class StockRiskRow(BaseModel):
    site_id: str
    product_id: str
    category_id: str
    total_days: int
    stockout_days: int
    overstock_days: int
    units_sold_total: int
    stockout_rate: float
    overstock_rate: float
    availability_rate: float
    avg_inventory_units: float
    avg_inventory_value_at_cost: str
    immobilized_value_overstock: str
    currency: str
    stockout_rank: int
    overstock_rank: int


class StockRiskResponse(ProvenanceEnvelope):
    ranking_dimension: str
    pagination: PaginationMeta
    items: list[StockRiskRow]


class SeasonalSalesRow(BaseModel):
    site_id: str
    product_id: str
    category_id: str
    year: int
    season_label: str
    observed_days: int
    units_sold_total: int
    revenue_total: str
    avg_daily_units: float
    avg_daily_revenue: str
    seasonal_demand_index: float | None
    yoy_growth_pct: float | None
    currency: str
    calendar_source_type: str


class SeasonalSalesResponse(ProvenanceEnvelope):
    pagination: PaginationMeta
    items: list[SeasonalSalesRow]


class EventSalesRow(BaseModel):
    site_id: str
    category_id: str
    event_type: str
    event_name: str
    event_days: int
    observed_sku_days: int
    raw_units_total: int
    raw_revenue_total: str
    avg_daily_units: float
    regular_avg_daily_units: float | None
    comparable_uplift_pct: float | None
    currency: str
    calendar_source_type: str
    association_label: str = Field(default="association observée")


class EventSalesResponse(ProvenanceEnvelope):
    pagination: PaginationMeta
    items: list[EventSalesRow]


class ProductSeasonalRankingRow(BaseModel):
    season_label: str
    product_id: str
    category_id: str
    units_sold_total: int
    revenue_total: str
    avg_daily_units: float
    seasonal_demand_index: float | None
    seasonal_rank: int
    currency: str
    calendar_source_type: str


class ProductRankingsResponse(ProvenanceEnvelope):
    pagination: PaginationMeta
    items: list[ProductSeasonalRankingRow]


class DashboardOverviewResponse(ProvenanceEnvelope):
    currency: str
    total_sku_days: int
    observed_sku_days: int
    completeness_rate: float
    total_units_sold: int
    aggregate_stockout_rate: float | None
    aggregate_overstock_rate: float | None
    aggregate_availability_rate: float | None
    total_avg_inventory_value_at_cost: str
    total_immobilized_value_overstock: str
    top_stockout_products: list[StockRiskRow]
    top_overstock_products: list[StockRiskRow]
    event_associations: list[EventSalesRow]
    calendar_source_type: str = "simulated"
    association_label: str = "association observée"
