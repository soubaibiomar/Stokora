"""Historical CDC replay adapter (FreshRetailNet-LT shape).

Turns validated historical rows into `historical_observation` v1 envelopes, a contract separate from the
transactional events v1 (contracts/events/README.md). The transactional contract stays stable, and history
is never disguised as live sales. Each source row yields two observations: daily sales and hourly
availability. No order, receipt, stock movement, price or amount is ever fabricated.

Properties: deterministic event ids and ordering, idempotent re-application, invalid rows quarantined
with Silver reason codes, the locked eval split refused, and real-source replay refused by the runtime
security gate. Publishing to Kafka is out of scope while that gate is closed.
"""

from __future__ import annotations

import hashlib
import json

from pipelines.adapters import freshretailnet as frn
from pipelines.realdata.evaluation import LockedEvaluationAccess

ENVELOPE = "historical_observation"
ENVELOPE_VERSION = 1
OPERATION = "r"  # replayed historical read: never c/u/d of a business transaction
KIND_SALES = "historical_sales_observation"
KIND_AVAILABILITY = "historical_hourly_availability_observation"
KINDS = (KIND_SALES, KIND_AVAILABILITY)
FORBIDDEN_FIELDS = {"quantity", "quantity_signed", "unit_price_minor", "currency", "purchase_order_id",
                    "supplier_id", "receipt_id", "stock_level"}


def _event_id(dataset: str, revision: str, split: str, store: int, product: int, day: str, kind: str) -> str:
    raw = "|".join([dataset, revision, split, str(store), str(product), day, kind])
    return hashlib.sha256(raw.encode()).hexdigest()


def build_replay(rows, *, dataset_identity: str, revision: str, split: str, is_simulated: bool,
                 allow_locked_split: bool = False) -> dict:
    """Return {"events": [...], "quarantine": [...]} for one source split."""
    if not is_simulated:
        frn.require_real_data_runtime_clearance()
    if split == "eval" and not allow_locked_split:
        raise LockedEvaluationAccess("the publisher eval split is the locked final test; it is not replayed")
    if split not in frn.SPLITS:
        raise ValueError(f"unknown split {split!r}")
    rows = list(rows)
    duplicates = frn.duplicate_keys(rows)
    events, quarantine = [], []
    for index, row in enumerate(rows):
        key = (row.get("split"), row.get("store_id"), row.get("product_id"), row.get("dt"))
        result = frn.evaluate_row(row)
        reasons = list(result["reasons"]) + (["DUPLICATE_KEY"] if key in duplicates else [])
        if reasons:
            quarantine.append({"row": index, "reasons": reasons})
            continue
        common = {"envelope": ENVELOPE, "version": ENVELOPE_VERSION, "operation": OPERATION,
                  "dataset_identity": dataset_identity, "source_revision": revision, "source_split": split,
                  "store_id": row["store_id"], "product_id": row["product_id"],
                  "business_date": result["business_date"], "is_simulated": is_simulated}
        events.append({**common, "kind": KIND_SALES,
                       "payload": {"sales": row["sale_amount"], "sales_unit": frn.SALES_UNIT,
                                   "sales_state": result["sales_state"]}})
        events.append({**common, "kind": KIND_AVAILABILITY,
                       "payload": {"hours_stock_status": list(row["hours_stock_status"]),
                                   "stockout_hours_business": result["stockout_hours_business"],
                                   "censoring_class": result["censoring_class"]}})
    events.sort(key=lambda e: (e["business_date"], e["store_id"], e["product_id"], KINDS.index(e["kind"])))
    for sequence, event in enumerate(events, start=1):
        event["event_id"] = _event_id(dataset_identity, revision, split, event["store_id"], event["product_id"],
                                      event["business_date"], event["kind"])
        event["sequence"] = sequence
        validate_event(event)
    return {"events": events, "quarantine": quarantine}


def validate_event(event: dict) -> None:
    required = {"envelope", "version", "operation", "dataset_identity", "source_revision", "source_split",
                "store_id", "product_id", "business_date", "is_simulated", "kind", "payload", "event_id", "sequence"}
    missing = required - set(event)
    if missing:
        raise ValueError(f"missing fields {sorted(missing)}")
    if event["envelope"] != ENVELOPE or event["version"] != ENVELOPE_VERSION or event["operation"] != OPERATION:
        raise ValueError("not a historical_observation v1 replay event")
    if event["kind"] not in KINDS:
        raise ValueError(f"forbidden kind {event['kind']!r}")
    leaked = FORBIDDEN_FIELDS & (set(event) | set(event["payload"]))
    if leaked:
        raise ValueError(f"fabricated transactional fields {sorted(leaked)}")


def apply_replay(state: dict, events) -> dict:
    """Idempotent consumer: (identity, store, product, date, kind) -> payload, keyed by event_id.

    Re-applying an event with the same id and content is a no-op. Same id with different content is
    rejected as a collision, never overwritten.
    """
    state = dict(state)
    for event in events:
        validate_event(event)
        digest = hashlib.sha256(json.dumps(event["payload"], sort_keys=True).encode()).hexdigest()
        previous = state.get(event["event_id"])
        if previous is not None and previous["digest"] != digest:
            raise ValueError(f"event id collision with different content: {event['event_id']}")
        state[event["event_id"]] = {"digest": digest, "kind": event["kind"],
                                    "key": (event["store_id"], event["product_id"], event["business_date"]),
                                    "payload": event["payload"]}
    return state
