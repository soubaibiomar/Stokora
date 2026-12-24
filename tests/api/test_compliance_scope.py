import asyncio
import csv
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from services.api.app import create_app
from services.api.auth import enforce_products_scope, issue_token, verify_token
from services.api.compliance_routes import neutralize_cell, to_csv
from services.api.decision_store import DecisionStore


SECRET = b"synthetic authorization fixture key"
MISSING = object()
_ENV = patch.dict(os.environ)


def setUpModule():
    """A live API container sets STOKORA_AUTHORIZATION_FILE; these tests choose their own policy, or none."""
    _ENV.start()
    os.environ.pop("STOKORA_AUTHORIZATION_FILE", None)


def tearDownModule():
    _ENV.stop()


def principal(products=MISSING, *, tenant="SIM_A", sites=("*",), datasets=("*",), roles=("approver",)):
    claims = {"sub": "scope-qualification", "tenant_id": tenant, "roles": list(roles),
              "sites": list(sites), "datasets": list(datasets), "exp": 2}
    if products is not MISSING:
        claims["products"] = products
    with patch.dict(os.environ, {"STOKORA_ALLOW_STATELESS_JWT_FOR_TESTS": "1"}):
        return verify_token(issue_token(claims, SECRET), SECRET, now_ts=1)


class ProductClaims(unittest.TestCase):
    def test_live_policy_fails_closed(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        claims = dict(sub="user", tenant_id="SIM_A", roles=["analyst"], sites=["S1"],
                      products=["P1"], datasets=["D"], iat=2, exp=10)
        token = issue_token(claims, SECRET)
        grant = dict(claims, enabled=True, revoked_through=0)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "current.json"
            with patch.dict(os.environ, STOKORA_AUTHORIZATION_FILE=str(path)):
                for invalid in (None, "{", "{}", *[json.dumps({"SIM_A": {"user": dict(grant, **change)}})
                        for change in (dict(enabled=False), dict(sites=["S2"]), dict(products=[]),
                                       dict(datasets=["other"]), dict(roles=["approver"]), dict(revoked_through=2))]):
                    if invalid is not None:
                        path.write_text(invalid, encoding="utf-8")
                    with self.assertRaises(HTTPException) as denied:
                        verify_token(token, SECRET, now_ts=3)
                    self.assertEqual(denied.exception.status_code, 403)
                path.write_text(json.dumps({"SIM_A": {"user": grant}}), encoding="utf-8")
                self.assertEqual(verify_token(token, SECRET, now_ts=3).allowed_products, ("P1",))

    def test_missing_and_empty_grants_deny(self):
        for scope in (principal(), principal([])):
            self.assertEqual(scope.allowed_products, ())
            with self.assertRaises(HTTPException):
                enforce_products_scope(scope, ["P1"])

        # Empty or omitted sites/datasets must fail closed to deny-all (), never wildcard
        for claims in (
            {"sub": "s", "tenant_id": "SIM_A", "roles": ["analyst"], "products": ["*"], "exp": 2},
            {"sub": "s", "tenant_id": "SIM_A", "roles": ["analyst"], "sites": [], "datasets": [], "products": ["*"], "exp": 2},
        ):
            with patch.dict(os.environ, {"STOKORA_ALLOW_STATELESS_JWT_FOR_TESTS": "1"}):
                ctx = verify_token(issue_token(claims, SECRET), SECRET, now_ts=1)
            self.assertEqual(ctx.allowed_sites, ())
            self.assertEqual(ctx.allowed_datasets, ())
        unrestricted = principal(["*"], sites=["*"], datasets=["*"])
        self.assertIsNone(unrestricted.allowed_sites)
        self.assertIsNone(unrestricted.allowed_datasets)

    def test_missing_policy_file_fails_closed_unless_test_bypass(self):
        claims = {"sub": "user", "tenant_id": "SIM_A", "roles": ["analyst"], "sites": ["*"], "datasets": ["*"], "products": ["*"], "exp": 10}
        token = issue_token(claims, SECRET)
        clean_env = {k: v for k, v in os.environ.items() if k not in ("STOKORA_AUTHORIZATION_FILE", "STOKORA_ALLOW_STATELESS_JWT_FOR_TESTS")}
        with patch.dict(os.environ, clean_env, clear=True):
            with self.assertRaises(HTTPException) as denied:
                verify_token(token, SECRET, now_ts=3)
            self.assertEqual(denied.exception.status_code, 403)
            self.assertEqual(denied.exception.detail["code"], "authorization_policy_missing")
        with patch.dict(os.environ, {**clean_env, "STOKORA_ALLOW_STATELESS_JWT_FOR_TESTS": "1"}, clear=True):
            self.assertEqual(verify_token(token, SECRET, now_ts=3).sub, "user")

    def test_metrics_endpoint_requires_operator_or_admin_and_live_policy(self):
        async def asgi_get(app, path: str, headers: dict[str, str] | None = None) -> tuple[int, str]:
            raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {}).items()]
            scope = {
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode("ascii"),
                "query_string": b"", "headers": raw_headers, "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 8000),
            }
            status_code = 500
            chunks: list[bytes] = []

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                elif message["type"] == "http.response.body":
                    chunks.append(message.get("body", b""))

            await app(scope, receive, send)
            return status_code, b"".join(chunks).decode("utf-8", errors="replace")

        secret_str = "unit-test-jwt-secret-0123456789abcdef0123456789"
        secret_bytes = secret_str.encode("utf-8")
        with TemporaryDirectory() as directory:
            policy_path = Path(directory) / "current.json"
            policy_path.write_text(
                json.dumps({
                    "SIM_A": {
                        "op1": {"enabled": True, "revoked_through": 0, "roles": ["operator"], "sites": ["*"], "products": ["*"], "datasets": ["*"]},
                        "adm1": {"enabled": True, "revoked_through": 0, "roles": ["admin"], "sites": ["*"], "products": ["*"], "datasets": ["*"]},
                        "an1": {"enabled": True, "revoked_through": 0, "roles": ["analyst"], "sites": ["*"], "products": ["*"], "datasets": ["*"]},
                    }
                }),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"STOKORA_API_JWT_SECRET": secret_str, "STOKORA_AUTHORIZATION_FILE": str(policy_path)}):
                app = create_app()
                app.state.jwt_secret = secret_bytes
                st_unauth, _ = asyncio.run(asgi_get(app, "/metrics"))
                self.assertEqual(st_unauth, 401)
                tok_analyst = issue_token({"sub": "an1", "tenant_id": "SIM_A", "roles": ["analyst"], "sites": ["*"], "products": ["*"], "datasets": ["*"], "iat": 2, "exp": 2000000000}, secret_bytes)
                st_analyst, _ = asyncio.run(asgi_get(app, "/metrics", {"Authorization": f"Bearer {tok_analyst}"}))
                self.assertEqual(st_analyst, 403)
                for sub, role in (("op1", "operator"), ("adm1", "admin")):
                    tok = issue_token({"sub": sub, "tenant_id": "SIM_A", "roles": [role], "sites": ["*"], "products": ["*"], "datasets": ["*"], "iat": 2, "exp": 2000000000}, secret_bytes)
                    st_ok, body_ok = asyncio.run(asgi_get(app, "/metrics", {"Authorization": f"Bearer {tok}"}))
                    self.assertEqual(st_ok, 200)
                    self.assertIn("stokora_api_requests_total", body_ok)

    def test_explicit_unrestricted_and_mixed_access(self):
        self.assertIsNone(principal(["*"]).allowed_products)
        enforce_products_scope(principal(["P1", "P2"]), ["P1", "P2"])
        with self.assertRaises(HTTPException):
            enforce_products_scope(principal(["P1"]), ["P1", "P2"])

    def test_invalid_grants_denied(self):
        for value in (["*", "P1"], [" "], ["../test"], [123], None):
            with self.subTest(value=value), self.assertRaises(HTTPException) as caught:
                principal(value)
            self.assertEqual(caught.exception.status_code, 403)

    def test_csv_formula_and_rfc_quoting(self):
        value = '  =SUM(1,2) "quoted"'
        result = to_csv([{"value": value}], ["value"]).decode("utf-8-sig")
        self.assertEqual(list(csv.reader(io.StringIO(result))), [["value"], ["'" + value]])
        self.assertEqual(neutralize_cell(-1), "-1")
        self.assertEqual(to_csv([], ["value"]).decode("utf-8-sig").strip(), "value")


@unittest.skipUnless(os.environ.get("STOKORA_COMPLIANCE_DB_TEST") == "1", "requires isolated compliance DB")
class IsolatedDecisionScope(unittest.TestCase):
    def test_mixed_scenarios_are_absent_from_lists_kpis_and_exports(self):
        store = DecisionStore.from_env()
        self.addCleanup(store.close)
        admin = principal(["*"], sites=["SIM_SITE_1","SIM_SITE_2"])
        with store.transaction() as (_, cur):
            cur.execute("""
                SELECT d.decision_id, d.scenario_id, d.site_id, d.dataset, s.payload_json
                FROM step09.decisions d JOIN step09.decision_scenarios s USING (scenario_id)
                WHERE d.tenant_id='SIM_A' AND d.status='pending_human_approval'
                AND jsonb_array_length(s.payload_json->'products') > 1 ORDER BY d.created_at DESC LIMIT 1
            """)
            row = cur.fetchone()
        self.assertIsNotNone(row)
        decision_id, scenario_id, site, dataset, payload = row
        products = sorted({item["product_id"] for item in payload["products"]})
        denied = principal(products[:1], sites=[site, "SIM_OTHER"], datasets=[dataset])
        allowed = principal(products, sites=[site, "SIM_OTHER"], datasets=[dataset])
        self.assertEqual(store.get_decision(allowed, decision_id)["decision_id"], decision_id)
        export, truncated = store.export_recommendation_lines(
            allowed, site_id=site, status="pending_human_approval", max_rows=1, dataset=dataset,
        )
        self.assertEqual(export[0]["decision_id"], decision_id)
        self.assertTrue(truncated)
        filtered, _ = store.export_recommendation_lines(
            allowed, site_id=site, status="pending_human_approval", max_rows=100, dataset=dataset,
            product_id=export[0]["product_id"],
        )
        self.assertTrue(filtered)
        self.assertEqual({row["product_id"] for row in filtered}, {export[0]["product_id"]})
        for scope in (denied, principal([]), principal(["*"], datasets=["unrelated"]),
                      principal(["*"], tenant="SIM_B"), principal(["*"], sites=["SIM_OTHER"]),
                      principal(["*"], sites=[]), principal(["*"], datasets=[])):
            self.assertNotIn(decision_id, {i["decision_id"] for i in store.list_decisions(scope, limit=100)["items"]})
            self.assertNotIn(decision_id, {i["decision_id"] for i in store.export_recommendation_lines(
                scope, site_id=None, status=None, max_rows=100)[0]})
            with self.assertRaises(HTTPException):
                store.get_decision(scope, decision_id)
        self.assertGreaterEqual(store.decision_statistics(admin)["pending"], 1)
        with self.assertRaises(HTTPException) as scenario_error:
            store.get_scenario(denied, scenario_id)
        self.assertEqual(scenario_error.exception.status_code, 403)
        for operation in ("approved", "rejected"):
            with self.assertRaises(HTTPException) as caught:
                store.transition_decision(principal=denied, decision_id=decision_id, target_status=operation,
                    reason="Fixture denial", current_forecast_snapshot_id=None,
                    expected_recommendation_digest=None, correlation_id="f14-denied-transition")
            self.assertEqual(caught.exception.status_code, 403)
        with self.assertRaises(HTTPException) as modification_error:
            store.modify_decision(principal=denied, decision_id=decision_id,
                lines=[{"product_id":products[0],"quantity":0}], reason="Fixture denial",
                expected_recommendation_digest="not-the-current-digest", expected_row_version=1,
                current_forecast_snapshot_id=None, correlation_id="f14-denied-modification")
        self.assertEqual(modification_error.exception.status_code, 403)
        self.assertEqual(store.get_decision(admin, decision_id)["approval_status"], "pending_human_approval")
