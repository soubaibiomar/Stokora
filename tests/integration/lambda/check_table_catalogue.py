"""Verify catalogue output against tables published from the business KPI oracle."""

from pathlib import Path
from tempfile import TemporaryDirectory

from pipelines.batch.import_business_sim import ingest_business_sim
from pipelines.gold.business_marts import publish_business_marts
from pipelines.realdata.table_catalogue import build_catalogue
from pipelines.storage.bronze import spark_session
from test_business01_marts import _build_oracle_fixture


def main() -> None:
    spark = spark_session()
    try:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            dataset = _build_oracle_fixture(root / "source")
            ingest = ingest_business_sim(spark, root / "source", root / "bronze")
            assert ingest["quarantined_rows"] == 0
            publication = publish_business_marts(spark, root / "bronze", root / "gold", dataset)
            catalogue = build_catalogue(spark, root / "bronze", root / "gold", dataset)
            assert catalogue["snapshot_id"] == publication["snapshot_id"]
            table = catalogue["tables"]["inventory_daily_metrics"]
            assert table["published_rows"] == publication["mart_counts"]["inventory_daily_metrics"]
            assert catalogue["tables"]["sim_sales_daily"]["version"] == 0
            assert "tenant_id" in {field["name"] for field in table["schema"]["fields"]}
            try:
                build_catalogue(spark, root / "bronze", root / "gold", "freshretailnet_lt")
            except ValueError:
                pass
            else:
                raise AssertionError("synthetic catalogue accepted a real dataset identity")
            print(f"PASS {len(catalogue['tables'])} verified tables")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
