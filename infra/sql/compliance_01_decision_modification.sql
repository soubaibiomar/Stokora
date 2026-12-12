-- STOKORA compliance C05-F09: human modification of a replenishment recommendation (CDC F09, R06; DC §4.1, §5.4).
-- Idempotent: safe on a fresh volume (after step09_decisions.sql) and on an existing step09 database.
-- Never rewrites the original recommendation: decisions.result_json stays the optimizer output; modified quantities
-- live in step09.decision_modifications, one row per modified line, append-only.

-- 1. Allow the third human decision outcome 'modified' (accepted with modified quantities).
ALTER TABLE step09.decisions DROP CONSTRAINT IF EXISTS decisions_status_check;
ALTER TABLE step09.decisions ADD CONSTRAINT decisions_status_check
    CHECK (status IN ('pending_human_approval', 'approved', 'modified', 'rejected', 'expired', 'superseded'));

-- 2. Optimistic version counter (DC §5.4 row_version), incremented by every transition.
ALTER TABLE step09.decisions ADD COLUMN IF NOT EXISTS row_version INTEGER NOT NULL DEFAULT 1;

-- 3. Final committed quantities/cost after the human decision (NULL while pending; equals the recommendation when
--    approved unchanged; the modified figures when modified; 0 when rejected).
ALTER TABLE step09.decisions ADD COLUMN IF NOT EXISTS final_total_units INTEGER CHECK (final_total_units >= 0);
ALTER TABLE step09.decisions ADD COLUMN IF NOT EXISTS final_expenditure_minor BIGINT CHECK (final_expenditure_minor >= 0);
ALTER TABLE step09.decisions ADD COLUMN IF NOT EXISTS modified_digest TEXT;

CREATE TABLE IF NOT EXISTS step09.decision_modifications (
    modification_id BIGSERIAL PRIMARY KEY,
    decision_id TEXT NOT NULL REFERENCES step09.decisions(decision_id),
    tenant_id TEXT NOT NULL,
    site_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    original_qty INTEGER NOT NULL CHECK (original_qty >= 0),
    modified_qty INTEGER NOT NULL CHECK (modified_qty >= 0),
    unit_acquisition_cost_minor BIGINT NOT NULL CHECK (unit_acquisition_cost_minor >= 0),
    original_line_cost_minor BIGINT NOT NULL CHECK (original_line_cost_minor >= 0),
    modified_line_cost_minor BIGINT NOT NULL CHECK (modified_line_cost_minor >= 0),
    currency TEXT NOT NULL,
    actor_sub TEXT NOT NULL,
    actor_roles TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (char_length(reason) BETWEEN 3 AND 500),
    original_recommendation_digest TEXT NOT NULL,
    modified_digest TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_step09_modification_line UNIQUE (decision_id, product_id)
);

CREATE INDEX IF NOT EXISTS idx_step09_modifications_scope
    ON step09.decision_modifications (tenant_id, site_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_step09_modifications_immutable ON step09.decision_modifications;
CREATE TRIGGER trg_step09_modifications_immutable
    BEFORE UPDATE OR DELETE ON step09.decision_modifications
    FOR EACH ROW EXECUTE FUNCTION step09.prevent_audit_mutation();

-- 4. Least privilege for the API role when it exists (skipped on databases without it).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'stokora_api_user') THEN
        GRANT SELECT, INSERT ON step09.decision_modifications TO stokora_api_user;
        REVOKE UPDATE, DELETE, TRUNCATE ON step09.decision_modifications FROM stokora_api_user;
        GRANT USAGE, SELECT ON SEQUENCE step09.decision_modifications_modification_id_seq TO stokora_api_user;
    END IF;
END
$$;
