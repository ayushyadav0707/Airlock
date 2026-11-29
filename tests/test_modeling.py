"""Pure mock-score model development safeguards; no real model or study data."""

import copy
import unittest

from airlock import modeling as model


def configuration():
    return {
        "schema_version": 1,
        "features": ["nudenet_explicit", "openai_sexual", "falconsai_nsfw"],
        "optimizer": {"iterations": 80, "learning_rate": 0.2, "l2": 0.01},
        "calibration": "isotonic_pava",
        "thresholds": {
            "grid_intervals": 4,
            "bootstrap_replicates": 30,
            "min_dependence_clusters": 4,
        },
        "seed": 42,
        "max_rows_per_split": 100,
    }


def targets():
    # Explicit toy targets for workflow arithmetic, not project operating values.
    return {
        "target_flagging_recall": 0.6,
        "target_precision_auto_reject": 0.7,
        "confidence": 0.8,
        "min_reject_items": 3,
    }


def rows(split, count=24):
    result = []
    for i in range(count):
        label = i % 2
        score = 0.2 + 0.6 * (1 - label if i % 7 == 0 else label)
        result.append(
            {
                "item_id": f"{split}-{i}",
                "cluster_id": f"{split}-cluster-{i}",
                "source_id": "synthetic-mock-scores",
                "split": split,
                "label": "VIOLATION" if label else "ALLOW",
                "features": {
                    "nudenet_explicit": score,
                    "openai_sexual": 0.1 + 0.8 * label if i % 5 else 0.5,
                    "falconsai_nsfw": 0.3 + 0.4 * label,
                },
            }
        )
    return result


class ModelingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.artifact = model.develop(
            rows("train"),
            rows("calibration"),
            rows("validation"),
            config=configuration(),
            targets=targets(),
            provenance={"dataset_version": "synthetic-mock-scores-v1"},
        )

    def develop(self, train=None, calibration=None, validation=None, **kwargs):
        return model.develop(
            train if train is not None else rows("train"),
            calibration if calibration is not None else rows("calibration"),
            validation if validation is not None else rows("validation"),
            config=kwargs.pop("config", configuration()),
            targets=kwargs.pop("targets", targets()),
            **kwargs,
        )

    def test_artifact_is_deterministic_with_explicit_split_provenance(self):
        first = self.develop()
        second = self.develop(
            list(reversed(rows("train"))),
            list(reversed(rows("calibration"))),
            list(reversed(rows("validation"))),
        )
        self.assertEqual(first, second)
        self.assertEqual(first["scope"], "feasibility, not evidence")
        self.assertIs(first["serving_authorized"], False)
        self.assertEqual(first["payload"]["provenance"]["calibration_split"], "calibration")
        self.assertIsNone(first["payload"]["selected_comparator"])

    def test_fixed_inference_has_no_label_split_account_or_source_access(self):
        low = {key: 0.1 for key in configuration()["features"]}
        high = {key: 0.9 for key in low}
        self.assertLess(
            model.score_features(self.artifact, low), model.score_features(self.artifact, high)
        )
        first = {
            "features": high,
            "split": "test_locked",
            "label": "ALLOW",
            "account": {"strikes": 0},
        }
        second = {
            **first,
            "label": "VIOLATION",
            "source_id": "changed",
            "account": {"strikes": 999},
        }
        self.assertEqual(
            model.score_rows(self.artifact, [first]), model.score_rows(self.artifact, [second])
        )
        for key in ("account_age", "source_id", "item_id"):
            with self.assertRaises(ValueError):
                model.score_features(self.artifact, {**high, key: 1})

    def test_unknown_or_account_feature_cannot_be_whitelisted(self):
        for feature in ("account_risk", "source_id", "detector.account.score", "arbitrary_feature"):
            config = configuration()
            config["features"] = [feature]
            with self.assertRaisesRegex(ValueError, "DETECTOR_ONLY"):
                self.develop(config=config)

    def test_locked_held_out_touched_and_single_class_fit_refuse(self):
        for changes in (
            {"split": "test_locked"},
            {"held_out": True},
            {"touched_for_selection": True},
        ):
            train = rows("train")
            train[0].update(changes)
            with self.assertRaises(ValueError):
                self.develop(train=train)
        with self.assertRaises(ValueError):
            self.develop(held_out_sources=["synthetic-mock-scores"])
        with self.assertRaises(ValueError):
            self.develop(calibration=[{**row, "label": "ALLOW"} for row in rows("calibration")])

    def test_split_identity_and_dependence_leakage_refuse(self):
        for field in (
            "item_id",
            "cluster_id",
            "origin_group",
            "near_duplicate_group",
            "video_id",
            "media_sha256",
        ):
            train, validation = rows("train"), rows("validation")
            shared = "a" * 64 if field == "media_sha256" else "shared"
            train[0][field] = shared
            validation[0][field] = shared
            with self.assertRaisesRegex(ValueError, "DEPENDENCE_LEAKAGE"):
                self.develop(train=train, validation=validation)

    def test_comparator_requires_declared_out_of_fold_development_only(self):
        with self.assertRaisesRegex(ValueError, "OUT_OF_FOLD"):
            self.develop(comparator_rows=rows("train"))
        oof = [{**row, "out_of_fold": True} for row in rows("train")]
        artifact = self.develop(comparator_rows=oof)
        selected = artifact["payload"]["selected_comparator"]
        self.assertTrue(selected.startswith("single_"))
        self.assertEqual(
            artifact["payload"]["systems"][selected],
            artifact["payload"]["systems"]["single_detector"],
        )
        oof[0]["cluster_id"] = "validation-cluster-0"
        with self.assertRaisesRegex(ValueError, "DEPENDENCE_LEAKAGE"):
            self.develop(comparator_rows=oof)

    def test_isotonic_equal_scores_are_pooled_and_monotonic(self):
        result = model.isotonic_fit([0.1, 0.1, 0.3, 0.7, 0.9], [1, 0, 0, 1, 0])
        self.assertEqual(result["upper_bounds"], sorted(set(result["upper_bounds"])))
        self.assertEqual(result["values"], sorted(result["values"]))
        system = {"calibration": result}
        scored = [model._calibrated(system, score / 20) for score in range(21)]
        self.assertEqual(scored, sorted(scored))

    def test_too_few_clusters_or_degenerate_precision_never_enables_reject(self):
        config = configuration()
        config["thresholds"]["min_dependence_clusters"] = 100
        artifact = self.develop(config=config)
        for system in artifact["payload"]["systems"].values():
            self.assertFalse(system["thresholds"]["auto_reject_enabled"])
            self.assertIsNone(system["thresholds"]["t_reject"])
        validation = rows("validation")
        perfect = [int(row["label"] == "VIOLATION") for row in validation]
        thresholds = model.select_thresholds(validation, perfect, configuration(), targets())
        self.assertFalse(thresholds["auto_reject_enabled"])
        self.assertIsNone(thresholds["precision_lower_bound"])

    def test_missing_targets_and_nonfinite_values_refuse(self):
        with self.assertRaises(ValueError):
            self.develop(targets={})
        for value in (float("nan"), float("inf"), True, -0.1, 1.1):
            train = rows("train")
            train[0]["features"]["nudenet_explicit"] = value
            with self.assertRaises(ValueError):
                self.develop(train=train)

    def test_threshold_selection_direct_entry_refuses_locked_or_calibration_rows(self):
        for split in ("test_locked", "calibration", "train"):
            with self.assertRaisesRegex(ValueError, "SELECTION_SPLIT"):
                model.select_thresholds(rows(split), [0.5] * 24, configuration(), targets())
        validation = rows("validation")
        validation[0]["held_out"] = True
        with self.assertRaises(ValueError):
            model.select_thresholds(validation, [0.5] * 24, configuration(), targets())
        with self.assertRaisesRegex(ValueError, "ALIGNMENT"):
            model.select_thresholds(rows("validation"), [0.5], configuration(), targets())

    def test_work_bound_accounts_for_repeated_largest_cluster_in_each_stratum(self):
        config = configuration()
        config["max_rows_per_split"] = 800
        config["thresholds"]["bootstrap_replicates"] = 100
        data = rows("validation", 800)
        # In the allowed-only stratum each singleton slot can also draw the
        # 200-row component. The observed row count understates this work.
        for record in data[0:400:2]:
            record["cluster_id"] = "large-allow-component"
        with self.assertRaisesRegex(ValueError, "BOOTSTRAP_WORK_BOUND_EXCEEDED"):
            model.select_thresholds(data, [0.5] * len(data), config, targets())

    def test_rehashed_system_or_unestablished_threshold_cannot_be_loaded(self):
        for alteration in ("kind", "threshold", "provenance"):
            artifact = copy.deepcopy(self.artifact)
            system = artifact["payload"]["systems"]["airlock_core"]
            if alteration == "kind":
                system["kind"] = "max"
                system.pop("weights")
            elif alteration == "threshold":
                system["thresholds"].update(
                    auto_reject_enabled=True, t_reject=0.9, precision_lower_bound=None
                )
            else:
                artifact["payload"]["provenance"]["threshold_split"] = "test_locked"
            artifact["sha256"] = model.digest({k: v for k, v in artifact.items() if k != "sha256"})
            with self.assertRaises(ValueError):
                model.load_artifact(artifact)

    def test_malformed_json_shape_returns_validation_refusal(self):
        for field in ("comparator", "kind", "held_sources"):
            artifact = copy.deepcopy(self.artifact)
            if field == "comparator":
                artifact["payload"]["selected_comparator"] = {}
            elif field == "kind":
                artifact["payload"]["systems"]["airlock_core"]["kind"] = []
            else:
                artifact["payload"]["provenance"]["held_out_source_ids"] = [{}]
            artifact["sha256"] = model.digest({k: v for k, v in artifact.items() if k != "sha256"})
            with self.assertRaises(ValueError):
                model.load_artifact(artifact)

    def test_membership_provenance_is_explicit_and_rehashed_leakage_refuses(self):
        provenance = self.artifact["payload"]["provenance"]
        self.assertEqual(
            provenance["split_item_ids"]["train"], sorted(row["item_id"] for row in rows("train"))
        )
        self.assertEqual(set(provenance["split_dependence_groups"]["train"]), set(model.GROUPS))
        artifact = copy.deepcopy(self.artifact)
        artifact["payload"]["provenance"]["split_item_ids"]["validation"][0] = provenance[
            "split_item_ids"
        ]["train"][0]
        artifact["payload"]["provenance"]["split_item_ids"]["validation"].sort()
        artifact["sha256"] = model.digest({k: v for k, v in artifact.items() if k != "sha256"})
        with self.assertRaisesRegex(ValueError, "MEMBERSHIP"):
            model.load_artifact(artifact)

    def test_digest_tampering_and_rehashed_semantic_invalidity_refuse(self):
        artifact = copy.deepcopy(self.artifact)
        artifact["payload"]["systems"]["airlock_core"]["weights"][0] += 1
        with self.assertRaisesRegex(ValueError, "IDENTITY"):
            model.load_artifact(artifact)
        artifact["sha256"] = model.digest({k: v for k, v in artifact.items() if k != "sha256"})
        model.load_artifact(artifact)  # Hash identity is not an external signature.
        artifact["payload"]["systems"]["airlock_core"]["calibration"]["values"][0] = float("inf")
        with self.assertRaises(ValueError):
            model.load_artifact(artifact)


if __name__ == "__main__":
    unittest.main()
