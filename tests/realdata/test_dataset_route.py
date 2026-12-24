"""API route test for the server-authoritative dataset catalogue (runs in the API image, metadata only)."""

import asyncio
import json
from pathlib import Path
import tempfile
import unittest

from fastapi import HTTPException
from starlette.requests import Request

from services.api import dataset_routes
from services.api.auth import PrincipalContext, get_principal

UNRESTRICTED = PrincipalContext("test", "SIM_A", ("analyst",), None, None, None)


def endpoint(router):
    (route,) = [r for r in router.routes if r.path == dataset_routes.ROUTE]
    return route


def request(headers=None):
    scope = {"type": "http", "method": "GET", "path": dataset_routes.ROUTE, "query_string": b"",
             "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]}
    return Request(scope)


class DatasetRouteTests(unittest.TestCase):
    def test_route_registered_and_authenticated(self):
        from services.api.app import create_app
        app = create_app()
        self.assertIn(dataset_routes.ROUTE, app.openapi()["paths"])  # works with lazily included routers
        route = endpoint(dataset_routes.build_dataset_router())
        self.assertIn(get_principal, [d.call for d in route.dependant.dependencies])
        with self.assertRaises(HTTPException) as ctx:
            get_principal(request())
        self.assertEqual(ctx.exception.status_code, 401)

    def test_catalogue_body_and_no_store(self):
        route = endpoint(dataset_routes.build_dataset_router())
        response = asyncio.run(route.endpoint(principal=UNRESTRICTED))
        self.assertEqual(response.headers["cache-control"], "no-store")
        body = json.loads(response.body)
        self.assertEqual(body["authority"], "server")
        selectable = {d["identity"]: d["selectable"] for d in body["datasets"]}
        self.assertEqual(selectable, {"synthetic_demo": True, "freshretailnet_lt": True, "rts_mendeley": False})

    def test_missing_registry_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            route = endpoint(dataset_routes.build_dataset_router(Path(tmp) / "absent.json"))
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(route.endpoint(principal=UNRESTRICTED))
            self.assertEqual(ctx.exception.status_code, 503)
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json")
            route = endpoint(dataset_routes.build_dataset_router(bad))
            with self.assertRaises(HTTPException):
                asyncio.run(route.endpoint(principal=UNRESTRICTED))

    def test_restricted_catalogue_only_lists_usable_datasets(self):
        route = endpoint(dataset_routes.build_dataset_router())
        scoped = PrincipalContext("test", "SIM_A", ("analyst",), None, None, ("P1",))
        body = json.loads(asyncio.run(route.endpoint(principal=scoped)).body)
        self.assertEqual([item["identity"] for item in body["datasets"]], ["synthetic_demo"])

    def test_published_simulator_grant_lists_only_the_synthetic_source(self):
        route = endpoint(dataset_routes.build_dataset_router())
        for granted, expected in (
            (("simulator:sim-spec-v1-seasonal_ml-42",), ["synthetic_demo"]),
            (("synthetic_demo",), ["synthetic_demo"]),
            (("freshretailnet_lt",), ["freshretailnet_lt"]),
            (("simulator:other",), []),
            (("unrelated",), []),
        ):
            with self.subTest(granted=granted):
                scoped = PrincipalContext("test", "SIM_A", ("analyst",), None, granted, None)
                body = json.loads(asyncio.run(route.endpoint(principal=scoped)).body)
                self.assertEqual([item["identity"] for item in body["datasets"]], expected)

    def test_empty_site_or_dataset_scope_denies_all_datasets(self):
        route = endpoint(dataset_routes.build_dataset_router())
        for empty_ctx in (
            PrincipalContext("test", "SIM_A", ("analyst",), (), None, None),
            PrincipalContext("test", "SIM_A", ("analyst",), None, (), None),
        ):
            body = json.loads(asyncio.run(route.endpoint(principal=empty_ctx)).body)
            self.assertEqual(body["datasets"], [])


if __name__ == "__main__":
    unittest.main()
