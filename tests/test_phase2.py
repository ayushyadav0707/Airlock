"""Acceptance checks for immutable history, migration and reviewer isolation."""

import asyncio
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import yaml
from fastapi.testclient import TestClient
from PIL import Image

from airlock.api import create_app
from airlock.config import ROOT, Actor, load_settings
from airlock.domain import Scenario, WorkflowError
from airlock.renditions import Renderer
from airlock.reviews import Reviews
from airlock.schema import migrate
from airlock.store import SCHEMA, Store
from airlock.worker import Worker
from tests import test_workflow as baseline


class Phase2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "review.yaml"
        data = yaml.safe_load((ROOT / "configs/review.yaml").read_bytes())
        data["enabled"] = True
        self.config.write_text(yaml.safe_dump(data), encoding="utf8")
        self.env = {
            "AIRLOCK_DATA_DIR": str(Path(self.temp.name) / "data"),
            "AIRLOCK_REVIEW_CONFIG": str(self.config),
            "AIRLOCK_AUTHOR_TOKEN": baseline.AUTHOR,
            "AIRLOCK_OPERATOR_TOKEN": baseline.OPERATOR,
            "AIRLOCK_REVIEWER_ONE_TOKEN": "r" * 32,
            "AIRLOCK_REVIEWER_TWO_TOKEN": "s" * 32,
        }
        self.settings = load_settings(env=self.env)
        self.now = [1000.0]
        self.store = Store(self.settings, lambda: self.now[0])
        self.reviews = Reviews(self.store)
        self.one = Actor("reviewer-one", "reviewer")
        self.two = Actor("reviewer-two", "reviewer")
        self.media = next(iter(self.settings.approved_fixtures.values()))
        self.n = 0

    def held(self, scenario=Scenario.HOLD):
        self.n += 1
        sid = self.store.submit("author", self.media, scenario, str(self.n))
        asyncio.run(Worker(self.store).run_once())
        return sid

    def claimed(self):
        sid = self.held()
        task = self.reviews.queue(self.one)["items"][0]
        result = self.reviews.claim(self.one, task["id"], task["generation"], "a" * 64, "claim")
        return sid, result

    def payload(self, result, verdict="APPROVE"):
        return {
            "generation": result["generation"],
            "revision": result["revision"],
            "base_decision_id": result["base_decision_id"],
            "verdict": verdict,
            "reason": "HUMAN_DECISION",
            "note": "optional",
        }

    def test_history_survives_approval_publication_and_exact_retry(self):
        sid, claim = self.claimed()
        payload = self.payload(claim)
        result = self.reviews.resolve(self.one, claim["id"], "a" * 64, "resolve", payload)
        self.assertEqual(self.store.get(sid)["state"], "APPROVED")
        self.assertTrue(self.store.publish(sid))
        self.assertEqual(self.store.media(sid, public=True), self.media)
        self.now[0] += 1000
        self.assertEqual(
            self.reviews.resolve(self.one, claim["id"], "a" * 64, "resolve", payload), result
        )
        with self.store.connection() as c:
            rows = c.execute(
                "SELECT * FROM decision_history WHERE submission_id=? ORDER BY sequence", (sid,)
            ).fetchall()
        self.assertEqual([r["target"] for r in rows], ["HELD", "APPROVED"])
        self.assertEqual([r["source"] for r in rows], ["automatic", "human"])
        self.assertIsNone(rows[1]["simulated_score"])
        self.assertEqual(rows[1]["parent_id"], rows[0]["id"])
        self.assertEqual(rows[1]["review_policy_sha256"], self.settings.review.policy_sha256)
        with self.assertRaises(WorkflowError):
            self.reviews.resolve(
                self.one, claim["id"], "a" * 64, "resolve", self.payload(claim, "REJECT")
            )

    def test_reject_stays_private_and_effective_pointer_cannot_move_back(self):
        sid, claim = self.claimed()
        self.reviews.resolve(
            self.one, claim["id"], "a" * 64, "resolve", self.payload(claim, "REJECT")
        )
        with self.assertRaises(WorkflowError):
            self.store.publish(sid)
        with self.store.connection() as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute(
                    "UPDATE submissions SET effective_decision_id=? WHERE id=?",
                    (claim["base_decision_id"], sid),
                )
            for query in (
                "UPDATE decision_history SET target='APPROVED'",
                "DELETE FROM decision_history",
                "INSERT OR REPLACE INTO decision_history SELECT * FROM decision_history LIMIT 1",
            ):
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute(query)
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute(
                    "INSERT OR REPLACE INTO review_commands SELECT * FROM review_commands LIMIT 1"
                )

    def test_two_reviewers_compete_and_stale_expired_capability_is_denied(self):
        self.held()
        task = self.reviews.queue(self.one)["items"][0]

        def attempt(actor):
            try:
                return self.reviews.claim(actor, task["id"], 0, "a" * 64, "claim")
            except WorkflowError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, [self.one, self.two]))
        self.assertEqual(sum(r is not None for r in results), 1)
        owner = self.one if results[0] else self.two
        other = self.two if owner == self.one else self.one
        with self.assertRaises(WorkflowError):
            self.reviews.inspect(other, task["id"], "a" * 64)
        self.now[0] += 301
        with self.assertRaises(WorkflowError):
            self.reviews.inspect(owner, task["id"], "a" * 64)
        new = self.reviews.queue(other)["items"][0]
        self.reviews.claim(other, new["id"], new["generation"], "b" * 64, "new")
        with self.assertRaises(WorkflowError):
            self.reviews.claim(owner, task["id"], 0, "a" * 64, "claim")

    def test_claim_cap_release_and_lost_claim_response(self):
        sid, claim = self.claimed()
        self.assertEqual(self.reviews.claim(self.one, claim["id"], 0, "a" * 64, "claim"), claim)
        self.held()
        next_task = self.reviews.queue(self.one)["items"][0]
        with self.assertRaisesRegex(WorkflowError, "CLAIM_LIMIT"):
            self.reviews.claim(self.one, next_task["id"], 0, "b" * 64, "second")
        result = self.reviews.resolve(
            self.one,
            claim["id"],
            "a" * 64,
            "release",
            {"generation": claim["generation"], "revision": claim["revision"]},
            release=True,
        )
        self.assertTrue(result["released"])
        self.assertEqual(self.store.get(sid)["state"], "HELD")
        with self.assertRaises(WorkflowError):
            self.reviews.inspect(self.one, claim["id"], "a" * 64)

    def test_operational_failures_and_escalation_never_enter_review_queue(self):
        for scenario in (Scenario.ERROR, Scenario.TIMEOUT, Scenario.ESCALATE):
            self.held(scenario)
        self.assertEqual(self.reviews.queue(self.one)["items"], [])
        with self.assertRaises(WorkflowError):
            self.reviews.queue(Actor("operator", "operator"))

    def test_resolution_rolls_back_every_write_if_audit_fails(self):
        sid, claim = self.claimed()
        with patch.object(self.store, "_audit", side_effect=RuntimeError("injected")):
            with self.assertRaises(RuntimeError):
                self.reviews.resolve(
                    self.one, claim["id"], "a" * 64, "resolve", self.payload(claim)
                )
        self.assertEqual(self.store.get(sid)["state"], "HELD")
        self.assertEqual(len(self.reviews.inspect(self.one, claim["id"], "a" * 64)["history"]), 1)
        self.reviews.resolve(self.one, claim["id"], "a" * 64, "resolve", self.payload(claim))

    def test_media_corruption_policy_drift_and_self_review_block_access(self):
        sid, claim = self.claimed()
        linked = replace(
            self.settings,
            review=replace(
                self.settings.review,
                people={**self.settings.review.people, "reviewer-one": "demo-author"},
            ),
        )
        with self.assertRaises(WorkflowError):
            Reviews(Store(linked)).inspect(self.one, claim["id"], "a" * 64)
        with self.store.transaction() as c:
            c.execute("UPDATE submissions SET media=? WHERE id=?", (b"bad", sid))
        with self.assertRaises(WorkflowError):
            self.reviews.resolve(self.one, claim["id"], "a" * 64, "resolve", self.payload(claim))
        with patch.object(Path, "read_bytes", return_value=b"changed"):
            with self.assertRaises(WorkflowError):
                self.reviews.inspect(self.one, claim["id"], "a" * 64)
        self.assertEqual(self.store.get(sid)["state"], "HELD")

    def test_http_roles_strict_bodies_png_preview_reveal_and_redaction(self):
        sid = self.held()
        with TestClient(create_app(self.settings)) as client:
            client.app.state.store.clock = lambda: self.now[0]
            headers = {"Authorization": "Bearer " + "r" * 32}
            task = client.get("/v1/review/queue", headers=headers).json()["items"][0]
            for token in (baseline.AUTHOR, baseline.OPERATOR):
                self.assertEqual(
                    client.get(
                        "/v1/review/queue", headers={"Authorization": "Bearer " + token}
                    ).status_code,
                    403,
                )
            self.assertEqual(client.get("/v1/submissions/" + sid, headers=headers).status_code, 403)
            headers.update({"X-Airlock-Review-Claim": "a" * 64, "Idempotency-Key": "claim"})
            bad = client.post(
                "/v1/review/" + task["id"] + "/claim",
                headers=headers,
                json={"generation": 0, "actor": "operator"},
            )
            self.assertEqual(bad.status_code, 422)
            claim = client.post(
                "/v1/review/" + task["id"] + "/claim", headers=headers, json={"generation": 0}
            ).json()
            self.assertEqual(client.get("/review").status_code, 200)
            self.assertEqual(client.get("/review.js").status_code, 200)
            preview = client.get("/v1/review/" + task["id"] + "/preview/fixture", headers=headers)
            self.assertEqual(preview.status_code, 200)
            self.assertTrue(preview.content.startswith(b"\x89PNG"))
            self.assertIn("no-store", preview.headers["cache-control"])
            headers["Idempotency-Key"] = "reveal"
            self.assertEqual(
                client.post(
                    "/v1/review/" + task["id"] + "/reveal",
                    headers=headers,
                    json={"frame_id": "fixture"},
                ).status_code,
                200,
            )
            headers["Idempotency-Key"] = "resolve"
            payload = self.payload(claim)
            payload["note"] = "<img src=x onerror=alert(1)>"
            response = client.post(
                "/v1/review/" + task["id"] + "/decision", headers=headers, json=payload
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                client.get(
                    "/v1/review/" + task["id"] + "/preview/fixture", headers=headers
                ).status_code,
                404,
            )
            author = client.get(
                "/v1/submissions/" + sid, headers={"Authorization": "Bearer " + baseline.AUTHOR}
            )
            self.assertNotIn("onerror", author.text)
            self.assertNotIn("a" * 64, json.dumps(self.store.audit(sid)))

    def test_renderer_nonuniform_in_memory_pattern_and_busy_slot(self):
        image = Image.new("RGB", (32, 32), "black")
        for x in range(16):
            for y in range(32):
                image.putpixel((x, y), (255, 255, 255))
        buf = io.BytesIO()
        image.save(buf, format="PPM")
        media = buf.getvalue()
        renderer = Renderer(
            replace(self.settings, approved_fixtures={hashlib.sha256(media).hexdigest(): media})
        )
        blurred = asyncio.run(renderer.render(media))
        revealed = asyncio.run(renderer.render(media, reveal=True))
        with Image.open(io.BytesIO(blurred)) as a, Image.open(io.BytesIO(revealed)) as b:
            self.assertNotEqual(a.tobytes(), b.tobytes())
            self.assertEqual(a.info, {})
        renderer.slot.acquire()
        try:
            with self.assertRaisesRegex(WorkflowError, "BUSY"):
                asyncio.run(renderer.render(media))
        finally:
            renderer.slot.release()
        self.assertNotIn(media, self.settings.approved_fixtures.values())

    def legacy(self, corrupt=False):
        legacy = Path(self.temp.name) / "legacy"
        legacy.mkdir()
        settings = replace(self.settings, data_dir=legacy)
        with closing(sqlite3.connect(legacy / "airlock.sqlite3")) as c:
            c.executescript(SCHEMA)
            from airlock.domain import TRANSITIONS

            c.executemany(
                "INSERT INTO allowed_transitions VALUES(?,?)",
                [(a.value, b.value) for a, targets in TRANSITIONS.items() for b in targets],
            )
            c.execute(
                """INSERT INTO submissions VALUES('legacy','author','RECEIVED',? ,?,'hold','key','fingerprint','mock-routing-v1','mock-detector-v1',?,1000,NULL)""",
                (self.media, hashlib.sha256(self.media).hexdigest(), settings.config_sha256),
            )
            for state in ("QUARANTINED", "SCANNING", "HELD"):
                c.execute("UPDATE submissions SET state=?", (state,))
            if not corrupt:
                c.execute("INSERT INTO decisions VALUES('legacy','HELD','MOCK_UNCERTAIN',0.5,1000)")
            c.execute("PRAGMA user_version=1")
            c.commit()
        return settings

    def test_legacy_migration_preserves_history_and_requires_explicit_command(self):
        settings = self.legacy()
        with self.assertRaisesRegex(ValueError, "explicit offline migration"):
            Store(settings)
        backup = Path(self.temp.name) / "backup.sqlite3"
        result = migrate(settings, backup)
        self.assertEqual(result["schema"], 5)
        old = sqlite3.connect(backup)
        self.addCleanup(old.close)
        self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 1)
        migrated = Store(settings)
        self.assertEqual(migrated.get("legacy")["state"], "HELD")
        self.assertEqual(len(Reviews(migrated).queue(self.one)["items"]), 1)
        self.assertTrue(migrate(settings, backup)["already_migrated"])

    def test_migration_refuses_to_create_a_backup_inside_the_store(self):
        settings = self.legacy()
        backup = settings.data_dir / "nested" / "backup.sqlite3"
        with self.assertRaisesRegex(ValueError, "Backup must be outside the data directory"):
            migrate(settings, backup)
        self.assertFalse(backup.parent.exists())
        with closing(sqlite3.connect(settings.data_dir / "airlock.sqlite3")) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_inconsistent_migration_rolls_back_and_keeps_backup(self):
        settings = self.legacy(corrupt=True)
        backup = Path(self.temp.name) / "failed.sqlite3"
        with self.assertRaises(ValueError):
            migrate(settings, backup)
        self.assertTrue(backup.exists())
        with closing(sqlite3.connect(settings.data_dir / "airlock.sqlite3")) as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertFalse(
                c.execute("SELECT name FROM sqlite_master WHERE name='decision_history'").fetchall()
            )

    def test_note_control_limits_header_duplicates_and_claim_payload_types(self):
        sid, claim = self.claimed()
        for note in ("x" * 1025, "bad\u0085control", "bad\x00", "\ud800"):
            payload = {**self.payload(claim), "note": note}
            with self.assertRaises(WorkflowError):
                self.reviews.resolve(self.one, claim["id"], "a" * 64, "note", payload)
        self.assertEqual(self.store.get(sid)["state"], "HELD")
        for limit in (0, 51, True):
            with self.assertRaises(WorkflowError):
                self.reviews.queue(self.one, limit)
        with TestClient(create_app(self.settings)) as client:
            headers = [
                ("Authorization", "Bearer " + "r" * 32),
                ("X-Airlock-Review-Claim", "a" * 64),
                ("X-Airlock-Review-Claim", "a" * 64),
            ]
            self.assertEqual(client.get("/v1/review/queue", headers=headers).status_code, 400)
            duplicate = client.post(
                "/v1/review/unknown/claim",
                headers={"Authorization": "Bearer " + "r" * 32, "Content-Type": "application/json"},
                content=b'{"generation":0,"generation":1}',
            )
            self.assertEqual(duplicate.status_code, 422)
            self.assertEqual(
                client.get(
                    "/v1/review/queue?limit=51", headers={"Authorization": "Bearer " + "r" * 32}
                ).status_code,
                422,
            )

    def test_renderer_deadline_does_not_release_a_still_running_slot(self):
        import threading

        release = threading.Event()
        completed = threading.Event()
        config = replace(
            self.settings.review, limits={**self.settings.review.limits, "rendition_seconds": 0.03}
        )
        renderer = Renderer(replace(self.settings, review=config))

        def blocked(*_):
            try:
                release.wait(2)
                return b"late"
            finally:
                completed.set()

        with patch.object(renderer, "transform", side_effect=blocked):
            try:
                with self.assertRaisesRegex(WorkflowError, "TIMEOUT"):
                    asyncio.run(renderer.render(self.media))
                with self.assertRaisesRegex(WorkflowError, "BUSY"):
                    asyncio.run(renderer.render(self.media))
            finally:
                release.set()
                self.assertTrue(completed.wait(2))

    def test_migration_preserves_a_published_approval_and_audit(self):
        settings = self.legacy()
        path = settings.data_dir / "airlock.sqlite3"
        # Build a valid legacy published row through its original guards.
        with closing(sqlite3.connect(path)) as c:
            c.execute(
                "UPDATE decisions SET target='APPROVED',reason='MOCK_APPROVE',simulated_score=.1"
            )
            c.execute("UPDATE submissions SET state='APPROVED'")
            c.execute("UPDATE submissions SET state='PUBLISHED',published_at=1001")
            c.execute(
                "INSERT INTO audit_log(submission_id,event,to_state,reason_codes,actor,policy_version,model_version,config_sha256,created_at) VALUES('legacy','STATE_CHANGE','PUBLISHED','[\"APPROVED_PUBLICATION\"]','worker','mock-routing-v1','mock-detector-v1',?,1001)",
                (settings.config_sha256,),
            )
            before = c.execute("SELECT * FROM audit_log").fetchall()
            c.commit()
        migrate(settings, Path(self.temp.name) / "published-backup.sqlite3")
        store = Store(settings)
        self.assertEqual(store.media("legacy", public=True), self.media)
        self.assertFalse(store.publish("legacy"))
        with store.connection() as c:
            after = [
                tuple(row)[: len(before[0])]
                for row in c.execute("SELECT * FROM audit_log").fetchall()
            ]
        self.assertEqual(before, after)

    def test_review_defaults_disabled_and_malformed_limits_refused(self):
        disabled = load_settings(env={**self.env, "AIRLOCK_REVIEW_CONFIG": ""})
        with TestClient(create_app(disabled)) as client:
            self.assertEqual(client.get("/review").status_code, 404)
            self.assertEqual(
                client.get(
                    "/v1/review/queue", headers={"Authorization": "Bearer " + baseline.AUTHOR}
                ).status_code,
                404,
            )
        original = yaml.safe_load(self.config.read_bytes())
        for field, value in (
            ("claim_seconds", True),
            ("queue_max_page", 1000),
            ("max_note_utf8_bytes", 10**400),
            ("capability_random_bytes", 16),
        ):
            data = {**original, "limits": {**original["limits"], field: value}}
            self.config.write_text(yaml.safe_dump(data), encoding="utf8")
            with self.assertRaises(ValueError):
                load_settings(env=self.env)

    def test_migration_refuses_unadmitted_media_before_creating_backup(self):
        settings = self.legacy()
        with closing(sqlite3.connect(settings.data_dir / "airlock.sqlite3")) as c:
            c.execute("UPDATE submissions SET media=?", (b"unadmitted harmless bytes",))
            c.commit()
        backup = Path(self.temp.name) / "must-not-exist.sqlite3"
        with self.assertRaisesRegex(ValueError, "before backup"):
            migrate(settings, backup)
        self.assertFalse(backup.exists())

    def test_unversioned_populated_database_is_not_adopted(self):
        folder = Path(self.temp.name) / "unknown"
        folder.mkdir()
        path = folder / "airlock.sqlite3"
        with closing(sqlite3.connect(path)) as c:
            c.execute("CREATE TABLE unrelated(value TEXT)")
            c.commit()
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "unversioned"):
            Store(replace(self.settings, data_dir=folder))
        self.assertEqual(path.read_bytes(), before)

    def test_review_policy_failure_does_not_rollback_automatic_error_hold(self):
        from airlock.config import ReviewSettings

        with patch.object(
            ReviewSettings, "verify_policy", side_effect=WorkflowError("REVIEW_POLICY_CHANGED")
        ):
            sid = self.held(Scenario.ERROR)
        self.assertEqual(self.store.get(sid)["state"], "HELD")
        self.assertEqual(self.store.get(sid)["reason_codes"], ["DETECTOR_ERROR"])
