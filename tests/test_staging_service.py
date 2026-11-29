"""Private service refuses unsafe startup and cleans up owned supervisor state."""

import json
import os
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

from airlock.credentials import initialize, revoke
from scripts import staging_service as staging


class StagingServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.registry = self.root / "revocations.json"
        initialize(self.registry)
        self.environment = {
            "AIRLOCK_DATA_DIR": str(self.root / "data"),
            "AIRLOCK_REVOCATIONS_FILE": str(self.registry),
            "AIRLOCK_HEARTBEAT_FILE": str(self.root / "worker.json"),
            "AIRLOCK_AUTHOR_TOKEN": "a" * 40,
            "AIRLOCK_OPERATOR_TOKEN": "o" * 40,
        }

    def test_missing_explicit_paths_refuse_before_creating_store(self):
        for name in ("AIRLOCK_DATA_DIR", "AIRLOCK_REVOCATIONS_FILE", "AIRLOCK_HEARTBEAT_FILE"):
            environment = {k: v for k, v in self.environment.items() if k != name}
            with self.assertRaisesRegex(ValueError, "EXPLICIT_PATHS"):
                staging.validate_environment(environment)
        self.assertFalse((self.root / "data").exists())

    def test_default_fixture_launcher_refuses_image_pilot_environment(self):
        with self.assertRaisesRegex(ValueError, "STAGING_PROFILE_MISMATCH"):
            staging.validate_environment({**self.environment, "AIRLOCK_IMAGE_PILOT": "1"})
        self.assertFalse((self.root / "data").exists())

    def test_image_pilot_refuses_demo_bootstrap(self):
        environment = {
            **self.environment,
            "AIRLOCK_IMAGE_PILOT": "1",
            "AIRLOCK_UI_DEMO_PORT": "8000",
        }
        with self.assertRaisesRegex(ValueError, "STAGING_DEMO_BOOTSTRAP_REFUSED"):
            staging.validate_environment(environment, image_pilot=True)

    def test_image_probe_failure_refuses_start_and_releases_lock(self):
        settings = object()
        with (
            patch.object(staging, "validate_environment", return_value=settings) as validate,
            patch.object(
                staging,
                "verify_image_detector",
                side_effect=RuntimeError("IMAGE_PILOT_LOCAL_DETECTOR_UNAVAILABLE"),
            ) as probe,
            patch.object(staging, "services") as services,
        ):
            with self.assertRaisesRegex(RuntimeError, "IMAGE_PILOT_LOCAL_DETECTOR_UNAVAILABLE"):
                staging.supervisor(8000, self.environment, threading.Event(), image_pilot=True)
        validate.assert_called_once_with(
            {**self.environment, "AIRLOCK_IMAGE_PILOT": "1"}, image_pilot=True
        )
        probe.assert_called_once_with(settings)
        services.assert_not_called()
        self.assertFalse((self.root / "worker.json.supervisor.lock").exists())
        self.assertFalse((self.root / "data").exists())

    def test_active_registry_is_required_and_hot_revocation_refuses_restart(self):
        staging.validate_environment(self.environment)
        self.assertFalse((self.root / "data").exists())
        revoke(self.registry, self.environment["AIRLOCK_AUTHOR_TOKEN"])
        with self.assertRaisesRegex(ValueError, "ACTIVE_CREDENTIALS"):
            staging.validate_environment(self.environment)

    def test_paths_cannot_overlap_data_or_each_other(self):
        for path in (
            self.root / "data/worker.json",
            self.registry,
            self.registry.with_name(self.registry.name + ".lock"),
        ):
            environment = {**self.environment, "AIRLOCK_HEARTBEAT_FILE": str(path)}
            with self.assertRaises(ValueError):
                staging.validate_environment(environment)
        self.assertFalse((self.root / "data").exists())

    def test_lock_is_exclusive_and_cannot_delete_replacement(self):
        lock = self.root / "worker.lock"
        with staging.owned_lock(lock):
            with self.assertRaises(FileExistsError):
                with staging.owned_lock(lock):
                    self.fail("Must not share a supervisor lock")
            lock.write_bytes(b"replacement-owner")
        self.assertEqual(lock.read_bytes(), b"replacement-owner")

    def test_missing_lock_does_not_mask_the_shutdown_error(self):
        lock = self.root / "worker.lock"
        with self.assertRaisesRegex(RuntimeError, "original shutdown error"):
            with staging.owned_lock(lock):
                lock.unlink()
                raise RuntimeError("original shutdown error")

    def test_readiness_failure_stops_owned_children_and_removes_lock(self):
        exited = []

        @contextmanager
        def children(*_):
            try:
                yield [MagicMock(poll=lambda: None), MagicMock(poll=lambda: None)]
            finally:
                exited.append(True)

        stop = threading.Event()
        limits = {
            "readiness_timeout_seconds": 1,
            "monitor_interval_seconds": 0.1,
            "unhealthy_checks_before_exit": 1,
            "api_limit_concurrency": 32,
        }
        response = MagicMock(status_code=200)
        response.json.return_value = []
        with (
            patch.object(staging, "services", children),
            patch.object(staging, "configuration", return_value=limits),
            patch.object(staging, "wait_for_api"),
            patch.object(staging.time, "monotonic", side_effect=[0, 2]),
            patch.object(staging.httpx, "Client") as client,
        ):
            client.return_value.__enter__.return_value.get.return_value = response
            with self.assertRaisesRegex(RuntimeError, "NOT_READY"):
                staging.supervisor(8000, self.environment, stop)
        self.assertEqual(exited, [True])
        self.assertFalse((self.root / "worker.json.supervisor.lock").exists())

    def test_configuration_rejects_duplicate_boolean_and_excessive_limits(self):
        path = self.root / "staging.yaml"
        for raw in (
            "schema_version: 1\nschema_version: 1\nlimits: {}\n",
            json.dumps({"schema_version": True, "limits": {}}),
            json.dumps({"schema_version": 1, "limits": {"api_limit_concurrency": 100000}}),
        ):
            path.write_text(raw)
            with self.assertRaises(ValueError):
                staging.configuration({"AIRLOCK_STAGING_CONFIG": str(path)})

        limits = {
            "readiness_timeout_seconds": 10**400,
            "monitor_interval_seconds": 0.1,
            "unhealthy_checks_before_exit": 1,
            "api_limit_concurrency": 32,
        }
        path.write_text(json.dumps({"schema_version": 1, "limits": limits}))
        with self.assertRaisesRegex(ValueError, "STAGING_CONFIG_INVALID"):
            staging.configuration({"AIRLOCK_STAGING_CONFIG": str(path)})

    @unittest.skipUnless(os.name == "posix", "POSIX modes do not establish Windows ACL privacy")
    def test_shared_runtime_parent_refuses(self):
        self.root.chmod(0o755)
        self.addCleanup(self.root.chmod, 0o700)
        with self.assertRaisesRegex(ValueError, "PRIVATE_PARENT"):
            staging.validate_environment(self.environment)


if __name__ == "__main__":
    unittest.main()
