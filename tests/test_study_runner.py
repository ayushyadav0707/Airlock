"""Full frozen analysis is exercised only against generated mock-score repositories."""

import copy
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from airlock import confirmation, modeling, study_runner
from scripts import evaluate_study
from scripts.model_workflow import mock_rows
from scripts.phase0 import FIELDS, clusters
from scripts.validation_prep import encoded
from tests.test_confirmation import FixtureStudy
from tests.test_modeling import configuration, targets


def complete_fixture(directory: Path) -> FixtureStudy:
    fixture = FixtureStudy(directory)
    parts = {
        split: mock_rows(split, 12)
        for split in ("train", "calibration", "validation", "test_locked")
    }
    full = []
    for rows in parts.values():
        for row in rows:
            full.append(
                {
                    key: value
                    for key, value in {
                        **row,
                        "dataset_id": "mock-score-fixture",
                        "dataset_version": "v1",
                    }.items()
                    if key in FIELDS
                }
            )
    fixture.rows = full
    config = configuration()
    config["max_rows_per_split"] = 100
    artifact = modeling.develop(
        parts["train"],
        parts["calibration"],
        parts["validation"],
        comparator_rows=[{**r, "out_of_fold": True} for r in parts["train"]],
        config=config,
        targets=targets(),
        provenance={"synthetic_only": True},
    )
    selected = artifact["payload"]["selected_comparator"]
    chosen = {
        "single_" + feature: name for name, feature in study_runner.COMPARATOR_FEATURES.items()
    }[selected]
    gate = fixture.gate
    gate["comparator"].update(
        selected=chosen, eligible_candidates=sorted(study_runner.COMPARATOR_FEATURES)
    )
    gate["comparator"]["candidate_pool"] = sorted(study_runner.COMPARATOR_FEATURES)
    gate["operating_point"].update(
        target_flagging_recall=targets()["target_flagging_recall"],
        target_precision_auto_reject=targets()["target_precision_auto_reject"],
    )
    gate["data"].update(
        split_manifest_sha256=fixture.artifact(full),
        cluster_manifest_sha256=fixture.artifact(clusters(full)),
    )
    gate["power"]["report_sha256"] = fixture.artifact(fixture.power_report(full))
    artifact_sha = fixture.artifact(artifact)
    descriptor_sha = fixture.artifact(
        {"schema_version": 1, "operation": "mock_preprocess", "version": "fixture-v1"}
    )
    permission_sha = fixture.artifact(
        {
            "schema_version": 1,
            "use_status": "approved",
            "scope": "synthetic_fixture",
            "license_reviewed": True,
            "content_use_reviewed": True,
            "provider_terms_reviewed": True,
            "reviewed_on": "2026-11-24",
        }
    )
    provenance_sha = fixture.artifact(
        {
            "schema_version": 1,
            "data_kind": "synthetic_mock_scores",
            "policy_version": "fixture-policy-v1",
            "preprocessing_sha256": descriptor_sha,
            "sampling_sha256": descriptor_sha,
            "detectors": {
                feature: {
                    "adapter_id": adapter,
                    "model_revision": "omni-moderation-2024-09-26"
                    if feature == "openai_sexual"
                    else "fixture-v1",
                    "configuration_sha256": descriptor_sha,
                    "permission_record_sha256": permission_sha,
                    "weights_sha256": None if feature == "openai_sexual" else "a" * 64,
                }
                for feature, adapter in {
                    "nudenet_explicit": "nudenet",
                    "openai_sexual": "openai_moderation",
                    "falconsai_nsfw": "falconsai_nsfw",
                }.items()
            },
        }
    )
    for name, candidate in gate["gate_candidate_configs"].items():
        if candidate["enabled"]:
            candidate.update(
                config_sha256=fixture.artifact(
                    {
                        "schema_version": 1,
                        "system_id": name,
                        "feature_provenance_sha256": provenance_sha,
                    }
                ),
                model_manifest_sha256=artifact_sha,
                thresholds_sha256=fixture.artifact(
                    artifact["payload"]["systems"][name]["thresholds"]
                ),
            )
    plan = {
        "schema_version": 1,
        "ece_bin_edges": [0, 0.5, 1],
        "slice_names": ["initial_disagreement", "unresolved", "fixture_slice"],
        "slice_assignments": {r["item_id"]: ["fixture_slice"] for r in parts["test_locked"]},
    }
    fixture.manifest["analysis_plan_sha256"] = fixture.artifact(plan)
    fields = {
        "item_id",
        "features",
        "initial_labels",
        "initial_disagreement",
        "adjudicated_label",
        "adjudication_status",
    }
    packet = {
        "schema_version": 1,
        "test_sample_id": "fixture-sample",
        "rows": [
            {key: value for key, value in r.items() if key in fields} for r in parts["test_locked"]
        ],
    }
    fixture.packet_path.write_bytes(encoded(packet))
    fixture.write_gate()
    fixture.git("add", ".")
    fixture.commit()
    fixture.git("tag", "--force", "fixture-gates")
    fixture.manifest.update(
        commit_sha=fixture.git("rev-parse", "HEAD").decode().strip(),
        gate_file_sha256=hashlib.sha256(fixture.gate_path.read_bytes()).hexdigest(),
        test_packet_sha256=hashlib.sha256(fixture.packet_path.read_bytes()).hexdigest(),
    )
    fixture.write_manifest()
    return fixture


class StudyRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)

    def test_full_guard_fixed_scoring_and_analysis_then_rerun_refusal(self):
        fixture = complete_fixture(Path(self.temporary.name))
        # Any attempted fitting or threshold selection while evaluating is a bug.
        with (
            patch.object(modeling, "develop", side_effect=AssertionError("No test-side fit")),
            patch.object(
                modeling, "select_thresholds", side_effect=AssertionError("No test-side selection")
            ),
        ):
            report = study_runner.run_confirmatory(
                fixture.gate_path,
                fixture.manifest_path,
                fixture.ledger_path,
                repository=fixture.root,
            )
        self.assertFalse(report["serving_authorized"])
        self.assertFalse(report["selection_performed"])
        self.assertFalse(report["valid_confirmatory_run"])
        self.assertTrue(all(value["state"] == "Untested" for value in report["gates"].values()))
        self.assertEqual(report["gates"]["G-PRIMARY"]["sample_size"], 12)
        self.assertEqual(report["gates"]["A3_context_check"]["state"], "Untested")
        self.assertEqual(report["gates"]["A4_account_signals"]["state"], "Untested")
        self.assertEqual(
            set(report["system_tables"]),
            {"single_detector", "airlock_uncalibrated", "airlock_core"},
        )
        self.assertIn("lenient_slice_intervals", report["gates"]["G-PRIMARY"])
        self.assertTrue(
            report["gates"]["G-PRIMARY"]["slice_readiness"]["fixture_slice"]["exploratory"]
        )
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(fixture.ledger_path)) as connection:
            outcome = connection.execute("SELECT kind,report_json FROM outcomes").fetchone()
        self.assertEqual(outcome[0], "completed")
        self.assertEqual(json.loads(outcome[1])["gates"], report["gates"])
        with self.assertRaisesRegex(confirmation.ConfirmationRefused, "SAMPLE_ALREADY_RESERVED"):
            study_runner.run_confirmatory(
                fixture.gate_path,
                fixture.manifest_path,
                fixture.ledger_path,
                repository=fixture.root,
            )

    def test_cli_reports_report_copy_failure_as_completed_ledger_run(self):
        report = evaluate_study.ROOT / "results" / "never-write-fixture-report.json"
        stdout = io.StringIO()
        with (
            patch.object(evaluate_study, "run_confirmatory", return_value={"gates": {}}) as run,
            patch.object(
                evaluate_study, "save_report", side_effect=FileExistsError("private details")
            ),
            redirect_stdout(stdout),
        ):
            code = evaluate_study.main(
                [
                    "--freeze-manifest",
                    "fixture.json",
                    "--ledger",
                    "fixture.sqlite3",
                    "--report",
                    str(report),
                ]
            )
        self.assertEqual(code, 1)
        run.assert_called_once()
        self.assertEqual(
            json.loads(stdout.getvalue()),
            {
                "status": "COMPLETED_REPORT_EXPORT_FAILED",
                "result_recorded_in_ledger": True,
                "serving_authorized": False,
            },
        )

    def test_invalid_feature_row_is_not_dropped_and_consumes_attempt(self):
        fixture = complete_fixture(Path(self.temporary.name))
        from scripts.validation_prep import parse_json

        packet = parse_json(fixture.packet_path.read_bytes())
        packet["rows"][0]["features"].pop("nudenet_explicit")
        fixture.packet_path.write_bytes(encoded(packet))
        fixture.manifest["test_packet_sha256"] = hashlib.sha256(
            fixture.packet_path.read_bytes()
        ).hexdigest()
        fixture.write_manifest()
        with self.assertRaises(ValueError):
            study_runner.run_confirmatory(
                fixture.gate_path,
                fixture.manifest_path,
                fixture.ledger_path,
                repository=fixture.root,
            )
        with self.assertRaisesRegex(confirmation.ConfirmationRefused, "SAMPLE_ALREADY_RESERVED"):
            study_runner.run_confirmatory(
                fixture.gate_path,
                fixture.manifest_path,
                fixture.ledger_path,
                repository=fixture.root,
            )

    def test_bad_candidate_or_plan_refuses_before_packet_access(self):
        fixture = complete_fixture(Path(self.temporary.name))
        study = fixture.validate()
        plan_hash = study.manifest["analysis_plan_sha256"]
        modified = copy.deepcopy(study.artifacts[plan_hash])
        modified["ece_bin_edges"] = [0, 0.3, 1]
        study.artifacts[plan_hash] = modified
        with self.assertRaisesRegex(confirmation.ConfirmationRefused, "ECE_BINS_MISMATCH"):
            study_runner.analysis_plan(study)
        declaration = study.gate["gate_candidate_configs"]["airlock_core"]
        study.artifacts[declaration["config_sha256"]] = {
            "schema_version": 1,
            "system_id": "single_detector",
        }
        with self.assertRaises(confirmation.ConfirmationRefused):
            study_runner.frozen_models(study)
        self.assertFalse(fixture.ledger_path.exists())

    def test_oof_dependence_and_calibration_model_drift_refuse_before_reservation(self):
        fixture = complete_fixture(Path(self.temporary.name))
        study = fixture.validate()
        digest = study.gate["gate_candidate_configs"]["airlock_core"]["model_manifest_sha256"]
        original = copy.deepcopy(study.artifacts[digest])
        for mutation in ("groups", "weights"):
            artifact = copy.deepcopy(original)
            if mutation == "groups":
                artifact["payload"]["provenance"]["comparator_oof_dependence_groups"][
                    "origin_group"
                ] = []
            else:
                artifact["payload"]["systems"]["airlock_uncalibrated"]["weights"][0] += 0.1
            artifact["sha256"] = modeling.digest(
                {key: value for key, value in artifact.items() if key != "sha256"}
            )
            study.artifacts[digest] = artifact
            with self.assertRaises(ValueError):
                study_runner.frozen_models(study)
        self.assertFalse(fixture.ledger_path.exists())


if __name__ == "__main__":
    unittest.main()
