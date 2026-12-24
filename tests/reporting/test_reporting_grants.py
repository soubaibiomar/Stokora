"""D-22: the Superset roles can read only reporting tables protected by row-level security."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = (ROOT / "infra/compose/stokora.yml").read_text(encoding="utf-8")
SCHEMA = (ROOT / "infra/sql/step11_reporting.sql").read_text(encoding="utf-8")


class ReportingGrantTests(unittest.TestCase):
    def test_superset_grants_cover_exactly_the_rls_tables(self):
        protected = set(re.findall(r"ALTER TABLE reporting\.(\w+) ENABLE ROW LEVEL SECURITY", SCHEMA))
        loop = re.search(r"for t in ([\w ]+); do(.*?)\n\s+done", COMPOSE, re.S)
        self.assertEqual(set(loop.group(1).split()), protected)
        self.assertNotIn("reporting_snapshot_manifest", protected)
        grants = [line for line in COMPOSE.splitlines() if re.search(r"GRANT SELECT\b.* TO superset_", line)]
        self.assertEqual(len(grants), 1)
        self.assertIn("GRANT SELECT ON reporting.$$t TO superset_sim_a_ro, superset_sim_b_ro;", grants[0])
        self.assertIn(grants[0].strip(), loop.group(2))

    def test_reporting_writer_keeps_the_manifest(self):
        self.assertIn("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA reporting TO stokora_reporting_writer;", COMPOSE)


if __name__ == "__main__":
    unittest.main()
