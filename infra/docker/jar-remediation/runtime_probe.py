"""Runtime probe for the jar remediation (synthetic data only, no network, no real dataset).

Exercises the STOKORA Spark code paths that the re-shaded / stripped namespaces could reach: session start and
stop (metrics servlet handlers, Hadoop local filesystem), Delta write/read/merge/history (Delta + parquet-jackson
metadata), Parquet and JSON I/O, SQL windows and joins, checkpointing, and Spark MLlib (VectorAssembler,
LinearRegression, GBTRegressor, model save/load: Jackson JSON metadata). Launch with -verbose:class to list the
classes actually loaded; the caller greps the managed prefixes.
"""
import ipaddress
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.regression import GBTRegressor, LinearRegression
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

JARS = os.environ.get("STOKORA_DELTA_JARS",
                      "/opt/bronze-jars/delta-spark_2.13-4.0.1.jar,/opt/bronze-jars/delta-storage-4.0.1.jar")


def _decode(addr: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """/proc/net/tcp{,6} address: 32-bit words in host (little-endian) byte order."""
    raw = b"".join(bytes.fromhex(addr[i:i + 8])[::-1] for i in range(0, len(addr), 8))
    ip = ipaddress.ip_address(raw)
    return ip.ipv4_mapped or ip if isinstance(ip, ipaddress.IPv6Address) else ip


def listening_sockets() -> list[str]:
    """TCP sockets in LISTEN state inside the container while the session is alive (/proc/net/tcp{,6}).

    Each entry is "<loopback|NON-LOOPBACK> <address>:<port>"; IPv4-mapped IPv6 (::ffff:127.0.0.1) is decoded, and a
    wildcard bind (0.0.0.0 / ::) counts as NON-LOOPBACK.
    """
    found = []
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = Path(table).read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if parts[3] == "0A":  # TCP_LISTEN
                addr, port = parts[1].split(":")
                ip = _decode(addr)
                found.append(f"{'loopback' if ip.is_loopback else 'NON-LOOPBACK'} {ip}:{int(port, 16)}")
    return sorted(found)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="probe-"))
    spark = (SparkSession.builder.master("local[2]").appName("stokora-jar-probe")
             .config("spark.driver.memory", "1g").config("spark.driver.host", "127.0.0.1")
             .config("spark.driver.bindAddress", "127.0.0.1").config("spark.ui.enabled", "false")
             .config("spark.ui.showConsoleProgress", "false").config("spark.sql.shuffle.partitions", "2")
             .config("spark.jars", JARS)
             .config("spark.driver.extraJavaOptions", "-verbose:class")
             .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
             .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    spark.sparkContext.setCheckpointDir(str(tmp / "ckpt"))
    rows = [(f"s{s}", f"p{p}", d, float((s * 7 + p * 3 + d) % 11), (d + p) % 2)
            for s in range(3) for p in range(4) for d in range(60)]
    df = spark.createDataFrame(rows, "store STRING, product STRING, day INT, sales DOUBLE, promo INT")
    w = Window.partitionBy("store", "product").orderBy("day")
    feat = (df.withColumn("lag1", F.lag("sales", 1).over(w)).withColumn("lag7", F.lag("sales", 7).over(w))
              .withColumn("roll7", F.avg("sales").over(w.rowsBetween(-7, -1))).na.drop())
    delta = str(tmp / "delta")
    feat.write.format("delta").mode("overwrite").save(delta)
    spark.createDataFrame([("s0", "p0", 999, 1.0, 0, 1.0, 1.0, 1.0)], feat.schema).write.format("delta").mode("append").save(delta)
    spark.sql(f"MERGE INTO delta.`{delta}` t USING (SELECT 's0' store,'p0' product,999 day, 2.0 sales) u "
              "ON t.store=u.store AND t.product=u.product AND t.day=u.day WHEN MATCHED THEN UPDATE SET sales=u.sales")
    hist = spark.sql(f"DESCRIBE HISTORY delta.`{delta}`").count()
    back = spark.read.format("delta").load(delta)
    back.write.mode("overwrite").parquet(str(tmp / "pq"))
    back.write.mode("overwrite").json(str(tmp / "js"))
    joined = spark.read.parquet(str(tmp / "pq")).join(spark.read.json(str(tmp / "js")).select("store", "product", "day"),
                                                      ["store", "product", "day"]).checkpoint()
    train = joined.filter("day < 45")
    va = VectorAssembler(inputCols=["lag1", "lag7", "roll7", "promo"], outputCol="features")
    lr = Pipeline(stages=[va, LinearRegression(labelCol="sales", maxIter=10)]).fit(train)
    gbt = Pipeline(stages=[va, GBTRegressor(labelCol="sales", maxIter=5, seed=7)]).fit(train)
    gbt.write().overwrite().save(str(tmp / "gbt"))
    reloaded = PipelineModel.load(str(tmp / "gbt"))
    mae = reloaded.transform(joined.filter("day >= 45")).select(F.avg(F.abs(F.col("prediction") - F.col("sales")))).first()[0]
    out = {"rows": back.count(), "delta_versions": hist, "lr_coefficients": len(lr.stages[-1].coefficients),
           "gbt_reloaded_mae": round(float(mae), 6), "listening_sockets": listening_sockets()}
    # RD2-SEC-01 (Spark 4.2.1): Parquet 1.17 no longer touches its relocated Jackson on the read/write path above,
    # so the re-shaded copy is exercised explicitly: ParquetMetadata.toJSON serialises a real footer through
    # shaded.parquet.com.fasterxml.jackson. The Jetty and Parquet versions actually loaded are reported too.
    jvm = spark.sparkContext._jvm
    part = sorted((tmp / "pq").glob("part-*.parquet"))[0]
    conf = spark.sparkContext._jsc.hadoopConfiguration()
    infile = jvm.org.apache.parquet.hadoop.util.HadoopInputFile.fromPath(jvm.org.apache.hadoop.fs.Path(str(part)), conf)
    reader = jvm.org.apache.parquet.hadoop.ParquetFileReader.open(infile)
    try:
        footer_json = jvm.org.apache.parquet.hadoop.metadata.ParquetMetadata.toJSON(reader.getFooter())
    finally:
        reader.close()
    out["parquet_footer_json_ok"] = bool(json.loads(footer_json).get("blocks"))
    out["jetty_version"] = jvm.org.sparkproject.jetty.util.Jetty.VERSION
    out["spark_version"] = spark.version
    spark.stop()
    shutil.rmtree(tmp, ignore_errors=True)
    print("PROBE_RESULT " + json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
