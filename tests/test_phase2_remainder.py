"""Safe offline maintenance and the admitted marker-video path."""

import asyncio
import hashlib
import json
import sqlite3
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import yaml
from fastapi.testclient import TestClient

from airlock import maintenance
from airlock.api import create_app
from airlock.config import ROOT, load_settings
from airlock.domain import Scenario, WorkflowError
from airlock.reviews import Reviews
from airlock.store import Store
from airlock.video import Video, aggregate, sample_indices
from airlock.worker import Worker
from tests import test_phase2 as prior


class RemainderTests(unittest.TestCase):
    setUp = prior.Phase2Tests.setUp
    held = prior.Phase2Tests.held
    claimed = prior.Phase2Tests.claimed
    payload = prior.Phase2Tests.payload

    def video_settings(self):
        config = yaml.safe_load((ROOT / "configs/video.yaml").read_bytes())
        config["enabled"] = True
        import shutil

        for tool in config["tools"].values():
            executable = shutil.which(tool["command"])
            if (
                not executable
                or hashlib.sha256(Path(executable).read_bytes()).hexdigest() != tool["sha256"]
            ):
                self.skipTest("Reviewed platform FFmpeg/ffprobe binaries unavailable")
        path = Path(self.temp.name) / "video.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf8")
        return load_settings(env={**self.env, "AIRLOCK_VIDEO_CONFIG": str(path)})

    def test_register_reset_is_explicit_and_refuses_unknown_files(self):
        self.held()
        identity = maintenance.register(self.settings)["instance_id"]
        self.assertFalse(maintenance.reset(self.settings, identity)["applied"])
        with self.assertRaises(ValueError):
            maintenance.reset(self.settings, "wrong", apply=True)
        unexpected = self.settings.data_dir / "unrelated.txt"
        unexpected.write_text("keep", encoding="utf8")
        with self.assertRaises(ValueError):
            maintenance.reset(self.settings, identity, apply=True)
        self.assertTrue(unexpected.exists())
        unexpected.unlink()
        result = maintenance.reset(self.settings, identity, apply=True)
        self.assertTrue(result["applied"])
        self.assertFalse(self.store.path.exists())
        self.assertTrue(self.settings.data_dir.exists())

    def test_maintenance_lock_stops_application_connections(self):
        maintenance.register(self.settings)
        with maintenance.offline(self.settings):
            with self.assertRaisesRegex(WorkflowError, "MAINTENANCE_ACTIVE"):
                self.store.get("missing")
        self.assertFalse((self.settings.data_dir / maintenance.LOCK).exists())

    def test_backup_requires_validation_and_preserves_failed_or_tampered_artifacts(self):
        self.held()
        identity = maintenance.register(self.settings)["instance_id"]
        result = maintenance.backup(self.settings, Path(self.temp.name) / "backups")
        folder = Path(result["directory"])
        with self.assertRaises(ValueError):
            maintenance.cleanup_backup(self.settings, folder, identity, apply=True)
        self.assertTrue((folder / maintenance.DB).exists())
        with patch.dict(__import__("os").environ, self.env):
            validated = maintenance.verify_backup(self.settings, folder, identity)
        self.assertTrue(validated["validated"])
        self.assertFalse(maintenance.cleanup_backup(self.settings, folder, identity)["applied"])
        self.assertTrue(
            maintenance.cleanup_backup(self.settings, folder, identity, apply=True)["applied"]
        )
        self.assertFalse((folder / maintenance.DB).exists())
        self.assertTrue(self.store.path.exists())

    def test_policy_refresh_invalidates_old_claim_without_rewriting_history(self):
        sid, claim = self.claimed()
        maintenance.register(self.settings)
        before = self.reviews.inspect(self.one, claim["id"], "a" * 64)["history"]
        raw = self.settings.review.path.read_text(encoding="utf8").replace(
            "mock-review-v1", "mock-review-v2"
        )
        policy = Path(self.temp.name) / "policy-v2.yaml"
        policy.write_text(raw, encoding="utf8", newline="\n")
        newhash = hashlib.sha256(policy.read_bytes()).hexdigest()
        changed = replace(
            self.settings,
            review=replace(
                self.settings.review,
                path=policy,
                policy_sha256=newhash,
                policy_version="mock-review-v2",
            ),
        )
        result = maintenance.refresh(
            changed,
            claim["id"],
            claim["revision"],
            claim["generation"],
            self.settings.review.policy_sha256,
            "refresh-one",
        )
        self.assertEqual(
            maintenance.refresh(
                changed,
                claim["id"],
                claim["revision"],
                claim["generation"],
                self.settings.review.policy_sha256,
                "refresh-one",
            ),
            result,
        )
        newreviews = Reviews(Store(changed, lambda: self.now[0]))
        with self.assertRaises(WorkflowError):
            newreviews.inspect(self.one, claim["id"], "a" * 64)
        newtask = newreviews.queue(self.two)["items"][0]
        newclaim = newreviews.claim(self.two, newtask["id"], newtask["generation"], "b" * 64, "new")
        after = newreviews.inspect(self.two, newtask["id"], "b" * 64)["history"]
        self.assertEqual(before, after)
        self.assertEqual(self.store.get(sid)["state"], "HELD")
        self.assertEqual(newclaim["revision"], claim["revision"] + 1)

    def test_reparse_and_unsafe_roots_are_refused(self):
        for root in (ROOT, ROOT.parent, Path.home(), Path(ROOT.anchor)):
            with self.assertRaises(ValueError):
                maintenance.safe_directory(root)
        from types import SimpleNamespace

        actual = Path.lstat

        def reparse(path, *args, **kwargs):
            value = actual(path, *args, **kwargs)
            if path == self.settings.data_dir:
                return SimpleNamespace(st_file_attributes=1024, st_mode=value.st_mode)
            return value

        with patch.object(Path, "lstat", reparse):
            with self.assertRaises(ValueError):
                maintenance.safe_directory(self.settings.data_dir)

    def test_sampling_and_aggregation_edges(self):
        self.assertEqual(sample_indices(4, 2, 1, 200), [0, 2, 3])
        plan = sample_indices(360, 2, 2, 200)
        self.assertEqual((plan[0], plan[-1], len(plan)), (0, 359, 200))
        self.assertEqual(
            aggregate([0.1, 0.5, 0.9], 2, 0.5),
            {"maximum": 0.9, "top_k_mean": 0.7, "count_above": 2, "fraction_above": 2 / 3},
        )
        for values in ([float("nan")], [True], [], [2]):
            with self.assertRaises(ValueError):
                aggregate(values, 3, 0.5)

    def test_short_and_extended_video_preprocessing_and_review(self):
        settings = self.video_settings()
        store = Store(settings, lambda: self.now[0])
        for digest, row in settings.video.fixtures.items():
            media = settings.approved_fixtures[digest]
            frames, info = Video(settings).prepare(media)
            self.assertEqual(info["sample_indices"][0], 0)
            self.assertEqual(info["sample_indices"][-1], row["frames"] - 1)
            self.assertLessEqual(len(frames), settings.video.limits["max_frames"])
            self.assertEqual(info["extended"], row["duration"] > 60)
            sid = store.submit("author", media, Scenario.HOLD, str(row["duration"]))
            asyncio.run(Worker(store).run_once())
            self.assertEqual(store.get(sid)["state"], "HELD")
        reviews = Reviews(store)
        task = reviews.queue(self.one)["items"][0]
        claim = reviews.claim(self.one, task["id"], task["generation"], "c" * 64, "claim-video")
        inspection = reviews.inspect(self.one, task["id"], "c" * 64)
        self.assertIsNotNone(inspection["evidence"]["features"])
        self.assertGreater(len(inspection["frames"]), 1)
        with TestClient(create_app(settings)) as client:
            client.app.state.store.clock = lambda: self.now[0]
            headers = {"Authorization": "Bearer " + "r" * 32, "X-Airlock-Review-Claim": "c" * 64}
            response = client.get("/v1/review/" + task["id"] + "/preview/0", headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content.startswith(b"\x89PNG"))
        reviews.resolve(self.one, task["id"], "c" * 64, "decision", self.payload(claim))
        with store.connection() as connection:
            sid = connection.execute(
                "SELECT submission_id FROM review_tasks WHERE id=?", (task["id"],)
            ).fetchone()[0]
        store.publish(sid)
        self.assertIn(store.media(sid, public=True), settings.approved_fixtures.values())

    def test_video_evidence_is_immutable_and_missing_evidence_blocks_publication(self):
        from airlock.domain import Outcome, State

        settings = self.video_settings()
        store = Store(settings, lambda: self.now[0])
        media = settings.approved_fixtures[next(iter(settings.video.fixtures))]
        sid = store.submit("author", media, Scenario.APPROVE, "video-evidence")
        claim = store.claim()
        store.complete(claim, Outcome(State.APPROVED, "MOCK_APPROVE", 0.1))
        with self.assertRaisesRegex(WorkflowError, "VIDEO_EVIDENCE"):
            store.publish(sid)
        self.assertEqual(store.get(sid)["state"], "APPROVED")
        sid2 = store.submit("author", media, Scenario.HOLD, "video-good-evidence")
        asyncio.run(Worker(store).run_once())
        with store.connection() as connection:
            for query in (
                "UPDATE scan_evidence SET payload='{}'",
                "DELETE FROM scan_evidence",
                "INSERT OR REPLACE INTO scan_evidence SELECT * FROM scan_evidence LIMIT 1",
            ):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(query)
        self.assertEqual(store.get(sid2)["state"], "HELD")

    def test_video_preprocessing_timeout_routes_to_hold(self):
        settings = self.video_settings()
        store = Store(settings, lambda: self.now[0])
        media = settings.approved_fixtures[next(iter(settings.video.fixtures))]
        sid = store.submit("author", media, Scenario.APPROVE, "video-timeout")
        with patch.object(Video, "prepare", side_effect=TimeoutError):
            asyncio.run(Worker(store).run_once())
        self.assertEqual(store.get(sid)["reason_codes"], ["SCAN_TIMEOUT"])
        with self.assertRaises(WorkflowError):
            store.publish(sid)

    def test_generated_video_fixture_bytes_are_reproducible(self):
        self.video_settings()
        from scripts.video_fixtures import generate

        one = generate(Path(self.temp.name) / "one", 2)
        two = generate(Path(self.temp.name) / "two", 2)
        expected = next(
            row["media_sha256"]
            for row in json.loads(
                (ROOT / "tests/fixtures/phase2_video/inventory.json").read_bytes()
            )
            if row["duration"] == 2
        )
        self.assertEqual(one.read_bytes(), two.read_bytes())
        self.assertEqual(hashlib.sha256(one.read_bytes()).hexdigest(), expected)

    def test_schema_two_migration_is_explicit_and_preserves_existing_history(self):
        from contextlib import closing

        from airlock.schema import GUARDS, HISTORY_SCHEMA, backfill, execute_script, migrate

        # Construct genuine schema 2, rather than downgrading a newer store.
        settings = prior.Phase2Tests.legacy(self)
        sid = "legacy"
        with closing(sqlite3.connect(settings.data_dir / "airlock.sqlite3")) as connection:
            execute_script(connection, HISTORY_SCHEMA)
            backfill(connection, settings)
            connection.execute("DROP TABLE decisions")
            execute_script(connection, GUARDS)
            connection.execute("PRAGMA user_version=2")
            connection.commit()
            before = [tuple(row) for row in connection.execute("SELECT * FROM decision_history")]
        with self.assertRaises(ValueError):
            Store(settings)
        result = migrate(settings, Path(self.temp.name) / "schema-two-backup.sqlite3")
        self.assertEqual(result["schema"], 5)
        with Store(settings).connection() as connection:
            self.assertEqual(
                before, [tuple(r) for r in connection.execute("SELECT * FROM decision_history")]
            )
        self.assertEqual(Store(settings).get(sid)["state"], "HELD")

    def test_legacy_migration_backup_can_be_adopted_verified_and_cleaned_as_a_copy(self):
        from airlock.schema import migrate

        legacy = prior.Phase2Tests.legacy(self)
        original = Path(self.temp.name) / "original-migration-backup.sqlite3"
        migrate(legacy, original)
        Store(legacy)
        expected = maintenance.register(legacy)["instance_id"]
        raw_hash = hashlib.sha256(original.read_bytes()).hexdigest()
        managed = maintenance.adopt_backup(
            legacy, original, expected, Path(self.temp.name) / "managed"
        )
        directory = Path(managed["directory"])
        self.assertEqual(managed["backup_schema"], 1)
        with patch.dict(__import__("os").environ, self.env):
            self.assertTrue(maintenance.verify_backup(legacy, directory, expected)["validated"])
        maintenance.cleanup_backup(legacy, directory, expected, apply=True)
        self.assertTrue(original.exists())
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), raw_hash)

    def test_periodic_finite_formula_matches_independent_frame_enumeration(self):
        from scripts.sampling_experiment import exact_miss, finite_periodic_miss

        for count in (12, 31, 150):
            for length in (1, 3, 5):
                for step in (2, 4, 10):
                    plan = sorted(set(range(0, count, step)) | {count - 1})
                    self.assertEqual(
                        exact_miss(count, length, plan), finite_periodic_miss(count, length, step)
                    )
