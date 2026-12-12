"""Publish synthetic Gold, then train and report a private demand forecast."""

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from tempfile import gettempdir
from time import perf_counter

from airflow.sdk import dag, get_current_context, task

FIXTURE_SPLITS = {
    "train": ("2024-03-01", "2024-03-17"),
    "validation": ("2024-03-24", "2024-04-03"),
    "test": ("2024-04-10", "2024-04-23"),
}


def workspace() -> Path:
    root = Path(os.environ["STOKORA_AIRFLOW_SYNTHETIC_WORKSPACE"]).resolve()
    if not root.is_relative_to(Path(gettempdir()).resolve()) or root == Path(gettempdir()).resolve():
        raise ValueError("an isolated temporary workspace is required")
    root.mkdir(parents=True, exist_ok=True)
    return root


def training_workspace() -> Path:
    run_id = get_current_context()["run_id"]
    return workspace() / "training" / hashlib.sha256(run_id.encode()).hexdigest()


def write_report(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, sort_keys=True, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def report_failure(_context) -> None:
    try:
        root = workspace()
    except (ValueError, KeyError):
        return
    write_report(root / "pipeline.json", {"success": 0})


@dag(
    dag_id="stokora_synthetic_publication",
    schedule=None,
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    on_failure_callback=report_failure,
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
            return {"dataset": dataset, "snapshot_id": result["snapshot_id"], "written": result["written"],
                    "tables": len(catalogue["tables"])}
        finally:
            spark.stop()

    @task
    def features(publication: dict) -> dict:
        from pyspark.sql import functions as F

        from pipelines.ml.step08.features import build_p01_feature_frame
        from pipelines.silver.business import build_silver_business, unpersist_silver
        from pipelines.storage.bronze import spark_session

        dataset = publication["dataset"]
        if not dataset.startswith("simulator:sim-spec-v1-"):
            raise ValueError("forecast fixture requires a synthetic dataset")
        destination = training_workspace() / "features"
        spark = spark_session()
        try:
            silver = build_silver_business(spark, workspace() / "bronze", dataset)
            try:
                frame = build_p01_feature_frame(silver, split_bounds=FIXTURE_SPLITS)
                (frame.where(F.col("split").isin(*FIXTURE_SPLITS) & F.col("feature_eligible")
                             & F.col("y_observed_units").isNotNull())
                 .write.mode("overwrite").parquet(str(destination)))
            finally:
                unpersist_silver(silver)
            splits = {row.split: row for row in spark.read.parquet(str(destination)).groupBy("split").agg(
                F.min("forecast_origin").alias("first"), F.max("target_date").alias("last"), F.count("*").alias("rows")
            ).collect()}
            if set(splits) != set(FIXTURE_SPLITS):
                raise ValueError("forecast requires three nonempty chronological partitions")
            for previous, following in zip(("train", "validation"), ("validation", "test")):
                if splits[previous].last >= splits[following].first:
                    raise ValueError("forecast horizons overlap across partitions")
            for name, (low, high) in FIXTURE_SPLITS.items():
                if not date.fromisoformat(low) <= splits[name].first <= date.fromisoformat(high):
                    raise ValueError("forecast partition is outside the configured fixture")
            return {"dataset": dataset, "snapshot_id": publication["snapshot_id"],
                    "split_rows": {name: row.rows for name, row in splits.items()}}
        finally:
            spark.stop()

    @task
    def train(feature_result: dict) -> dict:
        from pipelines.ml.step08.p01_forecasting import run_p01_experiments
        from pipelines.storage.bronze import spark_session

        root = training_workspace()
        spark = spark_session()
        start = perf_counter()
        try:
            result = run_p01_experiments(spark.read.parquet(str(root / "features")), root / "models",
                                         model_names=("mllib_linear_regression",))
            if not all(result["split_counts"].values()):
                raise ValueError("training requires nonempty partitions")
            write_report(root / "training.json", {key: value for key, value in result.items()
                                                  if not key.endswith("_df")})
            return {**feature_result, "training_seconds": round(perf_counter() - start, 3)}
        finally:
            spark.stop()

    @task
    def track(training: dict) -> dict:
        from pipelines.ml.step08.publish import log_step08_mlflow_runs

        root = training_workspace()
        marker = root / "tracking.json"
        if marker.exists():
            return {**training, **json.loads(marker.read_text(encoding="utf-8"))}
        result = log_step08_mlflow_runs(
            root / "mlflow", dataset_id=training["dataset"],
            dataset_manifest=json.loads((workspace() / "source" / "manifest.json").read_text(encoding="utf-8")),
            git_rev=os.environ.get("STOKORA_EXECUTION_REVISION", "unrecorded"),
            p01=json.loads((root / "training.json").read_text(encoding="utf-8")),
            split_bounds=FIXTURE_SPLITS,
        )
        write_report(marker, result)
        return {**training, **result}

    @task
    def report(tracking: dict) -> dict:
        root = training_workspace()
        model = json.loads((root / "training.json").read_text(encoding="utf-8"))
        validation = model["mllib_models"]["mllib_linear_regression"]["validation"]["mae"]
        baseline = min(values["mae"] for values in model["baselines_validation"].values())
        report_data = {**tracking, "success": 1, "model_validation_mae": validation,
                       "baseline_validation_mae": baseline, "selected_model": model["selected_model"]}
        write_report(root / "result.json", report_data)
        write_report(workspace() / "pipeline.json", report_data)
        return report_data

    report(track(train(features(publish(quality(ingest()))))))


synthetic_publication()
