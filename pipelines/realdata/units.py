"""Source-specific metric units.

Every published metric carries the unit of its dataset. Absolute metrics are not comparable across
datasets with different sales units; only scale-free ratios are, and only qualitatively.
A metric whose unit is UNAVAILABLE must be served as unavailable, never as zero.
"""

from __future__ import annotations

UNAVAILABLE = "UNAVAILABLE"
RATIO = "ratio"

SALES_UNITS = {
    "synthetic_demo": "units_simulated",
    "freshretailnet_lt": "normalized_sales_index",
}

_COMMON_RATIOS = {"wape": RATIO, "mase": RATIO, "stockout_frequency": RATIO, "availability_rate": RATIO,
                  "f1": RATIO, "negative_rate": RATIO}

METRIC_UNITS = {
    "synthetic_demo": {
        **_COMMON_RATIOS, "sales": "units_simulated", "mae": "units_simulated", "rmse": "units_simulated",
        "bias": "units_simulated", "revenue": "MAD_simulated", "stock_value": "MAD_simulated",
        "overstock_units": "units_simulated", "turnover": RATIO, "purchase_quantity": "units_simulated",
    },
    "freshretailnet_lt": {
        **_COMMON_RATIOS, "sales": "normalized_sales_index", "mae": "normalized_sales_index",
        "rmse": "normalized_sales_index", "bias": "normalized_sales_index",
        # No price, cost, stock level, supplier or receipt in the source.
        "revenue": UNAVAILABLE, "stock_value": UNAVAILABLE, "overstock_units": UNAVAILABLE,
        "turnover": UNAVAILABLE, "purchase_quantity": UNAVAILABLE,
    },
}

PHYSICAL_OR_MONEY = ("units", "MAD", "USD", "EUR", "each", "kg")


class MetricUnavailable(LookupError):
    pass


def metric_unit(dataset_identity: str, metric: str) -> str:
    try:
        unit = METRIC_UNITS[dataset_identity][metric]
    except KeyError:
        raise MetricUnavailable(f"{dataset_identity}: metric {metric!r} has no declared unit") from None
    if unit == UNAVAILABLE:
        raise MetricUnavailable(f"{dataset_identity}: {metric} is not computable from this source")
    return unit


def comparable(metric: str, dataset_a: str, dataset_b: str) -> bool:
    """True only if both datasets express `metric` in the same available unit."""
    try:
        return metric_unit(dataset_a, metric) == metric_unit(dataset_b, metric)
    except MetricUnavailable:
        return False
