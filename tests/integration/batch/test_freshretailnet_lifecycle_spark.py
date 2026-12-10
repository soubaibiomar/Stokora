"""Spark lifecycle / hierarchy semantics vs the pure-Python oracle (synthetic, is_simulated).

Run inside the Spark image with --network none:
  python -m unittest tests.integration.batch.test_freshretailnet_lifecycle_spark
The fixture is built in the test (no real data): five series, one per lifecycle class, and one level-3 category id
shared by two parent paths (same shape as FreshRetailNet-LT N3 161 under 37/13 and 59/23).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
import tempfile
import unittest

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as job
from pipelines.realdata.history import LIFECYCLES, SeriesHistory, grid_decomposition

START = dt.date(2025, 1, 1)
DAYS = 20
END = START + dt.timedelta(days=DAYS - 1)


def _days(first: int, last: int, skip=()) -> list[dt.date]:
    return [START + dt.timedelta(days=i - 1) for i in range(first, last + 1) if i not in skip]


# (store, product) -> observed days; product -> (management_group, first, second, third)
SERIES = {
    (1, 10): _days(1, 20),                     # complete
    (1, 11): _days(1, 20, skip=(5, 6, 12)),    # incomplete_full_span_with_gaps (runs 2 + 1)
    (2, 10): _days(8, 20),                     # newly_introduced
    (2, 12): _days(1, 15, skip=(9,)),          # discontinued_or_suspended
    (3, 13): _days(4, 17),                     # introduced_then_discontinued_or_suspended
}
HIERARCHY = {10: (1, 13, 37, 161), 11: (1, 13, 37, 161), 12: (1, 23, 59, 161), 13: (2, 5, 6, 7)}
EXPECTED_CLASS = {(1, 10): "complete", (1, 11): "incomplete_full_span_with_gaps", (2, 10): "newly_introduced",
                  (2, 12): "discontinued_or_suspended", (3, 13): "introduced_then_discontinued_or_suspended"}


def _sales(day: dt.date) -> float:
    return round(0.1 * day.day, 4)


def _stockout(day: dt.date) -> int:
    return 2 if day.day % 3 == 0 else 0


def silver_rows() -> list[dict]:
    rows = []
    for (store, product), days in SERIES.items():
        mg, c1, c2, c3 = HIERARCHY[product]
        for d in days:
            rows.append({"source_split": "train", "store_id": store, "product_id": product, "business_date": d,
                         "management_group_id": mg, "first_category_id": c1, "second_category_id": c2,
                         "third_category_id": c3, "sales_normalized": _sales(d), "stockout_hours_business": _stockout(d)})
    # one locked-evaluation row after the window: must never shift the window or enter any table
    rows.append({"source_split": "eval", "store_id": 1, "product_id": 10, "business_date": END + dt.timedelta(days=1),
                 "management_group_id": 1, "first_category_id": 13, "second_category_id": 37, "third_category_id": 161,
                 "sales_normalized": 99.0, "stockout_hours_business": 16})
    return rows


class LifecycleSparkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = job.spark_session("stokora-frn-lifecycle-check")
        cls.silver = cls.spark.createDataFrame(silver_rows())
        cls.oracle = {k: SeriesHistory.from_dates(v, START, END) for k, v in SERIES.items()}

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_window_ignores_eval(self):
        self.assertEqual(job.train_window(self.silver), (START, END))

    def test_lifecycle_per_series_matches_oracle(self):
        frame = job.series_lifecycle_frame(self.silver, START, END)
        got = {(r["store_id"], r["product_id"]): r for r in frame.collect()}  # 5 rows
        self.assertEqual(set(got), set(SERIES))
        for key, h in self.oracle.items():
            r = got[key]
            self.assertEqual(r["lifecycle"], h.lifecycle, key)
            self.assertEqual(r["lifecycle"], EXPECTED_CLASS[key], key)
            self.assertEqual(r["observed_days"], len(h.observed), key)
            self.assertEqual(r["internal_missing_days"], h.internal_missing_days, key)
            self.assertEqual(r["internal_gap_runs"], len(h.gap_runs()), key)
            self.assertEqual(r["longest_internal_gap_days"], max([n for _, n in h.gap_runs()], default=0), key)
            self.assertEqual(r["before_first_days"], (h.first - START).days, key)
            self.assertEqual(r["after_last_days"], (END - h.last).days, key)
        self.assertEqual(set(EXPECTED_CLASS.values()), set(LIFECYCLES))  # every class exercised

    def test_grid_decomposition_matches_oracle(self):
        frame = job.series_lifecycle_frame(self.silver, START, END)
        got = job.grid_decomposition_frame(frame, START, END)
        expected = grid_decomposition(self.oracle.values())
        for k, v in expected.items():
            self.assertEqual(got[k], v, k)
        self.assertEqual(got["missing"], got["internal_missing"] + got["before_first"] + got["after_last"])
        self.assertEqual(got["lifecycle_counts"], {c: 1 for c in LIFECYCLES})
        self.assertEqual(got["internal_gap_runs"], 3)

    def test_shared_level3_kept_apart(self):
        paths = {r["category_path_key"]: r for r in
                 job.hierarchy_dimension(self.silver.where("source_split = 'train'")).collect()}
        self.assertEqual(set(paths), {"1/13/37/161", "1/23/59/161", "2/5/6/7"})
        self.assertEqual(paths["1/13/37/161"]["products"], 2)
        self.assertEqual(paths["1/23/59/161"]["products"], 1)
        self.assertTrue(paths["1/13/37/161"]["shared_level3_id"] and paths["1/23/59/161"]["shared_level3_id"])
        self.assertEqual(paths["1/13/37/161"]["parent_paths"], 2)
        self.assertFalse(paths["2/5/6/7"]["shared_level3_id"])

    def test_category_path_stockout_no_double_counting(self):
        got = {r["category_path_key"]: r for r in job.category_path_stockout(self.silver).collect()}
        train = [r for r in silver_rows() if r["source_split"] == "train"]
        for key, row in got.items():
            sub = [r for r in train if "/".join(map(str, HIERARCHY[r["product_id"]])) == key]
            self.assertEqual(row["observed_days"], len(sub), key)
            self.assertEqual(row["products"], len({r["product_id"] for r in sub}), key)
            self.assertEqual(row["days_with_stockout"], sum(1 for r in sub if r["stockout_hours_business"] > 0), key)
            self.assertAlmostEqual(row["sales_normalized"], sum(r["sales_normalized"] for r in sub), places=6)
            self.assertEqual(row["sales_unit"], frn.SALES_UNIT)
        self.assertEqual(sum(r["observed_days"] for r in got.values()), len(train))  # eval row excluded
        self.assertNotIn(99.0, [r["sales_normalized"] for r in got.values()])

    def test_publish_lifecycle_reconciles(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = job.publish_lifecycle(self.spark, Path(tmp), self.silver)
        rec = out["category_path_reconciliation"]
        self.assertEqual(rec["silver_products"], rec["path_products"])
        self.assertEqual(rec["silver_observed_days"], rec["path_observed_days"])
        self.assertLess(rec["sales_abs_diff"], 1e-9)
        self.assertEqual(out["rows"], {"series_lifecycle": 5, "hierarchy_paths": 3, "category_path_stockout": 3})
        self.assertEqual(len(out["shared_level3_paths"]), 2)
        self.assertEqual(out["grid_decomposition"]["window"], [START.isoformat(), END.isoformat()])


if __name__ == "__main__":
    unittest.main()
