"""Deterministic workload allocation (pure function; module imports pyspark, so run in the Spark image)."""
import tempfile
import unittest
from pathlib import Path

from pipelines.batch.frn_real import allocate, delta_version


class AllocationTests(unittest.TestCase):
    def test_exact_total_and_bounds(self):
        sizes = {"a": 7259, "b": 5675, "c": 5560, "d": 2558, "e": 1887, "f": 3, "g": 1}
        for n in (1, 7, 50, 500, 1000, 22943):
            alloc = allocate(sizes, n)
            self.assertEqual(sum(alloc.values()), min(n, sum(sizes.values())))
            self.assertTrue(all(0 <= alloc[s] <= sizes[s] for s in sizes))

    def test_every_stratum_represented_when_possible(self):
        sizes = {f"s{i}": (1 if i < 10 else 1000) for i in range(40)}
        alloc = allocate(sizes, 500)
        self.assertTrue(all(v >= 1 for v in alloc.values()))
        self.assertEqual(sum(alloc.values()), 500)

    def test_proportional_and_deterministic(self):
        sizes = {"big": 9000, "small": 1000}
        self.assertEqual(allocate(sizes, 100), {"big": 90, "small": 10})
        self.assertEqual(allocate(sizes, 100), allocate(dict(reversed(list(sizes.items()))), 100))

    def test_full_population(self):
        sizes = {"x": 3, "y": 4}
        self.assertEqual(allocate(sizes, 100), sizes)


if __name__ == "__main__":
    unittest.main()


class InterruptedFirstWriteTests(unittest.TestCase):
    """A Bronze write killed before its first commit leaves _delta_log/ with no version file (observed on real data)."""

    def test_missing_or_uncommitted_log_is_no_table(self):
        with tempfile.TemporaryDirectory() as d:
            table = Path(d) / "bronze_frn"
            self.assertIsNone(delta_version(None, table))
            (table / "_delta_log" / "_staged_commits").mkdir(parents=True)
            (table / "part-00000.snappy.parquet").write_bytes(b"orphan")
            self.assertIsNone(delta_version(None, table))
