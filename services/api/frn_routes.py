"""FreshRetailNet-LT real-data read API (validated Gold snapshot and forecasts).

Server-authoritative gating: every response is refused unless the dataset registry declares the dataset
selectable and the requested pipeline state PASS (`gold_published`, `forecasts_available`). The registry
itself refuses a security_runtime PASS unless the RD2-SEC-01 clearance record is APPROVED and not revoked.

Data: an immutable JSON snapshot exported by pipelines.realdata.frn_serving_export, pinned by the SHA-256 in
its manifest (mismatch -> 503, fail closed). The dataset is public anonymized reference data with no tenant
or site attribute; access still requires an authenticated analytical principal whose dataset scope (when
restricted) includes it. Workload names come from a registry allowlist, never from a free path.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse

from pipelines.adapters import dataset_registry
from services.api.auth import PrincipalContext, enforce_dataset_scope, get_principal

IDENTITY = "freshretailnet_lt"
SNAPSHOT_VERSION = 1
SNAPSHOT_FILE = re.compile(r"frn_snapshot(-[0-9a-f]{16})?\.json")
PREFIX = "/api/v1/frn"
_lock = threading.Lock()
_cache: dict[tuple[str, str], dict] = {}


def _entry(registry_path):
    try:
        registry = dataset_registry.load(registry_path) if registry_path else dataset_registry.load()
    except (OSError, ValueError, KeyError):
        raise HTTPException(status_code=503, detail={"code": "registry_unavailable", "message": "Dataset registry unavailable"})
    entry = next((d for d in registry["datasets"] if d["identity"] == IDENTITY), None)
    if entry is None:
        raise HTTPException(status_code=404, detail={"code": "dataset_unknown", "message": "Unknown dataset"})
    return registry, entry


def _require(entry: dict, registry: dict, state: str) -> None:
    pipeline = entry.get("pipeline_states") or {}
    if not dataset_registry.is_selectable(entry, registry) or pipeline.get(state) != "PASS":
        raise HTTPException(status_code=409, detail={
            "code": "capability_unavailable", "state": pipeline.get(state, "BLOCKED"),
            "message": "Capability not available for this dataset", "capability": state})


def _snapshot(serving_root: Path, workload: str, allowed: list[str]) -> dict:
    if workload not in allowed:
        raise HTTPException(status_code=404, detail={"code": "workload_unknown", "message": "Unknown published workload"})
    folder = serving_root / workload
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if not SNAPSHOT_FILE.fullmatch(str(manifest.get("file", ""))):
            raise ValueError("manifest file name outside the published pattern")
        key = (workload, manifest["sha256"])
        with _lock:
            if key in _cache:
                return _cache[key]
        body = (folder / manifest["file"]).read_bytes()
    except (OSError, ValueError, KeyError):
        raise HTTPException(status_code=503, detail={"code": "snapshot_unavailable", "message": "Published snapshot unavailable"})
    if hashlib.sha256(body).hexdigest() != manifest["sha256"]:
        raise HTTPException(status_code=503, detail={"code": "snapshot_integrity", "message": "Published snapshot failed integrity check"})
    snap = json.loads(body)
    if snap.get("snapshot_version") != SNAPSHOT_VERSION or manifest.get("snapshot_version", SNAPSHOT_VERSION) != SNAPSHOT_VERSION:
        raise HTTPException(status_code=503, detail={"code": "snapshot_incompatible", "message": "Published snapshot version unsupported"})
    if snap.get("dataset_identity") != IDENTITY or snap.get("is_simulated") is not False or snap.get("workload") != workload:
        raise HTTPException(status_code=503, detail={"code": "snapshot_integrity", "message": "Snapshot identity mismatch"})
    snap["_manifest_sha256"] = manifest["sha256"]
    with _lock:
        _cache.clear()
        _cache[key] = snap
    return snap


def build_frn_router(serving_root: Path | None = None, registry_path=None) -> APIRouter:
    router = APIRouter(tags=["FreshRetailNet-LT (real data)"])
    root = Path(serving_root or os.environ.get("STOKORA_FRN_SERVING_DIR", "/data/serving/frn"))

    def context(principal: PrincipalContext, workload: str | None, state: str):
        enforce_dataset_scope(principal, IDENTITY)
        # The published reference aggregates cannot be decomposed by product or operational site.
        if principal.allowed_products is not None or principal.allowed_sites is not None:
            raise HTTPException(status_code=403, detail={
                "code": "aggregate_scope_denied", "message": "Published aggregates cannot be scoped to this grant"})
        registry, entry = _entry(registry_path)
        _require(entry, registry, state)
        serving = entry.get("serving") or {}
        snap = _snapshot(root, workload or serving.get("default_workload", ""), serving.get("published_workloads", []))
        return entry, snap

    def meta(entry, snap) -> dict:
        return {"dataset_identity": IDENTITY, "is_simulated": False, "workload": snap["workload"],
                "source_revision": snap["source_revision"], "sales_unit": snap["sales_unit"],
                "unit_label_fr": entry.get("units", {}).get("sales"), "attribution": snap["attribution"],
                "snapshot_sha256": snap["_manifest_sha256"], "generated_at_utc": snap.get("generated_at_utc"),
                "notes_fr": snap["notes_fr"], "authority": "server"}

    wl = Query(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")

    @router.get(PREFIX + "/overview")
    async def overview(workload: str | None = wl, principal: PrincipalContext = Depends(get_principal)):
        entry, snap = context(principal, workload, "gold_published")
        keys = ("observed", "completeness", "lifecycle", "monthly_stockout", "city_stockout", "category_stockout")
        return JSONResponse({**meta(entry, snap), **{k: snap[k] for k in keys}})

    @router.get(PREFIX + "/sales/daily")
    async def daily(workload: str | None = wl,
                    first_category_id: int | None = Query(default=None, ge=0, le=10_000),
                    city_id: int | None = Query(default=None, ge=0, le=10_000),
                    principal: PrincipalContext = Depends(get_principal)):
        if first_category_id is not None and city_id is not None:
            raise HTTPException(status_code=422, detail={"code": "one_filter", "message": "Filter by category or city, not both"})
        entry, snap = context(principal, workload, "gold_published")
        if first_category_id is not None:
            src, col, val = snap["daily_by_category"], 1, first_category_id
        elif city_id is not None:
            src, col, val = snap["daily_by_city"], 1, city_id
        else:
            src, col, val = snap["daily_total"], None, None
        rows = src["rows"] if col is None else [[r[0], r[2], r[3]] for r in src["rows"] if r[col] == val]
        return JSONResponse({**meta(entry, snap), "filter": {"first_category_id": first_category_id, "city_id": city_id},
                             "columns": ["business_date", "sales_normalized", "observations"], "rows": rows,
                             "missing_dates_are_not_zero": True})

    @router.get(PREFIX + "/rankings")
    async def rankings(workload: str | None = wl, principal: PrincipalContext = Depends(get_principal)):
        entry, snap = context(principal, workload, "gold_published")
        keys = ("top_stores", "top_products", "category_paths", "shared_level3_paths", "demand_patterns")
        return JSONResponse({**meta(entry, snap), **{k: snap[k] for k in keys}})

    @router.get(PREFIX + "/forecasts")
    async def forecasts(workload: str | None = wl, principal: PrincipalContext = Depends(get_principal)):
        entry, snap = context(principal, workload, "forecasts_available")
        if not snap.get("forecasts"):
            raise HTTPException(status_code=409, detail={"code": "capability_unavailable", "state": "NOT TESTED",
                                                         "capability": "forecasts_available",
                                                         "message": "No validated forecast in this snapshot"})
        return JSONResponse({**meta(entry, snap), "forecasts": snap["forecasts"]})

    return router
