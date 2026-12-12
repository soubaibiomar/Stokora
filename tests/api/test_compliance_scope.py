import csv
import io
import os
import unittest

from fastapi import HTTPException

from services.api.auth import enforce_products_scope, issue_token, verify_token
from services.api.compliance_routes import neutralize_cell, to_csv
from services.api.decision_store import DecisionStore


SECRET = b"synthetic authorization fixture key"
MISSING = object()


def principal(products=MISSING, *, tenant="SIM_A", sites=(), datasets=()):
    claims = {"sub": "scope-qualification", "tenant_id": tenant, "roles": ["approver"],
              "sites": list(sites), "datasets": list(datasets), "exp": 2}
    if products is not MISSING:
        claims["products"] = products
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
                      principal(["*"], tenant="SIM_B"), principal(["*"], sites=["SIM_OTHER"])):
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
