"""Offline unit tests for D01 reporting projection (decisions_summary_d01)."""

from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from pipelines.reporting.project_to_postgres import (
    _decision_db_from_env,
    _write_reporting_transaction,
    fetch_decision_rows,
    map_decision_row,
)


class _FakeCursor:
    def __init__(self, tables, select_rows=None):
        self.tables = tables
        self.select_rows = select_rows or []
        self.executed = []
        self._last_count = 0

    def execute(self, sql, params=None):
        norm = " ".join(sql.split())
        self.executed.append((norm, params))
        if norm.startswith("DELETE FROM reporting."):
            tbl = norm.split("DELETE FROM reporting.", 1)[1]
            self.tables[tbl] = []
        elif norm.startswith("INSERT INTO reporting.decisions_summary_d01"):
            self.tables.setdefault("decisions_summary_d01", []).append(params)
        elif norm.startswith("INSERT INTO reporting.reporting_snapshot_manifest"):
            self.tables.setdefault("reporting_snapshot_manifest", []).append(params)
        elif norm.startswith("SELECT COUNT(*) FROM reporting."):
            tbl = norm.split("SELECT COUNT(*) FROM reporting.", 1)[1]
            self._last_count = len(self.tables.get(tbl, []))

    def fetchall(self):
        return list(self.select_rows)

    def fetchone(self):
        return (self._last_count,)

    def close(self):
        pass


class _FakeConn:
    def __init__(self, tables, select_rows=None):
        self.tables = tables
        self.snapshot = {k: list(v) for k, v in tables.items()}
        self.select_rows = select_rows
        self.autocommit = True
        self.committed = False
        self.rolled_back = False
        self.closed = False
        self.cursor_obj = _FakeCursor(tables, select_rows)

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True
        self.tables.clear()
        self.tables.update(self.snapshot)

    def close(self):
        self.closed = True


class DecisionsProjectionTest(unittest.TestCase):
    def setUp(self):
        self.ts = datetime(2026, 12, 12, 10, 30, tzinfo=timezone.utc)
        self.raw_row = (
            "dec-001", "scen-001", "SIM_A", "SIM_SITE_1",
            "simulator:sim-spec-v1-seasonal_ml-42", "fc-snap-01",
            "approved", "OPTIMAL", 250050, 123405, 42, 3, self.ts,
        )

    def test_map_decision_row_converts_centimes_to_mad(self):
        mapped = map_decision_row(self.raw_row)
        self.assertEqual(mapped[0], "dec-001")
        self.assertEqual(mapped[6], "approved")
        self.assertEqual(mapped[7], "OPTIMAL")
        self.assertEqual(mapped[8], "2500.50")
        self.assertEqual(mapped[9], "1234.05")
        self.assertEqual(mapped[10], 42)
        self.assertEqual(mapped[11], 3)
        self.assertEqual(mapped[12], self.ts)

    def test_fetch_decision_rows_reads_and_maps(self):
        conn = _FakeConn({}, select_rows=[self.raw_row])
        rows = fetch_decision_rows(
            pg_host="h", pg_port=5432, pg_db="db", pg_user="u", pg_password="p",
            connect_fn=lambda **_kw: conn,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][8], "2500.50")
        self.assertTrue(conn.closed)

    def test_write_transaction_projects_and_reconciles_d01(self):
        tables = {"decisions_summary_d01": [("old-row",)]}
        conn = _FakeConn(tables)
        d01_rows = [map_decision_row(self.raw_row)]
        res = _write_reporting_transaction(
            connect_fn=lambda **_kw: conn,
            pg_host="h", pg_port=5432, pg_db="db", pg_user="u", pg_password="p",
            dataset_id="sim", b_snap="bs-1", f_snap="fs-1",
            a01_rows=[], a02_rows=[], p01_rows=[], p02_rows=[],
            d01_rows=d01_rows, include_d01=True,
        )
        self.assertTrue(conn.committed)
        self.assertFalse(conn.rolled_back)
        self.assertTrue(res["decisions_projected"])
        self.assertTrue(res["all_match"])
        self.assertEqual(res["reconciled"]["decisions_summary_d01"], {"source": 1, "target": 1, "match": True})
        self.assertEqual(len(tables["decisions_summary_d01"]), 1)

    def test_write_transaction_rolls_back_on_failure(self):
        tables = {"decisions_summary_d01": [("prev-row",)]}
        conn = _FakeConn(tables)
        with self.assertRaises(RuntimeError):
            _write_reporting_transaction(
                connect_fn=lambda **_kw: conn,
                pg_host="h", pg_port=5432, pg_db="db", pg_user="u", pg_password="p",
                dataset_id="sim", b_snap="bs-1", f_snap="fs-1",
                a01_rows=[], a02_rows=[], p01_rows=[], p02_rows=[],
                d01_rows=[map_decision_row(self.raw_row)], include_d01=True,
                fail_before_commit=True,
            )
        self.assertFalse(conn.committed)
        self.assertTrue(conn.rolled_back)
        self.assertEqual(tables["decisions_summary_d01"], [("prev-row",)])

    def test_decision_db_from_env_optional(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(_decision_db_from_env())
        with patch.dict(os.environ, {"STOKORA_DECISION_DB_PASSWORD": "test-only-placeholder"}, clear=True):
            cfg = _decision_db_from_env()
            self.assertEqual(cfg["db"], "stokora_step09")
            self.assertEqual(cfg["port"], 5432)


if __name__ == "__main__":
    unittest.main()
