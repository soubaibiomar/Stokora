"""Dataset-specific API response contracts and the server-authoritative capability catalogue.

The catalogue is computed on the server from contracts/datasets/registry.json: selectability is derived
from gate evidence (pipelines.adapters.dataset_registry), never from a client flag. Metric responses
always state dataset, simulation flag, unit and availability. An unavailable or blocked value is `null`
with a reason, never `0`.
"""

from __future__ import annotations

import math

from pipelines.adapters import dataset_registry
from pipelines.realdata import evaluation, units
from pipelines.realdata.field_provenance import business_field_provenance

CATALOGUE_VERSION = 1
AVAILABLE, UNAVAILABLE, BLOCKED = "AVAILABLE", "UNAVAILABLE", "BLOCKED"


def capability_catalogue(registry: dict | None = None) -> dict:
    registry = registry or dataset_registry.load()
    datasets = []
    for entry in dataset_registry.public_view(registry):
        identity = entry["identity"]
        contract = evaluation.CONTRACTS.get(identity)
        datasets.append({
            **entry,
            "field_provenance": business_field_provenance(identity),
            "metric_units": dict(sorted(units.METRIC_UNITS.get(identity, {}).items())),
            "evaluation": None if contract is None else {
                "horizon_days": contract.horizon_days,
                "lookback_days": contract.lookback_days,
                "locked_test": {"start": contract.locked_test.start.isoformat(),
                                "end": contract.locked_test.end.isoformat()},
            },
        })
    return {"catalogue_version": CATALOGUE_VERSION, "registry_version": registry["registry_version"],
            "authority": "server", "datasets": datasets}


def metric_response(dataset_identity: str, metric: str, value: float | None, *, registry: dict | None = None) -> dict:
    registry = registry or dataset_registry.load()
    entry = next((d for d in registry["datasets"] if d["identity"] == dataset_identity), None)
    if entry is None or dataset_identity in dataset_registry.ARCHIVED_IDENTITIES:
        raise LookupError(f"unknown or archived dataset {dataset_identity!r}")
    base = {"dataset_identity": dataset_identity, "is_simulated": entry["is_simulated"], "metric": metric}
    if not dataset_registry.is_selectable(entry, registry):
        if value is not None:
            raise ValueError("a value was produced for a dataset that is not selectable")
        return {**base, "state": BLOCKED, "unit": None, "value": None,
                "reason": entry.get("blocker", "dataset not selectable")}
    try:
        unit = units.metric_unit(dataset_identity, metric)
    except units.MetricUnavailable as exc:
        if value is not None:
            raise ValueError("a value was produced for a metric the source cannot support") from exc
        return {**base, "state": UNAVAILABLE, "unit": None, "value": None, "reason": str(exc)}
    if value is None or not math.isfinite(value):
        return {**base, "state": UNAVAILABLE, "unit": unit, "value": None, "reason": "no value computed"}
    return {**base, "state": AVAILABLE, "unit": unit, "value": value}


def validate_metric_response(obj: dict) -> None:
    keys = {"dataset_identity", "is_simulated", "metric", "state", "unit", "value"}
    if not keys <= set(obj):
        raise ValueError(f"missing {sorted(keys - set(obj))}")
    if obj["state"] == AVAILABLE:
        if obj["value"] is None or obj["unit"] is None:
            raise ValueError("available metric needs a value and a unit")
    elif obj["state"] in (UNAVAILABLE, BLOCKED):
        if obj["value"] is not None or not obj.get("reason"):
            raise ValueError("unavailable metric must have value null and a reason")
    else:
        raise ValueError(f"unknown state {obj['state']!r}")
