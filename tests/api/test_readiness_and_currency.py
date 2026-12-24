"""/health/ready reports snapshot and PostgreSQL separately (D-04); non-MAD decisions are refused (D-10)."""

import asyncio
import json
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from services.api import app as app_module
from services.api.auth import PrincipalContext
from services.api.decision_store import DecisionStore

APPROVER = PrincipalContext("approver", "SIM_A", ("approver",), None, None, None)


def new_store():
    return DecisionStore(host="127.0.0.1", port=1, database="x", user="x", password="x", pool_size=1)


class _Conn:
    """Replays one row per SELECT ... and records every statement."""

    def __init__(self, *rows):
        self.rows, self.sql, self.committed, self.closed = list(rows), [], False, False

    def cursor(self):
        return self

    def execute(self, sql, params=None):
        self.sql.append(" ".join(sql.split()))

    def fetchone(self):
        return self.rows.pop(0)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        self.closed = True


def get_ready(store, snapshot=True, warmup=None):
    app = app_module.create_app()
    app.state.engine = SimpleNamespace(is_ready_sync=lambda: snapshot)
    app.state.decision_store = store
    app.state.warmup = warmup
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": "/health/ready", "raw_path": b"/health/ready", "query_string": b"", "headers": [],
             "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8000)}
    asyncio.run(app(scope, receive, send))
    return sent[0]["status"], json.loads(b"".join(m.get("body", b"") for m in sent[1:]))


class ReadinessTests(unittest.TestCase):
    def test_database_up(self):
        store, conn = new_store(), _Conn((1,))
        store._open_conn = lambda timeout_s=None: conn
        status, body = get_ready(store)
        self.assertEqual((status, body["status"]), (200, "ready"))
        self.assertEqual(body["components"], {"snapshot": "ready", "database": "ready"})
        self.assertEqual(conn.sql, ["SELECT 1"])
        self.assertTrue(conn.closed)

    def test_database_down_is_503_with_the_snapshot_still_ready(self):
        status, body = get_ready(new_store())  # port 1: refused by the real driver
        self.assertEqual(status, 503)
        self.assertEqual(body["error"]["code"], "not_ready")
        self.assertEqual(body["error"]["components"], {"snapshot": "ready", "database": "unreachable"})

    def test_snapshot_missing_with_database_up(self):
        store = new_store()
        store._open_conn = lambda timeout_s=None: _Conn((1,))
        status, body = get_ready(store, snapshot=False)
        self.assertEqual(status, 503)
        self.assertEqual(body["error"]["components"], {"snapshot": "unavailable", "database": "ready"})

    def test_unconfigured_database_is_reported_as_such(self):
        status, body = get_ready(None)
        self.assertEqual(status, 200)
        self.assertEqual(body["components"], {"snapshot": "ready", "database": "not_configured"})
        self.assertEqual(get_ready(None, snapshot=False)[0], 503)

    def test_hanging_database_is_bounded(self):
        with patch.object(app_module, "PROBE_TIMEOUT_S", -0.4):  # deadline = 0.1 s
            t0 = time.perf_counter()
            state = get_ready(SimpleNamespace(probe=lambda: time.sleep(0.5) or True))
        self.assertEqual(state[0], 503)
        self.assertEqual(state[1]["error"]["components"]["database"], "unreachable")
        self.assertLess(time.perf_counter() - t0, 5)

    def test_probe_ignores_the_request_pool_and_is_shared_between_callers(self):
        store, opened = new_store(), []
        store._open_conn = lambda timeout_s=None: opened.append(timeout_s) or _Conn((1,))
        store._sem.acquire()  # every request slot is busy
        self.assertTrue(store.probe())
        self.assertTrue(store.probe())
        self.assertEqual(len(opened), 1)
        store._probe_result = None
        store._open_conn = lambda timeout_s=None: (_ for _ in ()).throw(OSError("refused"))
        self.assertFalse(store.probe())


class CurrencyTests(unittest.TestCase):
    def refused(self, call):
        with self.assertRaises(HTTPException) as ctx:
            call()
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail["code"], "unsupported_currency")
        return ctx.exception.detail["message"]

    def create(self, conn, currency, product_currency="MAD"):
        store = new_store()
        store._open_conn = lambda timeout_s=None: conn
        return store.create_scenario(
            principal=APPROVER, scenario_id="scn-1", site_id="S1", dataset="D", forecast_snapshot_id="F",
            budget_allocation_key="K", budget_cap_minor=1000, currency=currency, decision_timestamp="2026-12-24T00:00:00Z",
            max_forecast_age_days=7, is_simulated=True,
            payload={"products": [{"product_id": "P1", "currency": product_currency}]},
        )

    def test_scenario_creation_refuses_other_currencies_before_any_sql(self):
        for currency, product_currency in (("EUR", "MAD"), ("MAD", "EUR"), ("mad", "MAD"), ("", "MAD"), ("MAD", None)):
            with self.subTest(currency=currency, product_currency=product_currency):
                conn = _Conn()
                self.refused(lambda: self.create(conn, currency, product_currency))
                self.assertEqual(conn.sql, [])
        self.assertIn("EUR", self.refused(lambda: self.create(_Conn(), "EUR")))

    def test_scenario_creation_accepts_mad_but_not_an_existing_eur_allocation(self):
        conn = _Conn(("MAD",), (SimpleNamespace(isoformat=lambda: "t"),))
        self.assertEqual(self.create(conn, "MAD")["currency"], "MAD")
        self.assertTrue(conn.committed)
        conn = _Conn(("EUR",))
        self.refused(lambda: self.create(conn, "MAD"))
        self.assertFalse(conn.committed)

    def modify(self, scenario_currency, line_currency):
        result = {"recommendations": [{"product_id": "P1", "recommended_order_qty": 5, "unit_acquisition_cost": "1.00", "currency": line_currency}]}
        conn = _Conn(("d", "s", "SIM_A", "S1", "F", "K", "in", "rec", "pending_human_approval", "OPTIMAL", True, 1000, 1,
                      result, "D", {}, scenario_currency))
        store = new_store()
        store._open_conn = lambda timeout_s=None: conn
        self.refused(lambda: store.modify_decision(
            principal=APPROVER, decision_id="d", lines=[{"product_id": "P1", "quantity": 6}], reason="test",
            expected_recommendation_digest="rec", expected_row_version=1, current_forecast_snapshot_id="F", correlation_id="c"))
        self.assertFalse(conn.committed)
        self.assertFalse([s for s in conn.sql if s.startswith(("UPDATE", "INSERT"))])

    def test_modification_refuses_a_legacy_eur_decision(self):
        self.modify("EUR", "EUR")
        self.modify("MAD", "EUR")
        self.modify(None, "MAD")

    def transition(self, target):
        conn = _Conn(("d", "s", "SIM_A", "S1", "F", "K", "in", "rec", "pending_human_approval", "OPTIMAL", 100, True, 5,
                      [{"product_id": "P1"}], "D", {}, "EUR"), (SimpleNamespace(isoformat=lambda: "t"), 2))
        store = new_store()
        store._open_conn = lambda timeout_s=None: conn
        return conn, lambda: store.transition_decision(
            principal=APPROVER, decision_id="d", target_status=target, reason="test", current_forecast_snapshot_id="F",
            expected_recommendation_digest="rec", correlation_id="c")

    def test_legacy_eur_decision_cannot_be_approved_but_can_be_rejected(self):
        conn, approve = self.transition("approved")
        self.refused(approve)
        self.assertFalse(conn.committed)
        conn, reject = self.transition("rejected")
        self.assertEqual(reject()["final_expenditure_minor"], 0)
        self.assertTrue(conn.committed)


if __name__ == "__main__":
    unittest.main()
