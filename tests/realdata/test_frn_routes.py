"""FreshRetailNet-LT read API: server gating, snapshot integrity, scope and filters (API image, no dataset rows)."""

import asyncio
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from fastapi import HTTPException

from pipelines.adapters import dataset_registry
from services.api import frn_routes
from services.api.auth import PrincipalContext, get_principal

ANALYST = PrincipalContext(sub="a", tenant_id="T1", roles=("analyst",), allowed_sites=None, allowed_products=None, allowed_datasets=None)
OTHER_TENANT = PrincipalContext(sub="b", tenant_id="T2", roles=("analyst",), allowed_sites=None, allowed_products=None, allowed_datasets=None)
SCOPED_OUT = PrincipalContext(sub="c", tenant_id="T1", roles=("analyst",), allowed_sites=None,
                              allowed_datasets=("synthetic_demo",))

SNAP = {
    "snapshot_version": 1, "dataset_identity": "freshretailnet_lt", "source_revision": "rev", "is_simulated": False,
    "workload": "W1", "sales_unit": "normalized_sales_index", "attribution": "CC BY 4.0", "notes_fr": ["n"],
    "observed": {"series": 2}, "completeness": {"grid_cells": 4}, "lifecycle": {"complete": 2},
    "monthly_stockout": {"columns": [], "rows": []}, "city_stockout": {"columns": [], "rows": []},
    "category_stockout": {"columns": [], "rows": []},
    "daily_total": {"columns": ["business_date", "sales_normalized", "observations"],
                    "rows": [["2025-07-01", 3.0, 2], ["2025-07-02", 1.0, 1]]},
    "daily_by_category": {"columns": ["business_date", "first_category_id", "sales_normalized", "observations"],
                          "rows": [["2025-07-01", 5, 2.0, 1], ["2025-07-01", 6, 1.0, 1], ["2025-07-02", 5, 1.0, 1]]},
    "daily_by_city": {"columns": ["business_date", "city_id", "sales_normalized", "observations"],
                      "rows": [["2025-07-01", 0, 3.0, 2]]},
    "top_stores": {}, "top_products": {}, "category_paths": {}, "shared_level3_paths": {}, "demand_patterns": {},
    "forecasts": None,
}


def endpoint(router, path):
    (route,) = [r for r in router.routes if r.path == frn_routes.PREFIX + path]
    return route.endpoint


class FrnRouteTests(unittest.TestCase):
    def setUp(self):
        frn_routes._cache.clear()
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.serving = root / "serving"
        self.write_snapshot(SNAP)
        registry = json.loads(dataset_registry.REGISTRY.read_text(encoding="utf-8"))
        entry = next(d for d in registry["datasets"] if d["identity"] == "freshretailnet_lt")
        entry["serving"] = {"default_workload": "W1", "published_workloads": ["W1"]}
        self.registry = registry
        self.registry_path = root / "registry.json"
        self.save_registry(registry)

    def tearDown(self):
        self.tmp.cleanup()

    def write_snapshot(self, snap, tamper=False):
        folder = self.serving / snap["workload"]
        folder.mkdir(parents=True, exist_ok=True)
        body = json.dumps(snap).encode()
        (folder / "frn_snapshot.json").write_bytes(body + (b" " if tamper else b""))
        (folder / "manifest.json").write_text(json.dumps({"file": "frn_snapshot.json",
                                                          "sha256": hashlib.sha256(body).hexdigest()}))

    def save_registry(self, registry):
        self.registry_path.write_text(json.dumps(registry))

    def router(self):
        return frn_routes.build_frn_router(self.serving, self.registry_path)

    def call(self, path, principal=ANALYST, **kw):
        return asyncio.run(endpoint(self.router(), path)(principal=principal, **kw))

    def entry(self):
        return next(d for d in self.registry["datasets"] if d["identity"] == "freshretailnet_lt")

    def test_routes_require_authenticated_principal(self):
        for route in self.router().routes:
            self.assertIn(get_principal, [d.call for d in route.dependant.dependencies])

    def test_served_only_when_registry_declares_gold_published(self):
        state = self.entry().get("pipeline_states", {}).get("gold_published")
        if state == "PASS":
            body = json.loads(self.call("/overview", workload=None).body)
            self.assertEqual(body["authority"], "server")
            self.assertFalse(body["is_simulated"])
            self.assertEqual(body["sales_unit"], "normalized_sales_index")
        else:
            with self.assertRaises(HTTPException) as ctx:
                self.call("/overview", workload=None)
            self.assertEqual(ctx.exception.status_code, 409)

    def test_blocked_state_refuses(self):
        reg = copy.deepcopy(self.registry)
        e = next(d for d in reg["datasets"] if d["identity"] == "freshretailnet_lt")
        e.setdefault("pipeline_states", {})["gold_published"] = "BLOCKED"
        self.save_registry(reg)
        with self.assertRaises(HTTPException) as ctx:
            self.call("/overview", workload=None)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.detail["state"], "BLOCKED")

    def _open(self):
        """Registry view with all gates open, for testing the data path independently of the real state."""
        if self.entry()["gates"].get("security_runtime") != "PASS":
            self.skipTest("security_runtime not PASS in the committed registry (clearance not approved)")
        e = self.entry()
        e["pipeline_states"] = {**e.get("pipeline_states", {}), "gold_published": "PASS"}
        self.save_registry(self.registry)

    def test_dataset_scope_and_tenant_independence(self):
        self._open()
        for denied_ctx in (
            SCOPED_OUT,
            PrincipalContext(sub="d", tenant_id="T1", roles=("analyst",), allowed_sites=(), allowed_datasets=()),
        ):
            with self.assertRaises(HTTPException) as ctx:
                self.call("/overview", principal=denied_ctx, workload=None)
            self.assertEqual(ctx.exception.status_code, 403)
        a = json.loads(self.call("/overview", principal=ANALYST, workload=None).body)
        b = json.loads(self.call("/overview", principal=OTHER_TENANT, workload=None).body)
        self.assertEqual(a, b)  # public reference data: no tenant attribute, identical for every tenant
        self.assertNotIn("tenant_id", json.dumps(a))

    def test_integrity_and_workload_allowlist(self):
        self._open()
        with self.assertRaises(HTTPException) as ctx:
            self.call("/overview", workload="..")
        self.assertEqual(ctx.exception.status_code, 404)
        frn_routes._cache.clear()
        self.write_snapshot(SNAP, tamper=True)
        with self.assertRaises(HTTPException) as ctx:
            self.call("/overview", workload=None)
        self.assertEqual(ctx.exception.status_code, 503)

    def test_daily_filters_and_missing_dates(self):
        self._open()
        total = json.loads(self.call("/sales/daily", workload=None, first_category_id=None, city_id=None).body)
        self.assertEqual(total["rows"], [["2025-07-01", 3.0, 2], ["2025-07-02", 1.0, 1]])
        self.assertTrue(total["missing_dates_are_not_zero"])
        cat = json.loads(self.call("/sales/daily", workload=None, first_category_id=6, city_id=None).body)
        self.assertEqual(cat["rows"], [["2025-07-01", 1.0, 1]])  # 2025-07-02 absent, not zero
        with self.assertRaises(HTTPException) as ctx:
            self.call("/sales/daily", workload=None, first_category_id=5, city_id=0)
        self.assertEqual(ctx.exception.status_code, 422)

    def test_forecasts_need_their_own_state_and_content(self):
        self._open()
        with self.assertRaises(HTTPException) as ctx:
            self.call("/forecasts", workload=None)
        self.assertEqual(ctx.exception.status_code, 409)
        e = self.entry()
        if e["gates"].get("forecasting") == "PASS":
            e["pipeline_states"]["forecasts_available"] = "PASS"
            self.save_registry(self.registry)
            with self.assertRaises(HTTPException) as ctx:  # snapshot carries no forecast
                self.call("/forecasts", workload=None)
            self.assertEqual(ctx.exception.status_code, 409)


    def test_missing_snapshot_manifest_version_and_name_fail_closed(self):
        self._open()
        folder = self.serving / "W1"
        manifest = json.loads((folder / "manifest.json").read_text())
        cases = []
        (folder / "frn_snapshot.json").rename(folder / "gone.json")
        cases.append("snapshot missing")
        self.assert_503(cases[-1])
        (folder / "gone.json").rename(folder / "frn_snapshot.json")
        (folder / "manifest.json").rename(folder / "m.bak")
        self.assert_503("manifest missing")
        (folder / "m.bak").rename(folder / "manifest.json")
        bad = {**SNAP, "snapshot_version": 2}
        self.write_snapshot(bad)
        self.assert_503("incompatible snapshot version")
        self.write_snapshot(SNAP)
        (folder / "manifest.json").write_text(json.dumps({**manifest, "file": "../registry.json"}))
        self.assert_503("manifest file outside the published pattern")

    def assert_503(self, case):
        frn_routes._cache.clear()
        with self.assertRaises(HTTPException, msg=case) as ctx:
            self.call("/overview", workload=None)
        self.assertEqual(ctx.exception.status_code, 503, case)

    def test_revoked_clearance_fails_closed(self):
        self._open()
        from unittest import mock
        from pipelines.security import runtime_clearance as rc
        revoked = {**rc.load_record(), "revoked": True}
        with mock.patch.object(rc, "load_record", return_value=revoked):
            with self.assertRaises(HTTPException) as ctx:
                self.call("/overview", workload=None)
        self.assertEqual(ctx.exception.status_code, 503)

    def test_concurrent_reads_and_replacement_never_mix(self):
        """20 concurrent reads while the manifest is atomically swapped between two snapshots: every response is
        one complete snapshot (old or new), never a mix and never a 5xx."""
        import threading
        self._open()
        snap_b = {**SNAP, "observed": {"series": 3}}
        folder = self.serving / "W1"
        bodies = {}
        for name, snap in (("a", SNAP), ("b", snap_b)):
            body = json.dumps(snap).encode()
            digest = hashlib.sha256(body).hexdigest()
            fname = f"frn_snapshot-{digest[:16]}.json"
            (folder / fname).write_bytes(body)
            bodies[name] = json.dumps({"snapshot_version": 1, "file": fname, "sha256": digest})
        stop = threading.Event()

        def swap():
            import os
            i = 0
            while not stop.is_set():
                tmp = folder / ".manifest.tmp"
                tmp.write_text(bodies["ab"[i % 2]])
                os.replace(tmp, folder / "manifest.json")
                i += 1

        t = threading.Thread(target=swap)
        t.start()
        router = self.router()
        ep = endpoint(router, "/overview")

        async def many():
            return await asyncio.gather(*[ep(principal=ANALYST, workload=None) for _ in range(20)],
                                        return_exceptions=True)
        try:
            results = []
            for _ in range(10):
                results += asyncio.run(many())
        finally:
            stop.set()
            t.join()
        for r in results:
            self.assertNotIsInstance(r, Exception, repr(r))
            self.assertIn(json.loads(r.body)["observed"]["series"], (2, 3))


class RegistryBindingTests(unittest.TestCase):
    def test_pipeline_state_needs_prerequisite_gates(self):
        reg = json.loads(dataset_registry.REGISTRY.read_text(encoding="utf-8"))
        e = next(d for d in reg["datasets"] if d["identity"] == "freshretailnet_lt")
        e["gates"]["forecasting"] = "NOT TESTED"
        e["pipeline_states"] = {"forecasts_available": "PASS"}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "r.json"
            p.write_text(json.dumps(reg))
            with self.assertRaises(dataset_registry.RegistryError):
                dataset_registry.load(p)

    def test_security_runtime_pass_requires_approved_record(self):
        from unittest import mock
        from pipelines.security import runtime_clearance as rc
        reg = json.loads(dataset_registry.REGISTRY.read_text(encoding="utf-8"))
        e = next(d for d in reg["datasets"] if d["identity"] == "freshretailnet_lt")
        e["gates"]["security_runtime"] = "PASS"
        e.pop("pipeline_states", None)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "r.json"
            p.write_text(json.dumps(reg))
            revoked = {**rc.load_record(), "revoked": True}
            with mock.patch.object(rc, "load_record", return_value=revoked):
                with self.assertRaises(dataset_registry.RegistryError):
                    dataset_registry.load(p)
            with mock.patch.object(rc, "load_record", side_effect=rc.ClearanceError("absent")):
                with self.assertRaises(dataset_registry.RegistryError):
                    dataset_registry.load(p)
            dataset_registry.load(p)  # the committed APPROVED record allows it


if __name__ == "__main__":
    unittest.main()
