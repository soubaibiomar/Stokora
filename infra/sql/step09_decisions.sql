-- STOKORA STEP 09D: Transactional Decision Lifecycle, Shared Budget Allocation & Append-Only Audit Schema
-- Runs strictly in an isolated disposable qualification database (never canonical stokora-local).

CREATE SCHEMA IF NOT EXISTS step09;

CREATE TABLE IF NOT EXISTS step09.budget_allocations (
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    allocation_key TEXT NOT NULL,
    currency TEXT NOT NULL,
    total_budget_minor BIGINT NOT NULL CHECK (total_budget_minor >= 0),
    committed_minor BIGINT NOT NULL DEFAULT 0 CHECK (committed_minor >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, site_id, allocation_key),
    CHECK (committed_minor <= total_budget_minor)
);

CREATE TABLE IF NOT EXISTS step09.decision_scenarios (
    scenario_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    dataset TEXT NOT NULL,
    forecast_snapshot_id TEXT NOT NULL,
    budget_allocation_key TEXT NOT NULL,
    budget_cap_minor BIGINT NOT NULL CHECK (budget_cap_minor >= 0),
    currency TEXT NOT NULL,
    decision_timestamp TIMESTAMPTZ NOT NULL,
    max_forecast_age_days INTEGER NOT NULL DEFAULT 7,
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE,
    payload_json JSONB NOT NULL,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_step09_scenarios_scope
    ON step09.decision_scenarios (tenant_id, site_id, created_at DESC);

CREATE TABLE IF NOT EXISTS step09.decisions (
    decision_id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES step09.decision_scenarios(scenario_id),
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    dataset TEXT NOT NULL,
    forecast_snapshot_id TEXT NOT NULL,
    forecast_model_identity TEXT NOT NULL,
    solver_model_version TEXT NOT NULL,
    budget_allocation_key TEXT NOT NULL,
    input_digest TEXT NOT NULL,
    recommendation_digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending_human_approval', 'approved', 'rejected', 'expired', 'superseded')),
    solver_status TEXT NOT NULL,
    total_budget_minor BIGINT NOT NULL CHECK (total_budget_minor >= 0),
    total_expenditure_minor BIGINT NOT NULL CHECK (total_expenditure_minor >= 0),
    remaining_budget_minor BIGINT NOT NULL CHECK (remaining_budget_minor >= 0),
    total_recommended_units INTEGER NOT NULL CHECK (total_recommended_units >= 0),
    total_uncovered_units INTEGER NOT NULL CHECK (total_uncovered_units >= 0),
    optimality_gap DOUBLE PRECISION,
    solve_time_ms DOUBLE PRECISION NOT NULL,
    has_feasible_incumbent BOOLEAN NOT NULL,
    idempotency_key TEXT,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_by TEXT,
    decided_at TIMESTAMPTZ,
    decision_reason TEXT,
    result_json JSONB NOT NULL,
    CONSTRAINT uq_step09_decisions_tenant_idem UNIQUE (tenant_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_step09_decisions_scope
    ON step09.decisions (tenant_id, site_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS step09.decision_audit_log (
    audit_id BIGSERIAL PRIMARY KEY,
    decision_id TEXT NOT NULL REFERENCES step09.decisions(decision_id),
    scenario_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    actor_sub TEXT NOT NULL,
    actor_roles TEXT NOT NULL,
    reason TEXT,
    input_digest TEXT NOT NULL,
    recommendation_digest TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_step09_audit_decision
    ON step09.decision_audit_log (decision_id, audit_id ASC);

CREATE INDEX IF NOT EXISTS idx_step09_audit_tenant
    ON step09.decision_audit_log (tenant_id, created_at DESC);

-- Prevent UPDATE/DELETE on audit log even via trigger as defense-in-depth
CREATE OR REPLACE FUNCTION step09.prevent_audit_mutation() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'decision_audit_log is append-only; UPDATE and DELETE are prohibited';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_step09_audit_immutable ON step09.decision_audit_log;
CREATE TRIGGER trg_step09_audit_immutable
    BEFORE UPDATE OR DELETE ON step09.decision_audit_log
    FOR EACH ROW EXECUTE FUNCTION step09.prevent_audit_mutation();
