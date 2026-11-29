"""Metadata preflight cannot authorize production or mutate the runtime store."""

import contextlib
import io
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from scripts.deployment_preflight import CONFIGS, main, preflight


class DeploymentPreflightTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / "configs").mkdir()
        (self.root / "requirements.txt").write_text("PyYAML==6.0.3\n")
        for _, filename in CONFIGS.values():
            (self.root / "configs" / filename).write_text("enabled: false\n")
        (self.root / "configs/framework.yaml").write_text(
            "mode: framework_mock\nmock_scenarios: true\n"
        )
        (self.root / "configs/local_detector.yaml").write_text(
            "enabled: false\nrouting: hold_all\napprove_threshold: null\nreject_threshold: null\n"
        )
        self.env = {"AIRLOCK_AUTHOR_TOKEN": "a" * 40, "AIRLOCK_OPERATOR_TOKEN": "o" * 40}

    def snapshot(self):
        return {
            str(p.relative_to(self.root)): p.read_bytes()
            for p in self.root.rglob("*")
            if p.is_file()
        }

    def test_pass_is_only_metadata_and_production_always_blocked_without_mutation(self):
        before = self.snapshot()
        with patch("importlib.metadata.version", return_value="6.0.3"):
            result = preflight(self.root, self.env)
        self.assertEqual(result["local_metadata_status"], "PASSED")
        self.assertEqual(result["production_status"], "BLOCKED")
        self.assertEqual(result["database_integrity"], "NOT_CHECKED")
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / "storage").exists())

    def test_no_secrets_paths_or_exception_details_in_report(self):
        secret_path = self.root / "private-person-secret-config.yaml"
        secret_path.write_text("not: [valid")
        self.env["AIRLOCK_CONFIG"] = str(secret_path)
        raw = json.dumps(preflight(self.root, self.env))
        self.assertNotIn(str(self.root), raw)
        self.assertNotIn(secret_path.name, raw)
        for token in self.env.values():
            self.assertNotIn(token, raw)
        self.assertIn('"local_metadata_status": "BLOCKED"', raw)

    def test_database_header_is_read_only_and_schema_mismatch_blocks(self):
        directory = self.root / "runtime"
        directory.mkdir()
        self.env["AIRLOCK_DATA_DIR"] = str(directory)
        database = directory / "airlock.sqlite3"
        header = bytearray(100)
        header[:16] = b"SQLite format 3\x00"
        header[60:64] = (4).to_bytes(4, "big")
        database.write_bytes(header)
        before = self.snapshot()
        result = preflight(self.root, self.env)
        self.assertEqual(
            next(c for c in result["checks"] if c["check"] == "database_header")["state"],
            "SCHEMA_MISMATCH",
        )
        self.assertEqual(before, self.snapshot())
        self.assertEqual(list(directory.iterdir()), [database])

    def test_missing_database_does_not_hide_unsafe_storage(self):
        directory = self.root / "runtime"
        directory.mkdir()
        (directory / "unrelated.txt").write_text("preserve me")
        snapshot = self.snapshot()
        result = preflight(self.root, {**self.env, "AIRLOCK_DATA_DIR": str(directory)})
        check = next(item for item in result["checks"] if item["check"] == "database_header")
        self.assertEqual(check["state"], "UNREADABLE_OR_UNSAFE")
        self.assertFalse(check["passed"])
        self.assertEqual(snapshot, self.snapshot())

    def test_ignores_inactive_reviewer_credentials(self):
        result = preflight(self.root, {**self.env, "AIRLOCK_REVIEWER_TWO_TOKEN": "stale"})
        check = next(
            item for item in result["checks"] if item["check"] == "explicit_distinct_credentials"
        )
        self.assertTrue(check["passed"])

    def test_duplicate_tokens_and_real_auto_routing_block(self):
        self.env["AIRLOCK_OPERATOR_TOKEN"] = self.env["AIRLOCK_AUTHOR_TOKEN"]
        (self.root / "configs/local_detector.yaml").write_text(
            "enabled: true\nrouting: approve\napprove_threshold: 0.2\nreject_threshold: null\n"
        )
        result = preflight(self.root, self.env)
        failed = {c["check"] for c in result["checks"] if not c["passed"]}
        self.assertTrue(
            {
                "explicit_distinct_credentials",
                "real_detector_hold_boundary",
                "local_detector_disabled",
            }
            <= failed
        )

    def test_cli_exit_convention(self):
        with (
            patch(
                "scripts.deployment_preflight.preflight",
                return_value={"local_metadata_status": "PASSED"},
            ),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(main([]), 2)
            self.assertEqual(main(["--target", "local"]), 0)
        with (
            patch(
                "scripts.deployment_preflight.preflight",
                return_value={"local_metadata_status": "BLOCKED"},
            ),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(main(["--target", "local"]), 1)

    def test_dependency_mismatch_and_duplicate_configuration_are_rejected(self):
        (self.root / "configs/framework.yaml").write_text(
            "mode: framework_mock\nmode: public\nmock_scenarios: true\n"
        )
        with patch("importlib.metadata.version", return_value="different"):
            result = preflight(self.root, self.env)
        failed = {c["check"] for c in result["checks"] if not c["passed"]}
        self.assertTrue({"base_dependency_pins", "framework_metadata"} <= failed)

    def test_unhashable_config_key_returns_structured_refusal(self):
        (self.root / "configs/framework.yaml").write_text("? [mode]\n: framework_mock\n")
        result = preflight(self.root, self.env)
        self.assertIn({"check": "framework_metadata", "passed": False}, result["checks"])
        self.assertEqual(result["local_metadata_status"], "BLOCKED")

    def test_declared_model_file_is_never_opened(self):
        weights = self.root / "not-a-model.bin"
        weights.write_bytes(b"private bytes")
        config = self.root / "configs/local_detector.yaml"
        config.write_text(config.read_text() + "model_path: " + str(weights) + "\n")
        original = Path.open

        def guarded(path, *args, **kwargs):
            if path == weights:
                raise AssertionError("Preflight must not open model weights")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", guarded):
            preflight(self.root, self.env)
