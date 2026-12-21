"""Server-authoritative dataset capability catalogue (metadata only, no dataset rows).

GET /api/v1/datasets/capabilities requires an authenticated principal. The catalogue is global
metadata (sources, gates, units, capabilities): it carries no tenant or site data, so no tenant scope
applies. If the registry is missing or invalid the route fails closed (503). It never falls back to a
client-side list.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from pipelines.adapters import dataset_registry
from pipelines.realdata.api_contracts import capability_catalogue
from services.api.auth import PrincipalContext, get_principal

ROUTE = "/api/v1/datasets/capabilities"


def build_dataset_router(registry_path=None) -> APIRouter:
    router = APIRouter(tags=["Metadata"])

    @router.get(ROUTE)
    async def get_dataset_capabilities(principal: PrincipalContext = Depends(get_principal)):
        try:
            registry = dataset_registry.load(registry_path) if registry_path else dataset_registry.load()
            body = capability_catalogue(registry)
            body["datasets"] = [
                entry for entry in body["datasets"]
                if (principal.allowed_datasets is None or entry["identity"] in principal.allowed_datasets)
                and (entry.get("is_simulated") or (principal.allowed_products is None and principal.allowed_sites is None))
                and principal.allowed_products != ()
                and principal.allowed_sites != ()
                and principal.allowed_datasets != ()
            ]
        except (OSError, ValueError, KeyError):
            raise HTTPException(status_code=503, detail={"code": "registry_unavailable",
                                                         "message": "Dataset registry unavailable"})
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    return router
