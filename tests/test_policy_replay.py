"""Harmless fixture replay: original reproduction, scope and no locked score reads."""

import asyncio
import copy
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from airlock.domain import Scenario
from airlock.replay import FEATURE, fixture_packet, replay
from airlock.worker import Worker
from scripts import policy_replay
from scripts.validation_prep import ROOT, digest, encoded
from tests import test_phase2 as prior


class PolicyReplayTests(TestCase):
    def setUp(self):
        self.packet = fixture_packet()
        self.original = self.packet["original_policy"]

    def test_original_reproduction_and_proposed_changes_are_independent(self):
        before = copy.deepcopy(self.packet)
        proposed = {
            **self.original,
            "policy_version": "proposed-v2",
            "approve_max": 0.6,
            "reject_min": 0.95,
        }
        result = replay(self.packet, proposed)
        self.assertTrue(result["original_reproduction"]["passed"])
        self.assertEqual(len(result["changed_decisions"]), 2)
        self.assertIsNone(result["errors"]["original"])
        self.assertFalse(result["routing_changed"])
        self.assertEqual(self.packet, before)

    def test_recorded_mismatch_is_exposed_not_silently_repaired(self):
        self.packet["records"][0]["recorded_state"] = "REJECTED"
        result = replay(self.packet, self.original)
        self.assertFalse(result["original_reproduction"]["passed"])
        self.assertEqual(len(result["original_reproduction"]["mismatches"]), 1)

    def test_incomplete_known_inventory_and_partial_groups_refuse(self):
        for trim_complete in (False, True):
            packet = copy.deepcopy(self.packet)
            packet["inventory"] = packet["inventory"][:1]
            packet["records"] = packet["records"][:1]
            if trim_complete:
                packet["complete_inventory"] = packet["complete_inventory"][:1]
            packet["inventory_sha256"] = digest(packet["inventory"])
            with (
                self.subTest(trim_complete=trim_complete),
                self.assertRaisesRegex(ValueError, "canonical fixture member|dependence group"),
            ):
                replay(packet, self.original)

    def test_model_identity_is_required_and_remains_unverified_declaration(self):
        result = replay(self.packet, self.original)
        self.assertEqual(
            result["provenance"]["declared_model_version"], self.packet["model_version"]
        )
        self.assertFalse(result["provenance"]["model_version_verified"])
        self.packet["model_version"] = "local-real-detector"
        with self.assertRaises(ValueError):
            replay(self.packet, self.original)

    def test_missing_features_require_rescoring_without_guessed_routing(self):
        result = replay(
            self.packet, {**self.original, "required_features": [FEATURE, "scene_context"]}
        )
        self.assertTrue(result["rescoring_required"])
        self.assertEqual(result["missing_features"], ["scene_context"])
        self.assertIsNone(result["changed_decisions"])
        self.assertIsNone(result["review_volume"]["proposed"])
        self.assertIsNone(result["errors"]["proposed"])

    def test_operational_failures_and_mock_escalation_stay_flagged(self):
        self.packet["records"][0].update(
            simulated_score=None, failure_reason="SCAN_TIMEOUT", recorded_state="HELD"
        )
        self.packet["records"][1].update(
            simulated_score=None, escalated=True, recorded_state="ESCALATED"
        )
        result = replay(self.packet, {**self.original, "approve_max": 0.95, "reject_min": 1})
        self.assertTrue(result["original_reproduction"]["passed"])
        self.assertEqual(result["review_volume"]["proposed"]["review_count"], 2)

    def test_synthetic_error_denominators_keep_unknown_and_missing_class(self):
        self.packet["records"][1]["synthetic_label"] = "VIOLATION"
        result = replay(self.packet, {**self.original, "approve_max": 0.6, "reject_min": 0.95})
        errors = result["errors"]["proposed"]
        self.assertEqual(errors["missed_synthetic_violations"], 1)
        self.assertEqual(errors["unresolved"], 2)
        self.assertIsNone(errors["wrongful_reject_fraction"])

    def test_locked_and_calibration_inputs_refuse_before_records_access(self):
        for split in ("test_locked", "calibration"):
            packet = copy.deepcopy(self.packet)
            for group in ("inventory", "complete_inventory"):
                for row in packet[group]:
                    row["split"] = split
            packet["records"] = object()  # Would fail if examined first.
            with self.assertRaisesRegex(ValueError, "Locked|train/validation"):
                replay(packet, self.original)

    def test_file_cli_never_opens_scores_for_locked_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            rows = copy.deepcopy(self.packet["inventory"])
            for row in rows:
                row["split"] = "test_locked"
            inventory = folder / "inventory.json"
            inventory.write_bytes(encoded(rows))
            score = folder / "must-not-open.json"
            original = policy_replay.metadata
            calls = []

            def observed(path, limit):
                calls.append(path)
                if path == score:
                    raise AssertionError("Locked scores opened")
                return original(path, limit)

            with (
                patch.object(policy_replay, "metadata", observed),
                self.assertRaisesRegex(ValueError, "Locked"),
            ):
                policy_replay.from_files(inventory, inventory, score, folder / "policy.json")
            self.assertNotIn(score, calls)

    def test_hash_malformed_membership_and_real_scope_refuse(self):
        mutations = (
            lambda p: p.update(original_policy_sha256="0" * 64),
            lambda p: p.update(kind="real_detector_scores"),
            lambda p: p["records"].pop(),
            lambda p: p["records"][0].update(simulated_score=True),
            lambda p: p["records"][0].update(simulated_score=float("nan")),
            lambda p: p["records"][0].update(label="ALLOW"),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                packet = copy.deepcopy(self.packet)
                mutate(packet)
                with self.assertRaises((ValueError, TypeError)):
                    replay(packet, self.original)

    def test_unknown_source_or_features_cannot_admit_new_media(self):
        for group in ("inventory", "complete_inventory"):
            for row in self.packet[group]:
                row["dataset_id"] = "other-source"
        with self.assertRaisesRegex(ValueError, "exact admitted fixture"):
            replay(self.packet, self.original)

    def test_invalid_policy_numeric_edges_and_feature_duplicates_refuse(self):
        for change in (
            {"approve_max": True},
            {"reject_min": float("inf")},
            {"approve_max": 0.9, "reject_min": 0.2},
            {"required_features": [FEATURE, FEATURE]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replay(self.packet, {**self.original, **change})

    def test_cli_fixture_mode_does_not_need_media_or_model(self):
        result = subprocess.run(
            [sys.executable, "-m", "scripts.policy_replay", "--fixture"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"passed": true', result.stdout)
        self.assertIn('"routing_changed": false', result.stdout)

    def test_replays_actual_recorded_worker_decisions_without_touching_store(self):
        case = prior.Phase2Tests()
        try:
            case.setUp()
            for record, row, scenario in zip(
                self.packet["records"],
                sorted(self.packet["inventory"], key=lambda r: r["item_id"]),
                (Scenario.APPROVE, Scenario.HOLD, Scenario.REJECT),
            ):
                media = case.settings.approved_fixtures[row["media_sha256"]]
                sid = case.store.submit("author", media, scenario, row["item_id"])
                asyncio.run(Worker(case.store).run_once())
                with case.store.connection() as connection:
                    decision = connection.execute(
                        "SELECT target,simulated_score FROM decision_history WHERE submission_id=? ORDER BY sequence LIMIT 1",
                        (sid,),
                    ).fetchone()
                record.update(
                    recorded_state=decision["target"], simulated_score=decision["simulated_score"]
                )
            with case.store.connection() as connection:
                before = list(connection.iterdump())
            result = replay(self.packet, self.original)
            self.assertTrue(result["original_reproduction"]["passed"])
            with case.store.connection() as connection:
                self.assertEqual(list(connection.iterdump()), before)
            self.assertEqual(digest(self.packet["inventory"]), self.packet["inventory_sha256"])
        finally:
            case.doCleanups()
