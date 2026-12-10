"""Point-in-time and stockout-aware feature contracts.

Features at a cutoff C use only observations with business_date <= C, and, when an observation carries
`available_at`, only those available at or before `as_of` (default: end of day C). Missing days are
counted, never filled with zero. Censored days (>= 1 stockout hour in the business window) are flagged:
their sales are a lower bound on demand, so they never enter `mean_uncensored_28`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

LOOKBACK = 28
LAGS = (1, 7, 14)
BUSINESS_HOURS = 16
MIN_UNCENSORED_DAYS = 7

# name -> (unit kind, definition). Unit kind "sales" resolves to the dataset sales unit (units.py).
FEATURE_CONTRACT = {
    **{f"lag_{k}": ("sales", f"sales on C-{k - 1}; null if that day is missing") for k in LAGS},
    **{f"lag_{k}_censored": ("flag", f"C-{k - 1} had >= 1 stockout hour; null if missing") for k in LAGS},
    "observed_days_28": ("days", "observed days in C-27..C"),
    "missing_days_28": ("days", "28 - observed_days_28 (missing, never zero sales)"),
    "censored_days_28": ("days", "observed days in C-27..C with >= 1 stockout hour"),
    "mean_observed_28": ("sales", "mean sales over observed days, censored included; null if none"),
    "mean_uncensored_28": ("sales", f"mean over uncensored observed days; null if < {MIN_UNCENSORED_DAYS}"),
    "stockout_hour_share_28": ("ratio", "stockout hours / (16 x observed days); null if none"),
    "censored_zero_days_28": ("days", "observed days with zero sales and >= 1 stockout hour"),
}


@dataclass(frozen=True)
class Observation:
    business_date: date
    sales: float
    stockout_hours_business: int
    available_at: datetime | None = None

    def __post_init__(self):
        if self.sales < 0:
            raise ValueError("negative sales")
        if not 0 <= self.stockout_hours_business <= BUSINESS_HOURS:
            raise ValueError("stockout hours outside the business window")

    @property
    def censored(self) -> bool:
        return self.stockout_hours_business > 0


def visible(observations, cutoff: date, as_of: datetime | None = None) -> list[Observation]:
    """Observations an analyst could have seen at the end of `cutoff` (or at `as_of`)."""
    as_of = as_of or datetime.combine(cutoff, time.max)
    if as_of.date() < cutoff:
        raise ValueError("as_of precedes the cutoff day")
    out = [o for o in observations if o.business_date <= cutoff
           and (o.available_at is None or o.available_at <= as_of)]
    days = [o.business_date for o in out]
    if len(days) != len(set(days)):
        raise ValueError("duplicate observation date")
    return out


def point_in_time_features(observations, cutoff: date, as_of: datetime | None = None) -> dict:
    by_day = {o.business_date: o for o in visible(observations, cutoff, as_of)}
    window = [cutoff - timedelta(days=k) for k in range(LOOKBACK)]
    seen = [by_day[d] for d in window if d in by_day]
    uncensored = [o.sales for o in seen if not o.censored]
    out = {}
    for k in LAGS:
        o = by_day.get(cutoff - timedelta(days=k - 1))
        out[f"lag_{k}"] = o.sales if o else None
        out[f"lag_{k}_censored"] = o.censored if o else None
    out.update({
        "observed_days_28": len(seen),
        "missing_days_28": LOOKBACK - len(seen),
        "censored_days_28": sum(1 for o in seen if o.censored),
        "mean_observed_28": sum(o.sales for o in seen) / len(seen) if seen else None,
        "mean_uncensored_28": sum(uncensored) / len(uncensored) if len(uncensored) >= MIN_UNCENSORED_DAYS else None,
        "stockout_hour_share_28": (sum(o.stockout_hours_business for o in seen) / (BUSINESS_HOURS * len(seen))
                                   if seen else None),
        "censored_zero_days_28": sum(1 for o in seen if o.censored and o.sales == 0),
    })
    if set(out) != set(FEATURE_CONTRACT):
        raise AssertionError("feature output drifted from FEATURE_CONTRACT")
    return out
