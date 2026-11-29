"""Author appeals on harmless fixtures: authority, immutable history and recovery."""

import asyncio
import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from airlock import maintenance
from airlock.api import create_app
from airlock.appeals import Appeals
from airlock.config import Actor, load_settings
from airlock.domain import Scenario, WorkflowError
from airlock.reviews import Reviews
from airlock.schema import (
    EVIDENCE_SCHEMA,
    GUARDS,
    HISTORY_SCHEMA,
    backfill,
    execute_script,
    migrate,
    validate_history,
)
from airlock.store import Store
from airlock.worker import Worker
from tests import test_phase2 as prior
from tests import test_phase2_remainder as remainder
from tests import test_workflow as baseline


class AppealTests(TestCase):
    setUp = prior.Phase2Tests.setUp
    held = prior.Phase2Tests.held
    claimed = prior.Phase2Tests.claimed
    payload = prior.Phase2Tests.payload
    legacy = prior.Phase2Tests.legacy
    video_settings = remainder.RemainderTests.video_settings

    def rejection(self):
        return self.held(Scenario.REJECT)

    def request(self, sid, key="appeal", actor=None, payload=None):
        status = self.store.get(sid)
        body = payload or {
            "base_decision_id": status["appeal"]["base_decision_id"],
            "revision": status["appeal"]["revision"],
        }
        return Appeals(self.store).request(actor or Actor("author", "author"), sid, body, key)

    def claim_appeal(self, result, actor=None, cap="b" * 64):
        who = actor or self.one
        task = next(t for t in self.reviews.queue(who)["items"] if t["id"] == result["task_id"])
        self.assertEqual(task["kind"], "appeal")
        return self.reviews.claim(who, task["id"], task["generation"], cap, "appeal-claim")

    def history(self, sid):
        with self.store.connection() as connection:
            return [
                dict(r)
                for r in connection.execute(
                    "SELECT * FROM decision_history WHERE submission_id=? ORDER BY sequence", (sid,)
                )
            ]

    def test_appeal_approve_preserves_rejection_and_requires_guarded_publication(self):
        sid = self.rejection()
        original = self.history(sid)
        request = self.request(sid)
        self.assertEqual(self.store.get(sid)["state"], "APPEALED")
        self.assertEqual(self.store.get(sid)["verdict"], "HOLD")
        self.assertEqual(self.history(sid), original)
        with self.assertRaises(WorkflowError):
            self.store.publish(sid)
        claim = self.claim_appeal(request)
        self.assertEqual(self.reviews.inspect(self.one, claim["id"], "b" * 64)["kind"], "appeal")
        self.reviews.resolve(self.one, claim["id"], "b" * 64, "resolve", self.payload(claim))
        with self.assertRaises(WorkflowError):
            self.store.media(sid, public=True)
        self.assertTrue(self.store.publish(sid))
        self.assertEqual(self.store.media(sid, public=True), self.media)
        history = self.history(sid)
        self.assertEqual(history[0], original[0])
        self.assertEqual(history[1]["parent_id"], original[0]["id"])
        self.assertEqual(history[1]["reason"], "HUMAN_APPEAL_DECISION")
        self.assertIsNone(history[1]["simulated_score"])

    def test_upheld_rejection_is_private_and_cannot_appeal_again(self):
        sid = self.rejection()
        result = self.request(sid)
        body = {"base_decision_id": result["base_decision_id"], "revision": result["revision"] - 1}
        claim = self.claim_appeal(result)
        self.reviews.resolve(
            self.one, claim["id"], "b" * 64, "uphold", self.payload(claim, "REJECT")
        )
        self.assertEqual(self.store.get(sid)["state"], "REJECTED")
        self.assertFalse(self.store.get(sid)["appeal"]["available"])
        self.assertEqual(self.request(sid, payload=body), result)
        with self.assertRaisesRegex(WorkflowError, "APPEAL_ALREADY_REQUESTED"):
            self.request(sid, key="again", payload=body)
        with self.assertRaises(WorkflowError):
            self.store.media(sid, public=True)

    def test_exact_retries_and_competing_requests_create_one_task(self):
        sid = self.rejection()
        status = self.store.get(sid)["appeal"]
        body = {"base_decision_id": status["base_decision_id"], "revision": status["revision"]}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.request(sid, payload=body), range(8)))
        self.assertTrue(all(r == results[0] for r in results))
        with self.store.connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM appeals").fetchone()[0], 1)
            self.assertEqual(
                connection.execute(
                    "SELECT count(*) FROM review_tasks WHERE kind='appeal'"
                ).fetchone()[0],
                1,
            )
        with self.assertRaisesRegex(WorkflowError, "IDEMPOTENCY_CONFLICT"):
            self.request(sid, payload={**body, "revision": body["revision"] + 1})

    def test_competing_different_keys_commit_only_one_appeal(self):
        sid = self.rejection()
        status = self.store.get(sid)["appeal"]
        body = {"base_decision_id": status["base_decision_id"], "revision": status["revision"]}

        def attempt(index):
            try:
                return self.request(sid, key=str(index), payload=body)["task_id"]
            except WorkflowError as error:
                self.assertEqual(error.code, "APPEAL_ALREADY_REQUESTED")
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(attempt, range(8)))
        self.assertEqual(sum(value is not None for value in results), 1)

    def test_policy_refresh_keeps_pending_appeal_and_invalidates_old_claim(self):
        sid = self.rejection()
        request = self.request(sid)
        claim = self.claim_appeal(request)
        maintenance.register(self.settings)
        policy = Path(self.temp.name) / "appeal-policy.yaml"
        policy.write_text(
            self.settings.review.path.read_text(encoding="utf8").replace(
                "mock-review-v1", "mock-review-v2"
            ),
            encoding="utf8",
        )
        changed = replace(
            self.settings,
            review=replace(
                self.settings.review,
                path=policy,
                policy_sha256=hashlib.sha256(policy.read_bytes()).hexdigest(),
                policy_version="mock-review-v2",
            ),
        )
        refreshed = maintenance.refresh(
            changed,
            claim["id"],
            claim["revision"],
            claim["generation"],
            self.settings.review.policy_sha256,
            "appeal-refresh",
        )
        self.assertEqual(refreshed["state"], "APPEALED")
        with self.assertRaises(WorkflowError):
            self.reviews.inspect(self.one, claim["id"], "b" * 64)
        reviews = Reviews(Store(changed, lambda: self.now[0]))
        task = reviews.queue(self.one)["items"][0]
        self.assertEqual(task["kind"], "appeal")
        new = reviews.claim(self.one, task["id"], 0, "c" * 64, "new")
        reviews.resolve(self.one, new["id"], "c" * 64, "decide", self.payload(new))
        self.assertTrue(self.store.publish(sid))

    def test_stale_request_and_invalid_states_cannot_change_history(self):
        sid = self.rejection()
        body = self.store.get(sid)["appeal"]
        with self.assertRaisesRegex(WorkflowError, "STALE_APPEAL"):
            self.request(
                sid,
                payload={
                    "base_decision_id": body["base_decision_id"],
                    "revision": body["revision"] + 1,
                },
            )
        for scenario in (
            Scenario.HOLD,
            Scenario.ERROR,
            Scenario.TIMEOUT,
            Scenario.ESCALATE,
            Scenario.APPROVE,
        ):
            item = self.held(scenario)
            before = self.history(item)
            with self.assertRaisesRegex(WorkflowError, "APPEAL_NOT_AVAILABLE"):
                self.request(item, payload={"base_decision_id": "a" * 32, "revision": 0})
            self.assertEqual(self.history(item), before)

    def test_http_authority_strict_bodies_duplicate_json_and_opaque_ownership(self):
        settings = load_settings(env={**self.env, "AIRLOCK_SECOND_AUTHOR_TOKEN": baseline.OTHER})
        sid = self.rejection()
        body = self.store.get(sid)["appeal"]
        payload = {"base_decision_id": body["base_decision_id"], "revision": body["revision"]}
        url = f"/v1/submissions/{sid}/appeals"
        with TestClient(create_app(settings)) as client:
            for token, code in (
                (None, 401),
                (baseline.OPERATOR, 403),
                ("r" * 32, 403),
                (baseline.OTHER, 404),
            ):
                headers = {"Idempotency-Key": "appeal"}
                if token:
                    headers["Authorization"] = "Bearer " + token
                self.assertEqual(client.post(url, headers=headers, json=payload).status_code, code)
            headers = {"Authorization": "Bearer " + baseline.AUTHOR, "Idempotency-Key": "appeal"}
            for bad in ({**payload, "actor": "other"}, {**payload, "revision": True}):
                self.assertEqual(client.post(url, headers=headers, json=bad).status_code, 422)
            duplicate = (
                '{"revision":0,"revision":1,"base_decision_id":"'
                + payload["base_decision_id"]
                + '"}'
            )
            self.assertEqual(
                client.post(
                    url, headers={**headers, "Content-Type": "application/json"}, content=duplicate
                ).status_code,
                422,
            )
            response = client.post(url, headers=headers, json=payload)
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(
                client.post(url, headers=headers, json=payload).json(), response.json()
            )
            self.assertEqual(client.get(f"/v1/published/{sid}/media").status_code, 404)

    def test_prior_human_rejector_cannot_review_appeal(self):
        sid, claim = self.claimed()
        self.reviews.resolve(
            self.one, claim["id"], "a" * 64, "reject", self.payload(claim, "REJECT")
        )
        result = self.request(sid)
        self.assertFalse(self.reviews.queue(self.one)["items"])
        with self.assertRaisesRegex(WorkflowError, "NOT_FOUND"):
            self.reviews.claim(self.one, result["task_id"], 0, "b" * 64, "self")
        other = self.claim_appeal(result, actor=self.two)
        self.reviews.resolve(self.two, other["id"], "b" * 64, "reverse", self.payload(other))
        self.assertEqual(self.store.get(sid)["state"], "APPROVED")

    def test_release_expiry_restart_and_policy_drift_preserve_appeal(self):
        sid = self.rejection()
        result = self.request(sid)
        claim = self.claim_appeal(result)
        release = {"generation": claim["generation"], "revision": claim["revision"]}
        self.assertEqual(
            self.reviews.resolve(self.one, claim["id"], "b" * 64, "release", release, release=True)[
                "state"
            ],
            "APPEALED",
        )
        next_claim = self.reviews.claim(
            self.two, claim["id"], claim["generation"], "c" * 64, "next"
        )
        self.now[0] = next_claim["expires_at"]
        with self.assertRaises(WorkflowError):
            self.reviews.resolve(self.two, claim["id"], "c" * 64, "late", self.payload(next_claim))
        restarted = Store(self.settings, lambda: self.now[0])
        self.assertEqual(restarted.get(sid)["state"], "APPEALED")
        self.assertEqual(len(Reviews(restarted).queue(self.one)["items"]), 1)
        with patch.object(
            type(self.settings.review),
            "verify_policy",
            side_effect=WorkflowError("REVIEW_POLICY_CHANGED"),
        ):
            with self.assertRaises(WorkflowError):
                Reviews(restarted).queue(self.one)

    def test_request_audit_failure_rolls_back_every_write(self):
        sid = self.rejection()
        before = self.store.get(sid)
        with patch.object(Reviews, "_event", side_effect=sqlite3.OperationalError("injected")):
            with self.assertRaises(sqlite3.OperationalError):
                self.request(sid)
        self.assertEqual(self.store.get(sid), before)
        with self.store.connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM appeals").fetchone()[0], 0)
            self.assertEqual(
                connection.execute("SELECT count(*) FROM review_tasks").fetchone()[0], 0
            )

    def test_appeal_rows_are_append_only_and_maintenance_accepts_pending_state(self):
        sid = self.rejection()
        self.request(sid)
        with self.store.connection() as connection:
            validate_history(connection, self.settings)
            for sql in (
                "UPDATE appeals SET actor='other'",
                "DELETE FROM appeals",
                "INSERT OR REPLACE INTO appeals SELECT * FROM appeals",
            ):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(sql)
        identity = maintenance.register(self.settings)["instance_id"]
        backup = maintenance.backup(self.settings, Path(self.temp.name) / "appeal-backups")
        self.assertEqual(
            maintenance.validate_backup(self.settings, Path(backup["directory"]), identity)[
                "backup_schema"
            ],
            5,
        )

    def schema_three(self):
        settings = self.legacy()
        with closing(sqlite3.connect(settings.data_dir / "airlock.sqlite3")) as connection:
            execute_script(connection, HISTORY_SCHEMA)
            backfill(connection, settings)
            connection.execute("DROP TABLE decisions")
            execute_script(connection, GUARDS)
            execute_script(connection, EVIDENCE_SCHEMA)
            connection.execute("PRAGMA user_version=3")
            connection.commit()
        return settings

    def test_schema_three_requires_backup_migration_and_preserves_records(self):
        settings = self.schema_three()
        legacy_store = object.__new__(Store)
        legacy_store.__dict__.update(self.store.__dict__)
        legacy_store.settings = settings
        legacy_store.path = settings.data_dir / "airlock.sqlite3"
        legacy_reviews = Reviews(legacy_store)
        task = legacy_reviews.queue(self.one)["items"][0]
        original_claim = legacy_reviews.claim(self.one, task["id"], 0, "d" * 64, "legacy-claim")
        with self.assertRaisesRegex(ValueError, "explicit offline migration"):
            Store(settings)
        path = settings.data_dir / "airlock.sqlite3"
        with closing(sqlite3.connect(path)) as connection:
            before = list(connection.execute("SELECT * FROM decision_history"))
        backup = Path(self.temp.name) / "pre-appeals.sqlite3"
        self.assertEqual(migrate(settings, backup)["schema"], 5)
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 3)
        upgraded = Store(settings, lambda: self.now[0])
        with upgraded.connection() as connection:
            self.assertEqual(
                [tuple(r) for r in connection.execute("SELECT * FROM decision_history")], before
            )
            self.assertFalse(connection.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(upgraded.get("legacy")["state"], "HELD")
        self.assertEqual(
            Reviews(upgraded).claim(self.one, task["id"], 0, "d" * 64, "legacy-claim"),
            original_claim,
        )

    def test_failed_schema_upgrade_rolls_back_and_keeps_original_backup(self):
        settings = self.schema_three()
        path = settings.data_dir / "airlock.sqlite3"
        with closing(sqlite3.connect(path)) as connection:
            before = list(connection.iterdump())

        def interrupt(connection):
            connection.execute("ALTER TABLE review_tasks RENAME TO interrupted")
            raise RuntimeError("injected")

        backup = Path(self.temp.name) / "failed-upgrade.sqlite3"
        with (
            patch("airlock.schema.upgrade_appeals", side_effect=interrupt),
            self.assertRaises(RuntimeError),
        ):
            migrate(settings, backup)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(list(connection.iterdump()), before)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 3)
        self.assertTrue(backup.exists())

    def test_video_human_rejection_appeal_keeps_original_frame_evidence(self):
        settings = self.video_settings()
        store = Store(settings, lambda: self.now[0])
        reviews = Reviews(store)
        media = settings.approved_fixtures[next(iter(settings.video.fixtures))]
        sid = store.submit("author", media, Scenario.HOLD, "video-appeal")
        asyncio.run(Worker(store).run_once())
        task = reviews.queue(self.one)["items"][0]
        claim = reviews.claim(self.one, task["id"], 0, "a" * 64, "hold")
        reviews.resolve(self.one, task["id"], "a" * 64, "reject", self.payload(claim, "REJECT"))
        status = store.get(sid)["appeal"]
        request = Appeals(store).request(
            Actor("author", "author"),
            sid,
            {"base_decision_id": status["base_decision_id"], "revision": status["revision"]},
            "appeal",
        )
        claim = reviews.claim(self.two, request["task_id"], 0, "b" * 64, "appeal-video")
        detail = reviews.inspect(self.two, claim["id"], "b" * 64)
        self.assertTrue(detail["evidence"]["frames"])
        rendition = reviews.rendition(
            self.two, claim["id"], "b" * 64, "preview", frame_id=detail["frames"][0]
        )
        self.assertEqual(rendition["expected_proxy_sha256"], detail["evidence"]["proxy_sha256"])
        reviews.resolve(self.two, claim["id"], "b" * 64, "approve", self.payload(claim))
        self.assertTrue(store.publish(sid))
