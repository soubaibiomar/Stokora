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
                  "scan": {"critical": 0, "high": 0, "medium": 5, "suppressions": 0, "date": "2026-12-10", "db": "x"}}],
}
MEASURED = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": FP}


class DecisionTests(unittest.TestCase):
    def refused(self, record, measured=MEASURED):
        with self.assertRaises(rc.ClearanceError):
            rc.evaluate(record, measured)

    def test_exact_runtime_cleared(self):
        self.assertEqual(rc.evaluate(RECORD, MEASURED)["role"], "spark")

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

    def test_no_jvm_runtime_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(rc.ClearanceError):
                rc.measure_runtime(d)


if __name__ == "__main__":
    unittest.main()
