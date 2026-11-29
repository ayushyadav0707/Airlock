"""Numerical/decision invariants using synthetic labels and mocked score rows only."""

import copy
import math
import unittest
from collections import Counter
from unittest.mock import patch

from airlock import evaluation as ev

BINS = [0, 0.5, 1]
OPTIONS = {
    "prevalence": 0.1,
    "bin_edges": BINS,
    "replicates": 120,
    "confidence": 0.95,
    "min_clusters": 2,
    "seed": 17,
}
GATE = {
    "recall_floor": 0.9,
    "delta": 0.02,
    "m": 0.03,
    "review_cap": 0.2,
    "enabled": True,
    "valid_run": True,
}


def row(item, label, verdict, score, **extra):
    return {
        "item_id": item,
        "label": label,
        "verdict": verdict,
        "score": score,
        "source_id": "source-a",
        **extra,
    }


def example_rows():
    return [
        row("p1", "VIOLATION", "REJECT", 0.9),
        row("p2", "VIOLATION", "HOLD", 0.6),
        row("p3", "VIOLATION", "APPROVE", 0.1),
        row("n1", "ALLOW", "REJECT", 0.8),
        row("n2", "ALLOW", "HOLD", 0.4),
        row("n3", "ALLOW", "APPROVE", 0.2),
    ]


def paired_rows():
    system, comparator = [], []
    for index in range(8):
        for positive in (False, True):
            label = "VIOLATION" if positive else "ALLOW"
            verdict = "APPROVE" if (index % 3 == 0 if positive else index % 2 == 0) else "HOLD"
            other = "APPROVE" if (index % 4 == 0 if positive else index % 3 == 0) else "HOLD"
            metadata = {"origin_group": f"creator-{index}", "source_id": f"source-{index % 4}"}
            system.append(
                row(
                    f"item-{index}-{int(positive)}",
                    label,
                    verdict,
                    0.1 + index * 0.08 + int(positive) * 0.2,
                    **metadata,
                )
            )
            comparator.append(
                row(
                    f"item-{index}-{int(positive)}",
                    label,
                    other,
                    0.15 + index * 0.07 + int(positive) * 0.15,
                    **metadata,
                )
            )
    return system, comparator


def intervals(**updates):
    result = {
        name: {"lower": lower, "upper": upper, "valid": True}
        for name, lower, upper in (
            ("recall", 0.91, 0.99),
            ("recall_difference", -0.01, 0.02),
            ("fpr_benefit", 0.04, 0.09),
            ("hold_rate", 0.05, 0.15),
            ("ece_benefit", 0.03, 0.06),
            ("wrongful_auto_rejection_rate", 0.001, 0.02),
        )
    }
    result.update(updates)
    return result


def interval(lower, upper):
    return {"lower": lower, "upper": upper, "valid": True}


class EvaluationMetricsTests(unittest.TestCase):
    def test_three_way_counts_probabilities_auc_and_calibration_match_hand_calculation(self):
        measured = ev.metrics(example_rows(), bin_edges=BINS, prevalence=0.1)
        for name, expected in {
            "flagging_recall": 2 / 3,
            "flagging_fpr": 2 / 3,
            "wrongful_auto_rejection_rate": 1 / 3,
            "missed_violation_rate": 1 / 3,
            "auto_reject_precision": 1 / 2,
            "hold_rate": 1 / 3,
            "hold_precision": 1 / 2,
            "precision": 1 / 2,
            "f1": 4 / 7,
            "pr_auc": 13 / 18,
            "ece": 0.1,
            "hold_rate_at_prevalence": 1 / 3,
            "flagging_precision_at_prevalence": 0.1,
        }.items():
            self.assertAlmostEqual(measured[name], expected, msg=name)
        self.assertEqual(measured["class_counts"], {"ALLOW": 3, "VIOLATION": 3})
        self.assertEqual(measured["verdict_counts"], {"APPROVE": 2, "HOLD": 2, "REJECT": 2})

    def test_tied_scores_are_grouped_before_pr_step_and_bins_include_one(self):
        rows = [row("a", "ALLOW", "HOLD", 1), row("b", "VIOLATION", "HOLD", 1)]
        measured = ev.metrics(rows, bin_edges=BINS, prevalence=0.1)
        self.assertEqual(measured["pr_auc"], 0.5)
        self.assertEqual(measured["reliability_bins"][-1]["count"], 2)
        self.assertEqual(measured["flagging_fpr"], 1)
        self.assertEqual(measured["flagging_recall"], 1)

    def test_empty_and_single_class_metrics_are_explicitly_unavailable(self):
        empty = ev.metrics([], bin_edges=BINS, prevalence=0.1)
        self.assertIsNone(empty["flagging_recall"])
        self.assertIsNone(empty["ece"])
        self.assertEqual(empty["sample_size"], 0)
        one_class = ev.metrics([row("a", "ALLOW", "APPROVE", 0.1)], bin_edges=BINS, prevalence=0.1)
        self.assertIsNone(one_class["pr_auc"])
        self.assertIsNone(one_class["hold_rate_at_prevalence"])
        self.assertEqual(one_class["unavailable"]["hold_rate_at_prevalence"], "MISSING_CLASS")

    def test_invalid_score_bins_labels_and_weighted_designs_refuse(self):
        for value in (True, math.nan, math.inf, -0.1, 1.1, 10**1000):
            with self.assertRaises(ValueError):
                ev.metrics([row("a", "ALLOW", "HOLD", value)], bin_edges=BINS, prevalence=0.1)
        for bins in ([0, 0.5, 0.5, 1], [0.1, 1], [0, True, 1]):
            with self.assertRaises(ValueError):
                ev.metrics(example_rows(), bin_edges=bins, prevalence=0.1)
        for changed in ({"label": {}}, {"verdict": []}, {"slices": [{}]}, {"weight": 1}):
            rows = example_rows()
            rows[0].update(changed)
            with self.assertRaises(ValueError):
                ev.metrics(rows, bin_edges=BINS, prevalence=0.1)

    def test_declared_empty_slice_kept_with_unavailable_denominators(self):
        rows = example_rows()
        rows[0]["slices"] = ["statues"]
        report = ev.report_by_slice(
            rows, slice_names=["statues", "medical"], bin_edges=BINS, prevalence=0.1
        )
        self.assertEqual(report["slices"]["medical"]["sample_size"], 0)
        self.assertIsNone(report["slices"]["statues"]["flagging_fpr"])
        self.assertEqual(report["overall"]["sample_size"], 6)

    def test_workload_frontier_uses_only_declared_validation_frozen_points(self):
        point = {
            "configuration_id": "candidate-a",
            "approve_threshold": 0.2,
            "reject_threshold": 0.8,
            "auto_reject_enabled": True,
            "selection_split": "validation",
            "frozen": True,
            "thresholds_sha256": "a" * 64,
        }
        result = ev.workload_frontier(
            example_rows(), operating_points=[point], prevalences=[0.1], bin_edges=BINS
        )[0]
        self.assertAlmostEqual(result["wrongful_auto_rejections_per_1000"], 300)
        self.assertAlmostEqual(result["missed_violations_per_1000"], 100 / 3)
        self.assertAlmostEqual(result["review_items_per_1000"], 1000 / 3)
        self.assertTrue(result["scenario_only"])
        for change in (
            {"selection_split": "test_locked"},
            {"frozen": False},
            {"approve_threshold": 0.9},
        ):
            with self.assertRaises(ValueError):
                ev.workload_frontier(
                    example_rows(),
                    operating_points=[{**point, **change}],
                    prevalences=[0.1],
                    bin_edges=BINS,
                )


class PairedBootstrapTests(unittest.TestCase):
    def test_whole_clusters_same_draws_and_composition_strata_are_preserved(self):
        system, comparator = paired_rows()
        original = ev._metrics
        observed = []

        def inspect(rows, *args):
            observed.append([r["item_id"] for r in rows])
            return original(rows, *args)

        with patch.object(ev, "_metrics", side_effect=inspect):
            result = ev.paired_bootstrap(system, comparator, **OPTIONS)
        self.assertEqual(result["dependence_cluster_count"], 8)
        self.assertEqual(result["stratum_cluster_counts"], {"mixed": 8})
        self.assertEqual(result["reliability_flags"], [])
        self.assertTrue(result["intervals"]["recall"]["valid"])
        for index in range(0, len(observed), 2):
            self.assertEqual(observed[index], observed[index + 1])
            counts = Counter(observed[index])
            for cluster in result["cluster_members"]:
                self.assertEqual(len({counts[item] for item in cluster}), 1)
        self.assertEqual(result, ev.paired_bootstrap(system, comparator, **OPTIONS))
        reversed_result = ev.paired_bootstrap(
            list(reversed(system)), list(reversed(comparator)), **OPTIONS
        )
        self.assertEqual(result, reversed_result)

    def test_transitive_dependence_never_falls_back_when_clusters_are_few(self):
        system, comparator = paired_rows()
        for rows in (system, comparator):
            for record in rows:
                record["near_duplicate_group"] = "shared-known-dependence"
        result = ev.paired_bootstrap(system, comparator, **OPTIONS)
        self.assertEqual(result["dependence_cluster_count"], 1)
        self.assertIn("INSUFFICIENT_DEPENDENCE_CLUSTERS", result["reliability_flags"])
        self.assertTrue(all(not entry["valid"] for entry in result["intervals"].values()))
        self.assertTrue(all(entry["replicates"] == 0 for entry in result["intervals"].values()))

    def test_zero_event_degenerate_percentiles_do_not_claim_certainty(self):
        system, comparator = paired_rows()
        for rows in (system, comparator):
            for record in rows:
                record["verdict"] = "HOLD"
        result = ev.paired_bootstrap(system, comparator, **OPTIONS)
        self.assertFalse(result["intervals"]["recall"]["valid"])
        self.assertIsNone(result["intervals"]["recall"]["lower"])
        gate = ev.evaluate_gate(result["intervals"], **GATE)
        self.assertEqual(gate["state"], "Inconclusive")

    def test_slice_preserves_dependence_through_an_item_outside_the_slice(self):
        system = [
            row("a", "ALLOW", "APPROVE", 0.2, origin_group="a-b", slices=["target"]),
            row("b", "ALLOW", "APPROVE", 0.1, origin_group="a-b", near_duplicate_group="b-c"),
            row("c", "VIOLATION", "HOLD", 0.7, near_duplicate_group="b-c", slices=["target"]),
        ]
        comparator = [{**record, "score": 0.5, "verdict": "HOLD"} for record in system]
        result = ev.paired_slice_reports(
            system, comparator, slice_names=["target"], bootstrap_options=OPTIONS
        )["target"]
        self.assertEqual(result["system"]["sample_size"], 2)
        self.assertEqual(result["cluster_members"], [["a", "c"]])
        self.assertIn("INSUFFICIENT_DEPENDENCE_CLUSTERS", result["reliability_flags"])

    def test_pairing_mismatch_and_changed_dependence_are_refused(self):
        system, comparator = paired_rows()
        for changed in (
            {"label": "ALLOW"},
            {"origin_group": "other-creator"},
            {"slices": ["unresolved"]},
        ):
            altered = copy.deepcopy(comparator)
            altered[1].update(changed)
            with self.assertRaises(ValueError):
                ev.paired_bootstrap(system, altered, **OPTIONS)
        with self.assertRaises(ValueError):
            ev.paired_bootstrap(system[:-1], comparator, **OPTIONS)

    def test_source_bootstrap_is_nested_and_refuses_cross_source_clusters(self):
        system, comparator = paired_rows()
        result = ev.paired_bootstrap(
            system, comparator, **OPTIONS, resampling_unit="source", min_sources=2
        )
        self.assertEqual(result["source_count"], 4)
        self.assertEqual(result["resampling_unit"], "source")
        self.assertFalse(result["reliability_flags"])
        for rows in (system, comparator):
            rows[0]["source_id"] = "a-second-source-in-same-cluster"
        refused = ev.paired_bootstrap(
            system, comparator, **OPTIONS, resampling_unit="source", min_sources=2
        )
        self.assertIn(
            "CROSS_SOURCE_CLUSTERS_REQUIRE_SEPARATE_PREFROZEN_DESIGN", refused["reliability_flags"]
        )
        self.assertTrue(all(not x["valid"] for x in refused["intervals"].values()))

    def test_missing_class_and_descriptive_slice_intervals_stay_unavailable(self):
        system, comparator = paired_rows()
        system = [r for r in system if r["label"] == "ALLOW"]
        comparator = [r for r in comparator if r["label"] == "ALLOW"]
        result = ev.paired_bootstrap(system, comparator, **OPTIONS)
        self.assertIn("MISSING_CLASS", result["reliability_flags"])
        slices = ev.paired_slice_reports(
            system, comparator, slice_names=["absent"], bootstrap_options=OPTIONS
        )
        self.assertEqual(slices["absent"]["system"]["sample_size"], 0)
        self.assertIn("EMPTY_SAMPLE", slices["absent"]["reliability_flags"])


class GateRulesTests(unittest.TestCase):
    def state(self, values, **options):
        return ev.evaluate_gate(values, **{**GATE, **options})["state"]

    def test_supported_and_disabled_or_no_valid_run_states(self):
        self.assertEqual(self.state(intervals()), "Supported")
        for options in ({"enabled": False}, {"valid_run": False}):
            self.assertEqual(
                self.state({}, recall_floor=None, delta=None, m=None, review_cap=None, **options),
                "Untested",
            )

    def test_noninferiority_failure_to_support_is_not_negative(self):
        self.assertEqual(
            self.state(intervals(recall_difference=interval(-0.04, -0.01))), "Inconclusive"
        )
        self.assertEqual(
            self.state(intervals(recall_difference=interval(-0.08, -0.03))), "Negative for adoption"
        )
        self.assertEqual(
            self.state(intervals(recall_difference=interval(-0.04, -0.02))), "Inconclusive"
        )
        self.assertEqual(
            self.state(intervals(recall_difference=interval(-0.02, 0.01))), "Supported"
        )

    def test_review_cap_checks_upper_for_support_lower_for_negative(self):
        self.assertEqual(self.state(intervals(hold_rate=interval(0.1, 0.25))), "Inconclusive")
        self.assertEqual(
            self.state(intervals(hold_rate=interval(0.21, 0.3))), "Negative for adoption"
        )
        self.assertEqual(self.state(intervals(hold_rate=interval(0.2, 0.3))), "Inconclusive")
        self.assertEqual(self.state(intervals(hold_rate=interval(0.1, 0.2))), "Supported")

    def test_benefit_direction_and_recall_floor_boundaries(self):
        self.assertEqual(self.state(intervals(fpr_benefit=interval(0.03, 0.06))), "Supported")
        self.assertEqual(
            self.state(intervals(fpr_benefit=interval(-0.1, 0.02))), "Negative for adoption"
        )
        self.assertEqual(self.state(intervals(fpr_benefit=interval(0.01, 0.03))), "Inconclusive")
        self.assertEqual(self.state(intervals(recall=interval(0.8, 0.89))), "Negative for adoption")
        self.assertEqual(self.state(intervals(recall=interval(0.9, 0.99))), "Supported")

    def test_invalid_or_reliability_safeguard_overrides_negative(self):
        for change in (
            {"valid": False},
            interval(0.1, 0.1),
            interval(-0.1, 0.2),
            interval(0.2, math.inf),
        ):
            values = intervals(recall=change, fpr_benefit=interval(-0.5, -0.1))
            self.assertEqual(self.state(values), "Inconclusive")
        self.assertEqual(
            self.state(
                intervals(fpr_benefit=interval(-0.5, -0.1)),
                reliability_flags=["INSUFFICIENT_DEPENDENCE_CLUSTERS"],
            ),
            "Inconclusive",
        )

    def test_a2_uses_ece_benefit_and_wrongful_cap_is_optional(self):
        self.assertEqual(
            self.state(intervals(fpr_benefit=interval(-0.5, -0.1)), benefit="ece_benefit"),
            "Supported",
        )
        self.assertEqual(
            self.state(intervals(ece_benefit=interval(-0.1, 0.01)), benefit="ece_benefit"),
            "Negative for adoption",
        )
        self.assertEqual(
            self.state(intervals(wrongful_auto_rejection_rate={"valid": False})), "Supported"
        )
        self.assertEqual(
            self.state(
                intervals(wrongful_auto_rejection_rate={"valid": False}), wrongful_rejection_cap=0.1
            ),
            "Inconclusive",
        )


class LabelSensitivityTests(unittest.TestCase):
    def rows(self):
        rows = example_rows()
        for record in rows:
            record.update(
                initial_labels=[record["label"], record["label"]],
                initial_disagreement=False,
                adjudicated_label=record["label"],
                adjudication_status="agreed",
            )
        rows[0].update(
            initial_labels=["ALLOW", "VIOLATION"],
            initial_disagreement=True,
            adjudicated_label=None,
            adjudication_status="unresolved",
        )
        rows[1].update(
            initial_labels=["ALLOW", "VIOLATION"],
            initial_disagreement=True,
            adjudicated_label="ALLOW",
            adjudication_status="resolved_by_adjudication",
        )
        return rows

    def test_unresolved_retained_and_resolved_uses_blind_adjudication(self):
        rows = self.rows()
        original = copy.deepcopy(rows)
        strict, lenient = (
            ev.resolve_labels(rows, strict=True),
            ev.resolve_labels(rows, strict=False),
        )
        self.assertEqual(len(strict), len(rows))
        self.assertEqual(rows, original)
        a, b = {r["item_id"]: r for r in strict}, {r["item_id"]: r for r in lenient}
        self.assertEqual(a["p1"]["label"], "VIOLATION")
        self.assertEqual(b["p1"]["label"], "ALLOW")
        self.assertEqual(a["p2"]["label"], "ALLOW")
        self.assertIn("unresolved", a["p1"]["slices"])
        self.assertIn("initial_disagreement", a["p2"]["slices"])

    def test_invalid_adjudication_and_missing_metadata_refuse(self):
        for changed in (
            {"initial_disagreement": False},
            {"adjudicated_label": "ALLOW"},
            {"initial_labels": ["ALLOW", {}]},
        ):
            rows = self.rows()
            rows[0].update(changed)
            with self.assertRaises(ValueError):
                ev.resolve_labels(rows, strict=True)
        with self.assertRaises(ValueError):
            ev.resolve_labels(example_rows(), strict=True)
        rows = self.rows()
        rows[1]["adjudicated_label"] = {}
        with self.assertRaises(ValueError):
            ev.resolve_labels(rows, strict=True)
        rows = self.rows()
        rows[0]["slices"] = {"not": "a slice list"}
        with self.assertRaises(ValueError):
            ev.resolve_labels(rows, strict=True)

    def test_state_flip_forces_inconclusive(self):
        values = [
            {"intervals": intervals(), "reliability_flags": []},
            {"intervals": intervals(recall=interval(0.5, 0.8)), "reliability_flags": []},
        ]
        with patch.object(ev, "paired_bootstrap", side_effect=values):
            result = ev.evaluate_with_label_sensitivity(
                self.rows(), self.rows(), bootstrap_options=OPTIONS, gate_options=GATE
            )
        self.assertEqual(result["strict"]["gate"]["state"], "Supported")
        self.assertEqual(result["lenient"]["gate"]["state"], "Negative for adoption")
        self.assertEqual(result["state"], "Inconclusive")
        self.assertTrue(result["label_sensitivity_flip"])
        with patch.object(
            ev, "paired_bootstrap", side_effect=AssertionError("Must not access rows")
        ):
            result = ev.evaluate_with_label_sensitivity(
                [], [], bootstrap_options={}, gate_options={**GATE, "enabled": False}
            )
        self.assertEqual(result["state"], "Untested")


if __name__ == "__main__":
    unittest.main()
