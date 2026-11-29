"""Useful Windows diagnostics without printing environment credentials."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from airlock.__main__ import demo_storage, failure_message, main, operation, services, wait_for_api


class LauncherTests(unittest.TestCase):
    def denied(self) -> PermissionError:
        error = PermissionError(13, "private exception detail", "blocked-path")
        error.winerror = 5
        return error

    def test_permission_message_has_stage_code_and_path_but_not_arbitrary_details(self) -> None:
        error = self.denied()
        error.add_note("Airlock operation: starting api process")
        message = failure_message(error)
        self.assertIn("starting api process", message)
        self.assertIn("Windows error: 5", message)
        self.assertIn("OS errno: 13", message)
        self.assertIn("blocked-path", message)
        self.assertNotIn("private exception detail", message)

    def test_operation_preserves_original_error(self) -> None:
        error = self.denied()
        with self.assertRaises(PermissionError) as caught:
            with operation("reserving a loopback port"):
                raise error
        self.assertIs(caught.exception, error)
        self.assertIn("Airlock operation: reserving a loopback port", error.__notes__)

    def test_temp_creation_failure_names_the_creation_step(self) -> None:
        with patch("airlock.__main__.tempfile.TemporaryDirectory", side_effect=self.denied()):
            with self.assertRaises(PermissionError) as caught:
                with demo_storage():
                    self.fail("Should not enter a failed temporary directory")
        self.assertIn("creating temporary demo storage", failure_message(caught.exception))

    def test_temp_cleanup_failure_is_distinct_from_creation(self) -> None:
        temporary = MagicMock(name="temporary")
        temporary.name = "unused-fake-path"
        temporary.cleanup.side_effect = self.denied()
        with patch("airlock.__main__.tempfile.TemporaryDirectory", return_value=temporary):
            with self.assertRaises(PermissionError) as caught:
                with demo_storage() as path:
                    self.assertEqual(path, temporary.name)
        self.assertIn("cleaning temporary demo storage", failure_message(caught.exception))

    def test_process_permission_error_names_the_process_being_started(self) -> None:
        settings = MagicMock(shutdown_seconds=1)
        with patch("airlock.__main__.load_settings", return_value=settings):
            with patch("airlock.__main__.subprocess.Popen", side_effect=self.denied()):
                with self.assertRaises(PermissionError) as caught:
                    with services(8000, {}):
                        self.fail("Should not enter failed services")
        self.assertIn("starting api process", failure_message(caught.exception))

    def test_startup_ignores_non_object_health_before_own_service_is_ready(self) -> None:
        process = MagicMock(airlock_nonce="own", poll=lambda: None)
        settings = MagicMock(startup_seconds=1, poll_seconds=0.1)
        unexpected = MagicMock(status_code=200)
        unexpected.json.return_value = []
        ready = MagicMock(status_code=200)
        ready.json.return_value = {"instance_nonce": "own"}
        client = MagicMock()
        client.get.side_effect = [unexpected, ready]
        with patch("airlock.__main__.time.sleep"):
            wait_for_api(client, [process], settings)
        self.assertEqual(client.get.call_count, 2)

    def test_optional_temp_parent_is_used_and_temporary_contents_are_removed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory) / "demo-temp"
            with demo_storage(parent) as path:
                actual = Path(path)
                self.assertEqual(actual.parent.resolve(), parent.resolve())
                (actual / "safe-test.txt").write_text("safe", encoding="utf-8")
            self.assertFalse(actual.exists())
            self.assertTrue(parent.exists())

    def test_diagnostic_cli_exits_with_traceback_without_dumping_environment(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("sys.argv", ["airlock", "demo", "--diagnose"]):
            with patch.dict(os.environ, {"AIRLOCK_AUTHOR_TOKEN": "do-not-print-this-credential"}):
                with patch("airlock.__main__.demonstrate", side_effect=self.denied()):
                    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                        with self.assertRaises(SystemExit) as caught:
                            main()
        self.assertEqual(caught.exception.code, 1)
        self.assertIn("Windows error: 5", stderr.getvalue())
        self.assertIn("Traceback", stderr.getvalue())
        self.assertNotIn("do-not-print-this-credential", stdout.getvalue() + stderr.getvalue())

    def test_owned_temporary_cleanup_retries_only_windows_sharing_violation(self) -> None:
        sharing = self.denied()
        sharing.winerror = 32
        temporary = MagicMock()
        temporary.name = "owned-fake-directory"
        temporary.cleanup.side_effect = [sharing, None]
        with (
            patch("airlock.__main__.tempfile.TemporaryDirectory", return_value=temporary),
            patch("airlock.__main__.time.sleep"),
        ):
            with demo_storage(cleanup_seconds=1):
                pass
        self.assertEqual(temporary.cleanup.call_count, 2)


if __name__ == "__main__":
    unittest.main()
