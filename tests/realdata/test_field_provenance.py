import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipelines.adapters.freshretailnet import SOURCE_COLUMNS
from pipelines.generators.business_dataset import generate_dataset
from pipelines.realdata.field_provenance import business_field_provenance


class FieldProvenanceTest(unittest.TestCase):
    def test_simulator_csv_headers_are_fully_classified(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate_dataset("ci_small", root)
            source_tables = business_field_provenance("synthetic_demo")["source_tables"]
            self.assertEqual(set(source_tables), {file.stem for file in root.glob("*.csv")}
                             - {"sim_demand_ground_truth"})
            for table, fields in source_tables.items():
                with (root / f"{table}.csv").open(newline="", encoding="utf-8") as stream:
                    self.assertEqual(set(next(csv.reader(stream))), set(fields), table)
                self.assertTrue(all(info["source_fields"] == [name] and info["origin"] == "simulated"
                                    for name, info in fields.items()))

    def test_freshretail_source_fields_and_unavailable_operational_inputs(self):
        catalogue = business_field_provenance("freshretailnet_lt")
        fields = catalogue["source_tables"]["FreshRetailNet-LT"]
        self.assertEqual(set(fields), set(SOURCE_COLUMNS))
        self.assertEqual(fields["sale_amount"]["unit"], "normalized_sales_index")
        self.assertEqual(catalogue["derived_fields"]["sales_normalized"]["source_fields"], ["sale_amount"])
        for name in ("reserved_units", "unit_acquisition_cost", "physical_inventory", "lead_time_days"):
            self.assertIn(name, catalogue["unavailable_fields"])
            self.assertNotIn(name, fields)
