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
    return registry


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
    keep = ("identity", "label_fr", "kind", "is_simulated", "lifecycle", "license", "units", "capabilities", "blocker")
    return [{**{k: d[k] for k in keep if k in d}, "selectable": is_selectable(d, registry)}
            for d in registry["datasets"] if d["identity"] not in ARCHIVED_IDENTITIES]
