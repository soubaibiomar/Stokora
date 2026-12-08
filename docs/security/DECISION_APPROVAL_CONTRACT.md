# STOKORA — Transactional Decision Approval & Audit Security Contract (`STEP 09D`)

**Schema:** [infra/sql/step09_decisions.sql](../../infra/sql/step09_decisions.sql)
**Persistence Store:** [services/api/decision_store.py](../../services/api/decision_store.py)
**Database Runtime:** Disposable qualification PostgreSQL `16.16` UBI (`stokora-postgres:sec01-cycle05-f1`, `0` CRITICAL / `0` HIGH, SCRAM-SHA-256, non-root, read-only rootfs, private internal bridge network). Canonical `stokora-local` is never touched.

---

## 1. Decision Lifecycle & State Machine

- Every newly optimized recommendation starts strictly as **`pending_human_approval`**.
- Allowed transitions:
  - `pending_human_approval -> approved` (explicit `approver` or `admin` role only)
  - `pending_human_approval -> rejected` (explicit `approver` or `admin` role only)
  - `pending_human_approval -> expired` / `superseded` (snapshot change or staleness)
- **No Automatic Purchase Orders:** `approved` records an internal synthetic recommendation approval only; no external supplier order is generated or transmitted.

## 2. Authorization & Anti-Tampering Controls

- **Server-Derived Identity:** `tenant_id`, `sub`, `roles`, `allowed_sites`, and `allowed_datasets` are derived strictly from the verified HS256 JWT (`services/api/auth.py`). Pydantic `extra="forbid"` rejects client-supplied `status`, `tenant_id`, or `actor_sub`.
- **RBAC Separation:** `analyst` may read forecasts and create/optimize scenarios, but receives `403 approval_role_required` on `/approve` and `/reject`.
- **Object-Level ABAC:** Cross-tenant and cross-site reads/approvals return `403 tenant_scope_denied` / `site_scope_denied`.
- **CSRF Guard:** State-changing browser requests (`Origin` header present) require `Content-Type: application/json` or `X-Requested-With`.

## 3. ACID Concurrency, Shared Budget & Stale Revalidation

1. **Row-Level Decision Lock:** `SELECT ... FROM step09.decisions WHERE decision_id = %s FOR UPDATE` serializes concurrent approval attempts on the same decision (`4` parallel calls → exactly `1 × 200` and `3 × 409 decision_already_decided`).
2. **Snapshot & Digest Revalidation:** Before approval commits, the server verifies `decision.forecast_snapshot_id == current_committed_snapshot_id` (`409 stale_decision` on mismatch) and `expected_recommendation_digest == stored_recommendation_digest` (`409 recommendation_digest_mismatch`).
3. **Shared Budget Contention Lock:** `SELECT total_budget_minor, committed_minor FROM step09.budget_allocations WHERE (tenant_id, site_id, allocation_key) = (...) FOR UPDATE` plus DB `CHECK (committed_minor <= total_budget_minor)` prevents concurrent approvals sharing a budget cap from oversubscribing (`2` competing decisions → `1 × 200`, `1 × 409 shared_budget_exceeded`).
4. **Idempotency & Rollback Recovery:** `UNIQUE (tenant_id, idempotency_key)` + full transaction rollback on pre-commit failure guarantees zero partial records and exact replay on retry.
5. **Append-Only Audit Trail:** `stokora_api_user` has `SELECT, INSERT` only on `step09.decision_audit_log` (`REVOKE UPDATE, DELETE, TRUNCATE`) plus a `BEFORE UPDATE OR DELETE` trigger. Direct `DELETE` test returned `ERROR: permission denied for table decision_audit_log` (`rc=1`). Note: this provides least-privilege DB-enforced append-only protection, not cryptographic WORM/tamper-proof hardware attestation.
