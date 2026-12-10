"""Pure-Python tests of the Delta log audit (no Spark). Synthetic logs."""
import json
import tempfile
import unittest
from pathlib import Path

from pipelines.storage.delta_history import HistoricalReadRefused, audit_history


def make_table(root, commits, files=()):
    log = root / "_delta_log"
    log.mkdir(parents=True)
    for v, actions in enumerate(commits):
        (log / f"{v:020d}.json").write_text("\n".join(json.dumps(a) for a in actions) + "\n", encoding="utf-8")
    for f in files:
        (root / f).write_bytes(b"PAR1")


META = {"metaData": {"id": "t", "configuration": {"delta.appendOnly": "true"}}}
WRITE = {"commitInfo": {"operation": "WRITE"}}


class AuditTests(unittest.TestCase):
    def code(self, commits, files, version):
        with tempfile.TemporaryDirectory() as d:
            make_table(Path(d), commits, files)
            try:
                return audit_history(d, version)
            except HistoricalReadRefused as error:
                return error.code

    def test_eligible(self):
        out = self.code([[META, WRITE, {"add": {"path": "a.parquet"}}], [WRITE, {"add": {"path": "b.parquet"}}]],
                        ["a.parquet", "b.parquet"], 0)
        self.assertEqual(out["data_files_checked"], 1)
        self.assertEqual(out["latest_version"], 1)

    def test_remove_action_on_append_only_metadata(self):
        self.assertEqual(self.code([[META, {"add": {"path": "a.parquet"}}], [{"remove": {"path": "a.parquet"}}]],
                                   ["a.parquet"], 0), "REMOVE_ACTION")

    def test_vacuum_operation(self):
        self.assertEqual(self.code([[META, {"add": {"path": "a.parquet"}}], [{"commitInfo": {"operation": "VACUUM END"}}]],
                                   ["a.parquet"], 0), "MUTATING_OPERATION")

    def test_append_only_turned_off_later(self):
        off = {"metaData": {"id": "t", "configuration": {"delta.appendOnly": "false"}}}
        self.assertEqual(self.code([[META, {"add": {"path": "a.parquet"}}], [off]], ["a.parquet"], 0), "NOT_APPEND_ONLY")

    def test_missing_file(self):
        self.assertEqual(self.code([[META, {"add": {"path": "a.parquet"}}]], [], 0), "MISSING_DATA_FILE")

    def test_url_encoded_partition_path(self):
        with tempfile.TemporaryDirectory() as d:
            make_table(Path(d), [[META, {"add": {"path": "p%3D1/a.parquet"}}]])
            (Path(d) / "p=1").mkdir()
            (Path(d) / "p=1" / "a.parquet").write_bytes(b"PAR1")
            self.assertEqual(audit_history(d, 0)["data_files_checked"], 1)

    def test_gap_in_history(self):
        with tempfile.TemporaryDirectory() as d:
            make_table(Path(d), [[META], [WRITE], [WRITE]])
            (Path(d) / "_delta_log" / f"{1:020d}.json").unlink()
            with self.assertRaises(HistoricalReadRefused) as ctx:
                audit_history(d, 0)
            self.assertEqual(ctx.exception.code, "INCOMPLETE_HISTORY")


if __name__ == "__main__":
    unittest.main()
