"""An unreachable decision database is a dependency outage (503), never an internal error (500)."""
import unittest

from fastapi import HTTPException

from services.api.decision_store import DecisionStore


class UnreachableDecisionStoreTests(unittest.TestCase):
    def test_unreachable_database_is_503_and_releases_the_pool_slot(self):
        store = DecisionStore(host="127.0.0.1", port=1, database="x", user="x", password="x", pool_size=2)
        for _ in range(5):  # more attempts than pool slots: a leaked semaphore would end in db_pool_exhausted
            with self.assertRaises(HTTPException) as ctx:
                with store.transaction():
                    pass
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertEqual(ctx.exception.detail["code"], "decision_store_unreachable")


if __name__ == "__main__":
    unittest.main()
