"""FreshRetailNet-LT adapter contract tests. Project-authored synthetic data only (no real rows)."""

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from pipelines.adapters import dataset_registry, freshretailnet as frn, m5


class OracleTests(unittest.TestCase):
    def setUp(self):
        self.rows = frn.synthetic_fixture_rows()

    def reasons_by_key(self):
        out = {}
        for row in self.rows["train"]:
            out.setdefault((row["store_id"], row["product_id"], row["dt"]), []).append(frn.evaluate_row(row)["reasons"])
        return out

    def test_each_defect_maps_to_one_reason(self):
        expected = {
            "2025-02-30": "INVALID_DATE", "2025-03-02": "NEGATIVE_SALES", "2025-03-03": "HOURLY_LENGTH",
            "2025-03-04": "STATUS_DOMAIN", "2025-03-05": "DAILY_HOURLY_MISMATCH", "2025-03-06": "STOCKOUT_COUNT_MISMATCH",
            "2025-03-07": "DISCOUNT_RANGE", "2025-03-08": "FLAG_DOMAIN", "2025-03-09": "WEATHER_RANGE",
            "2025-03-10": "NULL_REQUIRED",
        }
        by_key = self.reasons_by_key()
        for day, reason in expected.items():
            self.assertEqual(by_key[(301, 1, day)], [[reason]], day)

    def test_duplicate_key_detected_and_valid_rows_clean(self):
        self.assertEqual(frn.duplicate_keys([dict(r, split="train") for r in self.rows["train"]]),
                         {("train", 301, 2, "2025-03-01")})
        valid = [r for r in self.rows["train"] if r["store_id"] != 301]
        self.assertTrue(valid)
        self.assertTrue(all(frn.evaluate_row(r)["reasons"] == [] for r in valid + self.rows["eval"]))

    def test_stockout_semantics_and_sales_states(self):
        derived = [frn.evaluate_row(r) for r in self.rows["train"] if r["store_id"] != 301]
        classes = {d["censoring_class"] for d in derived}
        self.assertEqual(classes, {"uncensored", "partially_censored", "fully_censored_business_window"})
        full = next(d for r, d in zip([r for r in self.rows["train"] if r["store_id"] != 301], derived)
                    if (r["store_id"], r["product_id"], r["dt"]) == (201, 3, "2025-03-04"))
        self.assertEqual((full["stockout_hours_business"], full["availability_rate_business"]), (16, 0.0))
        states = {d["sales_state"] for d in derived}
        self.assertIn("observed_zero_available", states)  # zero sales without stockout is not a stockout
        self.assertIn("observed_zero_censored", states)

    def test_window_is_hours_6_to_21(self):
        status = [0] * 24
        status[5] = status[22] = 1  # outside the business window
        self.assertEqual(frn.business_out_hours(status), 0)
        status[6] = status[21] = 1
        self.assertEqual(frn.business_out_hours(status), 2)

    def test_discount_is_a_ratio_not_a_price(self):
        row = copy.deepcopy(self.rows["train"][0])
        row.update(discount=0.9)
        derived = frn.evaluate_row(row)
        self.assertEqual(derived["discount_rate_off"], 0.1)
        self.assertTrue(derived["is_discounted"])
        self.assertNotIn("price", json.dumps(derived))

    def test_iso_date_only(self):
        row = copy.deepcopy(self.rows["train"][0])
        row["dt"] = "20250301"
        self.assertEqual(frn.evaluate_row(row)["reasons"], ["INVALID_DATE"])


class ContractTests(unittest.TestCase):
    def test_schema_drift_rejected(self):
        frn.check_schema(frn.EXPECTED_SCHEMA)
        drifted = list(frn.EXPECTED_SCHEMA)
        drifted[8] = ("sale_amount", "int64")
        with self.assertRaises(frn.SourceError) as ctx:
            frn.check_schema(drifted)
        self.assertEqual(ctx.exception.code, "SCHEMA_ERROR")

    def test_real_data_runtime_gate_is_closed_outside_cleared_runtime(self):
        # Host / unapproved runtime: no approved fingerprint matches (see tests/security/test_runtime_clearance.py).
        from unittest import mock
        from pipelines.security import runtime_clearance as rc
        unapproved = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": "0" * 64}
        with mock.patch.object(rc, "_measured", return_value=unapproved), self.assertRaises(frn.SourceError) as ctx:
            frn.require_real_data_runtime_clearance()
        self.assertEqual(ctx.exception.code, "SECURITY_BLOCKED")

    def test_m5_rights_gate_unchanged(self):
        with self.assertRaises(m5.InputError) as ctx:
            m5.require_real_m5_clearance()
        self.assertEqual(ctx.exception.code, "RIGHTS_BLOCKED")

    def _manifest(self, root, payload=b"synthetic"):
        files = []
        for split in frn.SPLITS:
            p = root / "parquet" / split / f"{split}.parquet"
            p.parent.mkdir(parents=True)
            p.write_bytes(payload + split.encode())
            files.append({"split": split, "local_path": p.relative_to(root).as_posix(), "size_bytes": p.stat().st_size,
                          "sha256_local": hashlib.sha256(p.read_bytes()).hexdigest()})
        manifest = {"dataset_identity": frn.DATASET_IDENTITY, "revision": frn.PINNED_REVISION, "files": files}
        path = root / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        return path

    def test_manifest_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = frn.load_manifest(self._manifest(root))
            self.assertEqual(len(frn.verify_files(root, manifest)), 2)
            (root / "parquet/eval/eval.parquet").write_bytes(b"syntheticEVAL")  # same size, other bytes
            with self.assertRaises(frn.SourceError) as ctx:
                frn.verify_files(root, manifest)
            self.assertEqual(ctx.exception.code, "CHECKSUM_MISMATCH")

    def test_manifest_rejects_other_revision_and_path_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = self._manifest(root)
            data = json.loads(path.read_text())
            data["revision"] = "main"
            path.write_text(json.dumps(data))
            with self.assertRaises(frn.SourceError):
                frn.load_manifest(path)
            data["revision"] = frn.PINNED_REVISION
            data["files"][0]["local_path"] = "../outside.parquet"
            path.write_text(json.dumps(data))
            with self.assertRaises(frn.SourceError):
                frn.verify_files(root, frn.load_manifest(path))


class RegistryTests(unittest.TestCase):
    def test_only_gated_datasets_selectable(self):
        registry = dataset_registry.load()
        self.assertEqual(dataset_registry.selectable_identities(registry), ["synthetic_demo"])

    def test_m5_archived_and_hidden(self):
        registry = dataset_registry.load()
        m5_entry = next(d for d in registry["datasets"] if d["identity"] == "m5")
        self.assertEqual((m5_entry["lifecycle"], m5_entry["rights"]), ("ARCHIVED", "RIGHTS_BLOCKED"))
        self.assertNotIn("m5", [d["identity"] for d in dataset_registry.public_view(registry)])
        forced = copy.deepcopy(m5_entry)
        forced["gates"] = {g: "PASS" for g in registry["required_gates_for_selection"]}
        forced["lifecycle"] = "ACTIVE"
        self.assertFalse(dataset_registry.is_selectable(forced, registry))

    def test_declared_selectable_without_gates_rejected(self):
        registry = dataset_registry.load()
        tampered = copy.deepcopy(registry)
        next(d for d in tampered["datasets"] if d["identity"] == "freshretailnet_lt")["selectable"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text(json.dumps(tampered))
            with self.assertRaises(dataset_registry.RegistryError):
                dataset_registry.load(path)

    def test_real_dataset_units_never_physical(self):
        view = {d["identity"]: d for d in dataset_registry.public_view()}
        self.assertIn("normalized", view["freshretailnet_lt"]["units"]["sales"])
        self.assertEqual(view["freshretailnet_lt"]["units"]["money"], "UNAVAILABLE")
        self.assertEqual(view["freshretailnet_lt"]["capabilities"]["D01"], "UNAVAILABLE")


class LockedEvaluationTests(unittest.TestCase):
    """The publisher eval split (70,000 rows) is the locked final test: no modelling code may read it."""

    SCRIPTS = Path(__file__).resolve().parents[2] / "tools" / "real_data" / "scripts"

    def test_model_selection_scripts_never_read_eval(self):
        source = (self.SCRIPTS / "baseline_censoring_frn.py").read_text(encoding="utf-8")
        code = source.split('"""', 2)[-1]  # ignore the module docstring that documents the rule
        self.assertNotIn("eval.parquet", code)
        self.assertNotIn("parquet/eval", code)

    def test_reconciliation_reads_eval_keys_only(self):
        source = (self.SCRIPTS / "reconcile_series_frn.py").read_text(encoding="utf-8")
        eval_reads = [line for line in source.splitlines() if "{EVAL}" in line]
        self.assertEqual(len(eval_reads), 2)
        for line in eval_reads:
            self.assertNotIn("*", line.split("FROM")[0])
            self.assertNotIn("sale_amount", line)
            self.assertNotIn("hours_sale", line)

    def test_gold_marts_exclude_eval(self):
        importer = (Path(__file__).resolve().parents[2] / "pipelines" / "batch" / "import_freshretailnet.py").read_text(encoding="utf-8")
        self.assertIn('silver.where(F.col("source_split") == "train")', importer)


if __name__ == "__main__":
    unittest.main()
