-- STOKORA STEP 11B: Isolated Read-Only Reporting Schema with PostgreSQL Row-Level Security (RLS)
-- Strictly separate from operational decision tables and protected Bronze/canonical volumes.

CREATE SCHEMA IF NOT EXISTS reporting;

CREATE TABLE IF NOT EXISTS reporting.reporting_snapshot_manifest (
    refresh_id TEXT PRIMARY KEY,
    dataset TEXT NOT NULL,
    business_snapshot_id TEXT NOT NULL,
    forecast_snapshot_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('committed')),
    row_counts_json JSONB NOT NULL,
    refreshed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS reporting.stock_performance_a01 (
    dataset TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    stockout_days INTEGER NOT NULL,
    overstock_days INTEGER NOT NULL,
    stockout_rate DOUBLE PRECISION NOT NULL,
    overstock_rate DOUBLE PRECISION NOT NULL,
    immobilized_value_overstock NUMERIC(14,2) NOT NULL,
    currency TEXT NOT NULL,
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_rep_a01_tenant ON reporting.stock_performance_a01 (tenant_id, site_id);

CREATE TABLE IF NOT EXISTS reporting.commercial_events_a02 (
    dataset TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    event_name TEXT,
    event_days INTEGER NOT NULL,
    comparable_uplift_pct DOUBLE PRECISION,
    association_label TEXT NOT NULL,
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_rep_a02_tenant ON reporting.commercial_events_a02 (tenant_id, site_id);

CREATE TABLE IF NOT EXISTS reporting.forecasts_7d_p01 (
    dataset TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    forecast_origin DATE NOT NULL,
    horizon_days_present INTEGER NOT NULL,
    predicted_7d_quantity DOUBLE PRECISION NOT NULL,
    model_name TEXT NOT NULL,
    forecast_target_type TEXT NOT NULL,
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_rep_p01_tenant ON reporting.forecasts_7d_p01 (tenant_id, site_id, forecast_origin DESC);

CREATE TABLE IF NOT EXISTS reporting.seasonal_predictions_p02 (
    dataset TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    target_year INTEGER NOT NULL,
    target_season TEXT NOT NULL,
    prior_avg_daily DOUBLE PRECISION,
    predicted_seasonal_avg_daily DOUBLE PRECISION,
    predicted_uplift_pct DOUBLE PRECISION,
    experimental_threshold DOUBLE PRECISION NOT NULL,
    regression_model_name TEXT NOT NULL,
    regression_increase_flag BOOLEAN NOT NULL,
    classification_model_name TEXT,
    classification_increase_flag BOOLEAN,
    models_agree BOOLEAN,
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_rep_p02_tenant ON reporting.seasonal_predictions_p02 (tenant_id, site_id, target_season);

CREATE TABLE IF NOT EXISTS reporting.decisions_summary_d01 (
    decision_id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    dataset TEXT NOT NULL,
    forecast_snapshot_id TEXT NOT NULL,
    approval_status TEXT NOT NULL,
    solver_status TEXT NOT NULL,
    total_budget_mad NUMERIC(14,2) NOT NULL,
    total_expenditure_mad NUMERIC(14,2) NOT NULL,
    total_recommended_units INTEGER NOT NULL,
    total_uncovered_units INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rep_d01_tenant ON reporting.decisions_summary_d01 (tenant_id, site_id, approval_status);

-- Enforce PostgreSQL Row-Level Security (RLS) on every tenant-scoped reporting table!
ALTER TABLE reporting.stock_performance_a01 ENABLE ROW LEVEL SECURITY;
ALTER TABLE reporting.commercial_events_a02 ENABLE ROW LEVEL SECURITY;
ALTER TABLE reporting.forecasts_7d_p01 ENABLE ROW LEVEL SECURITY;
ALTER TABLE reporting.seasonal_predictions_p02 ENABLE ROW LEVEL SECURITY;
ALTER TABLE reporting.decisions_summary_d01 ENABLE ROW LEVEL SECURITY;
