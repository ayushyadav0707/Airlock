"""Regression probes for the independent Phase 1 review."""

import asyncio
import os
import sqlite3
import threading
import time
import unittest
from dataclasses import replace
from itertools import product
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import yaml

from airlock.__main__ import wait_for_api
from airlock.api import Gateway
from airlock.config import ROOT, load_settings
from airlock.domain import Outcome, State, WorkflowError
from airlock.store import Store
from airlock.worker import Worker
from tests import test_workflow as workflow


class ReviewTests(unittest.TestCase):
    setUp = workflow.WorkflowTests.setUp
    submit = workflow.WorkflowTests.submit
    client = workflow.WorkflowTests.client
    upload = workflow.WorkflowTests.upload

    def test_escalation_is_hidden_from_author_but_visible_in_operator_metadata(self):
        client = self.client()
        sid = self.upload(client, "escalate").json()["id"]
        asyncio.run(Worker(client.app.state.store).run_once())
        author = {"Authorization": "Bearer " + workflow.AUTHOR}
        operator = {"Authorization": "Bearer " + workflow.OPERATOR}
        status = client.get(f"/v1/submissions/{sid}", headers=author).json()
        self.assertEqual((status["state"], status["reason_codes"]), ("HELD", ["UNDER_REVIEW"]))
        self.assertNotIn("ESCALAT", str(status))
        for headers in (author, operator, {"Authorization": "Bearer " + workflow.OTHER}):
            self.assertEqual(
                client.get(f"/v1/submissions/{sid}/media", headers=headers).status_code,
                404 if headers != operator else 403,
            )
        self.assertEqual(client.get(f"/v1/published/{sid}/media").status_code, 404)
        self.assertEqual(
            client.get(f"/v1/submissions/{sid}", headers=operator).json()["state"], "ESCALATED"
        )
        self.assertEqual(
            client.get(f"/v1/submissions/{sid}/audit", headers=operator).json()["events"][-1][
                "to_state"
            ],
            "ESCALATED",
        )
        # Idempotent retry also returns the redacted status.
        self.assertEqual(self.upload(client, "escalate").json()["reason_codes"], ["UNDER_REVIEW"])

    def test_blocking_adapter_times_out_and_late_result_cannot_publish(self):
        release = threading.Event()
        finished = threading.Event()
        calls = []

        class Blocking:
            id = "blocking"

            async def score(self, frame):
                calls.append(1)
                try:
                    release.wait(2)
                    return {
                        "detector_id": self.id,
                        "scores": {"mock_violation_signal": 0.1},
                        "latency_ms": 1,
                        "error": None,
                    }
                finally:
                    finished.set()

        settings = replace(self.settings, detector_seconds=0.05)
        store = Store(settings, lambda: self.now[0])
        worker = Worker(store, lambda *_: Blocking())
        sid = self.submit()
        try:
            started = time.monotonic()
            asyncio.run(worker.run_once())
            self.assertLess(time.monotonic() - started, 1)
            self.assertEqual(store.get(sid)["reason_codes"], ["SCAN_TIMEOUT"])
            second = self.submit()
            self.assertFalse(asyncio.run(worker.run_once()))
            self.assertEqual(store.get(second)["state"], "QUARANTINED")
            self.assertEqual(len(calls), 1)  # No unbounded thread accumulation.
        finally:
            release.set()
            self.assertTrue(finished.wait(2))
        self.assertEqual(store.get(sid)["state"], "HELD")
        with self.assertRaises(WorkflowError):
            store.publish(sid)

    def test_audit_insert_or_replace_and_upsert_cannot_modify_history(self):
        sid = self.submit()
        before = self.store.audit(sid)
        with self.store.connection() as connection:
            for query in (
                "INSERT OR REPLACE INTO audit_log SELECT * FROM audit_log WHERE id=?",
                "INSERT INTO audit_log SELECT * FROM audit_log WHERE id=? ON CONFLICT(id) DO UPDATE SET event='FORGED'",
            ):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "append only"):
                    connection.execute(query, (before[0]["id"],))
        self.assertEqual(self.store.audit(sid), before)
        # Existing version-1 stores gain the trigger at startup.
        with self.store.connection() as connection:
            connection.execute("DROP TRIGGER audit_no_replace")
        Store(self.settings)
        with self.store.connection() as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT OR REPLACE INTO audit_log SELECT * FROM audit_log WHERE id=?",
                    (before[0]["id"],),
                )

    def test_huge_numbers_and_implicit_scenarios_are_rejected_cleanly(self):
        original = yaml.safe_load((ROOT / "configs/framework.yaml").read_bytes())
        path = Path(self.temporary.name) / "invalid.yaml"
        for section, name in [
            ("limits", "max_file_bytes"),
            ("timeouts", "http_seconds"),
            ("simulation", "approve_score"),
        ]:
            data = yaml.safe_load(yaml.safe_dump(original))
            data[section][name] = 10**400
            path.write_text(yaml.safe_dump(data), encoding="utf8")
            with self.assertRaises(ValueError):
                load_settings(path, self.env)
        for mode, flag in [
            ("production", True),
            ("framework_mock", False),
            ("framework_mock", "true"),
        ]:
            data = {**original, "mode": mode, "mock_scenarios": flag}
            path.write_text(yaml.safe_dump(data), encoding="utf8")
            with self.assertRaises(ValueError):
                load_settings(path, self.env)
        del original["mock_scenarios"]
        path.write_text(yaml.safe_dump(original), encoding="utf8")
        with self.assertRaises(ValueError):
            load_settings(path, self.env)

    @unittest.skipUnless(os.name == "posix", "POSIX mode bits do not describe Windows ACLs")
    def test_existing_wide_storage_permissions_are_restricted(self):
        directory = Path(self.temporary.name) / "wide"
        directory.mkdir(mode=0o755)
        database = directory / "airlock.sqlite3"
        database.touch(mode=0o644)
        store = Store(replace(self.settings, data_dir=directory))
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(database.stat().st_mode & 0o777, 0o600)
        with store.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            for suffix in ("-wal", "-shm"):
                journal = database.with_name(database.name + suffix)
                if journal.exists():
                    self.assertEqual(journal.stat().st_mode & 0o777, 0o600)
            connection.rollback()

    def test_bad_approval_does_not_starve_queue(self):
        bad = self.submit()
        with self.store.transaction() as connection:
            self.store._transition(connection, bad, State.SCANNING, "TEST")
            self.store._transition(connection, bad, State.APPROVED, "TEST")
        good = self.submit()
        asyncio.run(Worker(self.store).run_once())
        self.assertEqual(self.store.get(good)["state"], "PUBLISHED")
        with self.assertRaises(WorkflowError):
            self.store.media(bad, public=True)

    def test_docs_are_disabled_and_duplicate_keys_rejected_before_upload(self):
        client = self.client()
        for path in ("/docs", "/openapi.json", "/redoc"):
            self.assertEqual(client.get(path).status_code, 404)
        for values in (["same", "same"], ["one", "two"]):
            response = client.post(
                "/v1/submissions",
                headers=[
                    ("Authorization", "Bearer " + workflow.AUTHOR),
                    *[("Idempotency-Key", value) for value in values],
                ],
                files={"file": ("fixture.ppm", self.media)},
            )
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store.publish_ready(), 0)
        with self.store.connection() as connection:
            self.assertEqual(
                connection.execute("SELECT count(*) FROM submissions").fetchone()[0], 0
            )

    def test_body_deadline_is_total_and_returns_408(self):
        async def probe():
            output = []
            calls = []

            async def downstream(*_):
                calls.append(1)

            async def receive():
                await asyncio.sleep(0.02)
                return {"type": "http.request", "body": b"x", "more_body": True}

            async def send(message):
                output.append(message)

            gateway = Gateway(downstream, replace(self.settings, http_seconds=0.05))
            await gateway(
                {
                    "type": "http",
                    "method": "POST",
                    "path": "/v1/submissions",
                    "headers": [(b"authorization", ("Bearer " + workflow.AUTHOR).encode())],
                },
                receive,
                send,
            )
            self.assertEqual(output[0]["status"], 408)
            self.assertFalse(calls)

        asyncio.run(probe())

    def test_readiness_refuses_a_foreign_healthy_server(self):
        process = MagicMock(airlock_nonce="expected-nonce")
        process.poll.return_value = None
        client = MagicMock()
        client.get.return_value = httpx.Response(
            200, json={"status": "ok", "instance_nonce": "foreign"}
        )
        with self.assertRaisesRegex(RuntimeError, "startup budget"):
            wait_for_api(
                client, [process], replace(self.settings, startup_seconds=0.03, poll_seconds=0.005)
            )
        client.get.assert_called_with("/health")
        client.get.return_value = httpx.Response(200, json={"instance_nonce": "expected-nonce"})
        wait_for_api(client, [process], self.settings)

    def test_wall_clock_discontinuities_never_accept_stale_results(self):
        sid = self.submit()
        claim = self.store.claim()
        self.now[0] += 1000
        self.store.recover_expired()
        self.now[0] -= 2000
        self.assertFalse(self.store.complete(claim, Outcome(State.APPROVED, "MOCK_APPROVE", 0.1)))
        self.assertEqual(self.store.get(sid)["state"], "HELD")

    def test_generated_account_fields_cannot_change_content_verdict(self):
        client = self.client()
        # Finite generated input space; no account features enter the scorer.
        for index, (scenario, age, strikes) in enumerate(
            product(("approve", "hold", "reject"), ("0", "999999"), ("0", "999999"))
        ):
            response = client.post(
                "/v1/submissions",
                headers={
                    "Authorization": "Bearer " + workflow.AUTHOR,
                    "Idempotency-Key": str(index),
                },
                files={"file": ("fixture.ppm", self.media)},
                data={"scenario": scenario, "account_age": age, "prior_strikes": strikes},
            )
            self.assertEqual(response.status_code, 202)
            asyncio.run(Worker(self.store).run_once())
            expected = {"approve": "APPROVE", "hold": "HOLD", "reject": "REJECT"}[scenario]
            self.assertEqual(self.store.get(response.json()["id"])["verdict"], expected)
