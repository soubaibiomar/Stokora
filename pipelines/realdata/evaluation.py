"""Dataset-specific chronological evaluation contracts.

A contract fixes, per dataset: the history usable for fitting and model selection, the validation
cutoffs (last history day; targets are cutoff+1..cutoff+horizon), the horizon and the locked final test. Selection code must call
`guard_selection_dates` on every date it reads; a locked-test date raises `LockedEvaluationAccess`.
The locked test is evaluated once, by `final_evaluation_window`, after a model is frozen.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


class ContractError(ValueError):
    pass


class LockedEvaluationAccess(ContractError):
    """Raised when model selection touches the locked final test."""


@dataclass(frozen=True)
class LockedTest:
    start: date
    end: date
    source: str  # where the locked rows come from (publisher split or internal window)

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


@dataclass(frozen=True)
class EvaluationContract:
    dataset_identity: str
    history_start: date
    history_end: date
    lookback_days: int
    horizon_days: int
    validation_cutoffs: tuple[date, ...]
    locked_test: LockedTest
    selection_metric: str
    is_simulated: bool

    def validate(self) -> "EvaluationContract":
        if not self.history_start < self.history_end:
            raise ContractError("history window is empty")
        if self.horizon_days < 1 or self.lookback_days < 1:
            raise ContractError("horizon and lookback must be positive")
        if not self.validation_cutoffs:
            raise ContractError("at least one validation cutoff is required")
        if list(self.validation_cutoffs) != sorted(set(self.validation_cutoffs)):
            raise ContractError("validation cutoffs must be unique and chronological")
        for cutoff in self.validation_cutoffs:
            if cutoff - timedelta(days=self.lookback_days - 1) < self.history_start:
                raise ContractError(f"cutoff {cutoff} lookback starts before the history window")
            if cutoff + timedelta(days=self.horizon_days) > self.history_end:
                raise ContractError(f"cutoff {cutoff} targets leave the history window")
        if self.locked_test.start <= self.history_end:
            raise ContractError("locked test must start strictly after the history window")
        if self.locked_test.end < self.locked_test.start:
            raise ContractError("locked test window is empty")
        return self

    def target_dates(self, cutoff: date) -> list[date]:
        return [cutoff + timedelta(days=h) for h in range(1, self.horizon_days + 1)]

    def lookback_dates(self, cutoff: date) -> list[date]:
        return [cutoff - timedelta(days=k) for k in range(self.lookback_days - 1, -1, -1)]

    def guard_selection_dates(self, dates) -> None:
        for day in dates:
            if self.locked_test.contains(day):
                raise LockedEvaluationAccess(
                    f"{self.dataset_identity}: {day.isoformat()} belongs to the locked final test")
            if day > self.history_end:
                raise LockedEvaluationAccess(
                    f"{self.dataset_identity}: {day.isoformat()} is after the selection history")

    def final_evaluation_window(self, *, model_frozen: bool) -> tuple[date, date]:
        """Locked test bounds, released only once the selected model is frozen."""
        if not model_frozen:
            raise LockedEvaluationAccess("the locked test is released only after model selection is frozen")
        return self.locked_test.start, self.locked_test.end


def _daily(start: date, end: date) -> tuple[date, ...]:
    return tuple(start + timedelta(days=i) for i in range((end - start).days + 1))


CONTRACTS: dict[str, EvaluationContract] = {
    # Publisher train 2023-06-05..2025-07-13; publisher eval 2025-07-14..2025-07-20 is the locked test.
    # Validation folds A and B are those of the host baseline study (docs/ml/REAL_DATA_MODEL_EVALUATION.md).
    "freshretailnet_lt": EvaluationContract(
        dataset_identity="freshretailnet_lt",
        history_start=date(2023, 6, 5), history_end=date(2025, 7, 13),
        lookback_days=28, horizon_days=7,
        validation_cutoffs=(date(2025, 6, 29), date(2025, 7, 6)),
        locked_test=LockedTest(date(2025, 7, 14), date(2025, 7, 20), "publisher split `eval` (70,000 rows)"),
        selection_metric="wape", is_simulated=False,
    ).validate(),
    # Frozen STEP 07 synthetic windows (pipelines/ml/run_baselines.WINDOWS). STEP 07 "origin" = first target day =
    # cutoff + 1: validation origins Apr 1..24 2024 -> cutoffs Mar 31..Apr 23; locked test targets in May 2024.
    "synthetic_demo": EvaluationContract(
        dataset_identity="synthetic_demo",
        history_start=date(2024, 1, 6) - timedelta(days=27), history_end=date(2024, 4, 30),
        lookback_days=28, horizon_days=7,
        validation_cutoffs=_daily(date(2024, 3, 31), date(2024, 4, 23)),
        locked_test=LockedTest(date(2024, 5, 1), date(2024, 5, 31), "frozen STEP 07 test window"),
        selection_metric="mae", is_simulated=True,
    ).validate(),
}


def contract_for(dataset_identity: str) -> EvaluationContract:
    try:
        return CONTRACTS[dataset_identity]
    except KeyError:
        raise ContractError(f"no evaluation contract for dataset {dataset_identity!r}") from None
