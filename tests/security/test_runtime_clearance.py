"""Runtime clearance decision tests (pure Python; synthetic records and file trees)."""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipelines.adapters import freshretailnet as frn
from pipelines.security import runtime_clearance as rc

FP = "a" * 64
RECORD = {
    "issue": "RD2-SEC-01", "status": "APPROVED", "revoked": False,
    "approved_by": "owner", "approval_date": "2026-12-10", "source_commit": "deadbeef",
    "policy": {"max_critical": 0, "max_high": 0, "suppressions_allowed": False},
    "runtimes": [{"role": "spark", "image_id": "sha256:" + "1" * 64, "fingerprint": FP,
                  "scan": {"critical": 0, "high": 0, "medium": 5, "suppressions": 0, "date": "2026-12-10", "db": "x"}},
                 {"role": "api", "image_id": "sha256:" + "2" * 64, "fingerprint": "c" * 64,
                  "scan": {"critical": 0, "high": 0, "medium": 5, "suppressions": 0, "date": "2026-12-10", "db": "x"}}],
    "execution_policy": {"read_only_rootfs": True, "no_new_privileges": True, "no_capabilities": True, "non_root": True},
}
MEASURED = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": FP}
EXEC_OK = {"read_only_rootfs": True, "no_new_privileges": True, "no_capabilities": True, "non_root": True}


class DecisionTests(unittest.TestCase):
    def refused(self, record, measured=MEASURED):
        with self.assertRaises(rc.ClearanceError):
            rc.evaluate(record, measured, "spark", EXEC_OK)

    def test_exact_runtime_cleared(self):
        self.assertEqual(rc.evaluate(RECORD, MEASURED, "spark", EXEC_OK)["role"], "spark")

    def test_role_confusion_blocked(self):
        """API-equivalent content (e.g. Spark image with /opt/mlflow removed) never gets the spark role."""
        api_content = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": "c" * 64}
        with self.assertRaisesRegex(rc.ClearanceError, "matches the approved 'api' runtime"):
            rc.evaluate(RECORD, api_content, "spark", EXEC_OK)
        self.assertEqual(rc.evaluate(RECORD, api_content, "api", EXEC_OK)["role"], "api")
        with self.assertRaisesRegex(rc.ClearanceError, "matches the approved 'spark' runtime"):
            rc.evaluate(RECORD, MEASURED, "api", EXEC_OK)

    def test_unapproved_execution_configuration_blocked(self):
        for k in EXEC_OK:
            with self.assertRaisesRegex(rc.ClearanceError, k):
                rc.evaluate(RECORD, MEASURED, "spark", {**EXEC_OK, k: False})
        with self.assertRaises(rc.ClearanceError):
            rc.evaluate({k: v for k, v in RECORD.items() if k != "execution_policy"}, MEASURED, "spark", EXEC_OK)

    def test_measure_execution_reads_proc(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "self").mkdir()
            Path(d, "self/status").write_text("Uid:\t1002\t1002\t1002\t1002\nNoNewPrivs:\t1\nCapEff:\t0000000000000000\nCapBnd:\t0000000000000000\n")
            Path(d, "mounts").write_text("overlay / overlay ro,relatime 0 0\nproc /proc proc rw 0 0\n")
            got = rc.measure_execution(Path(d))
            self.assertTrue(got["read_only_rootfs"] and got["no_new_privileges"] and got["no_capabilities"] and got["non_root"])
            # non-root with Docker's default bounding set: effective set empty, bounding set not -> not approved
            Path(d, "self/status").write_text("Uid:\t1002\t1002\t1002\t1002\nNoNewPrivs:\t1\nCapEff:\t0000000000000000\nCapBnd:\t00000000a80425fb\n")
            self.assertFalse(rc.measure_execution(Path(d))["no_capabilities"])
            Path(d, "mounts").write_text("overlay / overlay rw,relatime 0 0\n")
            Path(d, "self/status").write_text("Uid:\t0\t0\t0\t0\nNoNewPrivs:\t0\nCapEff:\t00000000a80425fb\n")
            got = rc.measure_execution(Path(d))
            self.assertFalse(got["read_only_rootfs"] or got["no_new_privileges"] or got["no_capabilities"] or got["non_root"])

    def test_mounted_source_bound_to_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d, "app")
            Path(root, "pipelines/x").mkdir(parents=True)
            Path(root, "contracts").mkdir()
            Path(root, "pipelines/x/job.py").write_text("RUN = 1\n")
            Path(root, "contracts/registry.json").write_text("{}")
            manifest = Path(d, "manifest.json")
            write = lambda **kw: manifest.write_text(__import__("json").dumps({"scheme": rc.SOURCE_SCHEME, "commit": "abc",
                                                                             "clean": True, "files": rc.source_files(root), **kw}))
            write()
            self.assertEqual(rc.verify_source(manifest, root)["commit"], "abc")
            Path(root, "pipelines/x/job.py").write_text("RUN = 2\n")             # modified mounted file
            with self.assertRaisesRegex(rc.ClearanceError, "differs"):
                rc.verify_source(manifest, root)
            Path(root, "pipelines/x/job.py").write_text("RUN = 1\n")
            Path(root, "pipelines/x/extra.py").write_text("EVIL = 1\n")         # extra file
            with self.assertRaisesRegex(rc.ClearanceError, "differs"):
                rc.verify_source(manifest, root)
            os.remove(Path(root, "pipelines/x/extra.py"))
            os.remove(Path(root, "contracts/registry.json"))                     # missing file
            with self.assertRaisesRegex(rc.ClearanceError, "differs"):
                rc.verify_source(manifest, root)
            Path(root, "contracts/registry.json").write_text("{}")
            write(clean=False)                                                    # not a clean commit
            with self.assertRaises(rc.ClearanceError):
                rc.verify_source(manifest, root)
            with self.assertRaises(rc.ClearanceError):                           # absent manifest
                rc.verify_source(Path(d, "none.json"), root)

    def test_other_runtime_blocked(self):
        self.refused(RECORD, {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": "b" * 64})

    def test_revoked_blocked(self):
        for change in ({"status": "REVOKED"}, {"revoked": True}, {"status": "PENDING"}):
            self.refused({**RECORD, **change})

    def test_weaker_policy_blocked(self):
        for policy in ({"max_critical": 0, "max_high": 1, "suppressions_allowed": False},
                       {"max_critical": 0, "max_high": 0, "suppressions_allowed": True}, {}):
            self.refused({**RECORD, "policy": policy})

    def test_high_finding_on_runtime_blocked(self):
        record = copy.deepcopy(RECORD)
        record["runtimes"][0]["scan"]["high"] = 1
        self.refused(record)
        record["runtimes"][0]["scan"].update(high=0, suppressions=1)
        self.refused(record)

    def test_tag_instead_of_image_id_blocked(self):
        record = copy.deepcopy(RECORD)
        record["runtimes"][0]["image_id"] = "stokora-spark:rd2-sec01-d2"
        self.refused(record)

    def test_missing_binding_fields_blocked(self):
        for field in ("approved_by", "approval_date", "source_commit"):
            self.refused({k: v for k, v in RECORD.items() if k != field})
        self.refused({**RECORD, "issue": "OTHER"})

    def test_environment_variables_cannot_clear(self):
        with mock.patch.dict(os.environ, {"STOKORA_REAL_DATA_CLEARED": "1", "RD2_SEC_01": "APPROVED"}), \
             mock.patch.object(rc, "RECORD_PATH", Path("/nonexistent/runtime_clearance.json")):
            with self.assertRaises(rc.ClearanceError):
                rc.require_clearance(Path("/nonexistent/runtime_clearance.json"))

    def test_gate_closed_outside_approved_runtime(self):
        # Host / any non-approved runtime: the adapter gate raises SECURITY_BLOCKED.
        unapproved = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": "0" * 64}
        with mock.patch.object(rc, "_measured", return_value=unapproved), self.assertRaises(frn.SourceError) as ctx:
            frn.require_real_data_runtime_clearance()
        self.assertEqual(ctx.exception.code, "SECURITY_BLOCKED")

    def test_fingerprint_detects_modified_jar(self):
        with tempfile.TemporaryDirectory() as d:
            jars = Path(d, "opt/spark/jars")
            jars.mkdir(parents=True)
            (jars / "a.jar").write_bytes(b"one")
            before = rc.measure_runtime(d)
            again = rc.measure_runtime(d)
            (jars / "a.jar").write_bytes(b"two")
            after = rc.measure_runtime(d)
            (jars / "a.jar").write_bytes(b"one")
            (jars / "extra.jar").write_bytes(b"x")
            added = rc.measure_runtime(d)
        self.assertEqual(before, again)
        self.assertNotEqual(before["fingerprint"], after["fingerprint"])
        self.assertNotEqual(before["fingerprint"], added["fingerprint"])

    def test_fingerprint_detects_python_jvm_and_symlink_changes(self):
        """v2 regression: v1 hashed only dist-info RECORD metadata, so an edited .py with an unchanged RECORD (and
        any JVM or stdlib change) kept the approved fingerprint (found on 2026-12-11)."""
        import os
        with tempfile.TemporaryDirectory() as d:
            Path(d, "opt/spark/jars").mkdir(parents=True)
            Path(d, "opt/spark/jars/a.jar").write_bytes(b"jar")
            pkg = Path(d, "opt/mlflow/mlflow")
            pkg.mkdir(parents=True)
            Path(d, "opt/mlflow/mlflow-1.dist-info").mkdir()
            Path(d, "opt/mlflow/mlflow-1.dist-info/RECORD").write_text("mlflow/__init__.py,sha256=x,1\n")
            (pkg / "__init__.py").write_text("SAFE = True\n")
            jvm = Path(d, "usr/lib/jvm/java-21/lib")
            jvm.mkdir(parents=True)
            (jvm / "modules").write_bytes(b"jvm")
            std = Path(d, "usr/lib64/python3.12")
            std.mkdir(parents=True)
            (std / "json.py").write_text("x = 1\n")
            base = rc.measure_runtime(d)
            (pkg / "__init__.py").write_text("SAFE = False\n")  # RECORD untouched
            edited_py = rc.measure_runtime(d)
            (pkg / "__init__.py").write_text("SAFE = True\n")
            (jvm / "modules").write_bytes(b"jvm2")
            edited_jvm = rc.measure_runtime(d)
            (jvm / "modules").write_bytes(b"jvm")
            (std / "json.py").write_text("x = 2\n")
            edited_std = rc.measure_runtime(d)
            (std / "json.py").write_text("x = 1\n")
            self.assertEqual(rc.measure_runtime(d), base)
            if hasattr(os, "symlink"):
                try:
                    os.symlink("a.jar", Path(d, "opt/spark/jars/link.jar"))
                    linked = rc.measure_runtime(d)
                    os.remove(Path(d, "opt/spark/jars/link.jar"))
                    os.symlink("elsewhere.jar", Path(d, "opt/spark/jars/link.jar"))
                    relinked = rc.measure_runtime(d)
                    self.assertNotEqual(linked["fingerprint"], relinked["fingerprint"])
                except (OSError, NotImplementedError):
                    pass  # symlink creation not permitted on this host
        for changed in (edited_py, edited_jvm, edited_std):
            self.assertNotEqual(base["fingerprint"], changed["fingerprint"])
        self.assertEqual(base["scheme"], "stokora-runtime-fingerprint-v2")

    def test_unreadable_runtime_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "opt/spark/jars").mkdir(parents=True)
            Path(d, "opt/spark/jars/a.jar").write_bytes(b"jar")
            with mock.patch.object(rc, "_sha256", side_effect=PermissionError("denied")):
                with self.assertRaises(rc.ClearanceError):
                    rc.measure_runtime(d)

    def test_no_jvm_runtime_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(rc.ClearanceError):
                rc.measure_runtime(d)


if __name__ == "__main__":
    unittest.main()
