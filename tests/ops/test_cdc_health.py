"""Unit tests for the CDC health decision function (SEC-01 Cycle 05). Synthetic samples only; no containers."""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "cdc_health", Path(__file__).resolve().parents[2] / "scripts" / "ops" / "cdc_health.py")
cdc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cdc)

RUNNING = {"connector": "RUNNING", "tasks": ["RUNNING"], "workers": ["localhost:8083"]}


def s(t, *, active=True, reply=2.0, pending=0, lsn="0/1000", rest=RUNNING, capped=False, slot=True):
    return {"t": t, "rest": dict(rest), "pg": {"slot_exists": slot, "active": active, "reply_age_s": reply if active else None,
            "pending_changes": pending, "confirmed_lsn": lsn, "scan_capped": capped}}


def run(samples, grace=90):
    prev, out = None, []
    for x in samples:
        state, prev, reasons = cdc.classify(x, prev, grace)
        out.append(state)
    return out, reasons


class Classify(unittest.TestCase):
    def test_idle_is_healthy_for_hours(self):
        # No business transactions: attached consumer, nothing pending, LSN unchanged. Never a fault.
        states, _ = run([s(t) for t in range(0, 4 * 3600, 600)])
        self.assertEqual(set(states), {"HEALTHY_IDLE"})

    def test_processing_with_progress(self):
        states, _ = run([s(0, pending=50, lsn="0/1000"), s(60, pending=40, lsn="0/2000"),
                         s(120, pending=30, lsn="0/3000"), s(180, pending=0, lsn="0/4000")])
        self.assertEqual(states, ["HEALTHY_PROCESSING"] * 3 + ["HEALTHY_IDLE"])

    def test_attached_but_not_confirming_is_stalled_after_grace(self):
        states, reasons = run([s(t, pending=10, lsn="0/1000") for t in (0, 30, 60, 89, 91)])
        self.assertEqual(states, ["HEALTHY_PROCESSING"] * 4 + ["STALLED"])
        self.assertIn("no confirmed progress", reasons[-1])

    def test_partition_recovering_then_stalled_while_status_says_running(self):
        # Cycle 04 incident shape: slot detached, status topic still RUNNING, changes pending.
        seq = [s(0)] + [s(t, active=False, pending=500) for t in (10, 60, 99, 100, 300)]
        states, reasons = run(seq)
        self.assertEqual(states, ["HEALTHY_IDLE", "RECOVERING", "RECOVERING", "RECOVERING", "STALLED", "STALLED"])
        self.assertTrue(any("RUNNING but no consumer" in r for r in reasons))

    def test_detached_without_pending_is_degraded_not_stalled(self):
        states, _ = run([s(0)] + [s(t, active=False) for t in (30, 120)])
        self.assertEqual(states, ["HEALTHY_IDLE", "RECOVERING", "DEGRADED_DETACHED"])

    def test_recovery_resets_clocks(self):
        seq = [s(0, active=False, pending=5), s(200, active=False, pending=5), s(210, pending=5, lsn="0/1000"),
               s(220, pending=0, lsn="0/2000")]
        states, _ = run(seq)
        self.assertEqual(states, ["RECOVERING", "STALLED", "RECOVERING", "HEALTHY_IDLE"])

    def test_reattached_then_progressing(self):
        seq = [s(0, active=False, pending=5), s(30, pending=5, lsn="0/1000"), s(40, pending=2, lsn="0/1800"),
               s(200, pending=2, lsn="0/1800")]
        states, _ = run(seq)
        self.assertEqual(states, ["RECOVERING", "RECOVERING", "HEALTHY_PROCESSING", "STALLED"])

    def test_stale_reply_counts_as_detached(self):
        states, _ = run([s(0, reply=500.0, pending=3), s(120, reply=620.0, pending=3)])
        self.assertEqual(states, ["RECOVERING", "STALLED"])

    def test_failed_task_and_missing_slot(self):
        self.assertEqual(run([s(0, rest={"connector": "RUNNING", "tasks": ["FAILED"]})])[0], ["FAILED"])
        self.assertEqual(run([s(0, slot=False)])[0], ["FAILED"])

    def test_capped_scan_counts_as_pending(self):
        states, _ = run([s(0, capped=True), s(100, capped=True)])
        self.assertEqual(states, ["HEALTHY_PROCESSING", "STALLED"])

    def test_idle_after_burst_with_delayed_slot_acknowledgement(self):
        # Cycle 05 smoke part5-C-1: after the burst the slot stayed at 0/1D823D8 with 50 heap changes after it,
        # while Connect had committed offset 0x1D87070 (all 50 delivered). Must stay HEALTHY_IDLE, never STALLED.
        def burst_tail(t):
            x = s(t, pending=50, lsn="0/1D823D8")
            x["pg"].update(delivered_lsn="0/1D87070", undelivered_changes=0)
            return x
        states, reasons = run([s(0, pending=50, lsn="0/1D00000")] + [burst_tail(t) for t in range(10, 4 * 3600, 300)])
        self.assertEqual(states[0], "HEALTHY_PROCESSING")
        self.assertEqual(set(states[1:]), {"HEALTHY_IDLE"})
        self.assertTrue(any("not yet acknowledged" in r for r in reasons))

    def test_undelivered_changes_still_stall(self):
        # The fix must not hide a real stall: changes after the committed offset with no delivery progress.
        def stuck(t):
            x = s(t, pending=80, lsn="0/1000")
            x["pg"].update(delivered_lsn="0/2000", undelivered_changes=30)
            return x
        states, _ = run([stuck(t) for t in (0, 45, 91)])
        self.assertEqual(states, ["HEALTHY_PROCESSING", "HEALTHY_PROCESSING", "STALLED"])

    def test_delivered_offset_progress_counts_as_progress(self):
        def at(t, delivered, undelivered):
            x = s(t, pending=100, lsn="0/1000")
            x["pg"].update(delivered_lsn=delivered, undelivered_changes=undelivered)
            return x
        states, _ = run([at(0, "0/2000", 60), at(60, "0/3000", 30), at(120, "0/4000", 10), at(180, "0/5000", 0)])
        self.assertEqual(states, ["HEALTHY_PROCESSING"] * 3 + ["HEALTHY_IDLE"])

    def test_pg_lsn_literal(self):
        self.assertEqual(cdc.pg_lsn(30961776), "'0/1D87070'")
        self.assertEqual(cdc.pg_lsn((5 << 32) + 16), "'5/10'")
        for bad in (None, "0/10; DROP", -1, True, 1.5):
            self.assertEqual(cdc.pg_lsn(bad), "NULL")

    def test_exit_codes(self):
        self.assertEqual({k: v for k, v in cdc.EXIT.items() if v == 0}, {"HEALTHY_PROCESSING": 0, "HEALTHY_IDLE": 0})
        self.assertEqual(cdc.EXIT["STALLED"], 2)


if __name__ == "__main__":
    unittest.main()
