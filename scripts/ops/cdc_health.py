"""CDC freshness and health probe for one STOKORA Compose project (SEC-01 Cycle 05).

Why: in Cycle 04 a 60 s network partition left the Debezium task unassigned for 300 s while the Connect status
topic still reported RUNNING/RUNNING. Connector state alone therefore cannot tell a stalled pipeline from a
healthy one. This probe combines three independent observations:

  1. Kafka Connect REST (inside the Connect container, operator mTLS identity): connector and task state, and the
     committed source offset (Debezium LSN and source commit timestamp) from GET /connectors/sales/offsets.
  2. PostgreSQL (inside the PostgreSQL container, peer-authenticated superuser): whether a walsender is attached
     to the `stokora_sales` slot, the slot's confirmed position, the walsender's last reply, and the number of
     heap changes to the published table in the WAL after the confirmed position (pg_walinspect, read-only,
     bounded to --scan-cap-mb of WAL). Reading the WAL does not touch the replication slot.
  3. Optionally (--kafka) the end offset of the CDC topic (Spark container, read-only observer account).

States (exit code):
  HEALTHY_PROCESSING (0)  consumer attached, changes pending, confirmed position advancing
  HEALTHY_IDLE       (0)  consumer attached and nothing pending (no business transactions is not a fault)
  RECOVERING         (1)  consumer detached or not yet progressing for less than --grace seconds
  DEGRADED_DETACHED  (1)  consumer detached for --grace seconds or more, nothing pending yet
  STALLED            (2)  changes pending and no progress (or no consumer) for --grace seconds or more
  FAILED             (2)  connector or task FAILED, or the slot is missing

The probe never restarts anything: it reports. Operators (or a future, separately approved supervisor) decide.
A small JSON state file carries the previous sample so "for N seconds" is measured, not guessed.

Usage:
  python scripts/ops/cdc_health.py --project stokora-local [--state FILE] [--grace 90] [--kafka]
         [--watch SECONDS --interval SECONDS --jsonl FILE]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SLOT = "stokora_sales"
TABLE = "operational.sales_events"
TOPIC = "stokora.operational.sales_events"
D = "/var/lib/postgresql/data"
EXIT = {"HEALTHY_PROCESSING": 0, "HEALTHY_IDLE": 0, "RECOVERING": 1, "DEGRADED_DETACHED": 1, "STALLED": 2, "FAILED": 2}

REST_PROBE = """import json, service
out = {}
try:
    s = service.rest('connectors/sales/status')
    out['connector'] = s['connector']['state']
    out['tasks'] = [t['state'] for t in s.get('tasks', [])]
    out['workers'] = sorted({t.get('worker_id') for t in s.get('tasks', [])})
except Exception as e:
    out['status_error'] = type(e).__name__
try:
    o = service.rest('connectors/sales/offsets')
    off = (o.get('offsets') or [{}])[0].get('offset') or {}
    out['offset'] = {k: off.get(k) for k in ('lsn', 'lsn_commit', 'ts_usec', 'txId')}
except Exception as e:
    out['offsets_error'] = type(e).__name__
print('REST ' + json.dumps(out))
"""

PG_SCRIPT = r"""\set QUIET on
\c stokora
SELECT pg_relation_filenode('{table}') AS rfn, (SELECT oid FROM pg_database WHERE datname = current_database()) AS dbo \gset
\c postgres
WITH s AS (SELECT active, active_pid, confirmed_flush_lsn AS cf, wal_status FROM pg_replication_slots WHERE slot_name = '{slot}'),
     c AS (SELECT pg_current_wal_lsn() AS cur),
     e AS (SELECT s.cf, {off}::pg_lsn AS off, GREATEST(s.cf, {off}::pg_lsn) AS d,
                  LEAST(c.cur, s.cf + {cap}::bigint) AS stop, c.cur FROM s, c),
     r AS (SELECT state, EXTRACT(EPOCH FROM now() - reply_time)::float8 AS reply_age
           FROM pg_stat_replication WHERE pid = (SELECT active_pid FROM s))
SELECT 'PG ' || json_build_object(
  'slot_exists', EXISTS (SELECT 1 FROM s),
  'active', (SELECT active FROM s),
  'wal_status', (SELECT wal_status FROM s),
  'confirmed_lsn', (SELECT cf::text FROM s),
  'current_lsn', (SELECT cur::text FROM c),
  'lag_bytes', (SELECT pg_wal_lsn_diff(cur, cf)::bigint FROM e),
  'scan_capped', (SELECT stop < cur FROM e),
  'walsender_state', (SELECT state FROM r),
  'reply_age_s', (SELECT reply_age FROM r),
  'pending_changes', (SELECT CASE WHEN e.stop <= e.cf THEN 0 ELSE (
       SELECT count(*) FROM pg_get_wal_block_info(e.cf, e.stop, false) b
       WHERE b.relfilenode = :rfn AND b.reldatabase = :dbo
         AND b.resource_manager IN ('Heap', 'Heap2')
         AND b.record_type ~ '^(INSERT|UPDATE|HOT_UPDATE|DELETE|MULTI_INSERT)') END FROM e),
  'delivered_lsn', (SELECT d::text FROM e),
  'undelivered_changes', (SELECT CASE WHEN e.stop <= e.d THEN 0 ELSE (
       SELECT count(*) FROM pg_get_wal_block_info(e.d, e.stop, false) b
       WHERE b.relfilenode = :rfn AND b.reldatabase = :dbo AND b.start_lsn IS DISTINCT FROM e.off
         AND b.resource_manager IN ('Heap', 'Heap2')
         AND b.record_type ~ '^(INSERT|UPDATE|HOT_UPDATE|DELETE|MULTI_INSERT)') END FROM e)
)::text;
"""


def sh(*args, inp=None, timeout=30):
    return subprocess.run(list(args), capture_output=True, text=True, input=inp, timeout=timeout)


def tagged(output, tag):
    for line in output.splitlines():
        if line.startswith(tag + " "):
            return json.loads(line[len(tag) + 1:])
    return None


def pg_lsn(value):
    """Debezium stores the source LSN as an integer; render it as a pg_lsn literal (or SQL NULL)."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return "NULL"
    return f"'{value >> 32:X}/{value & 0xFFFFFFFF:X}'"


def sample(project, scan_cap_mb=64, kafka=False):
    now = time.time()
    s = {"t": round(now, 3)}
    r = sh("docker", "exec", "-u", "0", "-w", "/app/infra/docker", f"{project}-connect", "python", "-c", REST_PROBE)
    s["rest"] = tagged(r.stdout, "REST") or {"status_error": (r.stderr or r.stdout)[-200:] or f"rc={r.returncode}"}
    r = sh("docker", "exec", "-i", "-u", "postgres", f"{project}-postgres", "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
           inp=PG_SCRIPT.format(table=TABLE, slot=SLOT, cap=scan_cap_mb * 1024 * 1024,
                                off=pg_lsn((s["rest"].get("offset") or {}).get("lsn"))))
    s["pg"] = tagged(r.stdout, "PG") or {"error": (r.stderr or r.stdout)[-300:] or f"rc={r.returncode}"}
    if kafka:
        r = sh("docker", "exec", f"{project}-spark", "kafka-get-offsets.sh", "--bootstrap-server", "kafka:9092",
               "--command-config", f"{D}/reader-auth/client.properties", "--topic", TOPIC, timeout=60)
        part = [l for l in r.stdout.split() if l.startswith(TOPIC + ":0:")]
        s["kafka_end_offset"] = int(part[0].rsplit(":", 1)[1]) if part else None
    return s


def classify(cur, prev, grace=90.0, reply_max_age=60.0):
    """Pure decision function (unit-tested). cur/prev are samples; prev carries derived fields from the last call.
    Returns (state, derived) where derived is persisted as the next call's prev."""
    t = cur["t"]
    rest, pg = cur.get("rest") or {}, cur.get("pg") or {}
    prev = prev or {}
    attached = bool(pg.get("active")) and pg.get("reply_age_s") is not None and pg["reply_age_s"] <= reply_max_age
    # Cycle 05 idle-after-burst fix: Debezium acknowledges a position to the slot (confirmed_flush_lsn) only on its
    # next WAL activity, so after a burst the slot can lag the last delivered change indefinitely while nothing is
    # produced. Changes at or before the source offset Kafka Connect has committed (written only after the producer
    # acknowledged the records) are delivered, not pending. The slot lag is still reported (WAL retention).
    unacked = pg.get("pending_changes") or 0
    pending = pg.get("undelivered_changes", pg.get("pending_changes"))
    pending = (pending or 0) > 0 or bool(pg.get("scan_capped"))
    confirmed = pg.get("delivered_lsn") or pg.get("confirmed_lsn")
    lsn = lambda x: int(x.split("/")[0], 16) << 32 | int(x.split("/")[1], 16) if x else None
    advanced = confirmed is not None and prev.get("confirmed_lsn") is not None and lsn(confirmed) > lsn(prev["confirmed_lsn"])
    detached_since = prev.get("detached_since") if not attached else None
    if not attached and detached_since is None:
        detached_since = t
    reattached = attached and prev.get("detached_since") is not None
    # "No progress" clock: cleared when nothing is pending, restarted whenever the confirmed position moves or a
    # consumer re-attaches (catch-up starts then, not when the outage began).
    if not pending:
        stuck_since = None
    elif advanced or reattached:
        stuck_since = t
    else:
        stuck_since = prev["stuck_since"] if prev.get("stuck_since") is not None else t
    derived = {"confirmed_lsn": confirmed, "detached_since": detached_since, "stuck_since": stuck_since}
    reasons = []
    states = [rest.get("connector")] + list(rest.get("tasks") or [])
    if "FAILED" in states:
        return "FAILED", derived, ["connector or task FAILED"]
    if pg.get("error") or not pg.get("slot_exists", False):
        return "FAILED", derived, [f"replication slot {SLOT} missing or PostgreSQL unreadable: {pg.get('error', '')[:120]}"]
    if rest.get("status_error"):
        reasons.append(f"Connect REST unavailable ({rest['status_error']})")
    if not rest.get("tasks"):
        reasons.append("no task assigned in Connect status")
    if not attached:
        down = t - detached_since
        if rest.get("connector") == "RUNNING" and down >= grace:
            reasons.append("Connect reports RUNNING but no consumer is attached to the slot")
        reasons.append(f"no consumer attached to {SLOT} for {down:.0f} s")
        if down < grace:
            return "RECOVERING", derived, reasons
        return ("STALLED" if pending else "DEGRADED_DETACHED"), derived, reasons + (
            [f"{pg.get('pending_changes')} pending change(s) after the confirmed position"] if pending else [])
    if not pending:
        if unacked:
            reasons.append(f"{unacked} delivered change(s) not yet acknowledged to {SLOT} (acknowledged on next WAL activity)")
        return "HEALTHY_IDLE", derived, reasons
    stuck = 0 if stuck_since is None else t - stuck_since
    if stuck >= grace:
        return "STALLED", derived, reasons + [f"pending changes and no confirmed progress for {stuck:.0f} s"]
    if reattached and not advanced:
        return "RECOVERING", derived, reasons + ["consumer re-attached; waiting for confirmed progress"]
    return "HEALTHY_PROCESSING", derived, reasons


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    p.add_argument("--state", default=str(Path(tempfile.gettempdir()) / "stokora-cdc-health-{project}.json"))
    p.add_argument("--grace", type=float, default=90.0)
    p.add_argument("--scan-cap-mb", type=int, default=64)
    p.add_argument("--kafka", action="store_true")
    p.add_argument("--watch", type=float, default=0.0, help="keep sampling for this many seconds")
    p.add_argument("--interval", type=float, default=15.0)
    p.add_argument("--jsonl")
    a = p.parse_args(argv)
    state_path = Path(a.state.format(project=a.project))
    end = time.time() + a.watch
    code = 0
    while True:
        prev = json.loads(state_path.read_text()) if state_path.exists() else None
        cur = sample(a.project, a.scan_cap_mb, a.kafka)
        state, derived, reasons = classify(cur, prev, a.grace)
        state_path.write_text(json.dumps(derived))
        line = {"t": cur["t"], "state": state, "reasons": reasons, **{k: cur[k] for k in cur if k != "t"}}
        print(json.dumps(line), flush=True)
        if a.jsonl:
            with open(a.jsonl, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        code = EXIT[state]
        if time.time() + a.interval > end:
            return code
        time.sleep(a.interval)


if __name__ == "__main__":
    sys.exit(main())
