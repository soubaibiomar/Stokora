"""Qualification for the Linux amd64 Spark role on disposable synthetic state."""

import importlib.metadata
import importlib.util
import os
from pathlib import Path
import pyexpat
import sqlite3
import sys
from tempfile import TemporaryDirectory

from pipelines.storage.bronze import spark_session


def main():
    # The qualified runtime is CPython 3.13. A candidate on another supported interpreter (Cycle 05 UBI 10: distro
    # CPython 3.12, no 3.13 RPM exists) must be named explicitly by the qualification run; the default never changes.
    expected = tuple(int(x) for x in os.environ.get("STOKORA_Q_EXPECTED_PYTHON", "3.13").split("."))
    assert sys.version_info[:2] == expected, (sys.version_info[:2], expected)
    with sqlite3.connect(":memory:") as connection:
        assert connection.execute("SELECT 1").fetchone() == (1,)
    assert sqlite3.sqlite_version_info >= (3, 42, 0)
    assert importlib.metadata.version("great_expectations") == "1.19.0"
    assert importlib.metadata.version("numpy") == "2.2.6"
    assert importlib.metadata.version("pandas") == "2.3.3"
    print("Python, Expat, SQLite", sys.version.split()[0], pyexpat.EXPAT_VERSION, sqlite3.sqlite_version)
    print("PyArrow installed:", importlib.util.find_spec("pyarrow") is not None)
    jars = Path("/opt/spark/jars")
    assert not list(jars.glob("derby*.jar"))
    # r5: the Hive metastore/Thrift server, ZooKeeper recovery and REPL console stack is absent.
    for pattern in ("hive-*.jar", "spark-hive*.jar", "libthrift-*.jar", "datanucleus-*.jar",
                    "zookeeper*.jar", "curator-*.jar", "jline-*.jar"):
        found = [p.name for p in jars.glob(pattern) if not p.name.startswith("hive-storage-api-")]
        assert not found, found
    # r5: one aligned Jackson 2.18 family and the patched snappy-java line.
    jackson = sorted(p.name for p in jars.glob("jackson-*.jar"))
    assert jackson and all("2.18.12" in name for name in jackson), jackson
    assert [p.name for p in jars.glob("snappy-java-*.jar")] == ["snappy-java-1.1.10.12.jar"]
    # r6: patched Guava and the maintained lz4-java fork (same jar as the Kafka role).
    assert [p.name for p in jars.glob("guava-*.jar")] == ["guava-33.7.2-jre.jar"]
    assert [p.name for p in jars.glob("lz4-java-*.jar")] == ["lz4-java-1.11.4.jar"]
    # Cycle 04: the unused Spark Connect server JAR is absent.
    assert not list(jars.glob("spark-connect_*.jar"))
    assert importlib.util.find_spec("pip") is None, "pip is build tooling and must not ship in the runtime"

    with TemporaryDirectory(prefix="stokora-runtime-") as scratch:
        spark = spark_session()
        try:
            assert spark.version == "4.0.5"
            assert spark.conf.get("spark.sql.catalogImplementation") == "in-memory"
            spark.sql(f"CREATE DATABASE cycle02_catalog LOCATION '{scratch}/catalog'")
            spark.sql("CREATE TABLE cycle02_catalog.probe USING DELTA AS SELECT 23 AS id")
            assert spark.table("cycle02_catalog.probe").first().id == 23
            assert spark.sql("SHOW TABLES IN cycle02_catalog").first().tableName == "probe"
            spark.sql("DROP DATABASE cycle02_catalog CASCADE")
            assert spark.sparkContext.parallelize([1, 2]).map(lambda n: n * 2).collect() == [2, 4]
            jvm = spark.sparkContext._jvm
            assert jvm.org.apache.hadoop.util.VersionInfo.getVersion() == "3.4.3"
            assert jvm.org.bouncycastle.jce.provider.BouncyCastleProvider().getVersionStr() == "1.87"
            assert all("4.1.141.Final" in str(version)
                       for version in jvm.io.netty.util.Version.identify().values())
            assert str(jvm.com.fasterxml.jackson.databind.cfg.PackageVersion.VERSION.toString()) == "2.18.12"
            loader = jvm.java.lang.Thread.currentThread().getContextClassLoader()
            for absent in ("org.apache.hadoop.hive.conf.HiveConf", "org.apache.thrift.TBase",
                           "org.apache.zookeeper.ZooKeeper", "org.jline.reader.LineReader",
                           "org.apache.spark.sql.connect.service.SparkConnectService"):
                try:
                    jvm.java.lang.Class.forName(absent, False, loader)
                except Exception:
                    continue
                raise AssertionError(f"{absent} is still loadable")
            # lz4 is Spark's default shuffle/broadcast codec: force a shuffle and a broadcast join through it.
            assert spark.conf.get("spark.io.compression.codec", "lz4") == "lz4"
            source = lambda c: str(jvm.java.lang.Class.forName(c, False, loader)
                                   .getProtectionDomain().getCodeSource().getLocation())
            assert source("net.jpountz.lz4.LZ4Factory").endswith("lz4-java-1.11.4.jar")
            assert source("com.google.common.base.Preconditions").endswith("guava-33.7.2-jre.jar")
            buckets = spark.range(20000).selectExpr("id % 7 AS k", "id AS v").repartition(3, "k")                 .groupBy("k").sum("v").orderBy("k").collect()
            assert sum(row[1] for row in buckets) == 199990000
            small = spark.range(7).selectExpr("id AS k", "id * 10 AS w")
            joined = spark.range(20000).selectExpr("id % 7 AS k").join(small.hint("broadcast"), "k")
            assert joined.selectExpr("sum(w)").first()[0] == sum((n % 7) * 10 for n in range(20000))
            # Snappy is Spark's default Parquet codec: round-trip through the patched native library.
            spark.range(1000).selectExpr("id", "id * 2 AS twice").write.option("compression", "snappy") \
                .parquet(f"{scratch}/snappy")
            assert spark.read.parquet(f"{scratch}/snappy").selectExpr("sum(twice)").first()[0] == 999000
            print("PASS Derby/Hive-free Spark SQL catalog, Delta table, CPython worker, Hadoop, BC, Netty, "
                  "Jackson 2.18.12, Guava 33.7.2, lz4 1.11.4 shuffle/broadcast and snappy Parquet round-trip")
        finally:
            spark.stop()


if __name__ == "__main__":
    main()

