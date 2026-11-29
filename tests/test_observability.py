"""Readiness is bound to this store/launch and exposes only safe aggregates."""

import asyncio
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from airlock.api import create_app
from airlock.config import load_settings
from airlock.domain import Scenario, WorkflowError
from airlock.observability import Monitor
from airlock.store import Store
from airlock.worker import Worker
from tests.test_workflow import AUTHOR, OPERATOR


class ObservabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.heartbeat_dir = self.root / "signals"
        self.heartbeat_dir.mkdir(mode=0o700)
        self.path = self.heartbeat_dir / "worker.json"
        self.env = {
            "AIRLOCK_AUTHOR_TOKEN": AUTHOR,
            "AIRLOCK_OPERATOR_TOKEN": OPERATOR,
            "AIRLOCK_DATA_DIR": str(self.root / "data"),
            "AIRLOCK_HEARTBEAT_FILE": str(self.path),
            "AIRLOCK_INSTANCE_NONCE": "1" * 64,
        }
        self.settings = load_settings(env=self.env)
        self.store = Store(self.settings)
        self.now = [1000.0]
        self.monitor = Monitor(self.settings, env=self.env, clock=lambda: self.now[0])
        self.media = next(iter(self.settings.approved_fixtures.values()))

    def change_signal(self, **values):
        record = json.loads(self.path.read_text())
        record.update(values)
        self.path.write_text(json.dumps(record), encoding="utf8")

    def client(self):
        with patch.dict("os.environ", self.env):
            app = create_app(self.settings)
        app.state.monitor.clock = lambda: self.now[0]
        result = TestClient(app)
        self.addCleanup(result.close)
        return result

    def test_missing_recent_stale_future_and_degraded_signals_fail_closed(self):
        self.assertEqual(self.monitor.signal(), "UNAVAILABLE_OR_INVALID")
        self.assertFalse(self.monitor.snapshot(self.store)["ready"])
        self.monitor.publish()
        self.assertTrue(self.monitor.snapshot(self.store)["ready"])
        self.now[0] += self.monitor.limits["heartbeat_max_age_seconds"] + 1
        self.assertEqual(self.monitor.signal(), "STALE")
        self.now[0] = 1000.0
        self.change_signal(observed_at=1100)
        self.assertEqual(self.monitor.signal(), "CLOCK_INVALID")
        self.change_signal(observed_at=1000, state="blocked")
        self.assertEqual(self.monitor.signal(), "WORKER_DEGRADED")

    def test_new_launch_needs_new_worker_signal_and_other_store_cannot_replace(self):
        self.monitor.publish()
        newer = Monitor(
            self.settings, env={**self.env, "AIRLOCK_INSTANCE_NONCE": "2" * 64}, clock=lambda: 1000
        )
        self.assertEqual(newer.signal(), "IDENTITY_MISMATCH")
        newer.publish()
        self.assertEqual(newer.signal(), "RECENT_COMPLETED_ITERATION")
        other = Monitor(replace(self.settings, data_dir=self.root / "other"), env=self.env)
        before = self.path.read_bytes()
        self.assertEqual(other.signal(), "IDENTITY_MISMATCH")
        with self.assertRaises(ValueError):
            other.publish()
        self.assertEqual(self.path.read_bytes(), before)

    def test_same_pilot_store_can_switch_between_known_routing_profiles(self):
        env = {
            **self.env,
            "AIRLOCK_IMAGE_PILOT": "1",
            "AIRLOCK_REVOCATIONS_FILE": str(self.root / "revocations.json"),
            "AIRLOCK_REVIEWER_ONE_TOKEN": "r" * 32,
        }
        review = Monitor(load_settings(env=env), env=env)
        review.publish()
        auto_env = {
            **env,
            "AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE": "1",
            "AIRLOCK_INSTANCE_NONCE": "2" * 64,
        }
        automatic = Monitor(load_settings(env=auto_env), env=auto_env)
        self.assertEqual(automatic.signal(), "IDENTITY_MISMATCH")
        automatic.publish()
        self.assertEqual(automatic.signal(), "RECENT_COMPLETED_ITERATION")
        self.assertEqual(review.signal(), "IDENTITY_MISMATCH")
        self.change_signal(config_sha256="f" * 64)
        with self.assertRaisesRegex(ValueError, "Refused unrelated heartbeat replacement"):
            Monitor(review.settings, env=env).publish()

    def test_signal_uses_one_clock_read_for_validation_and_age(self):
        self.monitor.publish()
        with patch.object(self.monitor, "clock", side_effect=[self.now[0], float("nan")]) as clock:
            self.assertEqual(self.monitor.signal(), "RECENT_COMPLETED_ITERATION")
            clock.assert_called_once_with()
        with patch.object(self.monitor, "clock", return_value=None):
            self.assertEqual(self.monitor.signal(), "CLOCK_INVALID")

    def test_transient_windows_sharing_denial_does_not_stop_heartbeat(self):
        self.monitor.publish()
        sharing_error = PermissionError("heartbeat held open by readiness reader")
        sharing_error.winerror = 5
        real_replace = os.replace

        def replace_after_transient_error(source, destination):
            if swap.call_count == 1:
                raise sharing_error
            real_replace(source, destination)

        with patch(
            "airlock.observability.os.replace", side_effect=replace_after_transient_error
        ) as swap:
            self.monitor.publish("blocked")
        self.assertEqual(swap.call_count, 2)
        self.assertEqual(self.monitor.signal(), "WORKER_DEGRADED")
        self.assertEqual(list(self.heartbeat_dir.iterdir()), [self.path])

    def test_oversized_malformed_and_duplicate_fields_are_unavailable(self):
        self.path.write_bytes(b"x" * (self.monitor.limits["heartbeat_max_bytes"] + 1))
        self.path.chmod(0o600)
        self.assertEqual(self.monitor.signal(), "UNAVAILABLE_OR_INVALID")
        with self.assertRaises(ValueError):
            self.monitor.publish()
        self.path.write_text('{"state":"ready","state":"ready"}', encoding="utf8")
        self.assertEqual(self.monitor.signal(), "UNAVAILABLE_OR_INVALID")
        self.path.write_text('{"path":"private-secret-do-not-return"}', encoding="utf8")
        response = self.client().get(
            "/v1/operator/readiness", headers={"Authorization": "Bearer " + OPERATOR}
        )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private-secret", response.text)
        self.assertNotIn(str(self.path), response.text)

    def test_unhashable_state_huge_timestamp_and_nested_json_are_refused_safely(self):
        self.monitor.publish()
        original = self.path.read_bytes()
        for changes in ({"state": {}}, {"state": []}, {"observed_at": 10**1000}):
            self.path.write_bytes(original)
            self.change_signal(**changes)
            self.assertEqual(self.monitor.signal(), "UNAVAILABLE_OR_INVALID")
            with self.assertRaises(ValueError):
                Monitor(self.settings, env=self.env).publish()
        self.path.write_bytes(b"[" * 1100 + b"0" + b"]" * 1100)
        self.assertEqual(self.monitor.signal(), "UNAVAILABLE_OR_INVALID")
        with self.assertRaises(ValueError):
            Monitor(self.settings, env=self.env).publish()

    @unittest.skipUnless(
        __import__("os").name == "posix", "POSIX modes do not establish Windows ACLs"
    )
    def test_posix_heartbeat_parent_and_file_must_be_private(self):
        self.monitor.publish()
        self.path.chmod(0o644)
        self.assertEqual(self.monitor.signal(), "UNAVAILABLE_OR_INVALID")
        self.path.chmod(0o600)
        self.heartbeat_dir.chmod(0o755)
        self.assertEqual(self.monitor.signal(), "UNAVAILABLE_OR_INVALID")

    def test_operator_authority_readiness_and_metrics_have_no_individual_records(self):
        client = self.client()
        for route in ("readiness", "metrics"):
            path = "/v1/operator/" + route
            self.assertEqual(client.get(path).status_code, 401)
            self.assertEqual(
                client.get(path, headers={"Authorization": "Bearer " + AUTHOR}).status_code, 403
            )
        self.monitor.publish()
        identifier = self.store.submit("author", self.media, Scenario.HOLD, "one")
        headers = {"Authorization": "Bearer " + OPERATOR}
        response = client.get("/v1/operator/readiness", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ready"])
        metrics = client.get("/v1/operator/metrics", headers=headers)
        self.assertEqual(metrics.status_code, 200)
        value = metrics.json()
        self.assertEqual(value["jobs_by_status"], {"pending": 1, "running": 0, "done": 0})
        self.assertEqual(value["submissions_by_state"]["QUARANTINED"], 1)
        for secret in (identifier, AUTHOR, OPERATOR, str(self.root), self.media.hex()):
            self.assertNotIn(secret, metrics.text)
        self.assertEqual(metrics.headers["cache-control"], "no-store")

    def test_query_failure_and_work_bound_return_fixed_unavailable_metrics(self):
        self.store.submit("author", self.media, Scenario.HOLD, "one")
        with patch.object(
            self.store, "connection", side_effect=WorkflowError("private-path-secret", 503)
        ):
            value = self.monitor.snapshot(self.store, metrics=True)
        self.assertFalse(value["database_queryable"])
        self.assertNotIn("private-path-secret", json.dumps(value))
        self.monitor.limits.update(
            database_progress_instructions=1, database_max_progress_callbacks=1
        )
        value = self.monitor.snapshot(self.store, metrics=True)
        self.assertFalse(value["database_queryable"])
        self.assertNotIn("submissions_by_state", value)

    def test_disabled_monitoring_does_not_create_any_file(self):
        disabled = Monitor(self.settings, env={})
        disabled.publish()
        self.assertEqual(disabled.signal(), "DISABLED")
        value = disabled.snapshot(self.store, metrics=True)
        self.assertTrue(value["database_queryable"])
        self.assertFalse(value["ready"])
        self.assertEqual(list(self.heartbeat_dir.iterdir()), [])

    def test_worker_completed_and_blocked_iterations_emit_expected_signal(self):
        with patch.dict("os.environ", self.env):
            worker = Worker(self.store)
        worker.monitor.clock = lambda: self.now[0]
        self.assertFalse(asyncio.run(worker.run_once()))
        self.assertEqual(self.monitor.signal(), "RECENT_COMPLETED_ITERATION")
        worker._video_slot.acquire()
        self.addCleanup(worker._video_slot.release)
        self.assertFalse(asyncio.run(worker.run_once()))
        self.assertEqual(self.monitor.signal(), "WORKER_DEGRADED")

    def test_paths_inside_store_missing_parents_and_symlinks_are_refused(self):
        for target in (
            self.settings.data_dir / "worker.json",
            self.root / "absent" / "worker.json",
        ):
            with self.assertRaises(ValueError):
                Monitor(self.settings, env={**self.env, "AIRLOCK_HEARTBEAT_FILE": str(target)})
        other = self.root / "external.json"
        other.write_text("keep", encoding="utf8")
        try:
            self.path.symlink_to(other)
        except OSError:
            self.skipTest("Creating symlinks is unavailable for this OS account")
        with self.assertRaises(ValueError):
            Monitor(self.settings, env=self.env)
        self.assertEqual(other.read_text(), "keep")
