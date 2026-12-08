"""SCALE-02A/B/C/D: Incremental Silver/Gold equivalence, fallback, crash/recovery, and Delta compaction tests."""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import functions as F

from pipelines.batch.import_m5 import ingest
from pipelines.gold.publish import gold_view, rebuild
from pipelines.storage.bronze import spark_session
from pipelines.storage.maintenance import compact_table, storage_metrics
from pipelines.streaming.merge_bronze import SCHEMA as CDC_SCHEMA
from pipelines.streaming.source import PROPERTY

BINDING = ["scale02-inc-cluster", "scale02-inc-topic", "stokora.operational.sales_events"]
EPOCH = hashlib.sha256(json.dumps(BINDING, separators=(",", ":")).encode()).hexdigest()
TS = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)


def _state(tenant, event_id, bday, qty, price=250, prod="SIM_PRODUCT"):
    return {
        "tenant_id": tenant, "site_id": "SIM_SITE", "event_id": event_id,
        "is_simulated": True, "synthetic_scenario_id": "SCALE02TEST",
        "product_id": prod, "source": "SIM_POS", "business_date": bday,
        "quantity": qty, "unit_price_minor": price, "currency": "MAD",
    }


def _append_cdc(spark, path, events, mode="append"):
    """Append (event + receipt) pairs to CDC Bronze Delta table."""
    rows = []
    for idx, (op, before, after, lsn, offset, uid_suffix) in enumerate(events):
        st = after or before
        tenant, site, eid = st["tenant_id"], st["site_id"], st["event_id"]
        payload = json.dumps({"op": op, "before": before, "after": after}, separators=(",", ":")).encode()
        key = f"{tenant}:{site}:{eid}".encode()
        sha = hashlib.sha256(payload).hexdigest()
        uid = f"uid-{tenant}-{eid}-{uid_suffix}"
        rcpt = f"rcpt-{tenant}-{eid}-{uid_suffix}"
        ledger = f"ledger-{tenant}-{eid}-{uid_suffix}"
        base = dict(
            record_kind="event", disposition="accepted",
            business_event_id=eid, event_uid=uid, receipt_id=rcpt, ledger_id=ledger,
            tenant_id=tenant, site_id=site, operation=op, schema_version=1,
            source_epoch=EPOCH, kafka_cluster_id=BINDING[0], kafka_topic_id=BINDING[1],
            kafka_topic=BINDING[2], kafka_partition=0, kafka_offset=offset,
            source_lsn=lsn, source_time_ms=1735689600000 + lsn, ingested_at=TS,
            reason=None, raw_value=payload, raw_key=key, payload_sha256=sha,
        )
        rows.append(base)
        rows.append(dict(base, record_kind="receipt"))

    schema = spark.createDataFrame([], CDC_SCHEMA).schema
    norm = []
    for r in rows:
        norm.append({f.name: r.get(f.name) for f in schema.fields})
    df = spark.createDataFrame(norm, schema)
    df.write.format("delta").mode(mode).save(str(path))
    if mode == "overwrite":
        spark.sql(f"ALTER TABLE delta.`{path}` SET TBLPROPERTIES ('{PROPERTY}' = '{json.dumps(BINDING)}')")
    return spark.sql(f"DESCRIBE HISTORY delta.`{path}`").first()["version"]


def _audit(spark, gold_dir, snap):
    row = (
        spark.read.format("delta").load(str(gold_dir / "lambda_snapshot"))
        .where((F.col("snapshot") == snap) & (F.col("kind") == "quality"))
        .select("detail").first()
    )
    return json.loads(row.detail)


def _assert_snapshot_equivalence(spark, gold_inc, snap_inc, gold_oracle, snap_oracle, label):
    """Compare EVERY logical row and EVERY mart between incremental and full-rebuild oracle."""
    inc_df = spark.read.format("delta").load(str(gold_inc / "lambda_snapshot")).where(F.col("snapshot") == snap_inc)
    ora_df = spark.read.format("delta").load(str(gold_oracle / "lambda_snapshot")).where(F.col("snapshot") == snap_oracle)
    ignore = {"published_at", "detail"}  # quality detail has processing_mode; compare non-quality detail explicitly
    kinds = sorted({r.kind for r in ora_df.select("kind").distinct().collect()})
    assert kinds == sorted({r.kind for r in inc_df.select("kind").distinct().collect()}), (label, "kind mismatch")
    for k in kinds:
        if k == "quality":
            a_i = json.loads(inc_df.where(F.col("kind") == "quality").first().detail)
            a_o = json.loads(ora_df.where(F.col("kind") == "quality").first().detail)
            for fld in ("gx_expectations_passed", "batch", "cdc_mutations", "quarantine", "accepted_sales", "inputs"):
                assert a_i[fld] == a_o[fld], (label, "quality mismatch", fld, a_i[fld], a_o[fld])
            continue
        cols = [c for c in ora_df.columns if c not in ("published_at",)]
        i_rows = sorted(tuple(str(r[c]) for c in cols) for r in inc_df.where(F.col("kind") == k).select(*cols).collect())
        o_rows = sorted(tuple(str(r[c]) for c in cols) for r in ora_df.where(F.col("kind") == k).select(*cols).collect())
        assert i_rows == o_rows, f"{label} mart={k} mismatch: inc={len(i_rows)} vs ora={len(o_rows)}"


def main():
    spark = spark_session()
    try:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            bd = root / "batch"
            assert ingest(spark, Path("/fixtures"), bd, synthetic=True, days=3)["status"] == "committed"
            bp = str(bd / "m5_bronze")

            cdc_dir = root / "cdc"
            gold_inc = root / "gold_inc"
            gold_ora = root / "gold_ora"
            gold_inc.mkdir()
            gold_ora.mkdir()

            # 1. Initial full build with multi-tenant overlapping event IDs ("ev-shared")
            v0 = _append_cdc(spark, cdc_dir, [
                ("c", None, _state("SIM_A", "ev-1", 19723, 5), 10, 0, "1"),
                ("c", None, _state("SIM_A", "ev-2", 19724, 3), 11, 1, "1"),
                ("c", None, _state("SIM_A", "ev-shared", 19725, 4), 12, 2, "1"),
                ("c", None, _state("SIM_B", "ev-shared", 19725, 7), 13, 3, "1"),
                ("c", None, _state("SIM_B", "ev-del", 19726, 2), 14, 4, "1"),
            ], mode="overwrite")
            s0_i, w0_i = rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v0)
            s0_o, w0_o = rebuild(spark, gold_ora, bp, str(cdc_dir), 0, v0, allow_incremental=False)
            assert w0_i and w0_o and s0_i == s0_o
            assert _audit(spark, gold_inc, s0_i)["processing_mode"] == "full_rebuild"
            assert _audit(spark, gold_inc, s0_i)["mode_reason"] == "no_base_snapshot"
            _assert_snapshot_equivalence(spark, gold_inc, s0_i, gold_ora, s0_o, "v0-initial")

            # 2. No-change idempotent run
            assert rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v0) == (s0_i, False)

            # 3. Incremental: new sale + updated qty + deleted sale + late arrival + business_date move + quarantine
            v1 = _append_cdc(spark, cdc_dir, [
                ("c", None, _state("SIM_A", "ev-new", 19727, 9), 20, 5, "1"),
                ("u", _state("SIM_A", "ev-1", 19723, 5), _state("SIM_A", "ev-1", 19723, 12), 21, 6, "2"),
                ("d", _state("SIM_B", "ev-del", 19726, 2), None, 22, 7, "2"),
                ("c", None, _state("SIM_A", "ev-late", 19720, 6), 23, 8, "1"),
                # Date move: ev-2 moves from 19724 -> 19728 (old day 19724 must disappear!)
                ("u", _state("SIM_A", "ev-2", 19724, 3), _state("SIM_A", "ev-2", 19728, 3), 24, 9, "2"),
                # Multi-tenant update on SIM_A ev-shared only (SIM_B ev-shared must stay 7!)
                ("u", _state("SIM_A", "ev-shared", 19725, 4), _state("SIM_A", "ev-shared", 19725, 11), 25, 10, "2"),
                # Invalid qty=0 -> quarantined
                ("c", None, _state("SIM_B", "ev-bad", 19727, 0), 26, 11, "1"),
            ], mode="append")
            s1_i, w1_i = rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v1)
            s1_o, w1_o = rebuild(spark, gold_ora, bp, str(cdc_dir), 0, v1, allow_incremental=False)
            assert w1_i and w1_o and s1_i == s1_o
            aud1 = _audit(spark, gold_inc, s1_i)
            assert aud1["processing_mode"] == "incremental", aud1
            assert aud1["mode_reason"] == "cdc_append_delta", aud1
            assert aud1["base_snapshot"] == s0_i
            _assert_snapshot_equivalence(spark, gold_inc, s1_i, gold_ora, s1_o, "v1-mixed-incremental")
            print("PASS SCALE-02A/B incremental equivalence: new, update, delete, late arrival, date move, multi-tenant, quarantine")

            # 4. Explicit fallback tests
            v2 = _append_cdc(spark, cdc_dir, [
                ("c", None, _state("SIM_A", "ev-fb1", 19729, 2), 30, 12, "1"),
                ("c", None, _state("SIM_A", "ev-fb2", 19729, 3), 31, 13, "1"),
            ], mode="append")
            old_lim = os.environ.get("STOKORA_GOLD_INC_MAX_CHANGED_ROWS")
            os.environ["STOKORA_GOLD_INC_MAX_CHANGED_ROWS"] = "1"
            try:
                s2_i, _ = rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v2)
            finally:
                if old_lim is None:
                    os.environ.pop("STOKORA_GOLD_INC_MAX_CHANGED_ROWS", None)
                else:
                    os.environ["STOKORA_GOLD_INC_MAX_CHANGED_ROWS"] = old_lim
            s2_o, _ = rebuild(spark, gold_ora, bp, str(cdc_dir), 0, v2, allow_incremental=False)
            aud2 = _audit(spark, gold_inc, s2_i)
            assert aud2["processing_mode"] == "full_rebuild" and aud2["mode_reason"] == "incremental_changed_rows_limit", aud2
            _assert_snapshot_equivalence(spark, gold_inc, s2_i, gold_ora, s2_o, "v2-threshold-fallback")

            # 5. Crash before commit & crash after commit (SCALE-02C)
            v3 = _append_cdc(spark, cdc_dir, [
                ("c", None, _state("SIM_B", "ev-crash", 19730, 8), 40, 14, "1"),
            ], mode="append")
            try:
                rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v3, before_commit=lambda: (_ for _ in ()).throw(RuntimeError("simulated_crash_before_commit")))
                raise AssertionError("expected before_commit crash")
            except RuntimeError as err:
                assert "simulated_crash_before_commit" in str(err)
            # Previous snapshot s2_i still intact; v3 not visible; retry succeeds cleanly!
            s3_i, w3_i = rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v3)
            s3_o, _ = rebuild(spark, gold_ora, bp, str(cdc_dir), 0, v3, allow_incremental=False)
            assert w3_i and s3_i == s3_o
            assert _audit(spark, gold_inc, s3_i)["processing_mode"] == "incremental"
            _assert_snapshot_equivalence(spark, gold_inc, s3_i, gold_ora, s3_o, "v3-after-precommit-crash-recovery")

            # Crash after commit -> replay is idempotent (written=False)
            v4 = _append_cdc(spark, cdc_dir, [
                ("c", None, _state("SIM_A", "ev-aftercrash", 19731, 4), 50, 15, "1"),
            ], mode="append")
            try:
                rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v4, after_commit=lambda: (_ for _ in ()).throw(RuntimeError("simulated_crash_after_commit")))
                raise AssertionError("expected after_commit crash")
            except RuntimeError as err:
                assert "simulated_crash_after_commit" in str(err)
            s4_replay, w4_replay = rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v4)
            assert not w4_replay
            # Non-existent/unmanifested snapshot returns 0 rows in gold_view
            assert gold_view(spark, gold_inc / "lambda_snapshot", "sales_daily", "nonexistent-snap", principal="A", grants={"A": ("SIM_A",)}, tenant="SIM_A").count() == 0
            print("PASS SCALE-02C atomic publication, crash before/after commit, replay idempotency, reader barrier")

            # 6. Delta compaction & storage efficiency (SCALE-02D)
            comp = compact_table(spark, gold_inc, gold_inc / "lambda_snapshot", verify_parity=True)
            assert comp["vacuum_executed"] is False
            assert comp["after"]["active_files"] <= comp["before"]["active_files"]
            # Historical snapshots s0_i and s4_replay remain readable via gold_view
            assert gold_view(spark, gold_inc / "lambda_snapshot", "sales_daily", s0_i, principal="A", grants={"A": ("SIM_A",)}, tenant="SIM_A").count() > 0
            assert gold_view(spark, gold_inc / "lambda_snapshot", "sales_daily", s4_replay, principal="A", grants={"A": ("SIM_A",)}, tenant="SIM_A").count() > 0
            # Incremental build AFTER compaction still works with exact parity!
            v5 = _append_cdc(spark, cdc_dir, [
                ("c", None, _state("SIM_A", "ev-postcompact", 19731, 5), 60, 16, "1"),
            ], mode="append")
            s5_i, w5_i = rebuild(spark, gold_inc, bp, str(cdc_dir), 0, v5)
            s5_o, _ = rebuild(spark, gold_ora, bp, str(cdc_dir), 0, v5, allow_incremental=False)
            assert w5_i and s5_i == s5_o
            assert _audit(spark, gold_inc, s5_i)["processing_mode"] == "incremental"
            _assert_snapshot_equivalence(spark, gold_inc, s5_i, gold_ora, s5_o, "v5-post-compaction-incremental")
            print(f"PASS SCALE-02D Delta compaction: active_files {comp['before']['active_files']} -> {comp['after']['active_files']}, parity=True, vacuum=False, post-compaction incremental=PASS")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
