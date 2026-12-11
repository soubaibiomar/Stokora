"""STEP 09D: Transactional PostgreSQL persistence for scenarios, decisions, shared budgets, and append-only audits."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from queue import LifoQueue, Empty
import ssl
import threading
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
import pg8000.dbapi as pg_dbapi

from services.api.auth import PrincipalContext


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

    def _open_conn(self):
        conn = pg_dbapi.connect(**self._conn_kwargs)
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
            self.metrics["db_queries"] += 2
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
        if principal.allowed_sites and row[2] not in principal.allowed_sites:
            raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Scenario outside site scope"})
        payload = row[11] if isinstance(row[11], dict) else json.loads(row[11])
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
        with self.transaction() as (_conn, cur):
            if idempotency_key:
                cur.execute(
                    """
                    SELECT decision_id, status, result_json, created_at, input_digest, recommendation_digest
                    FROM step09.decisions
                    WHERE tenant_id = %s AND idempotency_key = %s
                    """,
                    (principal.tenant_id, idempotency_key),
                )
                existing = cur.fetchone()
                self.metrics["db_queries"] += 1
                if existing is not None:
                    res_obj = existing[2] if isinstance(existing[2], dict) else json.loads(existing[2])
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
                       decided_by, decided_at, decision_reason, result_json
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
        if principal.allowed_sites and row[3] not in principal.allowed_sites:
            raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Decision outside site scope"})
        res_obj = row[26] if isinstance(row[26], dict) else json.loads(row[26])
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
        conds = ["tenant_id = %s"]
        args: list[Any] = [principal.tenant_id]
        if site_id:
            conds.append("site_id = %s")
            args.append(site_id)
        elif principal.allowed_sites:
            placeholders = ",".join(["%s"] * len(principal.allowed_sites))
            conds.append(f"site_id IN ({placeholders})")
            args.extend(principal.allowed_sites)
        if status:
            conds.append("status = %s")
            args.append(status)
        where_sql = " AND ".join(conds)
        with self.transaction() as (_conn, cur):
            cur.execute(f"SELECT COUNT(*) FROM step09.decisions WHERE {where_sql}", tuple(args))
            total = int(cur.fetchone()[0])
            cur.execute(
                f"""
                SELECT decision_id, scenario_id, tenant_id, site_id, dataset, forecast_snapshot_id,
                       budget_allocation_key, status, solver_status, total_budget_minor,
                       total_expenditure_minor, total_recommended_units, created_by, created_at,
                       decided_by, decided_at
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
                       status, solver_status, total_expenditure_minor, has_feasible_incumbent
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
                in_dig, rec_dig, prev_status, solver_status, exp_minor, has_incumbent,
            ) = row

            if tenant_id != principal.tenant_id:
                raise HTTPException(status_code=403, detail={"code": "tenant_scope_denied", "message": "Cross-tenant approval forbidden"})
            if principal.allowed_sites and site_id not in principal.allowed_sites:
                raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Cross-site approval forbidden"})
            if prev_status != "pending_human_approval":
                raise HTTPException(
                    status_code=409,
                    detail={"code": "decision_already_decided", "message": f"Decision already in terminal state '{prev_status}'"},
                )

            if target_status == "approved":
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
                    SELECT total_budget_minor, committed_minor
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

            cur.execute(
                """
                UPDATE step09.decisions
                SET status = %s, decided_by = %s, decided_at = NOW(), decision_reason = %s
                WHERE decision_id = %s
                RETURNING decided_at
                """,
                (target_status, principal.sub, reason, decision_id),
            )
            decided_at = cur.fetchone()[0]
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
            "correlation_id": correlation_id,
            "no_automatic_orders": True,
        }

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
