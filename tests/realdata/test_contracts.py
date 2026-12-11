"""Dataset-specific contract tests. Project-authored synthetic fixtures only (no real rows)."""

import copy
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest

from pipelines.adapters import dataset_registry, freshretailnet as frn
from pipelines.realdata import api_contracts, eligibility, evaluation, features, history, replay, units

D = date


def days(start, n):
    return [start + timedelta(days=i) for i in range(n)]


class EvaluationContractTests(unittest.TestCase):
    def test_frn_contract_matches_publisher_splits(self):
        c = evaluation.contract_for("freshretailnet_lt")
        self.assertEqual((c.history_start, c.history_end), (D(2023, 6, 5), D(2025, 7, 13)))
        self.assertEqual((c.locked_test.start, c.locked_test.end), (D(2025, 7, 14), D(2025, 7, 20)))
        self.assertEqual(c.target_dates(D(2025, 7, 6))[-1], c.history_end)
        self.assertEqual(c.lookback_dates(D(2025, 6, 29))[0], D(2025, 6, 2))
        self.assertFalse(c.is_simulated)

    def test_synthetic_windows_match_frozen_step07_cutoffs(self):
        # run_baselines.WINDOWS = (2024-01-06, 2024-04-01, 2024-05-01, 2024-05-31); not imported (needs pyspark).
        c = evaluation.contract_for("synthetic_demo")
        self.assertEqual(c.validation_cutoffs[0] + timedelta(days=1), D(2024, 4, 1))  # STEP 07 validation start
        self.assertEqual(c.target_dates(c.validation_cutoffs[-1])[-1], D(2024, 4, 30))
        self.assertEqual((c.locked_test.start, c.locked_test.end), (D(2024, 5, 1), D(2024, 5, 31)))

    def test_selection_cannot_touch_locked_test(self):
        c = evaluation.contract_for("freshretailnet_lt")
        c.guard_selection_dates(days(D(2025, 6, 2), 42))
        for bad in (D(2025, 7, 14), D(2025, 7, 20), D(2025, 8, 1)):
            with self.assertRaises(evaluation.LockedEvaluationAccess):
                c.guard_selection_dates([bad])
        with self.assertRaises(evaluation.LockedEvaluationAccess):
            c.final_evaluation_window(model_frozen=False)
        self.assertEqual(c.final_evaluation_window(model_frozen=True), (D(2025, 7, 14), D(2025, 7, 20)))

    def test_invalid_contracts_rejected(self):
        base = evaluation.contract_for("freshretailnet_lt")
        bad = [
            dict(locked_test=evaluation.LockedTest(D(2025, 7, 13), D(2025, 7, 20), "x")),   # overlaps history
            dict(validation_cutoffs=(D(2025, 7, 7),)),                                    # targets leave history
            dict(validation_cutoffs=(D(2025, 7, 6), D(2025, 6, 29))),                     # not chronological
            dict(validation_cutoffs=(D(2023, 6, 10),)),                                   # lookback before start
        ]
        for change in bad:
            with self.assertRaises(evaluation.ContractError):
                evaluation.EvaluationContract(**{**base.__dict__, **change}).validate()
        with self.assertRaises(evaluation.ContractError):
            evaluation.contract_for("m5")


class HistoryTests(unittest.TestCase):
    W0, W1 = D(2025, 1, 1), D(2025, 1, 20)

    def h(self, dates):
        return history.SeriesHistory.from_dates(dates, self.W0, self.W1)

    def test_lifecycle_classes_are_exhaustive_and_exclusive(self):
        full = days(self.W0, 20)
        cases = {
            "complete": full,
            "incomplete_full_span_with_gaps": [d for d in full if d.day not in (5, 6)],
            "newly_introduced": full[4:],
            "discontinued_or_suspended": full[:15],
            "introduced_then_discontinued_or_suspended": full[3:12],
        }
        for expected, dates in cases.items():
            self.assertEqual(self.h(dates).lifecycle, expected)
        self.assertEqual(set(cases), set(history.LIFECYCLES))

    def test_states_never_impute_zero(self):
        s = self.h([D(2025, 1, 3), D(2025, 1, 4), D(2025, 1, 8), D(2025, 1, 10)])
        self.assertEqual(s.state(D(2025, 1, 1)), history.BEFORE_FIRST_OBSERVATION)
        self.assertEqual(s.state(D(2025, 1, 5)), history.MISSING_INTERNAL)
        self.assertEqual(s.state(D(2025, 1, 8)), history.OBSERVED)
        self.assertEqual(s.state(D(2025, 1, 15)), history.AFTER_LAST_OBSERVATION)
        self.assertEqual(s.internal_missing_days, 4)
        self.assertEqual(s.gap_runs(), [(D(2025, 1, 5), 3), (D(2025, 1, 9), 1)])
        self.assertFalse(s.in_assortment_at(D(2025, 1, 5)))

    def test_grid_decomposition_closes(self):
        hs = [self.h(days(self.W0, 20)), self.h(days(D(2025, 1, 5), 3) + [D(2025, 1, 12)]), self.h([D(2025, 1, 20)])]
        g = history.grid_decomposition(hs)
        self.assertEqual(g["grid_cells"], 60)
        self.assertEqual(g["missing"], g["internal_missing"] + g["before_first"] + g["after_last"])
        self.assertEqual((g["internal_missing"], g["before_first"], g["after_last"]), (4, 4 + 19, 8))

    def test_duplicates_and_out_of_window_rejected(self):
        with self.assertRaises(ValueError):
            self.h([self.W0, self.W0])
        with self.assertRaises(ValueError):
            self.h([D(2024, 12, 31)])


class FeatureTests(unittest.TestCase):
    C = D(2025, 3, 28)

    def series(self):
        out = []
        for i, d in enumerate(days(D(2025, 2, 20), 50)):
            if d in (D(2025, 3, 20), D(2025, 3, 21)):
                continue  # missing days
            censored = d.day % 5 == 0
            out.append(features.Observation(d, 0.0 if d == D(2025, 3, 25) else 1.0 + (i % 3),
                                            16 if d == D(2025, 3, 25) else (4 if censored else 0)))
        return out

    def test_future_rows_never_change_features(self):
        obs = self.series()
        base = features.point_in_time_features(obs, self.C)
        perturbed = [features.Observation(o.business_date, 999.0, 16) if o.business_date > self.C else o for o in obs]
        self.assertEqual(base, features.point_in_time_features(perturbed, self.C))
        self.assertEqual(features.point_in_time_features(obs[:-5] + obs[-5:], self.C), base)

    def test_late_arrival_respects_as_of(self):
        late = features.Observation(self.C, 7.0, 0, available_at=datetime(2025, 3, 30, 9))
        obs = [o for o in self.series() if o.business_date != self.C] + [late]
        self.assertIsNone(features.point_in_time_features(obs, self.C)["lag_1"])
        self.assertEqual(features.point_in_time_features(obs, self.C, datetime(2025, 3, 30, 10))["lag_1"], 7.0)

    def test_missing_days_counted_not_zero_filled(self):
        f = features.point_in_time_features(self.series(), self.C)
        self.assertEqual(f["missing_days_28"], 2)
        self.assertEqual(f["observed_days_28"], 26)
        self.assertIsNone(features.point_in_time_features(self.series(), D(2025, 3, 27))["lag_7"])  # 03-21 missing

    def test_stockout_aware_contract(self):
        f = features.point_in_time_features(self.series(), self.C)
        window = [o for o in self.series() if self.C - timedelta(days=27) <= o.business_date <= self.C]
        uncensored = [o.sales for o in window if o.stockout_hours_business == 0]
        self.assertEqual(f["censored_days_28"], sum(1 for o in window if o.stockout_hours_business))
        self.assertAlmostEqual(f["mean_uncensored_28"], sum(uncensored) / len(uncensored))
        self.assertEqual(f["censored_zero_days_28"], 1)  # the fully censored zero day is not demand zero
        self.assertIs(f["lag_14_censored"], True)   # C-13 = 03-15: 4 stockout hours
        self.assertIs(f["lag_7_censored"], False)   # C-6 = 03-22: fully available
        self.assertEqual(set(f), set(features.FEATURE_CONTRACT))

    def test_uncensored_mean_requires_minimum_support(self):
        obs = [features.Observation(d, 1.0, 3) for d in days(D(2025, 3, 1), 28)]
        self.assertIsNone(features.point_in_time_features(obs, D(2025, 3, 28))["mean_uncensored_28"])

    def test_invalid_observations_rejected(self):
        with self.assertRaises(ValueError):
            features.Observation(self.C, -1.0, 0)
        with self.assertRaises(ValueError):
            features.Observation(self.C, 1.0, 17)
        with self.assertRaises(ValueError):
            features.point_in_time_features([features.Observation(self.C, 1.0, 0)] * 2, self.C)


class EligibilityTests(unittest.TestCase):
    c = evaluation.contract_for("freshretailnet_lt")

    def h(self, dates):
        return history.SeriesHistory.from_dates(dates, self.c.history_start, self.c.history_end)

    def test_seven_day_reasons(self):
        cutoff = D(2025, 6, 29)
        full = self.h(days(D(2025, 5, 1), 74))  # through 2025-07-13
        self.assertEqual(eligibility.scoring_eligibility(full, cutoff, self.c), [])
        self.assertEqual(eligibility.forecast_eligibility(self.h([D(2025, 7, 1)]), cutoff, self.c), ["NOT_YET_INTRODUCED"])
        short = self.h(days(D(2025, 6, 20), 24))
        self.assertIn("SHORT_TENURE", eligibility.forecast_eligibility(short, cutoff, self.c))
        gappy = self.h([d for d in days(D(2025, 5, 1), 74) if d != D(2025, 6, 15)])
        self.assertEqual(eligibility.forecast_eligibility(gappy, cutoff, self.c), ["INSUFFICIENT_OBSERVED_HISTORY"])
        self.assertEqual(eligibility.forecast_eligibility(gappy, cutoff, self.c, min_observed_lookback=21), [])
        stopped = self.h(days(D(2025, 5, 1), 50))
        self.assertIn("ABSENT_AT_CUTOFF", eligibility.forecast_eligibility(stopped, cutoff, self.c))
        holes = self.h([d for d in days(D(2025, 5, 1), 74) if d != D(2025, 7, 3)])
        self.assertEqual(eligibility.scoring_eligibility(holes, cutoff, self.c), ["TARGET_DAYS_MISSING"])

    def test_locked_targets_refused_during_selection(self):
        full = self.h(days(D(2025, 5, 1), 74))
        self.assertEqual(eligibility.scoring_eligibility(full, D(2025, 7, 13), self.c), ["TARGET_IN_LOCKED_TEST"])

    def test_seasonal_requires_prior_cycles(self):
        full = self.h(days(self.c.history_start, 770))
        self.assertEqual(eligibility.seasonal_eligibility(full, D(2025, 6, 29)), [])
        self.assertEqual(eligibility.seasonal_eligibility(full, D(2025, 3, 1)), ["DATASET_SHORTER_THAN_REQUIRED_CYCLES"])
        self.assertEqual(eligibility.seasonal_eligibility(full, D(2025, 3, 1), cycles=1), [])
        late = self.h(days(D(2024, 9, 1), 316))
        self.assertEqual(eligibility.seasonal_eligibility(late, D(2025, 6, 29)), ["NO_PRIOR_SEASON_1", "NO_PRIOR_SEASON_2"])
        thin = self.h([d for d in days(self.c.history_start, 770) if not D(2024, 7, 1) <= d <= D(2024, 7, 4)])
        self.assertEqual(eligibility.seasonal_eligibility(thin, D(2025, 6, 29)), ["LOW_PRIOR_SEASON_COVERAGE_1"])


class UnitTests(unittest.TestCase):
    def test_units_match_registry(self):
        registry = {d["identity"]: d for d in dataset_registry.load()["datasets"]}
        self.assertIn(units.SALES_UNITS["freshretailnet_lt"], registry["freshretailnet_lt"]["units"]["sales"])
        self.assertEqual(registry["freshretailnet_lt"]["units"]["money"], units.UNAVAILABLE)
        self.assertEqual(units.metric_unit("freshretailnet_lt", "mae"), "normalized_sales_index")

    def test_real_source_never_physical_or_money(self):
        for metric, unit in units.METRIC_UNITS["freshretailnet_lt"].items():
            self.assertFalse(any(unit.startswith(p) for p in units.PHYSICAL_OR_MONEY), metric)
        for metric in ("revenue", "stock_value", "overstock_units", "turnover", "purchase_quantity"):
            with self.assertRaises(units.MetricUnavailable):
                units.metric_unit("freshretailnet_lt", metric)

    def test_absolute_metrics_not_comparable_across_sources(self):
        self.assertFalse(units.comparable("mae", "synthetic_demo", "freshretailnet_lt"))
        self.assertTrue(units.comparable("wape", "synthetic_demo", "freshretailnet_lt"))
        self.assertFalse(units.comparable("revenue", "synthetic_demo", "freshretailnet_lt"))


class ReplayTests(unittest.TestCase):
    def build(self, split="train", **kw):
        rows = frn.synthetic_fixture_rows()[split]
        return replay.build_replay(rows, dataset_identity=frn.FIXTURE_IDENTITY, revision="fixture-v1",
                                   split=split, is_simulated=True, **kw)

    def test_valid_rows_become_two_observations_and_defects_quarantined(self):
        out = self.build()
        rows = frn.synthetic_fixture_rows()["train"]
        self.assertEqual(len(out["quarantine"]), 12)  # 10 single defects + 2 duplicate-key rows
        self.assertEqual(len(out["events"]), 2 * (len(rows) - 12))
        self.assertEqual({e["kind"] for e in out["events"]}, set(replay.KINDS))
        self.assertEqual([e["sequence"] for e in out["events"]], list(range(1, len(out["events"]) + 1)))
        dates = [e["business_date"] for e in out["events"]]
        self.assertEqual(dates, sorted(dates))
        self.assertTrue(all(e["payload"].get("sales_unit", frn.SALES_UNIT) == frn.SALES_UNIT for e in out["events"]))

    def test_deterministic_and_idempotent(self):
        a, b = self.build(), self.build()
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        state = replay.apply_replay({}, a["events"])
        self.assertEqual(replay.apply_replay(state, a["events"]), state)
        self.assertEqual(len(state), len(a["events"]))
        clash = copy.deepcopy(a["events"][0])
        clash["payload"]["sales"] = 123.0
        with self.assertRaises(ValueError):
            replay.apply_replay(state, [clash])

    def test_no_fabricated_transactions(self):
        event = copy.deepcopy(self.build()["events"][0])
        for field in ("quantity", "unit_price_minor", "purchase_order_id"):
            bad = copy.deepcopy(event)
            bad["payload"][field] = 1
            with self.assertRaises(ValueError):
                replay.validate_event(bad)
        bad = {**event, "kind": "sale_created"}
        with self.assertRaises(ValueError):
            replay.validate_event(bad)

    def test_locked_split_and_real_source_refused(self):
        with self.assertRaises(evaluation.LockedEvaluationAccess):
            self.build(split="eval")
        # Real-source replay outside an approved runtime (fingerprint not in the clearance record) is refused.
        from unittest import mock
        from pipelines.security import runtime_clearance as rc
        unapproved = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": "0" * 64}
        with mock.patch.object(rc, "_measured", return_value=unapproved), self.assertRaises(frn.SourceError) as ctx:
            replay.build_replay([], dataset_identity="freshretailnet_lt", revision=frn.PINNED_REVISION,
                                split="train", is_simulated=False)
        self.assertEqual(ctx.exception.code, "SECURITY_BLOCKED")


class ApiContractTests(unittest.TestCase):
    def test_catalogue_is_server_derived_and_hides_m5(self):
        cat = api_contracts.capability_catalogue()
        self.assertEqual(cat["authority"], "server")
        by_id = {d["identity"]: d for d in cat["datasets"]}
        self.assertNotIn("m5", by_id)
        self.assertTrue(by_id["synthetic_demo"]["selectable"])
        # FRN is selectable only through evidence gates bound to the approved RD2-SEC-01 clearance record
        self.assertTrue(by_id["freshretailnet_lt"]["selectable"])
        self.assertEqual(by_id["freshretailnet_lt"]["pipeline_states"]["runtime_cleared"], "PASS")
        self.assertFalse(by_id["rts_mendeley"]["selectable"])
        self.assertEqual(by_id["freshretailnet_lt"]["evaluation"]["locked_test"], {"start": "2025-07-14", "end": "2025-07-20"})
        text = json.dumps(cat)
        for leak in ("data/external", "C:\\\\", "evidence", "manifest"):
            self.assertNotIn(leak, text)

    def test_client_flag_cannot_make_a_source_selectable(self):
        registry = dataset_registry.load()
        tampered = copy.deepcopy(registry)
        for d in tampered["datasets"]:
            if d["identity"] == "rts_mendeley":  # a source whose gates are not PASS
                d["selectable"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text(json.dumps(tampered))
            with self.assertRaises(dataset_registry.RegistryError):
                dataset_registry.load(path)

    def test_metric_responses(self):
        ok = api_contracts.metric_response("synthetic_demo", "mae", 0.5)
        self.assertEqual((ok["state"], ok["unit"], ok["value"]), ("AVAILABLE", "units_simulated", 0.5))
        blocked = api_contracts.metric_response("rts_mendeley", "wape", None)
        self.assertEqual((blocked["state"], blocked["value"]), ("BLOCKED", None))
        with self.assertRaises(ValueError):
            api_contracts.metric_response("rts_mendeley", "wape", 0.33)
        real = api_contracts.metric_response("freshretailnet_lt", "mae", 0.6)
        self.assertEqual((real["state"], real["unit"]), ("AVAILABLE", "normalized_sales_index"))
        money = api_contracts.metric_response("freshretailnet_lt", "revenue", None)
        self.assertEqual(money["state"], "UNAVAILABLE")
        with self.assertRaises(ValueError):  # no revenue can ever be produced for this source
            api_contracts.metric_response("freshretailnet_lt", "revenue", 100.0)
        missing = api_contracts.metric_response("synthetic_demo", "mae", None)
        self.assertEqual((missing["state"], missing["value"]), ("UNAVAILABLE", None))
        for obj in (ok, blocked, missing):
            api_contracts.validate_metric_response(obj)
        with self.assertRaises(ValueError):
            api_contracts.validate_metric_response({**blocked, "value": 0})
        with self.assertRaises(LookupError):
            api_contracts.metric_response("m5", "mae", None)


if __name__ == "__main__":
    unittest.main()
