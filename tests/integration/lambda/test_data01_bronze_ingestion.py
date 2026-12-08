"""DATA-01: Spark Delta Bronze ingestion, idempotency, negative-control quarantine, and scale measurements."""

import csv
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from pyspark.sql import functions as F

from pipelines.batch.import_business_sim import OBSERVABLE_TABLES, ingest_business_sim
from pipelines.generators.business_dataset import generate_dataset
from pipelines.storage.bronze import spark_session


def _dir_bytes_and_files(root: Path):
    files, total = 0, 0
    for dp, _, fns in os.walk(root):
        for fn in fns:
            files += 1
            total += os.path.getsize(os.path.join(dp, fn))
    return files, total


def main():
    spark = spark_session()
    report = {"profiles": {}}
    try:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Generate & ingest ci_small, business_demo (730d), and seasonal_ml (1,096d)
            for prof in ("ci_small", "business_demo", "seasonal_ml"):
                src_dir = root / f"src_{prof}"
                bronze_dir = root / f"bronze_{prof}"
                t0 = time.perf_counter()
                manifest = generate_dataset(prof, src_dir, seed=42)
                gen_s = round(time.perf_counter() - t0, 3)

                ing1 = ingest_business_sim(spark, src_dir, bronze_dir)
                assert ing1["quarantined_rows"] == 0, (prof, ing1)
                assert set(ing1["ingested_tables"]) == set(OBSERVABLE_TABLES)
                assert not (bronze_dir / "sim_demand_ground_truth").exists()

                # Idempotency check: second run skips all 7 observable tables
                ing2 = ingest_business_sim(spark, src_dir, bronze_dir)
                assert set(ing2["skipped_tables"]) == set(OBSERVABLE_TABLES)
                assert ing2["ingested_tables"] == {}

                # Verify tenant isolation in ingested Delta Bronze
                sales_df = spark.read.format("delta").load(str(bronze_dir / "sim_sales_daily"))
                t_counts = {r.tenant_id: r["count"] for r in sales_df.groupBy("tenant_id").count().collect()}
                assert t_counts["SIM_A"] == t_counts["SIM_B"] == manifest["tables"]["sim_sales_daily"]["rows"] // 2

                b_files, b_bytes = _dir_bytes_and_files(bronze_dir)
                report["profiles"][prof] = {
                    "dataset": manifest["dataset"],
                    "days": manifest["date_range"]["days"],
                    "gen_s": gen_s,
                    "csv_bytes": manifest["total_bytes"],
                    "table_rows": {k: v["rows"] for k, v in manifest["tables"].items()},
                    "ingest_s": ing1["elapsed_s"],
                    "idempotent_skip_s": ing2["elapsed_s"],
                    "bronze_files": b_files,
                    "bronze_bytes": b_bytes,
                    "quarantined_rows": ing1["quarantined_rows"],
                }

            # 2. Negative control: manifest SHA-256 tamper must fail closed
            tamper_dir = root / "src_tamper"
            generate_dataset("ci_small", tamper_dir, seed=42)
            with (tamper_dir / "sim_sites.csv").open("a", encoding="utf-8") as f:
                f.write("tampered\n")
            try:
                ingest_business_sim(spark, tamper_dir, root / "bronze_tamper")
                raise AssertionError("tampered manifest should have failed")
            except ValueError as err:
                assert "manifest_sha256_mismatch" in str(err)

            # 3. Negative control: malformed rows (cost>=price, negative closing inventory, is_simulated=false) quarantined
            bad_dir = root / "src_bad"
            m_bad = generate_dataset("ci_small", bad_dir, seed=99)
            # Inject 1 bad catalog row (cost > price)
            cat_p = bad_dir / "sim_product_catalog.csv"
            with cat_p.open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
                fields = list(rows[0].keys())
            rows[0]["unit_acquisition_cost"] = "999.99"
            rows[0]["sell_price"] = "10.00"
            with cat_p.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            m_bad["tables"]["sim_product_catalog"]["sha256"] = hashlib.sha256(cat_p.read_bytes()).hexdigest()

            # Inject 1 bad inventory row (negative closing_inventory)
            inv_p = bad_dir / "sim_inventory_daily.csv"
            with inv_p.open("r", encoding="utf-8", newline="") as f:
                irows = list(csv.DictReader(f))
                ifields = list(irows[0].keys())
            irows[0]["closing_inventory"] = "-5"
            with inv_p.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=ifields)
                w.writeheader()
                w.writerows(irows)
            m_bad["tables"]["sim_inventory_daily"]["sha256"] = hashlib.sha256(inv_p.read_bytes()).hexdigest()

            # Inject 1 bad sales row (is_simulated=false)
            sal_p = bad_dir / "sim_sales_daily.csv"
            with sal_p.open("r", encoding="utf-8", newline="") as f:
                srows = list(csv.DictReader(f))
                sfields = list(srows[0].keys())
            srows[0]["is_simulated"] = "false"
            with sal_p.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=sfields)
                w.writeheader()
                w.writerows(srows)
            m_bad["tables"]["sim_sales_daily"]["sha256"] = hashlib.sha256(sal_p.read_bytes()).hexdigest()
            (bad_dir / "manifest.json").write_text(json.dumps(m_bad), encoding="utf-8")

            bad_bronze = root / "bronze_bad"
            ing_bad = ingest_business_sim(spark, bad_dir, bad_bronze)
            assert ing_bad["quarantined_rows"] == 3, ing_bad
            q_cnt = spark.read.format("delta").load(str(bad_bronze / "sim_bronze_quarantine")).count()
            assert q_cnt == 3, q_cnt
            report["negative_controls"] = {
                "manifest_tamper_rejected": True,
                "malformed_rows_quarantined": q_cnt,
            }

            peak = Path("/sys/fs/cgroup/memory.peak")
            report["peak_bytes"] = int(peak.read_text().strip()) if peak.exists() else -1
            print("DATA01_INGEST_JSON", json.dumps(report))
            print("PASS DATA-01 Bronze ingestion, idempotency, tenant isolation, tamper fail-closed, and 3/3 malformed quarantine")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
