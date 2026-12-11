"""The final evaluation cannot touch the locked split without an owner authorization bound to the package digest."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from pipelines.ml import frn_final_evaluation as fe


def package(tmp: Path, **changes) -> str:
    p = {"package_version": 1, "frozen_forecasts_sha256": "x" * 64, **changes}
    digest = hashlib.sha256(json.dumps(p, sort_keys=True, default=str).encode()).hexdigest()
    (tmp / "_final_evaluation_package.json").write_text(json.dumps({**p, "package_sha256": digest}))
    return digest


class FinalEvaluationLockTests(unittest.TestCase):
    def test_committed_record_is_pending(self):
        auth = json.loads(fe.AUTH.read_text(encoding="utf-8"))
        self.assertEqual(auth["status"], "PENDING_OWNER_AUTHORIZATION")
        with self.assertRaises(PermissionError):
            fe.authorization("0" * 64)

    def test_execute_refuses_before_any_locked_access(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            package(tmp)
            with mock.patch.object(fe, "spark_session", side_effect=AssertionError("locked split touched")), \
                 mock.patch.object(fe.frn, "require_real_data_runtime_clearance", side_effect=AssertionError("went past authorization")):
                with self.assertRaises(PermissionError):
                    fe.execute(tmp, Path("/nonexistent"))

    def test_authorization_bound_to_exact_package(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            digest = package(tmp)
            rec = tmp / "auth.json"
            rec.write_text(json.dumps({"status": "AUTHORIZED", "authorized_by": "owner", "authorization_date": "2026-12-12",
                                       "reference": "test", "package_sha256": "f" * 64}))
            with mock.patch.object(fe, "AUTH", rec):
                with self.assertRaisesRegex(PermissionError, "another package"):
                    fe.authorization(digest)
                rec.write_text(json.dumps({"status": "AUTHORIZED", "authorized_by": "owner", "authorization_date": "2026-12-12",
                                           "reference": "test", "package_sha256": digest}))
                self.assertEqual(fe.authorization(digest)["authorized_by"], "owner")
            # a modified package manifest is refused even with a matching authorization
            m = json.loads((tmp / "_final_evaluation_package.json").read_text())
            m["frozen_forecasts_sha256"] = "y" * 64
            (tmp / "_final_evaluation_package.json").write_text(json.dumps(m))
            with mock.patch.object(fe, "spark_session", side_effect=AssertionError("locked split touched")):
                with self.assertRaisesRegex(PermissionError, "modified"):
                    fe.execute(tmp, Path("/nonexistent"))


if __name__ == "__main__":
    unittest.main()
