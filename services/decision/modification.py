"""CDC F09: pure validation and costing of a human modification of a replenishment recommendation.

No I/O here: the store calls this inside its row-locked transaction, so the checks run on the locked recommendation.
Money is handled in integer minor units (centimes) derived from the exact decimal strings of the optimizer output.
"""

from __future__ import annotations

from typing import Any, Iterable

from services.decision.adapter import compute_canonical_digest
from services.decision.models import to_minor_units

MAX_LINE_UNITS = 1_000_000
MAX_LINES = 250


class ModificationError(ValueError):
    """Invalid modification request; `code` is the stable API error code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def compute_modified_plan(
    recommendations: Iterable[dict[str, Any]],
    lines: list[dict[str, Any]],
    budget_cap_minor: int,
) -> dict[str, Any]:
    """Validate modified quantities against the original recommendation and return the costed final plan.

    Rules (each violation raises ModificationError):
      - at least one line, at most MAX_LINES, product ids unique;
      - every product must belong to the original recommendation (no new products, no cross-decision lines);
      - quantity is an integer in [0, MAX_LINE_UNITS] (bool rejected);
      - a positive quantity respects the supplier MOQ and the order multiple of that product;
      - at least one quantity actually changes (otherwise the user should approve unchanged);
      - final expenditure (all lines, modified or not) stays within the scenario budget cap.
    """
    recs = {str(r["product_id"]): r for r in recommendations}
    if not lines:
        raise ModificationError("empty_modification", "At least one modified line is required")
    if len(lines) > MAX_LINES:
        raise ModificationError("too_many_lines", f"At most {MAX_LINES} modified lines are accepted")

    requested: dict[str, int] = {}
    for ln in lines:
        pid = str(ln.get("product_id", ""))
        qty = ln.get("quantity")
        if pid in requested:
            raise ModificationError("duplicate_product", f"Product {pid} appears more than once")
        if pid not in recs:
            raise ModificationError("product_not_in_recommendation", f"Product {pid} is not part of this recommendation")
        if isinstance(qty, bool) or not isinstance(qty, int):
            raise ModificationError("invalid_quantity", f"Quantity for {pid} must be an integer")
        if qty < 0 or qty > MAX_LINE_UNITS:
            raise ModificationError("quantity_out_of_bounds", f"Quantity for {pid} must be between 0 and {MAX_LINE_UNITS}")
        rec = recs[pid]
        moq = int(rec.get("moq_units", 0) or 0)
        multiple = max(1, int(rec.get("order_multiple", 1) or 1))
        if qty > 0 and qty < moq:
            raise ModificationError("below_supplier_moq", f"Quantity {qty} for {pid} is below the supplier minimum {moq}")
        if qty > 0 and qty % multiple != 0:
            raise ModificationError("not_order_multiple", f"Quantity {qty} for {pid} is not a multiple of {multiple}")
        requested[pid] = qty

    changed: list[dict[str, Any]] = []
    final_lines: list[dict[str, Any]] = []
    original_units = final_units = original_minor = final_minor = 0
    for pid in sorted(recs):
        rec = recs[pid]
        unit_minor = to_minor_units(rec["unit_acquisition_cost"])
        orig = int(rec["recommended_order_qty"])
        new = requested.get(pid, orig)
        o_cost, n_cost = orig * unit_minor, new * unit_minor
        original_units += orig
        final_units += new
        original_minor += o_cost
        final_minor += n_cost
        final_lines.append({"product_id": pid, "quantity": new})
        if new != orig:
            changed.append(
                {
                    "product_id": pid,
                    "original_qty": orig,
                    "modified_qty": new,
                    "unit_cost_minor": unit_minor,
                    "original_line_cost_minor": o_cost,
                    "modified_line_cost_minor": n_cost,
                    "currency": str(rec.get("currency", "MAD")),
                }
            )
    if not changed:
        raise ModificationError("no_modification", "No quantity differs from the recommendation; approve it instead")
    if final_minor > budget_cap_minor:
        raise ModificationError(
            "budget_cap_exceeded",
            f"Modified expenditure {final_minor} exceeds the scenario budget cap {budget_cap_minor} (minor units)",
        )
    return {
        "changed_lines": changed,
        "final_lines": final_lines,
        "original_total_units": original_units,
        "final_total_units": final_units,
        "original_expenditure_minor": original_minor,
        "final_expenditure_minor": final_minor,
        "modified_digest": compute_canonical_digest({"final_lines": final_lines, "final_expenditure_minor": final_minor}),
    }
