"""Missing-date and assortment-history handling for daily series.

A series is the observed dates of one (store, product). Inside the dataset window every calendar day
gets exactly one state; nothing is imputed, and a missing day is never turned into a zero sale.
Lifecycle classes match docs/data/FRESHRETAILNET_LT_SERIES_RECONCILIATION.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

OBSERVED = "observed"
MISSING_INTERNAL = "missing_internal"          # between first and last observation
BEFORE_FIRST_OBSERVATION = "before_first_observation"
AFTER_LAST_OBSERVATION = "after_last_observation"

LIFECYCLES = (
    "complete",
    "incomplete_full_span_with_gaps",
    "newly_introduced",
    "discontinued_or_suspended",
    "introduced_then_discontinued_or_suspended",
)


@dataclass(frozen=True)
class SeriesHistory:
    first: date
    last: date
    observed: frozenset[date]
    window_start: date
    window_end: date

    @classmethod
    def from_dates(cls, dates, window_start: date, window_end: date) -> "SeriesHistory":
        dates = list(dates)
        observed = frozenset(dates)
        if not observed:
            raise ValueError("a series needs at least one observation")
        if len(observed) != len(dates):
            raise ValueError("duplicate observation date")
        if min(observed) < window_start or max(observed) > window_end:
            raise ValueError("observation outside the dataset window")
        return cls(min(observed), max(observed), observed, window_start, window_end)

    def state(self, day: date) -> str:
        if not self.window_start <= day <= self.window_end:
            raise ValueError("date outside the dataset window")
        if day in self.observed:
            return OBSERVED
        if day < self.first:
            return BEFORE_FIRST_OBSERVATION
        if day > self.last:
            return AFTER_LAST_OBSERVATION
        return MISSING_INTERNAL

    @property
    def internal_missing_days(self) -> int:
        return (self.last - self.first).days + 1 - len(self.observed)

    @property
    def lifecycle(self) -> str:
        starts, ends = self.first == self.window_start, self.last == self.window_end
        if starts and ends:
            return "complete" if self.internal_missing_days == 0 else "incomplete_full_span_with_gaps"
        if ends:
            return "newly_introduced"
        if starts:
            return "discontinued_or_suspended"
        return "introduced_then_discontinued_or_suspended"

    def gap_runs(self) -> list[tuple[date, int]]:
        """(first missing day, length) of each internal run of missing days."""
        runs, ordered = [], sorted(self.observed)
        for prev, cur in zip(ordered, ordered[1:]):
            if (cur - prev).days > 1:
                runs.append((prev + timedelta(days=1), (cur - prev).days - 1))
        return runs

    def in_assortment_at(self, day: date) -> bool:
        """Known in the assortment on `day` using only information available on `day`.

        True only if the series was observed on `day`. A missing day is unknown, not "zero sales".
        """
        return day in self.observed

    def observed_as_of(self, origin: date, lookback_days: int) -> list[date]:
        start = origin - timedelta(days=lookback_days - 1)
        return [d for d in sorted(self.observed) if start <= d <= origin]


def grid_decomposition(histories) -> dict:
    """Exact decomposition of absent grid cells (see the reconciliation document)."""
    histories = list(histories)
    if not histories:
        raise ValueError("no series")
    window_start, window_end = histories[0].window_start, histories[0].window_end
    days = (window_end - window_start).days + 1
    out = {"series": len(histories), "grid_cells": len(histories) * days,
           "observed": sum(len(h.observed) for h in histories),
           "internal_missing": sum(h.internal_missing_days for h in histories),
           "before_first": sum((h.first - window_start).days for h in histories),
           "after_last": sum((window_end - h.last).days for h in histories)}
    out["missing"] = out["grid_cells"] - out["observed"]
    if out["missing"] != out["internal_missing"] + out["before_first"] + out["after_last"]:
        raise AssertionError("grid decomposition does not close")
    return out
