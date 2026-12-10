"""Seven-day forecast and seasonal prediction eligibility.

Eligibility at a cutoff uses only what is known at that cutoff (presence of observations up to C).
Scoring eligibility additionally needs the target days to be observed: it reads target *presence*,
never target values, and refuses locked-test targets during model selection.
Every refusal carries explicit reason codes; nothing is silently dropped or zero-filled.
"""

from __future__ import annotations

from datetime import date, timedelta

from pipelines.realdata.evaluation import EvaluationContract
from pipelines.realdata.history import SeriesHistory

SEASON_LAG_DAYS = 364  # same weekday one year earlier


def forecast_eligibility(history: SeriesHistory, cutoff: date, contract: EvaluationContract,
                         *, min_observed_lookback: int | None = None) -> list[str]:
    """Reasons a 7-day forecast may not be issued at `cutoff` (empty list = eligible)."""
    need = contract.lookback_days if min_observed_lookback is None else min_observed_lookback
    if not 1 <= need <= contract.lookback_days:
        raise ValueError("min_observed_lookback must be within the lookback")
    reasons = []
    if cutoff < history.window_start or cutoff > history.window_end:
        reasons.append("CUTOFF_OUTSIDE_DATASET")
        return reasons
    if history.first > cutoff:
        return ["NOT_YET_INTRODUCED"]
    if cutoff not in history.observed:
        reasons.append("ABSENT_AT_CUTOFF")  # missing or after last observation: status unknown at C
    if (cutoff - history.first).days + 1 < contract.lookback_days:
        reasons.append("SHORT_TENURE")
    if len(history.observed_as_of(cutoff, contract.lookback_days)) < need:
        reasons.append("INSUFFICIENT_OBSERVED_HISTORY")
    return reasons


def scoring_eligibility(history: SeriesHistory, cutoff: date, contract: EvaluationContract,
                        *, final_evaluation: bool = False, **kwargs) -> list[str]:
    reasons = forecast_eligibility(history, cutoff, contract, **kwargs)
    targets = contract.target_dates(cutoff)
    if not final_evaluation and any(contract.locked_test.contains(d) or d > contract.history_end for d in targets):
        reasons.append("TARGET_IN_LOCKED_TEST")
    elif not all(d in history.observed for d in targets):
        reasons.append("TARGET_DAYS_MISSING")
    return reasons


def seasonal_eligibility(history: SeriesHistory, cutoff: date, *, horizon_days: int = 7,
                         cycles: int = 2, min_coverage: float = 0.8) -> list[str]:
    """Reasons a seasonal (year-over-year) prediction is not supported for the target week."""
    if cycles < 1 or not 0 < min_coverage <= 1:
        raise ValueError("invalid seasonal requirement")
    targets = [cutoff + timedelta(days=h) for h in range(1, horizon_days + 1)]
    if targets[0] - timedelta(days=SEASON_LAG_DAYS * cycles) < history.window_start:
        return ["DATASET_SHORTER_THAN_REQUIRED_CYCLES"]
    reasons = []
    for k in range(1, cycles + 1):
        prior = [d - timedelta(days=SEASON_LAG_DAYS * k) for d in targets]
        coverage = sum(1 for d in prior if d in history.observed and d <= cutoff) / len(prior)
        if coverage == 0:
            reasons.append(f"NO_PRIOR_SEASON_{k}")
        elif coverage < min_coverage:
            reasons.append(f"LOW_PRIOR_SEASON_COVERAGE_{k}")
    return reasons
