"""A database restart leaves dead pooled connections: they must give 503 and be discarded so service recovers."""
import unittest

from fastapi import HTTPException
import pg8000.dbapi as pg_dbapi

from services.api.decision_store import DecisionStore


class _Cursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=None):
        if self.conn.dead:
            raise pg_dbapi.InterfaceError("network error")
        self.conn.executed.append(sql)

    def fetchone(self):
        return (1,)

    def close(self):
        pass


class _Conn:
    def __init__(self, dead=False):
        self.dead, self.closed, self.executed = dead, False, []

    def cursor(self):
        return _Cursor(self)

    def commit(self):
        if self.dead:
            raise pg_dbapi.InterfaceError("network error")

    def rollback(self):
        if self.dead:
            raise pg_dbapi.InterfaceError("network error")

    def close(self):
        self.closed = True


class StalePoolTests(unittest.TestCase):
    def setUp(self):
        self.store = DecisionStore(host="127.0.0.1", port=1, database="x", user="x", password="x", pool_size=4)
        self.stale = [_Conn(dead=True) for _ in range(3)]
        for c in self.stale:
            self.store._pool.put_nowait(c)
        self.fresh = []

        def _open():
            c = _Conn()
            self.fresh.append(c)
            return c

        self.store._open_conn = _open

    def test_dead_pooled_connection_is_503_then_next_request_recovers(self):
        with self.assertRaises(HTTPException) as ctx:
            with self.store.transaction() as (_c, cur):
                cur.execute("SELECT 1")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.detail["code"], "decision_store_unreachable")
        self.assertTrue(all(c.closed for c in self.stale), "every stale idle connection is discarded")
        self.assertTrue(self.store._pool.empty())
        with self.store.transaction() as (_c, cur):  # database is back: a fresh connection serves the request
            cur.execute("SELECT 1")
        self.assertEqual(len(self.fresh), 1)
        self.assertEqual(self.fresh[0].executed, ["SELECT 1"])
        self.assertIs(self.store._pool.get_nowait(), self.fresh[0], "healthy connection returns to the pool")

    def test_application_errors_keep_their_type_and_healthy_connection(self):
        self.store.close()
        with self.assertRaises(ValueError):
            with self.store.transaction() as (_c, cur):
                cur.execute("SELECT 1")
                raise ValueError("business rule")
        self.assertIs(self.store._pool.get_nowait(), self.fresh[0])

    def test_semaphore_released_on_dependency_failure(self):
        for _ in range(10):
            for c in [_Conn(dead=True)]:
                self.store._pool.put_nowait(c)
            with self.assertRaises(HTTPException):
                with self.store.transaction() as (_c, cur):
                    cur.execute("SELECT 1")


if __name__ == "__main__":
    unittest.main()
