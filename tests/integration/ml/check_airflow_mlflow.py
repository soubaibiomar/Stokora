"""Verify workflow outputs independently of Airflow and reload the logged MLlib model."""

import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from mlflow.tracking import MlflowClient
from pyspark.ml import PipelineModel

from pipelines.storage.bronze import spark_session

root = Path("/tmp/stokora-workflow")
os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
report = json.loads((root / "pipeline.json").read_text(encoding="utf-8"))
assert report["success"] == 1 and report["dataset"].startswith("simulator:sim-spec-v1-")
client = MlflowClient(tracking_uri=report["tracking_uri"])
run_id = report["p01_run_ids"]["mllib_linear_regression"]
run = client.get_run(run_id)
assert run.info.status == "FINISHED"
assert run.data.tags["is_simulated"] == "true"
assert run.data.params["train_bounds"] == "2024-03-01..2024-03-17"
assert all(count > 0 for count in report["split_rows"].values())
assert math.isclose(run.data.metrics["validation_mae"], report["model_validation_mae"])
with TemporaryDirectory() as directory:
    baselines = Path(client.download_artifacts(run_id, "validation_baselines.json", directory))
    assert math.isclose(min(value["mae"] for value in json.loads(baselines.read_text()).values()),
                        report["baseline_validation_mae"])
    model = client.download_artifacts(run_id, "spark_pipeline_model", directory)
    spark = spark_session()
    try:
        assert PipelineModel.load(model).stages
    finally:
        spark.stop()
print(json.dumps({"verified_run": run_id, "split_rows": report["split_rows"],
                  "model_validation_mae": report["model_validation_mae"],
                  "baseline_validation_mae": report["baseline_validation_mae"]}, sort_keys=True))
