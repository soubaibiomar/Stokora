"""Run the synthetic Bronze, Great Expectations, Silver and Gold publication path."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from tempfile import gettempdir

from airflow.sdk import dag, task


def workspace() -> Path:
    root = Path(os.environ["STOKORA_AIRFLOW_SYNTHETIC_WORKSPACE"]).resolve()
    if not root.is_relative_to(Path(gettempdir()).resolve()) or root == Path(gettempdir()).resolve():
        raise ValueError("an isolated temporary workspace is required")
    root.mkdir(parents=True, exist_ok=True)
    return root


@dag(
    dag_id="stokora_synthetic_publication",
    schedule=None,
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(seconds=10), "execution_timeout": timedelta(minutes=6)},
    tags=["stokora", "synthetic"],
)
def synthetic_publication():
    @task
    def ingest() -> str:
        from pipelines.batch.import_business_sim import ingest_business_sim
        from pipelines.generators.business_dataset import generate_dataset
        from pipelines.storage.bronze import spark_session

        root = workspace()
        generate_dataset("ci_small", root / "source")
        spark = spark_session()
        try:
            return ingest_business_sim(spark, root / "source", root / "bronze")["dataset"]
        finally:
            spark.stop()

    @task
    def quality(dataset: str) -> str:
        import great_expectations as gx
        import pandas as pd
        from pyspark.sql import functions as F

        from pipelines.batch.import_business_sim import OBSERVABLE_TABLES
        from pipelines.storage.bronze import spark_session

        spark = spark_session()
        try:
            registry = (spark.read.format("delta").load(str(workspace() / "bronze" / "sim_bronze_registry"))
                        .where(F.col("dataset") == dataset))
            summary = registry.agg(F.count("*").alias("input_records"),
                                   F.countDistinct("table_name").alias("input_tables"),
                                   F.min("accepted_rows").alias("smallest_accepted_table"),
                                   F.sum("quarantined_rows").alias("quarantined_rows")).first().asDict()
        finally:
            spark.stop()
        context = gx.get_context(mode="ephemeral")
        batch = (context.data_sources.add_pandas("synthetic_bronze").add_dataframe_asset("registry_summary")
                 .add_batch_definition_whole_dataframe("current").get_batch(
                     batch_parameters={"dataframe": pd.DataFrame([summary])}))
        required = len(OBSERVABLE_TABLES)
        for name, minimum, maximum in (
            ("input_records", required, required),
            ("input_tables", required, required),
            ("smallest_accepted_table", 1, None),
            ("quarantined_rows", 0, 0),
        ):
            expectation = gx.expectations.ExpectColumnValuesToBeBetween(
                column=name, min_value=minimum, max_value=maximum, mostly=1)
            if summary[name] is None or not batch.validate(expectation, result_format="BOOLEAN_ONLY").success:
                raise ValueError(f"synthetic Bronze quality gate: {name}={summary[name]}")
        print(f"Great Expectations validated Bronze registry totals: {summary}")
        return dataset

    @task
    def publish(dataset: str) -> dict:
        from pipelines.gold.business_marts import publish_business_marts
        from pipelines.realdata.table_catalogue import build_catalogue
        from pipelines.storage.bronze import spark_session

        root = workspace()
        spark = spark_session()
        try:
            result = publish_business_marts(spark, root / "bronze", root / "gold", dataset)
            catalogue = build_catalogue(spark, root / "bronze", root / "gold", dataset)
            if catalogue["snapshot_id"] != result["snapshot_id"]:
                raise ValueError("Gold publication and catalogue disagree")
            return {"snapshot_id": result["snapshot_id"], "written": result["written"],
                    "tables": len(catalogue["tables"])}
        finally:
            spark.stop()

    publish(quality(ingest()))


synthetic_publication()
