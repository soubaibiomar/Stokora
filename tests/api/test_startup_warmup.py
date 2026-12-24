"""D-06: /health/ready stays 503 while the startup warmup runs; the warmup is bounded and never blocks readiness forever."""

import threading
import time
from types import SimpleNamespace
import unittest

from services.api.warmup import StartupWarmup, warmup_steps
from tests.api.test_readiness_and_currency import get_ready


def wait_until(condition, timeout_s=5):
    deadline = time.monotonic() + timeout_s
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


class StartupWarmupTests(unittest.TestCase):
    def start(self, steps, timeout_s=30):
        warmup = StartupWarmup(None, None, timeout_s=timeout_s, steps=lambda *_: iter(steps))
        warmup.start()
        return warmup

    def test_readiness_waits_for_the_warmup(self):
        release = threading.Event()
        self.addCleanup(release.set)
        warmup = self.start([("slow", lambda: release.wait(10))])
        status, body = get_ready(None, warmup=warmup)
        self.assertEqual(status, 503)
        self.assertEqual(body["error"]["components"], {"snapshot": "warming", "database": "not_configured"})
        release.set()
        self.assertTrue(wait_until(lambda: not warmup.in_progress))
        self.assertEqual(get_ready(None, warmup=warmup)[0], 200)

    def test_missing_snapshot_is_reported_as_unavailable_not_warming(self):
        status, body = get_ready(None, snapshot=False, warmup=SimpleNamespace(in_progress=True))
        self.assertEqual((status, body["error"]["components"]["snapshot"]), (503, "unavailable"))

    def test_deadline_releases_readiness_and_skips_the_remaining_steps(self):
        release, ran = threading.Event(), []
        self.addCleanup(release.set)
        warmup = self.start([("slow", lambda: release.wait(10)), ("next", lambda: ran.append(1))], timeout_s=0.1)
        self.assertTrue(wait_until(lambda: not warmup.in_progress, 2))
        release.set()
        self.assertTrue(warmup._finished.wait(5))
        self.assertEqual(ran, [])

    def test_failed_step_does_not_stop_the_others(self):
        ran = []
        warmup = self.start([("bad", lambda: 1 / 0), ("good", lambda: ran.append(1))])
        self.assertTrue(warmup._finished.wait(5))
        self.assertEqual(ran, [1])

    def test_no_snapshot_ends_at_once(self):
        def unavailable(dataset=None):
            raise RuntimeError("no snapshot")

        warmup = StartupWarmup(SimpleNamespace(_current_manifest_sync=unavailable), None, steps=warmup_steps)
        warmup.start()
        self.assertTrue(warmup._finished.wait(5))
        self.assertFalse(warmup.in_progress)

    def test_zero_timeout_disables_the_warmup(self):
        ran = []
        warmup = self.start([("step", lambda: ran.append(1))], timeout_s=0)
        self.assertFalse(warmup.in_progress)
        self.assertEqual(ran, [])


if __name__ == "__main__":
    unittest.main()
