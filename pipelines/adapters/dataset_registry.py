"""Dataset registry contract: which data sources exist and which may be selected.

Selection is derived from gate evidence, never from a free flag: a dataset is selectable only when
every required gate is PASS. M5 is archived and can never be selectable.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "contracts" / "datasets" / "registry.json"
ARCHIVED_IDENTITIES = frozenset({"m5"})
GATE_STATES = {"PASS", "FAIL", "BLOCKED", "NOT TESTED", "PLANNED", "N/A", "PARTIAL"}


class RegistryError(ValueError):
    pass


def load(path: Path = REGISTRY) -> dict:
    registry = json.loads(path.read_text(encoding="utf-8"))
    identities = [d["identity"] for d in registry["datasets"]]
    if len(identities) != len(set(identities)):
        raise RegistryError("Duplicate dataset identity.")
    for dataset in registry["datasets"]:
        for gate, state in dataset["gates"].items():
            if state not in GATE_STATES:
                raise RegistryError(f"{dataset['identity']}: invalid state {state!r} for gate {gate}.")
        if dataset.get("selectable") and not is_selectable(dataset, registry):
            raise RegistryError(f"{dataset['identity']}: declared selectable without passing gates.")
        if not dataset.get("is_simulated") and dataset["gates"].get("security_runtime") == "PASS":
            _require_runtime_approval(dataset["identity"])
        _check_pipeline_states(dataset)
    return registry


# Separate capability states, each backed by its own gate: a dataset is never "operational" as a block.
PIPELINE_STATES = ("dataset_verified", "runtime_cleared", "bronze_available", "silver_available",
                   "gold_published", "forecasts_available", "historical_replay_available")
STATE_PREREQUISITES = {
    "runtime_cleared": ("security_runtime",),
    "bronze_available": ("security_runtime", "bronze"),
    "silver_available": ("security_runtime", "bronze", "silver"),
    "gold_published": ("security_runtime", "bronze", "silver", "gold_publication"),
    "forecasts_available": ("security_runtime", "bronze", "silver", "gold_publication", "forecasting"),
    "historical_replay_available": ("security_runtime", "bronze", "silver", "historical_replay"),
    "dataset_verified": ("acquisition", "license", "profiling"),
}


def _require_runtime_approval(identity: str) -> None:
    """A real dataset may claim security_runtime PASS only while the owner clearance record is APPROVED and not
    revoked. The record is the single authority; the registry cannot grant it on its own (fail closed)."""
    from pipelines.security import runtime_clearance as rc
    try:
        record = rc.load_record()
    except rc.ClearanceError as error:
        raise RegistryError(f"{identity}: security_runtime PASS without a readable clearance record.") from error
    if record.get("issue") != rc.ISSUE or record.get("status") != "APPROVED" or record.get("revoked") is not False:
        raise RegistryError(f"{identity}: security_runtime PASS but the runtime clearance is not APPROVED.")


def _check_pipeline_states(dataset: dict) -> None:
    states = dataset.get("pipeline_states")
    if states is None:
        return
    for name, state in states.items():
        if name not in STATE_PREREQUISITES or state not in GATE_STATES:
            raise RegistryError(f"{dataset['identity']}: invalid pipeline state {name}={state!r}.")
        if state == "PASS" and any(dataset["gates"].get(g) != "PASS" for g in STATE_PREREQUISITES[name]):
            raise RegistryError(f"{dataset['identity']}: {name} PASS without its prerequisite gates.")


def is_selectable(dataset: dict, registry: dict) -> bool:
    if dataset["identity"] in ARCHIVED_IDENTITIES or dataset.get("lifecycle") == "ARCHIVED":
        return False
    return all(dataset["gates"].get(g) == "PASS" for g in registry["required_gates_for_selection"])


def selectable_identities(registry: dict | None = None) -> list[str]:
    registry = registry or load()
    return [d["identity"] for d in registry["datasets"] if is_selectable(d, registry)]


def public_view(registry: dict | None = None) -> list[dict]:
    """Fields safe to expose to the UI (no paths, no evidence locations)."""
    registry = registry or load()
    keep = ("identity", "label_fr", "kind", "is_simulated", "lifecycle", "license", "units", "capabilities", "blocker",
            "pipeline_states")
    return [{**{k: d[k] for k in keep if k in d}, "selectable": is_selectable(d, registry)}
            for d in registry["datasets"] if d["identity"] not in ARCHIVED_IDENTITIES]
