"""Power planning uses declared synthetic OOF arrays, never test observations."""

import copy
import hashlib
import unittest
from collections import Counter
from unittest.mock import patch

from airlock import evaluation as ev
from airlock import power
from airlock.modeling import dependence_clusters


def paired_rows():
    first, second = [], []
    for cluster in range(8):
        for positive in (False, True):
            label = "VIOLATION" if positive else "ALLOW"
            own = "APPROVE" if (cluster % 4 == 0 if positive else cluster % 2 == 0) else "HOLD"
            other = "APPROVE" if (cluster % 5 == 0 if positive else cluster % 4 == 0) else "HOLD"
            item = f"item-{cluster}-{int(positive)}"
            common = {
                "item_id": item,
                "cluster_id": f"cluster-{cluster}",
                "origin_group": f"origin-{cluster}",
                "media_sha256": hashlib.sha256(item.encode()).hexdigest(),
                "source_id": "synthetic-source",
                "split": "train",
                "out_of_fold": True,
                "label": label,
                "initial_labels": [label, label],
                "initial_disagreement": False,
                "adjudicated_label": label,
                "adjudication_status": "agreed",
            }
            first.append({**common, "verdict": own, "score": 0.1 if own == "APPROVE" else 0.8})
            second.append({**common, "verdict": other, "score": 0.1 if other == "APPROVE" else 0.7})
    return first, second


def scenario(identical=False):
    first, second = paired_rows()
    if identical:
        second = copy.deepcopy(first)
    effect = ev._statistics(
        ev.metrics(first, bin_edges=[0, 0.5, 1], prevalence=0.1),
        ev.metrics(second, bin_edges=[0, 0.5, 1], prevalence=0.1),
    )["fpr_benefit"]
    return {
        "scenario_id": "declared-mock-effect",
        "predeclared": True,
        "assumed_benefit": effect,
        "system": first,
        "comparator": second,
    }


def options():
    return {
        "cluster_counts": [4, 8],
        "simulations": 4,
        "bootstrap_replicates": 12,
        "confidence": 0.8,
        "min_clusters": 2,
        "seed": 12,
        "target_power": 0.7,
        "prevalence": 0.1,
        "bin_edges": [0, 0.5, 1],
        "criteria": {
            "recall_floor": 0.2,
            "delta": 0.4,
            "m": 0.03,
            "review_cap": 0.9,
            "benefit": "fpr_benefit",
        },
        "readiness_scenario_id": "declared-mock-effect",
        "planned_cluster_count": 8,
        "limits": {
            "max_scenarios": 4,
            "max_source_rows": 100,
            "max_cluster_count": 100,
            "max_simulations": 100,
            "max_bootstrap_replicates": 100,
            "max_simulated_rows": 1000,
            "max_nested_row_visits": 100000,
        },
    }


class PowerPlanningTests(unittest.TestCase):
    def test_zero_effect_retains_inconclusive_gate_and_zero_power(self):
        report = power.plan_power([scenario(identical=True)], **options())
        self.assertEqual(report["data"], "development_only")
        self.assertEqual(report["ml_result_state"], "Untested")
        self.assertFalse(report["adequate"])
        self.assertIsNone(report["minimum_detectable_benefit"])
        for result in report["scenario_results"]:
            self.assertEqual(result["state_counts"]["Supported"], 0)
            self.assertEqual(
                result["probability_all_acceptance_criteria_pass_under_assumed_effect"]["estimate"],
                0,
            )
            self.assertGreater(
                result["probability_all_acceptance_criteria_pass_under_assumed_effect"]["upper"], 0
            )

    def test_deterministic_whole_cluster_planning_does_not_mutate_arrays(self):
        declared = scenario()
        before = copy.deepcopy(declared)
        first = power.plan_power([declared], **options())
        second = power.plan_power([declared], **options())
        self.assertEqual(first, second)
        self.assertEqual(declared, before)
        observed = first["scenario_diagnostics"][0]
        self.assertEqual(observed["dependence_clusters"], 8)
        self.assertEqual(observed["observed_discordance"]["discordant_items"], 4)
        for result in first["scenario_results"]:
            self.assertEqual(sum(result["state_counts"].values()), options()["simulations"])
            self.assertEqual(
                sum(result["stratum_cluster_allocation"].values()),
                result["hypothetical_dependence_clusters"],
            )

    def test_locked_held_out_touched_and_non_oof_inputs_refuse(self):
        for change in (
            {"split": "test_locked"},
            {"split": "validation"},
            {"out_of_fold": False},
            {"held_out": True},
            {"touched_for_selection": True},
        ):
            declared = scenario()
            declared["system"][0].update(change)
            with self.assertRaises(ValueError):
                power.plan_power([declared], **options())
        with self.assertRaises(ValueError):
            power.plan_power([scenario()], held_out_sources=["synthetic-source"], **options())

    def test_score_effect_and_group_metadata_must_be_declared_and_paired(self):
        declared = scenario()
        declared["assumed_benefit"] = 0.9
        with self.assertRaisesRegex(ValueError, "Assumed benefit"):
            power.plan_power([declared], **options())
        for group in ("origin_group", "cluster_id", "media_sha256"):
            declared = scenario()
            declared["comparator"][0][group] = "b" * 64 if group == "media_sha256" else "different"
            with self.assertRaises(ValueError):
                power.plan_power([declared], **options())
        declared = scenario()
        declared["predeclared"] = False
        with self.assertRaises(ValueError):
            power.plan_power([declared], **options())

    def test_hypothetical_copies_remap_media_and_keep_whole_components(self):
        declared = scenario()
        strict = ev.resolve_labels(declared["system"], strict=True)
        strata = power._strata(strict)
        allocations = power._allocation(strata, 12)
        import random

        first, second = power._draw(
            declared["system"], declared["comparator"], strata, allocations, random.Random(2), 0
        )
        self.assertEqual(len(first), 24)
        self.assertEqual(len(dependence_clusters(first)), 12)
        self.assertEqual(Counter(len(cluster) for cluster in dependence_clusters(first)), {2: 12})
        self.assertEqual([row["item_id"] for row in first], [row["item_id"] for row in second])
        self.assertEqual(len({row["media_sha256"] for row in first}), 24)
        self.assertFalse(
            {row["media_sha256"] for row in first}
            & {row["media_sha256"] for row in declared["system"]}
        )

    def test_work_bounds_and_preselected_readiness_pair_are_required(self):
        for change in (
            {"simulations": True},
            {"cluster_counts": [8, 4]},
            {"planned_cluster_count": 100},
            {"readiness_scenario_id": "missing"},
            {"simulations": 100, "bootstrap_replicates": 100},
        ):
            with self.assertRaises(ValueError):
                power.plan_power([scenario()], **{**options(), **change})

    def test_monte_carlo_interval_is_not_zero_width_at_boundaries(self):
        zero = power.monte_carlo_interval(0, 20, 0.95)
        full = power.monte_carlo_interval(20, 20, 0.95)
        self.assertEqual(zero["estimate"], 0)
        self.assertGreater(zero["upper"], zero["lower"])
        self.assertEqual(full["estimate"], 1)
        self.assertLess(full["lower"], 1)

    def test_insufficient_cluster_design_never_falls_back(self):
        report = power.plan_power([scenario()], **{**options(), "min_clusters": 20})
        self.assertTrue(
            all(
                result["state_counts"]["Inconclusive"] == options()["simulations"]
                for result in report["scenario_results"]
            )
        )
        self.assertFalse(report["adequate"])

    def test_readiness_uses_predeclared_pair_and_mde_is_supplied_grid_only(self):
        first, second = scenario(), scenario(identical=True)
        second["scenario_id"] = "required-null-scenario"
        supplied = {
            **options(),
            "target_power": 0.01,
            "readiness_scenario_id": second["scenario_id"],
        }
        events = [{"state": "Supported"}] * 8 + [{"state": "Inconclusive"}] * 8
        with patch.object(ev, "evaluate_with_label_sensitivity", side_effect=events):
            report = power.plan_power([first, second], **supplied)
        self.assertTrue(report["scenario_results"][0]["adequate"])
        self.assertFalse(report["adequate"])
        self.assertEqual(report["minimum_detectable_benefit"], first["assumed_benefit"])
        self.assertEqual(
            report["probability_all_acceptance_criteria_pass_under_assumed_effect"]["estimate"], 0
        )


if __name__ == "__main__":
    unittest.main()
