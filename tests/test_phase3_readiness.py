"""Bounded metadata-only readiness and refusal tests; no study data or inference."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import phase3_readiness as ready
from scripts.validation_prep import ROOT, encoded


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ready.CATALOG:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / name).read_bytes())
        # A hypothetical matching candidate, never a real freeze or owner record.
        # Bind copied fixture bytes; real historical acceptance hashes stay historical.
        self.change_json(
            ready.OWNER,
            lambda value: value["accepted_policy"].update(
                current_metadata_updated_sha256=ready.sha((self.root / ready.POLICY).read_bytes())
            ),
        )
        self.change_json(
            ready.ACCEPTANCE,
            lambda value: value.update(
                protected_sha256={
                    name: ready.sha((self.root / name).read_bytes())
                    for name in (ready.POLICY, ready.GATES, ready.DETECTOR)
                }
            ),
        )
        self.change_json(
            ready.FREEZE,
            lambda value: value.update(
                instructions=[
                    {
                        "path": name,
                        "bytes": len((self.root / name).read_bytes()),
                        "sha256": ready.sha((self.root / name).read_bytes()),
                        "canonical_commit": None,
                    }
                    for name in (ready.POLICY, ready.GUIDE)
                ]
            ),
        )

    def report(self):
        return ready.build_report(self.root)

    def change_json(self, name, change):
        path = self.root / name
        value = json.loads(path.read_bytes())
        change(value)
        path.write_bytes(encoded(value))

    def test_matching_fixture_metadata_is_observed_without_authorizing_study(self):
        report = self.report()
        self.assertEqual(report["status"], "BLOCKED_FOR_REAL_STUDY")
        self.assertFalse(any(report["authorization"].values()))
        observed = report["observations"]
        self.assertEqual(observed["phase2_exit_record"], "recorded_local_acceptance")
        self.assertEqual(
            observed["phase2_current_protected_bindings"], "hashes_match_not_attestation"
        )
        self.assertEqual(observed["instruction_candidate_bindings"], "hashes_match_not_attestation")
        self.assertEqual(
            observed["policy_acceptance_current_binding"], "hashes_match_not_attestation"
        )
        self.assertEqual(observed["real_detector_config"], "hold_only_null_thresholds")
        self.assertEqual(report["stage_a"]["worksheet_status"], "unapproved_metadata_leads")
        self.assertEqual(report["stage_a"]["metadata_leads"], 4)
        self.assertEqual(report["stage_a"]["status"], "PREPARATION_ONLY")
        self.assertTrue(report["gates"])
        self.assertTrue(all(row["state"] == "Untested" for row in report["gates"]))
        self.assertEqual(report, self.report())

    def test_missing_artifacts_produce_specific_inventory_without_guessing(self):
        (self.root / ready.POLICY).unlink()
        (self.root / ready.INVENTORY).unlink()
        (self.root / ready.STAGE_A_WORKSHEET).unlink()
        report = self.report()
        self.assertEqual(report["artifacts"][ready.POLICY]["status"], "missing")
        self.assertEqual(
            report["observations"]["development_fixture_inventory"], "unavailable_or_invalid"
        )
        self.assertEqual(
            report["observations"]["policy_acceptance_current_binding"], "target_unavailable"
        )
        self.assertFalse(report["authorization"]["annotation"])
        self.assertIsNone(report["stage_a"]["metadata_leads"])

    def test_stage_a_worksheet_cannot_claim_acquisition_or_duplicate_leads(self):
        path = self.root / ready.STAGE_A_WORKSHEET
        original = path.read_bytes()
        for change in (
            lambda value: value["authorization"].update(acquisition=True),
            lambda value: value.update(approved_items=1),
            lambda value: value["items"][0]["acquisition"].update(status="acquired"),
            lambda value: value["items"].append(copy.deepcopy(value["items"][0])),
        ):
            path.write_bytes(original)
            self.change_json(ready.STAGE_A_WORKSHEET, change)
            report = self.report()
            self.assertEqual(report["stage_a"]["worksheet_status"], "unavailable_or_invalid")
            self.assertIsNone(report["stage_a"]["metadata_leads"])
            self.assertFalse(any(report["authorization"].values()))

    def test_duplicate_nonfinite_and_oversized_metadata_are_invalid(self):
        path = self.root / ready.OWNER
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}', b"x" * 65537):
            with self.subTest(raw=raw[:30]):
                path.write_bytes(raw)
                report = self.report()
                self.assertEqual(report["artifacts"][ready.OWNER]["status"], "invalid")
                self.assertEqual(
                    report["observations"]["policy_content_acceptance"], "not_established"
                )

    def test_changed_policy_is_stale_in_all_binding_records(self):
        path = self.root / ready.POLICY
        path.write_bytes(path.read_bytes() + b"\nchanged rule bytes\n")
        observed = self.report()["observations"]
        self.assertEqual(observed["policy_acceptance_current_binding"], "stale_bindings")
        self.assertEqual(observed["phase2_current_protected_bindings"], "stale_bindings")
        self.assertEqual(
            observed["instruction_candidate_bindings"], "stale_or_unavailable_bindings"
        )

    def test_historical_candidate_mismatch_is_reported_without_rewriting(self):
        path = self.root / ready.FREEZE
        original = (ROOT / ready.FREEZE).read_bytes()
        path.write_bytes(original)
        report = self.report()
        self.assertEqual(
            report["observations"]["instruction_candidate_bindings"],
            "stale_or_unavailable_bindings",
        )
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(report["authorization"]["annotation"])

    def test_claimed_completion_frozen_flags_and_prose_cannot_authorize(self):
        self.change_json(
            ready.FREEZE,
            lambda value: value.update(
                status="FROZEN",
                guide_process_confirmed=True,
                policy_understanding_demonstrated=True,
                annotation_authorized=True,
                git_tag="claimed-freeze",
            ),
        )
        gate = self.root / ready.GATES
        gate.write_text(
            gate.read_text().replace("status: draft", "status: frozen"), encoding="utf8"
        )
        (self.root / "results/datasets.md").write_text("All datasets approved", encoding="utf8")
        report = self.report()
        self.assertFalse(any(report["authorization"].values()))
        self.assertEqual(
            report["observations"]["gate_freeze"], "not_verified_even_if_declared_frozen"
        )
        self.assertEqual(
            report["observations"]["instruction_freeze"], "not_verified_candidate_is_not_freeze"
        )

    def test_unknown_paths_duplicate_bindings_and_wrong_types_are_not_followed(self):
        path = self.root / ready.FREEZE
        original = json.loads(path.read_bytes())
        for replacement in (
            "../secret.json",
            "storage/labels.sqlite3",
            [ready.POLICY],
            ready.GUIDE,
        ):
            with self.subTest(replacement=replacement):
                value = copy.deepcopy(original)
                value["instructions"][0]["path"] = replacement
                path.write_bytes(encoded(value))
                self.assertEqual(
                    self.report()["observations"]["instruction_candidate_bindings"],
                    "invalid_bindings",
                )

    def test_reparse_metadata_and_output_are_refused(self):
        target = self.root / ready.POLICY
        actual = Path.lstat

        def reparse(path, *args, **kwargs):
            info = actual(path, *args, **kwargs)
            if path == target:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=1024)
            return info

        with patch.object(Path, "lstat", reparse):
            self.assertEqual(self.report()["artifacts"][ready.POLICY]["status"], "invalid")
        target = self.root / "results"
        with patch.object(Path, "lstat", reparse):
            with self.assertRaises(ValueError):
                ready.write_report({}, target / "new.json", self.root)
        self.assertFalse((target / "new.json").exists())

    def test_report_is_exclusive_and_cannot_target_live_storage(self):
        report = self.report()
        target = self.root / "results/readiness.json"
        ready.write_report(report, target, self.root)
        before = target.read_bytes()
        with self.assertRaises(FileExistsError):
            ready.write_report({}, target, self.root)
        self.assertEqual(target.read_bytes(), before)
        for name in ("storage/live.json", "results/../live.json", "results/not-json.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ready.write_report({}, self.root / name, self.root)
        self.assertFalse((self.root / "storage").exists())

    def test_locked_or_score_bearing_fixture_metadata_is_not_silently_filtered(self):
        path = self.root / ready.INVENTORY
        original = json.loads(path.read_bytes())
        for field, value in (("split", "test_locked"), ("scores", {"nsfw": 0.2})):
            rows = copy.deepcopy(original)
            rows[0][field] = value
            path.write_bytes(encoded(rows))
            report = self.report()
            self.assertEqual(
                report["observations"]["development_fixture_inventory"], "unavailable_or_invalid"
            )
            self.assertNotIn('"nsfw"', json.dumps(report))

    def test_no_media_database_network_or_live_store_access(self):
        actual = Path.open
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        reads = []

        def guarded(path, *args, **kwargs):
            mode = args[0] if args else kwargs.get("mode", "r")
            self.assertNotIn("w", mode)
            self.assertNotIn("x", mode)
            self.assertNotIn("+", mode)
            self.assertNotIn(path.suffix, {".ppm", ".png", ".jpg", ".onnx", ".sqlite3"})
            reads.append(path)
            return actual(path, *args, **kwargs)

        with patch.object(Path, "open", guarded), patch("socket.create_connection") as network:
            self.report()
            network.assert_not_called()
        self.assertTrue(reads)
        self.assertEqual(
            before, sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        )

    def test_cli_refuses_real_modes_before_creating_reports(self):
        for mode in ("study", "confirmation"):
            target = self.root / (mode + ".json")
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.phase3_readiness",
                    "--mode",
                    mode,
                    "--report",
                    str(target),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("unsupported", result.stderr)
            self.assertFalse(target.exists())

    def test_cli_reports_current_blockers_without_serving_or_inference(self):
        result = subprocess.run(
            [sys.executable, "-m", "scripts.phase3_readiness"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "BLOCKED_FOR_REAL_STUDY")
        self.assertFalse(any(report["authorization"].values()))

    def test_cli_retention_uses_idle_deadline_for_late_closure(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.phase3_readiness",
                "--last-activity-utc",
                "2026-11-24T12:00:00Z",
                "--closure-utc",
                "2027-01-01T12:00:00Z",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(
            report["stage_a"]["retention_from_supplied_times"]["retention_due_at"],
            "2027-03-24T12:00:00Z",
        )
        self.assertFalse(any(report["authorization"].values()))

    def test_invalid_gate_shapes_never_produce_supported_state(self):
        for value in ({}, {"gates": {"ablation_gates": {"G-PRIMARY": {}}, "G-PRIMARY": {}}}):
            (self.root / ready.GATES).write_text(json.dumps(value), encoding="utf8")
            report = self.report()
            self.assertEqual(report["gates"], [])
            self.assertEqual(report["ml_result_state"], "Untested")
