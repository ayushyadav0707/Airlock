"""The verification runner isolates personal settings and preserves failed evidence."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import check_project as checks


class ProjectCheckTests(unittest.TestCase):
    def test_personal_credentials_and_airlock_settings_are_not_forwarded(self):
        clean, secrets = checks.isolated_environment(
            {"PATH": "tools", "AIRLOCK_DATA_DIR": "private", "MY_API_KEY": "sensitive-value"}
        )
        self.assertEqual(clean["PATH"], "tools")
        self.assertNotIn("AIRLOCK_DATA_DIR", clean)
        self.assertNotIn("MY_API_KEY", clean)
        self.assertEqual(
            checks.redact("sensitive-value Bearer unknown-token", secrets),
            "[REDACTED] Bearer [REDACTED]",
        )

    def test_failure_log_is_redacted_and_hashed(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            completed = subprocess.CompletedProcess(["python"], 2, b"bad secret-value")
            with patch.object(checks.subprocess, "run", return_value=completed) as run:
                result = checks.run_check("unit", ["python"], output, {}, ["secret-value"], 1)
            self.assertEqual(result["status"], "FAILED")
            self.assertEqual(result["exit_code"], 2)
            raw = (output / "unit.txt").read_bytes()
            self.assertNotIn(b"secret-value", raw)
            self.assertEqual(result["log_sha256"], checks.sha(raw))
            self.assertEqual(run.call_args.kwargs["cwd"], checks.ROOT)
            self.assertNotIn("shell", run.call_args.kwargs)

    def test_timeout_is_failure_and_keeps_partial_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(
                checks.subprocess,
                "run",
                side_effect=subprocess.TimeoutExpired(["python"], 1, output=b"partial"),
            ):
                result = checks.run_check("lint", ["python"], Path(temporary), {}, [], 1)
            self.assertEqual(result["status"], "TIMED_OUT")
            self.assertIsNone(result["exit_code"])
            self.assertIn("partial", (Path(temporary) / "lint.txt").read_text())

    def test_output_refuses_existing_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / "checks.json").write_text(json.dumps({"preserve": True}))
            with self.assertRaises(ValueError):
                checks.prepare_output(root)
            self.assertTrue(json.loads((root / "checks.json").read_text())["preserve"])

    def test_output_refuses_source_contamination_before_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / "airlock"
            source.mkdir()
            output = source / "reports"
            with patch.object(checks, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "outside the source inventory"):
                    checks.prepare_output(output)
            self.assertFalse(output.exists())

    def test_unit_summary_retains_skips(self):
        with tempfile.TemporaryDirectory() as temporary:
            raw = b"test_platform ... skipped 'platform'\nRan 5 tests in 0.1s\nOK (skipped=1)\n"
            with patch.object(
                checks.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["python"], 0, raw),
            ):
                result = checks.run_check("unit", ["python"], Path(temporary), {}, [], 1)
            self.assertEqual(result["observed_run_count"], 5)
            self.assertEqual(result["observed_skip_count"], 1)
            self.assertEqual(len(result["skip_details"]), 1)


if __name__ == "__main__":
    unittest.main()
