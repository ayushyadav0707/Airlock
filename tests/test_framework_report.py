"""Saved-evidence reproduction is deterministic and cannot promote or rerun studies."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import framework_report as report
from scripts.validation_prep import ROOT, encoded


class FrameworkReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "results").mkdir()
        (self.root / "output").mkdir()
        self.record = {
            "date": "2026-11-24",
            "status": "PASSED",
            "unit_summary": {"run": 4, "passed": 3, "failed": 0, "skipped": 1},
            "checks": [{"name": "unit", "exit_code": 0}],
            "ml_result_state": "Untested",
            "ml_wording": report.WORDING,
        }
        self.manifest = {
            "schema_version": 1,
            "kind": report.KIND,
            "claim_level": 3,
            "ml_result_state": "Untested",
            "ml_wording": report.WORDING,
            "provenance": {
                "date": "2026-11-24",
                "base_commit": "a" * 40,
                "policy_version": "mock-routing-v1",
                "model_version": "mock-detector-v1",
                "dataset_versions": ["airlock-harmless-colors:v1"],
                "seed": 42,
            },
            "records": [],
        }
        self.manifest_path = self.root / "results/manifest.json"
        self.save_record(self.record)

    def save_record(self, value):
        raw = encoded(value)
        (self.root / "results/check.json").write_bytes(raw)
        self.manifest["records"] = [
            {"id": "checks", "path": "results/check.json", "sha256": report.sha(raw)}
        ]
        self.save_manifest()

    def save_manifest(self):
        self.manifest_path.write_bytes(encoded(self.manifest))

    def build(self):
        return report.build(self.manifest_path, self.root)

    def test_byte_identical_reports_and_completion_manifest_from_same_saved_evidence(self):
        first = self.build()
        self.assertEqual(first, self.build())
        self.assertEqual(
            first["records"][0]["summary"]["unit_summary"], self.record["unit_summary"]
        )
        a, b = self.root / "output/one", self.root / "output/two"
        report.write(first, a, self.root)
        report.write(self.build(), b, self.root)
        self.assertEqual(
            {p.name for p in a.iterdir()}, {"report.json", "report.md", "REPORT_MANIFEST.json"}
        )
        for path in a.iterdir():
            self.assertEqual(path.read_bytes(), (b / path.name).read_bytes())
        completion = json.loads((a / "REPORT_MANIFEST.json").read_bytes())
        for name, binding in completion["files"].items():
            raw = (a / name).read_bytes()
            self.assertEqual(binding, {"bytes": len(raw), "sha256": report.sha(raw)})
        self.assertIn("4 run; 3 passed; 0 failed; 1 skipped", (a / "report.md").read_text())

    def test_changed_or_missing_saved_input_refuses_without_creating_output(self):
        path = self.root / "results/check.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            self.build()
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.build()
        self.assertEqual(list((self.root / "output").iterdir()), [])

    def test_strict_duplicate_nonfinite_and_oversized_metadata_refused(self):
        path = self.root / "results/check.json"
        for raw in (
            b'{"status":"PASSED","status":"FAILED"}',
            b'{"number":NaN}',
            b'{"number":1e999}',
            b"x" * 65537,
        ):
            with self.subTest(raw=raw[:35]):
                path.write_bytes(raw)
                self.manifest["records"][0]["sha256"] = report.sha(raw)
                self.save_manifest()
                with self.assertRaises(ValueError):
                    self.build()

    def test_duplicate_ids_paths_self_reference_and_unsafe_paths_refused(self):
        original = copy.deepcopy(self.manifest)
        for value in (
            [original["records"][0], {**original["records"][0], "id": "other"}],
            [original["records"][0], {**original["records"][0], "path": "results/other.json"}],
            [{**original["records"][0], "path": "results/manifest.json"}],
        ):
            self.manifest["records"] = value
            self.save_manifest()
            with self.assertRaises((ValueError, FileNotFoundError)):
                self.build()
        for name in (
            "../secret.json",
            "results/../secret.json",
            "storage/labels.sqlite3",
            "results/image.png",
            "results/sub/check.json",
            "results\\check.json",
            "C:/secret.json",
        ):
            self.manifest = copy.deepcopy(original)
            self.manifest["records"][0]["path"] = name
            self.save_manifest()
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.build()

    def test_overlapping_record_counts_are_never_summed(self):
        second = self.root / "results/second.json"
        second.write_bytes(encoded(self.record))
        self.manifest["records"].append(
            {
                "id": "rerun",
                "path": "results/second.json",
                "sha256": report.sha(second.read_bytes()),
            }
        )
        self.save_manifest()
        result = self.build()
        self.assertEqual(
            [row["summary"]["unit_summary"]["run"] for row in result["records"]], [4, 4]
        )
        self.assertNotIn("unit_summary", result)
        self.assertIn("No test or case totals are aggregated", report.markdown(result).decode())

    def test_invalid_counts_status_and_ml_or_locked_claims_refuse(self):
        invalid = [
            {**self.record, "unit_summary": {"run": 5, "passed": 3, "failed": 0, "skipped": 1}},
            {**self.record, "checks": [{"exit_code": 1}]},
            {**self.record, "cases": {"failed": False}},
            {**self.record, "status": ["PASSED"]},
            {**self.record, "claim_level": 1},
            {**self.record, "ml_result_state": "Supported"},
            {**self.record, "split": "test_locked"},
            {**self.record, "locked_test_used": True},
        ]
        for value in invalid:
            with self.subTest(value=value):
                self.save_record(value)
                with self.assertRaises(ValueError):
                    self.build()

    def test_unknown_content_and_command_references_are_not_copied_opened_or_executed(self):
        self.save_record(
            {
                **self.record,
                "secret": "do-not-echo-credentials",
                "media_path": "storage/image.jpg",
                "command": ["do-not-execute"],
                "scope": "do-not-echo-private-free-text",
            }
        )
        with patch("subprocess.run") as execute, patch("socket.create_connection") as network:
            rendered = encoded(self.build())
            execute.assert_not_called()
            network.assert_not_called()
        for text in (b"do-not-echo", b"do-not-execute", b"storage/image.jpg"):
            self.assertNotIn(text, rendered)

    def test_absent_typed_command_counts_are_not_guessed(self):
        self.save_record({"status": "PASSED", "checks": ["some saved prose", {"unknown": True}]})
        summary = self.build()["records"][0]["summary"]
        self.assertEqual(
            summary["checks"], {"listed": 2, "with_exit_status": 0, "passed": 0, "failed": 0}
        )
        self.assertNotIn("unit_summary", summary)

    def test_reparse_input_and_output_refused_without_following(self):
        actual = Path.lstat
        target = self.root / "results/check.json"

        def reparse(path, *args, **kwargs):
            info = actual(path, *args, **kwargs)
            return (
                SimpleNamespace(st_mode=info.st_mode, st_file_attributes=1024)
                if path == target
                else info
            )

        with patch.object(Path, "lstat", reparse), self.assertRaises(ValueError):
            self.build()
        target = self.root / "output"
        with patch.object(Path, "lstat", reparse), self.assertRaises(ValueError):
            report.write({}, target / "new", self.root)
        self.assertEqual(list(target.iterdir()), [])

    def test_output_never_overwrites_or_targets_live_storage(self):
        result = self.build()
        target = self.root / "output/complete"
        report.write(result, target, self.root)
        before = (target / "report.json").read_bytes()
        with self.assertRaises(FileExistsError):
            report.write(result, target, self.root)
        self.assertEqual((target / "report.json").read_bytes(), before)
        for destination in (
            self.root / "storage/new",
            self.root / "output/../escape",
            self.root / "output/UPPER",
        ):
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                report.write(result, destination, self.root)

    def test_interrupted_output_has_no_completion_marker_and_is_preserved(self):
        result = self.build()
        target = self.root / "output/partial"
        actual = Path.open

        def interrupted(path, *args, **kwargs):
            if path == target / "report.md":
                raise OSError("injected")
            return actual(path, *args, **kwargs)

        with patch.object(Path, "open", interrupted), self.assertRaises(OSError):
            report.write(result, target, self.root)
        self.assertTrue((target / "report.json").exists())
        self.assertFalse((target / "REPORT_MANIFEST.json").exists())
        with self.assertRaises(FileExistsError):
            report.write(result, target, self.root)

    def test_manifest_shape_limits_and_unsupported_run_modes_refuse(self):
        self.manifest["provenance"]["unexpected_token"] = "never-echo"
        self.save_manifest()
        with self.assertRaises(ValueError):
            self.build()
        for mode in ("study", "confirmation"):
            target = self.root / "output/no-report"
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.framework_report",
                    str(self.manifest_path),
                    "--output",
                    str(target),
                    "--mode",
                    mode,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("unsupported", result.stderr)
            self.assertFalse(target.exists())
