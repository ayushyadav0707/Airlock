"""Safety and recovery checks for the fixture-only API/worker implementation."""

import asyncio
import hashlib
import json
import math
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import yaml
from fastapi.testclient import TestClient
from httpx import Response

from airlock.api import create_app
from airlock.config import ROOT, Settings, load_settings
from airlock.domain import Outcome, Scenario, State, WorkflowError, mock_decision
from airlock.store import Store
from airlock.worker import MockDetector, Worker

AUTHOR = "a" * 32
OTHER = "b" * 32
OPERATOR = "c" * 32


class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.env = {
            "AIRLOCK_DATA_DIR": str(Path(self.temporary.name) / "runtime"),
            "AIRLOCK_AUTHOR_TOKEN": AUTHOR,
            "AIRLOCK_SECOND_AUTHOR_TOKEN": OTHER,
            "AIRLOCK_OPERATOR_TOKEN": OPERATOR,
        }
        self.settings = load_settings(env=self.env)
        self.now = [1000.0]
        self.store = Store(self.settings, lambda: self.now[0])
        self.media = next(iter(self.settings.approved_fixtures.values()))
        self.counter = 0

    def submit(self, scenario: Scenario = Scenario.APPROVE, owner: str = "author") -> str:
        self.counter += 1
        return self.store.submit(owner, self.media, scenario, str(self.counter))

    def client(self) -> TestClient:
        client = TestClient(create_app(self.settings))
        self.addCleanup(client.close)
        return client

    def upload(
        self, client: TestClient, scenario: str = "approve", token: str = AUTHOR, key: str = "one"
    ) -> Response:
        return client.post(
            "/v1/submissions",
            headers={"Authorization": "Bearer " + token, "Idempotency-Key": key},
            files={"file": ("fixture.ppm", self.media)},
            data={"scenario": scenario},
        )

    def test_whole_simulated_workflow_has_expected_private_and_public_states(self) -> None:
        client = self.client()
        expected = {
            "approve": "PUBLISHED",
            "hold": "HELD",
            "reject": "REJECTED",
            "error": "HELD",
            "timeout": "HELD",
            "escalate": "HELD",
        }
        for scenario, target in expected.items():
            response = self.upload(client, scenario, key=scenario)
            self.assertEqual(response.status_code, 202)
            submission_id = response.json()["id"]
            self.assertEqual(response.json()["state"], "QUARANTINED")
            self.assertEqual(client.get(f"/v1/published/{submission_id}/media").status_code, 404)
            asyncio.run(Worker(client.app.state.store).run_once())
            status = client.get(
                f"/v1/submissions/{submission_id}", headers={"Authorization": "Bearer " + AUTHOR}
            )
            self.assertEqual(status.json()["state"], target)
            self.assertTrue(status.json()["simulation"])
            self.assertNotIn("score", status.text)
            self.assertNotIn("detector", status.text)
            public = client.get(f"/v1/published/{submission_id}/media")
            self.assertEqual(public.status_code, 200 if target == "PUBLISHED" else 404)

    def test_authentication_precedes_upload_and_accounts_are_isolated(self) -> None:
        client = self.client()
        with patch.object(client.app.state.store, "submit") as submit:
            self.assertEqual(client.post("/v1/submissions", content=b"untrusted").status_code, 401)
            submit.assert_not_called()
        response = self.upload(client)
        submission_id = response.json()["id"]
        author = {"Authorization": "Bearer " + AUTHOR}
        other = {"Authorization": "Bearer " + OTHER}
        self.assertEqual(
            client.get(f"/v1/submissions/{submission_id}", headers=other).status_code, 404
        )
        self.assertEqual(
            client.get(f"/v1/submissions/{submission_id}/media", headers=other).status_code, 404
        )
        self.assertEqual(
            client.post(f"/v1/submissions/{submission_id}/publish", headers=other).status_code, 404
        )
        self.assertEqual(
            client.get(f"/v1/submissions/{submission_id}/media", headers=author).content, self.media
        )
        self.assertEqual(client.get("/storage/local/airlock.sqlite3").status_code, 404)

    def test_audit_access_is_operator_only_and_excludes_media_and_tokens(self) -> None:
        client = self.client()
        submission_id = self.upload(client).json()["id"]
        self.assertEqual(
            client.get(
                f"/v1/submissions/{submission_id}/audit",
                headers={"Authorization": "Bearer " + AUTHOR},
            ).status_code,
            403,
        )
        response = client.get(
            f"/v1/submissions/{submission_id}/audit",
            headers={"Authorization": "Bearer " + OPERATOR},
        )
        self.assertEqual(response.status_code, 200)
        events = response.json()["events"]
        self.assertEqual([item["to_state"] for item in events], ["RECEIVED", "QUARANTINED"])
        for event in events:
            self.assertEqual(event["policy_version"], self.settings.policy_version)
            self.assertEqual(event["model_version"], self.settings.model_version)
            self.assertEqual(event["config_sha256"], self.settings.config_sha256)
        self.assertNotIn(AUTHOR, response.text)
        self.assertNotIn(OPERATOR, response.text)
        self.assertNotIn("P6", response.text)
        self.assertNotIn("media", events[0])

    def test_upload_limits_and_fixture_admission_fail_before_persistence(self) -> None:
        client = self.client()
        headers = {"Authorization": "Bearer " + AUTHOR, "Idempotency-Key": "one"}
        for data, expected in (
            (b"", 422),
            (b"corrupt", 422),
            (b"x" * 1025, 413),
            (b"x" * 9000, 413),
        ):
            response = client.post(
                "/v1/submissions", headers=headers, files={"file": ("bad.ppm", data)}
            )
            self.assertEqual(response.status_code, expected)
        with self.store.connection() as connection:
            self.assertEqual(
                connection.execute("SELECT count(*) FROM submissions").fetchone()[0], 0
            )

    def test_request_body_limit_also_applies_without_content_length(self) -> None:
        client = self.client()
        response = client.post(
            "/v1/submissions",
            headers={"Authorization": "Bearer " + AUTHOR},
            content=iter([b"x" * 5000, b"x" * 5000]),
        )
        self.assertEqual(response.status_code, 413)
        response = client.post(
            "/v1/submissions",
            headers={"Authorization": "Bearer " + AUTHOR, "Content-Length": "9" * 5000},
            content=b"",
        )
        self.assertEqual(response.status_code, 413)

    def test_video_upload_accepts_only_an_admitted_video_fixture(self) -> None:
        video = (ROOT / "tests/fixtures/phase2_video/colors-2s.mkv").read_bytes()
        digest = hashlib.sha256(video).hexdigest()
        settings = replace(
            self.settings,
            video=replace(self.settings.video, enabled=True, fixtures={digest: {}}),
            approved_fixtures={**self.settings.approved_fixtures, digest: video},
        )
        with TestClient(create_app(settings)) as client:
            headers = {"Authorization": "Bearer " + AUTHOR, "Idempotency-Key": "video"}
            refused = client.post(
                "/v1/video/submissions",
                headers=headers,
                files={"file": ("wrong.mkv", self.media)},
            )
            self.assertEqual(refused.status_code, 422)
            self.assertEqual(refused.json()["detail"], "FIXTURE_NOT_APPROVED")
            accepted = client.post(
                "/v1/video/submissions", headers=headers, files={"file": ("video.mkv", video)}
            )
            self.assertEqual(accepted.status_code, 202)

    def test_file_names_and_account_form_fields_cannot_select_paths_or_owners(self) -> None:
        client = self.client()
        response = client.post(
            "/v1/submissions",
            headers={"Authorization": "Bearer " + AUTHOR, "Idempotency-Key": "one"},
            files={"file": ("../../outside.ppm", self.media)},
            data={"scenario": "approve", "account_id": "second-author", "risk": "high"},
        )
        self.assertEqual(response.status_code, 202)
        submission_id = response.json()["id"]
        self.assertEqual(
            client.get(
                f"/v1/submissions/{submission_id}", headers={"Authorization": "Bearer " + OTHER}
            ).status_code,
            404,
        )
        self.assertFalse((Path(self.temporary.name) / "outside.ppm").exists())

    def test_upload_idempotency_rejects_payload_changes_and_scopes_keys_to_owner(self) -> None:
        first = self.store.submit("author", self.media, Scenario.APPROVE, "same")
        self.assertEqual(self.store.submit("author", self.media, Scenario.APPROVE, "same"), first)
        with self.assertRaisesRegex(WorkflowError, "IDEMPOTENCY_CONFLICT"):
            self.store.submit("author", self.media, Scenario.REJECT, "same")
        self.assertNotEqual(
            self.store.submit("second-author", self.media, Scenario.APPROVE, "same"), first
        )

    def test_concurrent_duplicate_uploads_produce_one_job(self) -> None:
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(
                pool.map(
                    lambda _: self.store.submit("author", self.media, Scenario.APPROVE, "same"),
                    range(8),
                )
            )
        self.assertEqual(len(set(ids)), 1)
        with self.store.connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)

    def test_concurrent_workers_claim_a_job_only_once(self) -> None:
        submission_id = self.submit()
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = list(pool.map(lambda _: self.store.claim(), range(8)))
        claimed = [item for item in claims if item is not None]
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0].submission_id, submission_id)

    def test_duplicate_processing_and_publication_do_not_repeat_audit_events(self) -> None:
        submission_id = self.submit()
        claim = self.store.claim()
        outcome = Outcome(State.APPROVED, "MOCK_APPROVE", 0.1)
        self.assertTrue(self.store.complete(claim, outcome))
        self.assertFalse(self.store.complete(claim, outcome))
        self.assertTrue(self.store.publish(submission_id))
        self.assertFalse(self.store.publish(submission_id))
        self.assertEqual(
            [row["to_state"] for row in self.store.audit(submission_id)],
            ["RECEIVED", "QUARANTINED", "SCANNING", "APPROVED", "PUBLISHED"],
        )

    def test_worker_restart_holds_expired_scan_and_rejects_stale_approval(self) -> None:
        submission_id = self.submit()
        claim = self.store.claim()
        self.now[0] += self.settings.lease_seconds + 1
        self.assertFalse(self.store.complete(claim, Outcome(State.APPROVED, "MOCK_APPROVE", 0.1)))
        restarted = Store(self.settings, lambda: self.now[0])
        self.assertEqual(restarted.recover_expired(), 1)
        self.assertEqual(restarted.get(submission_id)["state"], "HELD")
        self.assertFalse(restarted.complete(claim, Outcome(State.APPROVED, "MOCK_APPROVE", 0.1)))
        with self.assertRaises(WorkflowError):
            restarted.publish(submission_id)

    def test_restart_after_decision_before_publish_recovers_exactly_once(self) -> None:
        submission_id = self.submit()
        claim = self.store.claim()
        self.store.complete(claim, Outcome(State.APPROVED, "MOCK_APPROVE", 0.1))
        with self.assertRaises(WorkflowError):
            self.store.media(submission_id, public=True)
        restarted = Store(self.settings, lambda: self.now[0])
        self.assertEqual(restarted.publish_ready(), 1)
        self.assertEqual(restarted.publish_ready(), 0)
        self.assertEqual(restarted.media(submission_id, public=True), self.media)

    def test_job_claim_and_audit_roll_back_together_on_failure(self) -> None:
        submission_id = self.submit()
        with patch.object(self.store, "_audit", side_effect=RuntimeError("injected")):
            with self.assertRaises(RuntimeError):
                self.store.claim()
        self.assertEqual(self.store.get(submission_id)["state"], "QUARANTINED")
        self.assertIsNotNone(self.store.claim())

    def test_audit_is_append_only_even_for_direct_sql_updates(self) -> None:
        self.submit()
        for statement in ("UPDATE audit_log SET event='changed'", "DELETE FROM audit_log"):
            with self.store.connection() as connection:
                with self.assertRaisesRegex(sqlite3.IntegrityError, "append only"):
                    connection.execute(statement)

    def test_database_blocks_direct_publication_bypass(self) -> None:
        submission_id = self.submit()
        for _ in range(2):
            with self.store.transaction() as connection:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "UPDATE submissions SET state='PUBLISHED' WHERE id=?", (submission_id,)
                    )
            if self.store.get(submission_id)["state"] == "QUARANTINED":
                self.store.claim()
        self.assertEqual(self.store.get(submission_id)["state"], "SCANNING")

    def test_publish_refuses_quarantined_scanning_and_nonapprove_terminals(self) -> None:
        # Prepare states through the documented transitions, independent of publish's guard.
        paths = {
            State.QUARANTINED: [],
            State.SCANNING: [State.SCANNING],
            State.HELD: [State.SCANNING, State.HELD],
            State.REJECTED: [State.SCANNING, State.REJECTED],
            State.ESCALATED: [State.SCANNING, State.ESCALATED],
            State.APPEALED: [State.SCANNING, State.REJECTED, State.APPEALED],
        }
        for expected, path in paths.items():
            submission_id = self.submit()
            with self.store.transaction() as connection:
                for target in path:
                    self.store._transition(connection, submission_id, target, "TEST_TRANSITION")
            self.assertEqual(self.store.get(submission_id)["state"], expected.value)
            with self.subTest(state=expected), self.assertRaises(WorkflowError):
                self.store.publish(submission_id)
            with self.assertRaises(WorkflowError):
                self.store.media(submission_id, public=True)

    def test_no_decisive_outcome_can_commit_without_a_valid_simulated_score(self) -> None:
        submission_id = self.submit()
        claim = self.store.claim()
        for score in (None, True, math.nan, math.inf, -1, 2):
            with self.subTest(score=score), self.assertRaises(WorkflowError):
                self.store.complete(claim, Outcome(State.APPROVED, "MOCK_APPROVE", score))
        self.assertEqual(self.store.get(submission_id)["state"], "SCANNING")

    def test_received_state_cannot_bypass_publication_guard_during_ingestion(self) -> None:
        original = self.store._audit

        def inspect_received(
            connection: sqlite3.Connection,
            row: sqlite3.Row,
            old: State | None,
            new: State,
            reason: str,
            actor: str,
            layer2_decision_id: str | None = None,
        ) -> None:
            if new == State.RECEIVED:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "UPDATE submissions SET state='PUBLISHED' WHERE id=?", (row["id"],)
                    )
            original(connection, row, old, new, reason, actor, layer2_decision_id)

        with patch.object(self.store, "_audit", side_effect=inspect_received):
            submission_id = self.submit()
        self.assertEqual(self.store.get(submission_id)["state"], "QUARANTINED")

    def test_removed_media_is_private_and_cannot_be_republished(self) -> None:
        submission_id = self.submit()
        asyncio.run(Worker(self.store).run_once())
        with self.store.transaction() as connection:
            self.store._transition(connection, submission_id, State.REMOVED, "TEST_REMOVAL")
        with self.assertRaises(WorkflowError):
            self.store.publish(submission_id)
        with self.assertRaises(WorkflowError):
            self.store.media(submission_id, public=True)

    def test_approved_state_without_committed_decision_does_not_publish(self) -> None:
        submission_id = self.submit()
        with self.store.transaction() as connection:
            self.store._transition(connection, submission_id, State.SCANNING, "TEST_TRANSITION")
            self.store._transition(connection, submission_id, State.APPROVED, "TEST_TRANSITION")
        with self.assertRaisesRegex(WorkflowError, "REQUIRES_APPROVED_DECISION"):
            self.store.publish(submission_id)

    def test_invalid_cutoffs_fail_closed(self) -> None:
        for approve, reject in (
            (math.nan, 0.75),
            (0.25, math.inf),
            (0.8, 0.2),
            (-1, 0.75),
            (0.25, 2),
            (True, 0.75),
        ):
            self.assertEqual(mock_decision(0.1, approve, reject).state, State.HELD)

    def test_config_changes_hold_jobs_without_reinterpreting_existing_decisions(self) -> None:
        submission_id = self.submit()
        changed = Store(replace(self.settings, config_sha256="0" * 64), lambda: self.now[0])
        asyncio.run(Worker(changed).run_once())
        self.assertEqual(changed.get(submission_id)["reason_codes"], ["CONFIG_MISMATCH"])
        self.assertEqual(changed.get(submission_id)["state"], "HELD")
        self.assertTrue(
            all(
                row["config_sha256"] == self.settings.config_sha256
                for row in changed.audit(submission_id)
            )
        )

    def test_corrupt_private_media_is_never_scanned_or_published(self) -> None:
        submission_id = self.submit()
        with self.store.transaction() as connection:
            connection.execute(
                "UPDATE submissions SET media=? WHERE id=?", (b"corrupt", submission_id)
            )
        asyncio.run(Worker(self.store).run_once())
        self.assertEqual(self.store.get(submission_id)["reason_codes"], ["STORAGE_INTEGRITY_ERROR"])

    def test_substituting_a_different_approved_fixture_is_detected(self) -> None:
        submission_id = self.submit()
        other = next(
            value for value in self.settings.approved_fixtures.values() if value != self.media
        )
        with self.store.transaction() as connection:
            connection.execute("UPDATE submissions SET media=? WHERE id=?", (other, submission_id))
        asyncio.run(Worker(self.store).run_once())
        self.assertEqual(self.store.get(submission_id)["reason_codes"], ["STORAGE_INTEGRITY_ERROR"])

    def test_corruption_after_publication_does_not_serve_changed_bytes(self) -> None:
        submission_id = self.submit()
        asyncio.run(Worker(self.store).run_once())
        with self.store.transaction() as connection:
            connection.execute(
                "UPDATE submissions SET media=? WHERE id=?", (b"corrupt", submission_id)
            )
        with self.assertRaisesRegex(WorkflowError, "STORAGE_INTEGRITY_ERROR"):
            self.store.media(submission_id, public=True)

    def test_invalid_adapter_outputs_and_exceptions_fail_closed(self) -> None:
        for malformed in (
            None,
            {},
            {"detector_id": "wrong", "scores": {}, "latency_ms": 0, "error": None},
        ):
            submission_id = self.submit()

            class BadDetector:
                id = "broken"

                async def score(self, frame: bytes) -> object:
                    return malformed

            asyncio.run(Worker(self.store, lambda scenario, settings: BadDetector()).run_once())
            self.assertEqual(self.store.get(submission_id)["state"], "HELD")
        submission_id = self.submit()

        def broken_factory(scenario: Scenario, settings: Settings) -> MockDetector:
            raise RuntimeError("private exception text")

        asyncio.run(Worker(self.store, broken_factory).run_once())
        self.assertEqual(self.store.get(submission_id)["reason_codes"], ["DETECTOR_ERROR"])
        self.assertNotIn("private exception text", json.dumps(self.store.audit(submission_id)))

    def test_layer_budget_and_detector_timeout_both_hold(self) -> None:
        for settings in (
            replace(self.settings, layer1_seconds=0.01),
            replace(self.settings, detector_seconds=0.01),
        ):
            submission_id = self.submit(Scenario.TIMEOUT)
            store = Store(settings, lambda: self.now[0])
            asyncio.run(Worker(store).run_once())
            self.assertEqual(store.get(submission_id)["reason_codes"], ["SCAN_TIMEOUT"])

    def test_detector_failure_with_partial_signals_stays_held(self) -> None:
        class FailingDetector:
            id = "failing"

            async def score(self, frame: bytes) -> dict:
                return {
                    "detector_id": self.id,
                    "scores": {"mock_escalation_signal": 1.0},
                    "latency_ms": 1.0,
                    "error": "DETECTOR_ERROR",
                }

        submission_id = self.submit()
        worker = Worker(self.store, lambda scenario, settings: FailingDetector())
        asyncio.run(worker.run_once())
        self.assertEqual(self.store.get(submission_id)["state"], "HELD")
        self.assertEqual(self.store.get(submission_id)["reason_codes"], ["DETECTOR_ERROR"])

    def test_video_timeout_releases_slot_after_queued_preprocessing_finishes(self) -> None:
        async def exercise():
            loop = asyncio.get_running_loop()
            loop.set_default_executor(ThreadPoolExecutor(max_workers=1))
            release = threading.Event()
            blocker = loop.run_in_executor(None, release.wait, 5)
            try:
                self.submit()
                claim = self.store.claim()
                worker = Worker(self.store)
                worker.settings = replace(
                    self.settings,
                    video=replace(
                        self.settings.video,
                        limits={**self.settings.video.limits, "layer1_seconds": 0.01},
                    ),
                )
                with patch(
                    "airlock.video.Video.prepare",
                    side_effect=WorkflowError("MEDIA_UNREADABLE"),
                ) as prepare:
                    outcome = await worker.scan_video(claim)
                    self.assertEqual(outcome, Outcome(State.HELD, "SCAN_TIMEOUT"))
                    self.assertTrue(worker._video_slot.locked())
                    release.set()
                    await blocker
                    await loop.run_in_executor(None, lambda: None)
                    prepare.assert_called_once_with(claim.media)
                    self.assertFalse(worker._video_slot.locked())
            finally:
                release.set()

        asyncio.run(exercise())

    def test_threshold_boundaries_are_inclusive_and_bad_scores_hold(self) -> None:
        for score, target in (
            (0, State.APPROVED),
            (0.25, State.APPROVED),
            (0.5, State.HELD),
            (0.75, State.REJECTED),
            (1, State.REJECTED),
        ):
            self.assertEqual(mock_decision(score, 0.25, 0.75).state, target)
        for score in (None, True, "0.1", math.nan, math.inf, -0.1, 1.1):
            self.assertEqual(mock_decision(score, 0.25, 0.75).state, State.HELD)

    def test_account_identity_does_not_change_a_content_decision(self) -> None:
        for scenario in (Scenario.APPROVE, Scenario.HOLD, Scenario.REJECT):
            ids = [self.submit(scenario, owner) for owner in ("author", "second-author")]
            worker = Worker(self.store)
            for _ in ids:
                asyncio.run(worker.run_once())
            self.assertEqual(self.store.get(ids[0])["verdict"], self.store.get(ids[1])["verdict"])

    def test_mock_adapter_returns_an_error_instead_of_raising(self) -> None:
        result = asyncio.run(MockDetector(Scenario.ERROR, self.settings).score(self.media))
        self.assertEqual(result["error"], "MOCK_DETECTOR_ERROR")

    def test_database_failures_return_retryable_error_without_details(self) -> None:
        client = self.client()
        with patch.object(
            client.app.state.store, "get", side_effect=sqlite3.OperationalError("private path")
        ):
            response = client.get(
                "/v1/submissions/anything", headers={"Authorization": "Bearer " + AUTHOR}
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "STORAGE_UNAVAILABLE"})

    def test_parallel_startup_is_safe(self) -> None:
        settings = replace(self.settings, data_dir=Path(self.temporary.name) / "parallel")
        with ThreadPoolExecutor(max_workers=4) as pool:
            stores = list(pool.map(lambda _: Store(settings), range(8)))
        self.assertEqual(len({store.path for store in stores}), 1)

    def test_settings_reject_real_mode_invalid_budgets_duplicate_keys_and_missing_tokens(
        self,
    ) -> None:
        original = (ROOT / "configs/framework.yaml").read_text(encoding="utf-8")
        path = Path(self.temporary.name) / "config.yaml"
        bad = [
            original.replace("framework_mock", "production"),
            original + "mode: framework_mock\n",
        ]
        data = yaml.safe_load(original)
        data["timeouts"]["lease_seconds"] = 0.1
        bad.append(yaml.safe_dump(data))
        data = yaml.safe_load(original)
        data["simulation"]["approve_max"] = math.nan
        bad.append(yaml.safe_dump(data))
        for text in bad:
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_settings(path, self.env)
        with self.assertRaises(ValueError):
            load_settings(env={})
        self.assertNotIn(AUTHOR, repr(self.settings))
        self.assertIsNone(self.settings.actor("non-ascii-\u0100"))
        defaults = load_settings(env={**self.env, "AIRLOCK_DATA_DIR": "", "AIRLOCK_CONFIG": ""})
        self.assertEqual(defaults.data_dir, (ROOT / "storage/local").resolve())
        with self.assertRaises(ValueError):
            load_settings(env={**self.env, "AIRLOCK_AUTHOR_TOKEN": " " * 32})
