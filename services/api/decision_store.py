"""STEP 09D: Transactional PostgreSQL persistence for scenarios, decisions, shared budgets, and append-only audits."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from queue import LifoQueue, Empty
import ssl
import threading
from time import monotonic
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
import pg8000.dbapi as pg_dbapi

from services.api.auth import PrincipalContext, enforce_dataset_scope, enforce_products_scope, enforce_site_scope
from services.decision.modification import ModificationError
from services.decision.modification import compute_modified_plan as _compute_modified_plan


def compute_modified_plan(recommendations, lines, budget_cap_minor):
    """Store-facing wrapper: an invalid modification is a 422, never a 500."""
    try:
        return _compute_modified_plan(recommendations, lines, budget_cap_minor)
    except ModificationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from None


class DecisionStoreError(RuntimeError):
    """Raised on injected or transactional persistence failures."""


# SQLSTATE classes meaning the server or the link went away (connection exception, operator intervention).
_DEPENDENCY_SQLSTATE_PREFIXES = ("08", "57P")


def _is_connection_failure(exc: BaseException) -> bool:
    """True when an error means the database link is unusable rather than the statement being wrong."""
    if isinstance(exc, (pg_dbapi.InterfaceError, OSError)):
        return True
    if isinstance(exc, pg_dbapi.DatabaseError) and exc.args and isinstance(exc.args[0], dict):
        code = str(exc.args[0].get("C", ""))
        return code.startswith(_DEPENDENCY_SQLSTATE_PREFIXES)
    return False


_UNREACHABLE = {"code": "decision_store_unreachable", "message": "Decision database unreachable"}

# Decision amounts are stored in centimes and reported in *_mad columns: MAD (ISO 4217) is the only accepted currency.
DECISION_CURRENCY = "MAD"

PROBE_TIMEOUT_S = 2.0
PROBE_CACHE_S = 1.0


def require_decision_currency(*currencies: Any) -> None:
    """Fail closed (422) unless every currency is exactly MAD; a missing currency is refused too."""
    refused = sorted({str(c) for c in currencies if c != DECISION_CURRENCY})
    if refused or not currencies:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_currency",
                "message": f"Only {DECISION_CURRENCY} (ISO 4217) is supported for decisions; received: {', '.join(refused) or 'none'}",
            },
        )


def _product_predicate(principal: PrincipalContext, alias: str = "") -> tuple[str, list[Any]]:
    """CDC F14: a decision is visible only if every recommended product is inside the principal's product scope."""
    if principal.allowed_products is None:
        return "", []
    if not principal.allowed_products:
        return " AND FALSE", []
    outer = alias or "decisions"
    products = list(principal.allowed_products)
    return (
        f" AND EXISTS (SELECT 1 FROM step09.decision_scenarios s "
        f"WHERE s.scenario_id = {outer}.scenario_id AND s.tenant_id = {outer}.tenant_id "
        "AND jsonb_array_length(COALESCE(s.payload_json->'products', '[]')) > 0 "
        "AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(s.payload_json->'products') e "
        "WHERE ((e->>'product_id') = ANY(%s)) IS NOT TRUE)) "
        f"AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE({outer}.result_json->'recommendations', '[]')) e "
        "WHERE ((e->>'product_id') = ANY(%s)) IS NOT TRUE)",
        [products, products],
    )


def _enforce_decision_products(principal: PrincipalContext, result: dict) -> None:
    enforce_products_scope(principal, (r.get("product_id") for r in result.get("recommendations", [])))


def _enforce_scenario_products(principal: PrincipalContext, payload: dict) -> None:
    products = payload.get("products", [])
    if principal.allowed_products is not None and not products:
        raise HTTPException(status_code=403, detail={"code": "product_scope_denied", "message": "Scenario is outside authorized scope"})
    enforce_products_scope(principal, (row.get("product_id") for row in products))


class DecisionStore:
    """Bounded connection-pooled PostgreSQL store enforcing ACID approvals and shared-budget locking."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        database: str,
        user: str,
        password: str,
        ssl_ca_path: str | None = None,
        ssl_required: bool = False,
        pool_size: int = 8,
    ):
        self._conn_kwargs: dict[str, Any] = {
            "host": host,
            "port": port,
            "database": database,
            "user": user,
            "password": password,
            "timeout": 10.0,
        }
        if ssl_required or ssl_ca_path:
            ctx = ssl.create_default_context(cafile=ssl_ca_path) if ssl_ca_path else ssl.create_default_context()
            if not ssl_ca_path:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            self._conn_kwargs["ssl_context"] = ctx
        self._pool: LifoQueue = LifoQueue(maxsize=pool_size)
        self._sem = threading.BoundedSemaphore(pool_size)
        self.metrics = {"db_queries": 0, "tx_commits": 0, "tx_rollbacks": 0}
        self._probe_lock = threading.Lock()
        self._probe_result: tuple[float, bool] | None = None

    @classmethod
    def from_env(cls) -> "DecisionStore | None":
        host = os.environ.get("STOKORA_DECISION_DB_HOST", "")
        if not host:
            return None
        password = os.environ.get("STOKORA_DECISION_DB_PASSWORD", "")
        pw_file = os.environ.get("STOKORA_DECISION_DB_PASSWORD_FILE", "")
        if not password and pw_file and os.path.isfile(pw_file):
            with open(pw_file, "r", encoding="utf-8") as f:
                password = f.read().strip()
        return cls(
            host=host,
            port=int(os.environ.get("STOKORA_DECISION_DB_PORT", "5432")),
            database=os.environ.get("STOKORA_DECISION_DB_NAME", "stokora_step09"),
            user=os.environ.get("STOKORA_DECISION_DB_USER", "stokora_api_user"),
            password=password,
            ssl_ca_path=os.environ.get("STOKORA_DECISION_DB_SSL_CA") or None,
            ssl_required=os.environ.get("STOKORA_DECISION_DB_SSL", "false").lower() == "true",
            pool_size=int(os.environ.get("STOKORA_DECISION_DB_POOL_SIZE", "8")),
        )

    def _open_conn(self, timeout_s: float | None = None):
        kwargs = self._conn_kwargs if timeout_s is None else {**self._conn_kwargs, "timeout": timeout_s}
        conn = pg_dbapi.connect(**kwargs)
        conn.autocommit = False
        return conn

    @contextmanager
    def transaction(self):
        if not self._sem.acquire(timeout=10.0):
            raise HTTPException(status_code=503, detail={"code": "db_pool_exhausted", "message": "Decision database pool busy"})
        conn = None
        try:
            try:
                conn = self._pool.get_nowait()
            except Empty:
                try:
                    conn = self._open_conn()
                except Exception:  # unreachable/refused/authentication: a dependency outage, not an internal error
                    raise HTTPException(status_code=503, detail=dict(_UNREACHABLE)) from None
            cur = None
            try:
                cur = conn.cursor()
                yield conn, cur
                conn.commit()
                self.metrics["tx_commits"] += 1
            except Exception as exc:
                broken = _is_connection_failure(exc)
                if not broken:
                    try:
                        conn.rollback()
                        self.metrics["tx_rollbacks"] += 1
                    except Exception as rb_exc:
                        broken = True
                        if not _is_connection_failure(rb_exc):
                            raise
                if broken:
                    # A dead link (server restart, network cut) poisons every idle pooled connection opened
                    # before it: discard this one and drain the pool so the next request reconnects.
                    self._discard(conn)
                    conn = None
                    self._drain_pool()
                    if _is_connection_failure(exc):
                        raise HTTPException(status_code=503, detail=dict(_UNREACHABLE)) from None
                raise
            finally:
                if cur is not None:
                    try:
                        cur.close()
                    except Exception:
                        pass
        finally:
            if conn is not None:
                try:
                    self._pool.put_nowait(conn)
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass
            self._sem.release()

    @staticmethod
    def _discard(conn) -> None:
        try:
            conn.close()
        except Exception:
            pass

    def _drain_pool(self) -> None:
        self.close()

    def close(self):
        while True:
            try:
                c = self._pool.get_nowait()
                try:
                    c.close()
                except Exception:
                    pass
            except Empty:
                break

    def ping(self) -> bool:
        try:
            with self.transaction() as (_conn, cur):
                cur.execute("SELECT 1")
                self.metrics["db_queries"] += 1
                return cur.fetchone()[0] == 1
        except Exception:
            return False

    def probe(self) -> bool:
        """Readiness probe: SELECT 1 on a fresh short-timeout connection, never through the request pool.

        /health/ready is public, so the result is shared for PROBE_CACHE_S and probes are serialized: polling cannot
        open more than one connection at a time, and a busy pool is not mistaken for an unreachable database.
        """
        if not self._probe_lock.acquire(timeout=PROBE_TIMEOUT_S):
            return False
        try:
            if self._probe_result and monotonic() - self._probe_result[0] < PROBE_CACHE_S:
                return self._probe_result[1]
            conn = None
            try:
                conn = self._open_conn(PROBE_TIMEOUT_S)
                cur = conn.cursor()
                cur.execute("SELECT 1")
                ok = cur.fetchone()[0] == 1
            except Exception:  # refused, unresolved, timed out or authentication failure: not ready
                ok = False
            finally:
                if conn is not None:
                    self._discard(conn)
            self._probe_result = (monotonic(), ok)
            return ok
        finally:
            self._probe_lock.release()

    def create_scenario(
        self,
        *,
        principal: PrincipalContext,
        scenario_id: str,
        site_id: str,
        dataset: str,
        forecast_snapshot_id: str,
        budget_allocation_key: str,
        budget_cap_minor: int,
        currency: str,
        decision_timestamp: str,
        max_forecast_age_days: int,
        is_simulated: bool,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        enforce_site_scope(principal, site_id)
        enforce_dataset_scope(principal, dataset)
        _enforce_scenario_products(principal, payload)
        require_decision_currency(currency, *(p.get("currency") for p in payload.get("products", [])))
        with self.transaction() as (_conn, cur):
            # Ensure shared budget allocation exists (idempotent upsert without decreasing existing total)
            cur.execute(
                """
                INSERT INTO step09.budget_allocations
                    (tenant_id, site_id, allocation_key, currency, total_budget_minor, committed_minor)
                VALUES (%s, %s, %s, %s, %s, 0)
                ON CONFLICT (tenant_id, site_id, allocation_key) DO NOTHING
                """,
                (principal.tenant_id, site_id, budget_allocation_key, currency, budget_cap_minor),
            )
            cur.execute(
                """
                SELECT currency FROM step09.budget_allocations
                WHERE tenant_id = %s AND site_id = %s AND allocation_key = %s
                """,
                (principal.tenant_id, site_id, budget_allocation_key),
            )
            require_decision_currency(cur.fetchone()[0])  # a pre-existing allocation keeps its own currency
            cur.execute(
                """
                INSERT INTO step09.decision_scenarios
                    (scenario_id, tenant_id, site_id, dataset, forecast_snapshot_id,
                     budget_allocation_key, budget_cap_minor, currency, decision_timestamp,
                     max_forecast_age_days, is_simulated, payload_json, created_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                RETURNING created_at
                """,
                (
                    scenario_id,
                    principal.tenant_id,
                    site_id,
                    dataset,
                    forecast_snapshot_id,
                    budget_allocation_key,
                    budget_cap_minor,
                    currency,
                    decision_timestamp,
                    max_forecast_age_days,
                    is_simulated,
                    json.dumps(payload, sort_keys=True, default=str),
                    principal.sub,
                ),
            )
            created_at = cur.fetchone()[0]
            self.metrics["db_queries"] += 3
        return {
            "scenario_id": scenario_id,
            "tenant_id": principal.tenant_id,
            "site_id": site_id,
            "dataset": dataset,
            "forecast_snapshot_id": forecast_snapshot_id,
            "budget_allocation_key": budget_allocation_key,
            "budget_cap_minor": budget_cap_minor,
            "currency": currency,
            "decision_timestamp": decision_timestamp,
            "is_simulated": is_simulated,
            "created_by": principal.sub,
            "created_at": created_at.isoformat(),
        }

    def get_scenario(self, principal: PrincipalContext, scenario_id: str) -> dict[str, Any]:
        with self.transaction() as (_conn, cur):
            cur.execute(
                """
                SELECT scenario_id, tenant_id, site_id, dataset, forecast_snapshot_id,
                       budget_allocation_key, budget_cap_minor, currency, decision_timestamp,
                       max_forecast_age_days, is_simulated, payload_json, created_by, created_at
                FROM step09.decision_scenarios
                WHERE scenario_id = %s
                """,
                (scenario_id,),
            )
            row = cur.fetchone()
            self.metrics["db_queries"] += 1
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "scenario_not_found", "message": "Scenario not found"})
        if row[1] != principal.tenant_id:
            raise HTTPException(status_code=403, detail={"code": "tenant_scope_denied", "message": "Scenario outside tenant scope"})
        if principal.allowed_sites is not None and row[2] not in principal.allowed_sites:
            raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Scenario outside site scope"})
        payload = row[11] if isinstance(row[11], dict) else json.loads(row[11])
        enforce_dataset_scope(principal, row[3])
        _enforce_scenario_products(principal, payload)
        return {
            "scenario_id": row[0],
            "tenant_id": row[1],
            "site_id": row[2],
            "dataset": row[3],
            "forecast_snapshot_id": row[4],
            "budget_allocation_key": row[5],
            "budget_cap_minor": int(row[6]),
            "currency": row[7],
            "decision_timestamp": row[8].isoformat() if hasattr(row[8], "isoformat") else str(row[8]),
            "max_forecast_age_days": int(row[9]),
            "is_simulated": bool(row[10]),
            "payload": payload,
            "created_by": row[12],
            "created_at": row[13].isoformat(),
        }

    def persist_decision(
        self,
        *,
        principal: PrincipalContext,
        decision_id: str,
        scenario_id: str,
        site_id: str,
        dataset: str,
        forecast_snapshot_id: str,
        forecast_model_identity: str,
        solver_model_version: str,
        budget_allocation_key: str,
        input_digest: str,
        recommendation_digest: str,
        solver_status: str,
        total_budget_minor: int,
        total_expenditure_minor: int,
        remaining_budget_minor: int,
        total_recommended_units: int,
        total_uncovered_units: int,
        optimality_gap: float | None,
        solve_time_ms: float,
        has_feasible_incumbent: bool,
        idempotency_key: str | None,
        result_payload: dict[str, Any],
        correlation_id: str,
        fail_before_commit: bool = False,
    ) -> dict[str, Any]:
        """Atomically persist decision + creation audit entry with idempotency key support."""
        enforce_site_scope(principal, site_id)
        enforce_dataset_scope(principal, dataset)
        _enforce_decision_products(principal, result_payload)
        if principal.allowed_products is not None:
            self.get_scenario(principal, scenario_id)
        with self.transaction() as (_conn, cur):
            if idempotency_key:
                cur.execute(
                    """
                    SELECT decision_id, status, result_json, created_at, input_digest, recommendation_digest, site_id, dataset, scenario_id
                    FROM step09.decisions
                    WHERE tenant_id = %s AND idempotency_key = %s
                    """,
                    (principal.tenant_id, idempotency_key),
                )
                existing = cur.fetchone()
                self.metrics["db_queries"] += 1
                if existing is not None:
                    enforce_site_scope(principal, existing[6])
                    enforce_dataset_scope(principal, existing[7])
                    if existing[8] != scenario_id:
                        raise HTTPException(status_code=409, detail={"code": "idempotency_conflict", "message": "Idempotency key belongs to a different request"})
                    res_obj = existing[2] if isinstance(existing[2], dict) else json.loads(existing[2])
                    _enforce_decision_products(principal, res_obj)
                    return {
                        "decision_id": existing[0],
                        "status": existing[1],
                        "idempotent_replay": True,
                        "input_digest": existing[4],
                        "recommendation_digest": existing[5],
                        "created_at": existing[3].isoformat(),
                        "result": res_obj,
                    }

            cur.execute(
                """
                INSERT INTO step09.decisions
                    (decision_id, scenario_id, tenant_id, site_id, dataset, forecast_snapshot_id,
                     forecast_model_identity, solver_model_version, budget_allocation_key,
                     input_digest, recommendation_digest, status, solver_status,
                     total_budget_minor, total_expenditure_minor, remaining_budget_minor,
                     total_recommended_units, total_uncovered_units, optimality_gap,
                     solve_time_ms, has_feasible_incumbent, idempotency_key, created_by, result_json)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending_human_approval',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                RETURNING created_at
                """,
                (
                    decision_id, scenario_id, principal.tenant_id, site_id, dataset, forecast_snapshot_id,
                    forecast_model_identity, solver_model_version, budget_allocation_key,
                    input_digest, recommendation_digest, solver_status,
                    total_budget_minor, total_expenditure_minor, remaining_budget_minor,
                    total_recommended_units, total_uncovered_units, optimality_gap,
                    solve_time_ms, has_feasible_incumbent, idempotency_key, principal.sub,
                    json.dumps(result_payload, sort_keys=True, default=str),
                ),
            )
            created_at = cur.fetchone()[0]
            cur.execute(
                """
                INSERT INTO step09.decision_audit_log
                    (decision_id, scenario_id, tenant_id, site_id, previous_status, new_status,
                     actor_sub, actor_roles, reason, input_digest, recommendation_digest, correlation_id)
                VALUES (%s, %s, %s, %s, NULL, 'pending_human_approval', %s, %s, %s, %s, %s, %s)
                """,
                (
                    decision_id, scenario_id, principal.tenant_id, site_id,
                    principal.sub, ",".join(principal.roles), "optimization_created",
                    input_digest, recommendation_digest, correlation_id,
                ),
            )
            self.metrics["db_queries"] += 2
            if fail_before_commit:
                raise DecisionStoreError("Injected persistence failure before transaction commit")
        return {
            "decision_id": decision_id,
            "status": "pending_human_approval",
            "idempotent_replay": False,
            "input_digest": input_digest,
            "recommendation_digest": recommendation_digest,
            "created_at": created_at.isoformat(),
            "result": result_payload,
        }

    def get_decision(self, principal: PrincipalContext, decision_id: str) -> dict[str, Any]:
        with self.transaction() as (_conn, cur):
            cur.execute(
                """
                SELECT decision_id, scenario_id, tenant_id, site_id, dataset, forecast_snapshot_id,
                       forecast_model_identity, solver_model_version, budget_allocation_key,
                       input_digest, recommendation_digest, status, solver_status,
                       total_budget_minor, total_expenditure_minor, remaining_budget_minor,
                       total_recommended_units, total_uncovered_units, optimality_gap,
                       solve_time_ms, has_feasible_incumbent, created_by, created_at,
                       decided_by, decided_at, decision_reason, result_json,
                       row_version, final_total_units, final_expenditure_minor, modified_digest
                FROM step09.decisions
                WHERE decision_id = %s
                """,
                (decision_id,),
            )
            row = cur.fetchone()
            self.metrics["db_queries"] += 1
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "decision_not_found", "message": "Decision not found"})
        if row[2] != principal.tenant_id:
            raise HTTPException(status_code=403, detail={"code": "tenant_scope_denied", "message": "Decision outside tenant scope"})
        if principal.allowed_sites is not None and row[3] not in principal.allowed_sites:
            raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Decision outside site scope"})
        enforce_dataset_scope(principal, row[4])
        if principal.allowed_products is not None:
            self.get_scenario(principal, row[1])
        res_obj = row[26] if isinstance(row[26], dict) else json.loads(row[26])
        _enforce_decision_products(principal, res_obj)
        return {
            "decision_id": row[0],
            "scenario_id": row[1],
            "tenant_id": row[2],
            "site_id": row[3],
            "dataset": row[4],
            "forecast_snapshot_id": row[5],
            "forecast_model_identity": row[6],
            "solver_model_version": row[7],
            "budget_allocation_key": row[8],
            "input_digest": row[9],
            "recommendation_digest": row[10],
            "approval_status": row[11],
            "solver_status": row[12],
            "total_budget_minor": int(row[13]),
            "total_expenditure_minor": int(row[14]),
            "remaining_budget_minor": int(row[15]),
            "total_recommended_units": int(row[16]),
            "total_uncovered_units": int(row[17]),
            "optimality_gap": row[18],
            "solve_time_ms": float(row[19]),
            "has_feasible_incumbent": bool(row[20]),
            "created_by": row[21],
            "created_at": row[22].isoformat(),
            "decided_by": row[23],
            "decided_at": row[24].isoformat() if row[24] else None,
            "decision_reason": row[25],
            "row_version": int(row[27]),
            "final_total_units": int(row[28]) if row[28] is not None else None,
            "final_expenditure_minor": int(row[29]) if row[29] is not None else None,
            "modified_digest": row[30],
            "result": res_obj,
        }

    def list_decisions(
        self,
        principal: PrincipalContext,
        *,
        site_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        where_sql, args = self._scope_sql(principal, site_id)
        if status:
            where_sql += " AND status = %s"
            args.append(status)
        with self.transaction() as (_conn, cur):
            cur.execute(f"SELECT COUNT(*) FROM step09.decisions WHERE {where_sql}", tuple(args))
            total = int(cur.fetchone()[0])
            cur.execute(
                f"""
                SELECT decision_id, scenario_id, tenant_id, site_id, dataset, forecast_snapshot_id,
                       budget_allocation_key, status, solver_status, total_budget_minor,
                       total_expenditure_minor, total_recommended_units, created_by, created_at,
                       decided_by, decided_at, final_expenditure_minor
                FROM step09.decisions
                WHERE {where_sql}
                ORDER BY created_at DESC, decision_id ASC
                LIMIT %s OFFSET %s
                """,
                tuple(args + [limit, offset]),
            )
            rows = cur.fetchall()
            self.metrics["db_queries"] += 2
        items = [
            {
                "decision_id": r[0],
                "scenario_id": r[1],
                "tenant_id": r[2],
                "site_id": r[3],
                "dataset": r[4],
                "forecast_snapshot_id": r[5],
                "budget_allocation_key": r[6],
                "approval_status": r[7],
                "solver_status": r[8],
                "total_budget_minor": int(r[9]),
                "total_expenditure_minor": int(r[10]),
                "total_recommended_units": int(r[11]),
                "created_by": r[12],
                "created_at": r[13].isoformat(),
                "decided_by": r[14],
                "decided_at": r[15].isoformat() if r[15] else None,
                "final_expenditure_minor": int(r[16]) if r[16] is not None else None,
            }
            for r in rows
        ]
        return {"total_count": total, "limit": limit, "offset": offset, "items": items}

    def transition_decision(
        self,
        *,
        principal: PrincipalContext,
        decision_id: str,
        target_status: str,
        reason: str,
        current_forecast_snapshot_id: str | None,
        expected_recommendation_digest: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        """Atomic, row-locked approve/reject transition with snapshot revalidation and shared-budget lock."""
        if target_status not in ("approved", "rejected"):
            raise HTTPException(status_code=422, detail={"code": "invalid_transition", "message": "Unsupported target status"})
        if not any(r in ("approver", "admin") for r in principal.roles):
            raise HTTPException(status_code=403, detail={"code": "approval_role_required", "message": "Approver or admin role required"})

        with self.transaction() as (_conn, cur):
            cur.execute(
                """
                SELECT decision_id, scenario_id, tenant_id, site_id, forecast_snapshot_id,
                       budget_allocation_key, input_digest, recommendation_digest,
                       status, solver_status, total_expenditure_minor, has_feasible_incumbent,
                       total_recommended_units, result_json->'recommendations', dataset,
                       (SELECT s.payload_json FROM step09.decision_scenarios s WHERE s.scenario_id = decisions.scenario_id AND s.tenant_id = decisions.tenant_id),
                       (SELECT s.currency FROM step09.decision_scenarios s WHERE s.scenario_id = decisions.scenario_id AND s.tenant_id = decisions.tenant_id)
                FROM step09.decisions
                WHERE decision_id = %s
                FOR UPDATE
                """,
                (decision_id,),
            )
            row = cur.fetchone()
            self.metrics["db_queries"] += 1
            if row is None:
                raise HTTPException(status_code=404, detail={"code": "decision_not_found", "message": "Decision not found"})

            (
                _did, scenario_id, tenant_id, site_id, snap_id, alloc_key,
                in_dig, rec_dig, prev_status, solver_status, exp_minor, has_incumbent, total_units, rec_lines_raw, dataset, scenario_payload,
                currency,
            ) = row

            if tenant_id != principal.tenant_id:
                raise HTTPException(status_code=403, detail={"code": "tenant_scope_denied", "message": "Cross-tenant approval forbidden"})
            if principal.allowed_sites is not None and site_id not in principal.allowed_sites:
                raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Cross-site approval forbidden"})
            enforce_dataset_scope(principal, dataset)
            if principal.allowed_products is not None:
                _enforce_scenario_products(principal, scenario_payload if isinstance(scenario_payload, dict) else json.loads(scenario_payload or "{}"))
            rec_lines = rec_lines_raw if isinstance(rec_lines_raw, list) else json.loads(rec_lines_raw or "[]")
            _enforce_decision_products(principal, {"recommendations": rec_lines})
            if prev_status != "pending_human_approval":
                raise HTTPException(
                    status_code=409,
                    detail={"code": "decision_already_decided", "message": f"Decision already in terminal state '{prev_status}'"},
                )

            if target_status == "approved":  # a legacy non-MAD decision can still be rejected, never approved
                require_decision_currency(currency)
                if not has_incumbent or solver_status not in ("OPTIMAL", "FEASIBLE", "TIME_LIMIT"):
                    raise HTTPException(
                        status_code=409,
                        detail={"code": "no_feasible_recommendation", "message": "Cannot approve a decision without a feasible recommendation"},
                    )
                if expected_recommendation_digest and expected_recommendation_digest != rec_dig:
                    raise HTTPException(
                        status_code=409,
                        detail={"code": "recommendation_digest_mismatch", "message": "Recommendation digest does not match reviewed version"},
                    )
                if current_forecast_snapshot_id and snap_id != current_forecast_snapshot_id:
                    # Mark expired/stale and reject approval
                    cur.execute(
                        """
                        UPDATE step09.decisions
                        SET status = 'expired', decided_by = %s, decided_at = NOW(),
                            decision_reason = 'stale_forecast_snapshot_superseded'
                        WHERE decision_id = %s
                        """,
                        (principal.sub, decision_id),
                    )
                    cur.execute(
                        """
                        INSERT INTO step09.decision_audit_log
                            (decision_id, scenario_id, tenant_id, site_id, previous_status, new_status,
                             actor_sub, actor_roles, reason, input_digest, recommendation_digest, correlation_id)
                        VALUES (%s,%s,%s,%s,%s,'expired',%s,%s,%s,%s,%s,%s)
                        """,
                        (
                            decision_id, scenario_id, tenant_id, site_id, prev_status,
                            principal.sub, ",".join(principal.roles), "stale_forecast_snapshot_superseded",
                            in_dig, rec_dig, correlation_id,
                        ),
                    )
                    self.metrics["db_queries"] += 2
                    # Commit expiration record before raising 409? No: raise 409 cleanly (no silent mutation on error!)
                    raise HTTPException(
                        status_code=409,
                        detail={"code": "stale_decision", "message": "Forecast snapshot changed since optimization; recomputation required"},
                    )

                # Shared budget row lock to prevent concurrent budget oversubscription!
                cur.execute(
                    """
                    SELECT total_budget_minor, committed_minor, currency
                    FROM step09.budget_allocations
                    WHERE tenant_id = %s AND site_id = %s AND allocation_key = %s
                    FOR UPDATE
                    """,
                    (tenant_id, site_id, alloc_key),
                )
                b_row = cur.fetchone()
                self.metrics["db_queries"] += 1
                if b_row is None:
                    raise HTTPException(status_code=409, detail={"code": "budget_allocation_missing", "message": "Budget allocation record not found"})
                require_decision_currency(b_row[2])
                total_b, committed_b = int(b_row[0]), int(b_row[1])
                if committed_b + int(exp_minor) > total_b:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "shared_budget_exceeded",
                            "message": f"Shared budget allocation '{alloc_key}' insufficient: committed={committed_b}, requested={exp_minor}, cap={total_b}",
                        },
                    )
                cur.execute(
                    """
                    UPDATE step09.budget_allocations
                    SET committed_minor = committed_minor + %s, updated_at = NOW()
                    WHERE tenant_id = %s AND site_id = %s AND allocation_key = %s
                    """,
                    (int(exp_minor), tenant_id, site_id, alloc_key),
                )
                self.metrics["db_queries"] += 1

            final_units = int(total_units) if target_status == "approved" else 0
            final_minor = int(exp_minor) if target_status == "approved" else 0
            cur.execute(
                """
                UPDATE step09.decisions
                SET status = %s, decided_by = %s, decided_at = NOW(), decision_reason = %s,
                    final_total_units = %s, final_expenditure_minor = %s, row_version = row_version + 1
                WHERE decision_id = %s
                RETURNING decided_at, row_version
                """,
                (target_status, principal.sub, reason, final_units, final_minor, decision_id),
            )
            decided_at, new_row_version = cur.fetchone()
            cur.execute(
                """
                INSERT INTO step09.decision_audit_log
                    (decision_id, scenario_id, tenant_id, site_id, previous_status, new_status,
                     actor_sub, actor_roles, reason, input_digest, recommendation_digest, correlation_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    decision_id, scenario_id, tenant_id, site_id, prev_status, target_status,
                    principal.sub, ",".join(principal.roles), reason, in_dig, rec_dig, correlation_id,
                ),
            )
            self.metrics["db_queries"] += 2
        return {
            "decision_id": decision_id,
            "scenario_id": scenario_id,
            "previous_status": prev_status,
            "approval_status": target_status,
            "decided_by": principal.sub,
            "decided_at": decided_at.isoformat(),
            "reason": reason,
            "row_version": int(new_row_version),
            "final_total_units": final_units,
            "final_expenditure_minor": final_minor,
            "correlation_id": correlation_id,
            "no_automatic_orders": True,
        }

    def modify_decision(
        self,
        *,
        principal: PrincipalContext,
        decision_id: str,
        lines: list[dict[str, Any]],
        reason: str,
        expected_recommendation_digest: str,
        expected_row_version: int | None,
        current_forecast_snapshot_id: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        """Accept a recommendation with human-modified quantities (CDC F09) in one row-locked transaction.

        The optimizer output in decisions.result_json is never rewritten: every changed line is stored with its original
        and modified quantity/cost in step09.decision_modifications, and the decision moves to the terminal state
        'modified'. Constraints re-checked server-side: product belongs to the recommendation, MOQ, order multiple,
        per-line upper bound, scenario budget cap and the shared budget allocation (row-locked).
        """
        if not any(r in ("approver", "admin") for r in principal.roles):
            raise HTTPException(status_code=403, detail={"code": "approval_role_required", "message": "Approver or admin role required"})

        with self.transaction() as (_conn, cur):
            cur.execute(
                """
                SELECT decision_id, scenario_id, tenant_id, site_id, forecast_snapshot_id,
                       budget_allocation_key, input_digest, recommendation_digest, status, solver_status,
                       has_feasible_incumbent, total_budget_minor, row_version, result_json, dataset,
                       (SELECT s.payload_json FROM step09.decision_scenarios s WHERE s.scenario_id = decisions.scenario_id AND s.tenant_id = decisions.tenant_id),
                       (SELECT s.currency FROM step09.decision_scenarios s WHERE s.scenario_id = decisions.scenario_id AND s.tenant_id = decisions.tenant_id)
                FROM step09.decisions
                WHERE decision_id = %s
                FOR UPDATE
                """,
                (decision_id,),
            )
            row = cur.fetchone()
            self.metrics["db_queries"] += 1
            if row is None:
                raise HTTPException(status_code=404, detail={"code": "decision_not_found", "message": "Decision not found"})
            (
                _did, scenario_id, tenant_id, site_id, snap_id, alloc_key, in_dig, rec_dig,
                prev_status, solver_status, has_incumbent, total_budget_minor, row_version, result_raw, dataset, scenario_payload,
                currency,
            ) = row
            if tenant_id != principal.tenant_id:
                raise HTTPException(status_code=403, detail={"code": "tenant_scope_denied", "message": "Cross-tenant modification forbidden"})
            if principal.allowed_sites is not None and site_id not in principal.allowed_sites:
                raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Cross-site modification forbidden"})
            enforce_dataset_scope(principal, dataset)
            if principal.allowed_products is not None:
                _enforce_scenario_products(principal, scenario_payload if isinstance(scenario_payload, dict) else json.loads(scenario_payload or "{}"))
            result = result_raw if isinstance(result_raw, dict) else json.loads(result_raw)
            _enforce_decision_products(principal, result)
            if prev_status != "pending_human_approval":
                raise HTTPException(
                    status_code=409,
                    detail={"code": "decision_already_decided", "message": f"Decision already in terminal state '{prev_status}'"},
                )
            require_decision_currency(currency, *(r.get("currency") for r in result.get("recommendations", [])))
            if expected_recommendation_digest != rec_dig:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "recommendation_digest_mismatch", "message": "Recommendation digest does not match reviewed version"},
                )
            if expected_row_version is not None and int(expected_row_version) != int(row_version):
                raise HTTPException(status_code=409, detail={"code": "row_version_mismatch", "message": "Decision changed since it was reviewed"})
            if not has_incumbent or solver_status not in ("OPTIMAL", "FEASIBLE", "TIME_LIMIT"):
                raise HTTPException(
                    status_code=409,
                    detail={"code": "no_feasible_recommendation", "message": "Cannot modify a decision without a feasible recommendation"},
                )
            if current_forecast_snapshot_id and snap_id != current_forecast_snapshot_id:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "stale_decision", "message": "Forecast snapshot changed since optimization; recomputation required"},
                )

            plan = compute_modified_plan(result.get("recommendations", []), lines, int(total_budget_minor))

            cur.execute(
                """
                SELECT total_budget_minor, committed_minor, currency
                FROM step09.budget_allocations
                WHERE tenant_id = %s AND site_id = %s AND allocation_key = %s
                FOR UPDATE
                """,
                (tenant_id, site_id, alloc_key),
            )
            b_row = cur.fetchone()
            self.metrics["db_queries"] += 1
            if b_row is None:
                raise HTTPException(status_code=409, detail={"code": "budget_allocation_missing", "message": "Budget allocation record not found"})
            require_decision_currency(b_row[2])
            total_b, committed_b = int(b_row[0]), int(b_row[1])
            if committed_b + plan["final_expenditure_minor"] > total_b:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "shared_budget_exceeded",
                        "message": f"Shared budget allocation '{alloc_key}' insufficient: committed={committed_b}, "
                        f"requested={plan['final_expenditure_minor']}, cap={total_b}",
                    },
                )
            cur.execute(
                """
                UPDATE step09.budget_allocations
                SET committed_minor = committed_minor + %s, updated_at = NOW()
                WHERE tenant_id = %s AND site_id = %s AND allocation_key = %s
                """,
                (plan["final_expenditure_minor"], tenant_id, site_id, alloc_key),
            )
            mod_digest = plan["modified_digest"]
            for ln in plan["changed_lines"]:
                cur.execute(
                    """
                    INSERT INTO step09.decision_modifications
                        (decision_id, tenant_id, site_id, product_id, original_qty, modified_qty,
                         unit_acquisition_cost_minor, original_line_cost_minor, modified_line_cost_minor, currency,
                         actor_sub, actor_roles, reason, original_recommendation_digest, modified_digest, correlation_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        decision_id, tenant_id, site_id, ln["product_id"], ln["original_qty"], ln["modified_qty"],
                        ln["unit_cost_minor"], ln["original_line_cost_minor"], ln["modified_line_cost_minor"], ln["currency"],
                        principal.sub, ",".join(principal.roles), reason, rec_dig, mod_digest, correlation_id,
                    ),
                )
            cur.execute(
                """
                UPDATE step09.decisions
                SET status = 'modified', decided_by = %s, decided_at = NOW(), decision_reason = %s,
                    final_total_units = %s, final_expenditure_minor = %s, modified_digest = %s,
                    row_version = row_version + 1
                WHERE decision_id = %s
                RETURNING decided_at, row_version
                """,
                (principal.sub, reason, plan["final_total_units"], plan["final_expenditure_minor"], mod_digest, decision_id),
            )
            decided_at, new_row_version = cur.fetchone()
            cur.execute(
                """
                INSERT INTO step09.decision_audit_log
                    (decision_id, scenario_id, tenant_id, site_id, previous_status, new_status,
                     actor_sub, actor_roles, reason, input_digest, recommendation_digest, correlation_id)
                VALUES (%s,%s,%s,%s,%s,'modified',%s,%s,%s,%s,%s,%s)
                """,
                (
                    decision_id, scenario_id, tenant_id, site_id, prev_status,
                    principal.sub, ",".join(principal.roles), reason, in_dig, rec_dig, correlation_id,
                ),
            )
            self.metrics["db_queries"] += 4 + len(plan["changed_lines"])
        return {
            "decision_id": decision_id,
            "scenario_id": scenario_id,
            "previous_status": prev_status,
            "approval_status": "modified",
            "decided_by": principal.sub,
            "decided_at": decided_at.isoformat(),
            "reason": reason,
            "row_version": int(new_row_version),
            "original_recommendation_digest": rec_dig,
            "modified_digest": mod_digest,
            "original_total_units": plan["original_total_units"],
            "original_expenditure_minor": plan["original_expenditure_minor"],
            "final_total_units": plan["final_total_units"],
            "final_expenditure_minor": plan["final_expenditure_minor"],
            "changed_lines": plan["changed_lines"],
            "correlation_id": correlation_id,
            "no_automatic_orders": True,
        }

    @staticmethod
    def _scope_sql(principal: PrincipalContext, site_id: str | None, alias: str = "") -> tuple[str, list[Any]]:
        p = f"{alias}." if alias else ""
        conds, args = [f"{p}tenant_id = %s"], [principal.tenant_id]
        if site_id:
            conds.append(f"{p}site_id = %s")
            args.append(site_id)
        elif principal.allowed_sites is not None:
            if principal.allowed_sites:
                conds.append(f"{p}site_id IN ({','.join(['%s'] * len(principal.allowed_sites))})")
                args.extend(principal.allowed_sites)
            else:
                conds.append("FALSE")
        enforce_site_scope(principal, site_id)
        if principal.allowed_datasets is not None:
            if principal.allowed_datasets:
                conds.append(f"{p}dataset = ANY(%s)")
                args.append(list(principal.allowed_datasets))
            else:
                conds.append("FALSE")
        prod_sql, prod_args = _product_predicate(principal, alias)
        return " AND ".join(conds) + prod_sql, args + prod_args

    def decision_statistics(self, principal: PrincipalContext, *, site_id: str | None = None) -> dict[str, Any]:
        """CDC §4.4 'Décisions achats' and §1.3 'délai de traitement': counts by outcome and time to decision."""
        where_sql, args = self._scope_sql(principal, site_id)
        with self.transaction() as (_conn, cur):
            cur.execute(f"SELECT status, COUNT(*) FROM step09.decisions WHERE {where_sql} GROUP BY status", tuple(args))
            by_status = {r[0]: int(r[1]) for r in cur.fetchall()}
            cur.execute(
                f"""
                SELECT COUNT(*),
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (decided_at - created_at))),
                       AVG(EXTRACT(EPOCH FROM (decided_at - created_at))),
                       COALESCE(SUM(final_total_units), 0), COALESCE(SUM(final_expenditure_minor), 0)
                FROM step09.decisions
                WHERE {where_sql} AND status IN ('approved', 'modified', 'rejected') AND decided_at IS NOT NULL
                """,
                tuple(args),
            )
            n_dec, med_s, avg_s, units, minor = cur.fetchone()
            self.metrics["db_queries"] += 2
        examined = int(n_dec)
        total = sum(by_status.values())

        def rate(k):
            return round(by_status.get(k, 0) / examined, 6) if examined else None

        return {
            "tenant_id": principal.tenant_id,
            "site_id": site_id,
            "recommendations_total": total,
            "pending": by_status.get("pending_human_approval", 0),
            "examined": examined,
            "accepted": by_status.get("approved", 0),
            "modified": by_status.get("modified", 0),
            "rejected": by_status.get("rejected", 0),
            "expired": by_status.get("expired", 0),
            "superseded": by_status.get("superseded", 0),
            "acceptance_rate": rate("approved"),
            "modification_rate": rate("modified"),
            "rejection_rate": rate("rejected"),
            "median_time_to_decision_s": round(float(med_s), 3) if med_s is not None else None,
            "mean_time_to_decision_s": round(float(avg_s), 3) if avg_s is not None else None,
            "committed_units": int(units),
            "committed_expenditure_minor": int(minor),
            "definition": "examined = approved + modified + rejected ; rates = share of examined ; time = decided_at - created_at",
        }

    def export_recommendation_lines(
        self, principal: PrincipalContext, *, site_id: str | None, status: str | None, max_rows: int,
        dataset: str | None = None, product_id: str | None = None,
        start_date: date | None = None, end_date: date | None = None
    ) -> tuple[list[dict[str, Any]], bool]:
        """Flatten scoped decisions into one row per recommendation line, with the human outcome (F13)."""
        where_sql, args = self._scope_sql(principal, site_id, "d")
        if status:
            where_sql += " AND d.status = %s"
            args.append(status)
        if dataset is not None:
            enforce_dataset_scope(principal, dataset)
            where_sql += " AND d.dataset = %s"
            args.append(dataset)
        if start_date is not None:
            where_sql += " AND d.created_at >= %s"
            args.append(datetime.combine(start_date, time.min, tzinfo=timezone.utc))
        if end_date is not None:
            where_sql += " AND d.created_at < %s"
            args.append(datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc))
        if product_id is not None:
            enforce_products_scope(principal, [product_id])
            where_sql += " AND r.line->>'product_id' = %s"
            args.append(product_id)
        with self.transaction() as (_conn, cur):
            cur.execute(
                f"""
                SELECT d.decision_id, d.site_id, d.dataset, d.status, d.created_at, d.decided_by, d.decided_at,
                       d.decision_reason, r.line, m.modified_qty,
                       COALESCE(d.result_json->>'is_simulated', 'true') = 'true'
                FROM step09.decisions d
                CROSS JOIN LATERAL jsonb_array_elements(d.result_json->'recommendations')
                    WITH ORDINALITY AS r(line, ord)
                LEFT JOIN step09.decision_modifications m ON m.decision_id = d.decision_id
                    AND m.tenant_id = d.tenant_id AND m.product_id = r.line->>'product_id'
                WHERE {where_sql}
                ORDER BY d.created_at DESC, d.decision_id ASC, r.ord ASC
                LIMIT %s
                """,
                tuple(args + [max_rows + 1]),
            )
            rows = cur.fetchall()
            self.metrics["db_queries"] += 1
        out: list[dict[str, Any]] = []
        for r in rows[:max_rows]:
            rec = r[8] if isinstance(r[8], dict) else json.loads(r[8])
            rq = int(rec.get("recommended_order_qty", 0))
            st = r[3]
            final = {"approved": rq, "modified": r[9] if r[9] is not None else rq, "rejected": 0}.get(st)
            out.append({
                "decision_id": r[0], "site_id": r[1], "dataset": r[2], "decision_status": st,
                "product_id": rec["product_id"], "priority_rank": rec.get("priority_rank"),
                "recommended_qty": rq, "final_qty": final,
                "reference_reorder_qty": rec.get("reference_reorder_qty"),
                "recommended_order_date": rec.get("recommended_order_date"), "order_urgency": rec.get("order_urgency"),
                "stock_position_units": rec.get("stock_position_units"), "reserved_units": rec.get("reserved_units"),
                "safety_stock_units": rec.get("safety_stock_units"), "lead_time_days": rec.get("lead_time_days"),
                "unit_acquisition_cost": rec.get("unit_acquisition_cost"), "estimated_line_cost": rec.get("estimated_line_cost"),
                "currency": rec.get("currency"), "warnings": "|".join(rec.get("warnings", []) or []),
                "explanations": "|".join(rec.get("constraint_explanations", []) or []),
                "is_simulated": r[10],
                "created_at": r[4].isoformat(), "decided_by": r[5], "decided_at": r[6].isoformat() if r[6] else None,
                "decision_reason": r[7],
            })
        return out, len(rows) > max_rows

    def get_modifications(self, principal: PrincipalContext, decision_id: str) -> list[dict[str, Any]]:
        self.get_decision(principal, decision_id)  # object-level tenant/site authorization first
        with self.transaction() as (_conn, cur):
            cur.execute(
                """
                SELECT product_id, original_qty, modified_qty, unit_acquisition_cost_minor, original_line_cost_minor,
                       modified_line_cost_minor, currency, actor_sub, reason, original_recommendation_digest,
                       modified_digest, created_at
                FROM step09.decision_modifications
                WHERE decision_id = %s AND tenant_id = %s
                ORDER BY product_id ASC
                """,
                (decision_id, principal.tenant_id),
            )
            rows = cur.fetchall()
            self.metrics["db_queries"] += 1
        return [
            {
                "product_id": r[0], "original_qty": int(r[1]), "modified_qty": int(r[2]),
                "unit_acquisition_cost_minor": int(r[3]), "original_line_cost_minor": int(r[4]),
                "modified_line_cost_minor": int(r[5]), "currency": r[6], "actor_sub": r[7], "reason": r[8],
                "original_recommendation_digest": r[9], "modified_digest": r[10], "created_at": r[11].isoformat(),
            }
            for r in rows
        ]

    def get_audit_history(self, principal: PrincipalContext, decision_id: str) -> list[dict[str, Any]]:
        # Verify object-level tenant/site authorization first
        self.get_decision(principal, decision_id)
        with self.transaction() as (_conn, cur):
            cur.execute(
                """
                SELECT audit_id, decision_id, scenario_id, tenant_id, site_id,
                       previous_status, new_status, actor_sub, actor_roles, reason,
                       input_digest, recommendation_digest, correlation_id, created_at
                FROM step09.decision_audit_log
                WHERE decision_id = %s AND tenant_id = %s
                ORDER BY audit_id ASC
                """,
                (decision_id, principal.tenant_id),
            )
            rows = cur.fetchall()
            self.metrics["db_queries"] += 1
        return [
            {
                "audit_id": int(r[0]),
                "decision_id": r[1],
                "scenario_id": r[2],
                "tenant_id": r[3],
                "site_id": r[4],
                "previous_status": r[5],
                "new_status": r[6],
                "actor_sub": r[7],
                "actor_roles": r[8].split(",") if r[8] else [],
                "reason": r[9],
                "input_digest": r[10],
                "recommendation_digest": r[11],
                "correlation_id": r[12],
                "created_at": r[13].isoformat(),
            }
            for r in rows
        ]
