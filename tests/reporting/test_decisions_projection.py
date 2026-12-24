"""Offline unit tests for D01 reporting projection (decisions_summary_d01)."""

from datetime import datetime, timezone
from decimal import Decimal
import os
import unittest
from unittest.mock import patch

from pipelines.reporting.project_to_postgres import (
    CurrencyProjectionError,
    DecisionProjectionError,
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
        self._last = (0,)
        self.drift = Decimal(0)  # simulates an amount altered between the INSERT and the reconciliation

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
            self._last = (len(self.tables.get(tbl, [])),)
        elif norm.endswith("FROM reporting.decisions_summary_d01"):
            rows = self.tables.get("decisions_summary_d01", [])
            money = lambda i: sum((Decimal(r[i]) for r in rows), Decimal(0)) * 100
            self._last = (len(rows), money(8), money(9) + self.drift, sum(r[10] for r in rows), sum(r[11] for r in rows))
        elif norm.endswith("FROM step09.decisions"):
            rows = self.select_rows
            final = lambda r, i, j: r[j] if r[i] is None else r[i]
            self._last = (len(rows), sum(r[8] for r in rows), sum(final(r, 13, 9) for r in rows),
                          sum(final(r, 14, 10) for r in rows), sum(r[11] for r in rows))

    def fetchall(self):
        return list(self.select_rows)

    def fetchone(self):
        return self._last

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
            "approved", "OPTIMAL", 250050, 123405, 42, 3, self.ts, None, None, ["MAD"],
        )
        # recommended 4,300.00 MAD / 215 units, modified by the approver to 24,100.00 MAD / 1,205 units
        self.modified_row = (
            "dec-002", "scen-002", "SIM_A", "SIM_SITE_1",
            "simulator:sim-spec-v1-seasonal_ml-42", "fc-snap-01",
            "modified", "OPTIMAL", 5000000, 430000, 215, 0, self.ts, 2410000, 1205, ["MAD"],
        )

    def project(self, raw_rows, tables=None, drift=0):
        """Real fetch then real write, both on fake connections."""
        rows, totals = self.fetch(_FakeConn({}, select_rows=raw_rows))
        tables = {} if tables is None else tables
        conn = _FakeConn(tables)
        conn.cursor_obj.drift = Decimal(drift)
        res = _write_reporting_transaction(
            connect_fn=lambda **_kw: conn,
            pg_host="h", pg_port=5432, pg_db="db", pg_user="u", pg_password="p",
            dataset_id="sim", b_snap="bs-1", f_snap="fs-1",
            a01_rows=[], a02_rows=[], p01_rows=[], p02_rows=[],
            d01_rows=rows, d01_totals=totals, include_d01=True,
        )
        return res, conn, tables

    @staticmethod
    def fetch(conn):
        return fetch_decision_rows(
            pg_host="h", pg_port=5432, pg_db="db", pg_user="u", pg_password="p", connect_fn=lambda **_kw: conn,
        )

    def test_modified_decision_projects_final_values(self):
        res, _conn, tables = self.project([self.raw_row, self.modified_row])
        unmodified, modified = tables["decisions_summary_d01"]
        self.assertEqual((unmodified[9], unmodified[10]), ("1234.05", 42))
        self.assertEqual((modified[6], modified[9], modified[10]), ("modified", "24100.00", 1205))
        d01 = res["reconciled"]["decisions_summary_d01"]
        self.assertEqual(d01["source_totals"]["expenditure_minor"], 123405 + 2410000)
        self.assertEqual(d01["source_totals"]["units"], 42 + 1205)
        self.assertEqual(d01["source_totals"], d01["target_totals"])
        self.assertTrue(res["all_match"] and res["committed"])

    def test_rejected_decision_projects_zero_not_the_recommendation(self):
        row = self.raw_row[:6] + ("rejected",) + self.raw_row[7:13] + (0, 0, ["MAD"])
        self.assertEqual(map_decision_row(row)[9:11], ("0.00", 0))

    def test_modified_decision_without_final_values_fails_closed(self):
        row = self.modified_row[:13] + (None, None, ["MAD"])
        with self.assertRaisesRegex(DecisionProjectionError, "missing_final_values: decision dec-002"):
            map_decision_row(row)

    def test_sum_mismatch_with_equal_row_counts_is_rolled_back(self):
        res, conn, tables = self.project([self.modified_row], {"decisions_summary_d01": [("prev-row",)]}, drift=1)
        d01 = res["reconciled"]["decisions_summary_d01"]
        self.assertEqual((d01["source"], d01["target"]), (1, 1))
        self.assertFalse(d01["match"] or res["all_match"] or res["committed"])
        self.assertTrue(conn.rolled_back and not conn.committed)
        self.assertEqual(tables["decisions_summary_d01"], [("prev-row",)])

    def test_fractional_centime_total_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "Non-integral expenditure_minor"):
            self.project([self.modified_row], drift="0.5")

    def test_large_amounts_stay_exact(self):
        row = self.modified_row[:8] + (99999999999999, 1, 1, 0, self.ts, 99999999999999, 1, ["MAD"])
        res, _conn, tables = self.project([row])
        self.assertEqual(tables["decisions_summary_d01"][0][9], "999999999999.99")
        self.assertTrue(res["all_match"])

    def test_non_mad_decision_never_reaches_the_mad_columns(self):
        for currencies in (["EUR"], ["EUR", "MAD"], [None], [], ["mad"]):
            with self.subTest(currencies=currencies):
                tables = {"decisions_summary_d01": [("prev-row",)]}
                with self.assertRaisesRegex(CurrencyProjectionError, "unsupported_currency: decision dec-002"):
                    self.project([self.raw_row, self.modified_row[:15] + (currencies,)], tables)
                self.assertEqual(tables["decisions_summary_d01"], [("prev-row",)])

    def test_projection_without_source_totals_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Source decision totals"):
            _write_reporting_transaction(
                connect_fn=lambda **_kw: self.fail("no connection expected"),
                pg_host="h", pg_port=5432, pg_db="db", pg_user="u", pg_password="p",
                dataset_id="sim", b_snap="b", f_snap="f", a01_rows=[], a02_rows=[], p01_rows=[], p02_rows=[],
                d01_rows=[], include_d01=True,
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
        rows, totals = self.fetch(conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][8], "2500.50")
        self.assertEqual(totals, {"rows": 1, "budget_minor": 250050, "expenditure_minor": 123405, "units": 42, "uncovered_units": 3})
        self.assertIn("REPEATABLE READ READ ONLY", conn.cursor_obj.executed[0][0])
        self.assertTrue(conn.closed)

    def test_write_transaction_projects_and_reconciles_d01(self):
        tables = {"decisions_summary_d01": [("old-row",)]}
        res, conn, _tables = self.project([self.raw_row], tables)
        self.assertTrue(conn.committed)
        self.assertFalse(conn.rolled_back)
        self.assertTrue(res["decisions_projected"])
        self.assertTrue(res["all_match"])
        d01 = res["reconciled"]["decisions_summary_d01"]
        self.assertEqual((d01["source"], d01["target"], d01["match"]), (1, 1, True))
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
                d01_rows=[map_decision_row(self.raw_row)], d01_totals={}, include_d01=True,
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
