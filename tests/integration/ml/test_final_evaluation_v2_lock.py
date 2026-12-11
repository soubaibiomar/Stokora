"""The v2 final evaluation cannot touch the locked split without an owner authorization bound to the package digest,
the exact code and runtime, and it is never repeated once completed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from pipelines.ml import frn_final_evaluation_v2 as fe


def package(tmp: Path, **changes) -> str:
    p = {"package_version": 2, "frozen_forecasts_sha256": "x" * 64, "code_sha256": fe.code_digests(),
         "runtime": {"image_id": "sha256:" + "a" * 64, "fingerprint": "b" * 64}, **changes}
    digest = fe._digest(p)
    (tmp / fe.PACKAGE).write_text(json.dumps({**p, "package_sha256": digest}))
    return digest


def authorize(rec: Path, digest: str):
    rec.write_text(json.dumps({"status": "AUTHORIZED", "authorized_by": "owner", "authorization_date": "2026-12-11",
                               "reference": "test", "package_sha256": digest}))




class FinalEvaluationV2LockTests(unittest.TestCase):
    def guard(self):
        return mock.patch.multiple(fe, spark_session=mock.Mock(side_effect=AssertionError("locked split touched")),
                                   _file_sha_streaming=mock.Mock(side_effect=AssertionError("locked file read")))

    AUTHORIZED_V2 = "f0a9ab89368fb0b8adce20f72fa0ffa100d2e541fa0b88733a03691cde6151cf"

    def test_committed_record_is_bound_to_the_reviewed_v2_package(self):
        # PENDING until the owner authorized the reviewed digest (2026-12-11); never bound to any other package.
        auth = json.loads(fe.AUTH.read_text(encoding="utf-8"))
        self.assertIn(auth["status"], ("PENDING_OWNER_AUTHORIZATION", "AUTHORIZED"))
        with self.assertRaises(PermissionError):
            fe.authorization("0" * 64)
        if auth["status"] == "AUTHORIZED":
            self.assertEqual(auth["package_sha256"], self.AUTHORIZED_V2)
            self.assertTrue(auth["authorized_by"] and auth["authorization_date"] and auth["reference"])
            self.assertEqual(fe.authorization(self.AUTHORIZED_V2)["package_sha256"], self.AUTHORIZED_V2)

    def test_v1_package_record_stays_pending(self):
        from pipelines.ml import frn_final_evaluation as v1
        self.assertEqual(json.loads(v1.AUTH.read_text(encoding="utf-8"))["status"], "PENDING_OWNER_AUTHORIZATION")

    def test_execute_refuses_before_any_locked_access_without_authorization(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); package(tmp)
            with self.guard(), mock.patch.object(fe.frn, "require_real_data_runtime_clearance", side_effect=AssertionError("past gate")):
                with self.assertRaises(PermissionError):
                    fe.execute(tmp, Path("/nonexistent"))

    def test_authorization_bound_to_exact_package_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); digest = package(tmp); rec = tmp / "auth.json"
            authorize(rec, "f" * 64)
            with mock.patch.object(fe, "AUTH", rec):
                with self.assertRaisesRegex(PermissionError, "another package"):
                    fe.authorization(digest)
                authorize(rec, digest)
                self.assertEqual(fe.authorization(digest)["authorized_by"], "owner")
                m = json.loads((tmp / fe.PACKAGE).read_text()); m["frozen_forecasts_sha256"] = "y" * 64
                (tmp / fe.PACKAGE).write_text(json.dumps(m))
                with self.guard(), self.assertRaisesRegex(PermissionError, "modified"):
                    fe.execute(tmp, Path("/nonexistent"))

    def test_code_digest_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); rec = tmp / "auth.json"
            codes = {**fe.code_digests(), "frn_forecast.py": "0" * 64}
            authorize(rec, package(tmp, code_sha256=codes))
            with mock.patch.object(fe, "AUTH", rec), self.guard(), self.assertRaisesRegex(PermissionError, "code differs"):
                fe.execute(tmp, Path("/nonexistent"))

    def test_runtime_mismatch_refused_before_locked_file(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); rec = tmp / "auth.json"; authorize(rec, package(tmp))
            with mock.patch.object(fe, "AUTH", rec), self.guard(), \
                 mock.patch.object(fe.frn, "require_real_data_runtime_clearance", return_value={"image_id": "sha256:other", "fingerprint": "b" * 64}):
                with self.assertRaisesRegex(PermissionError, "runtime differs"):
                    fe.execute(tmp, Path("/nonexistent"))

    def test_completed_result_is_final(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); rec = tmp / "auth.json"; authorize(rec, package(tmp))
            (tmp / fe.RESULT).write_text("{}")
            with mock.patch.object(fe, "AUTH", rec), self.guard(), self.assertRaisesRegex(PermissionError, "first valid evaluation is final"):
                fe.execute(tmp, Path("/nonexistent"), rerun_reason="anything")

    def test_rerun_after_attempt_requires_reason(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); rec = tmp / "auth.json"; authorize(rec, package(tmp))
            (tmp / fe.ATTEMPTS).write_text(json.dumps({"event": "started"}) + "\n" + json.dumps({"event": "failed"}) + "\n")
            with mock.patch.object(fe, "AUTH", rec), self.guard(), self.assertRaisesRegex(PermissionError, "rerun-reason"):
                fe.execute(tmp, Path("/nonexistent"))

    def test_prepare_never_regenerates(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); package(tmp)
            with mock.patch.object(fe.frn, "require_real_data_runtime_clearance", side_effect=AssertionError("ran")):
                with self.assertRaises(FileExistsError):
                    fe.prepare(tmp)


if __name__ == "__main__":
    unittest.main()
