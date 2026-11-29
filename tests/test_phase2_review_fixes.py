"""Regressions for the independent Phase 2 review, on harmless local fixtures."""

import asyncio
import json
import os
import sqlite3
import threading
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi.testclient import TestClient

from airlock import maintenance
from airlock.__main__ import wait_for_api
from airlock.api import create_app
from airlock.config import ROOT
from airlock.domain import Scenario, WorkflowError
from airlock.renditions import Renderer
from airlock.reviews import Reviews
from airlock.store import Store
from airlock.video import Video
from airlock.worker import Worker
from tests import test_phase2 as prior
from tests import test_phase2_remainder as remainder


class Phase2ReviewFixTests(TestCase):
    setUp = prior.Phase2Tests.setUp
    held = prior.Phase2Tests.held
    claimed = prior.Phase2Tests.claimed
    payload = prior.Phase2Tests.payload
    video_settings = remainder.RemainderTests.video_settings

    def client_for(self, settings=None):
        app = create_app(settings or self.settings)
        app.state.store.clock = lambda: self.now[0]
        client = TestClient(app)
        self.addCleanup(client.close)
        return client

    def headers(self, key=None):
        result = {"Authorization": "Bearer " + "r" * 32, "X-Airlock-Review-Claim": "a" * 64}
        if key:
            result["Idempotency-Key"] = key
        return result

    def access_rows(self):
        with self.store.connection() as connection:
            return [
                r[0]
                for r in connection.execute(
                    "SELECT reason_codes FROM audit_log WHERE event='REVIEW_ACCESS'"
                )
            ]

    def test_failed_render_does_not_record_reveal_and_retry_records_once(self):
        _, claim = self.claimed()
        client = self.client_for()
        url = "/v1/review/" + claim["id"] + "/reveal"
        for code in ("RENDERER_BUSY", "RENDITION_TIMEOUT", "RENDITION_FAILED"):
            with patch.object(Renderer, "render", AsyncMock(side_effect=WorkflowError(code, 503))):
                self.assertEqual(
                    client.post(
                        url, headers=self.headers("reveal"), json={"frame_id": "fixture"}
                    ).status_code,
                    503,
                )
            self.assertFalse(self.access_rows())
        for _ in range(2):
            self.assertEqual(
                client.post(
                    url, headers=self.headers("reveal"), json={"frame_id": "fixture"}
                ).status_code,
                200,
            )
        self.assertEqual(len(self.access_rows()), 1)

    def test_repeated_previews_deduplicate_audit_and_expiry_during_render_denies_bytes(self):
        _, claim = self.claimed()
        client = self.client_for()
        url = "/v1/review/" + claim["id"] + "/preview/fixture"
        for _ in range(3):
            self.assertEqual(client.get(url, headers=self.headers()).status_code, 200)
        self.assertEqual(len(self.access_rows()), 1)

        async def expire(*args, **kwargs):
            self.now[0] = claim["expires_at"]
            return b"not-returned"

        with patch.object(Renderer, "render", side_effect=expire):
            response = client.get(url, headers=self.headers())
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b"not-returned", response.content)
        self.assertEqual(len(self.access_rows()), 1)

    def test_live_reviewer_can_release_a_task_when_media_is_unavailable(self):
        sid, claim = self.claimed()
        client = self.client_for()
        route = "/v1/review/" + claim["id"]
        with patch.object(
            Reviews, "_media", side_effect=WorkflowError("STORAGE_INTEGRITY_ERROR", 503)
        ):
            self.assertEqual(
                client.get(route + "/inspection", headers=self.headers()).status_code, 503
            )
            self.assertEqual(
                client.post(
                    route + "/decision",
                    headers=self.headers("integrity-approve"),
                    json=self.payload(claim),
                ).status_code,
                503,
            )
            release = client.post(
                route + "/release",
                headers=self.headers("integrity-release"),
                json={"generation": claim["generation"], "revision": claim["revision"]},
            )
            self.assertEqual(release.status_code, 200, release.text)
            self.assertTrue(release.json()["released"])
        self.assertEqual(self.store.get(sid)["state"], "HELD")
        self.assertEqual(client.get(route + "/inspection", headers=self.headers()).status_code, 404)

    def test_video_proxy_mismatch_blocks_preview_and_reveal_without_access_audit(self):
        settings = self.video_settings()
        store = Store(settings, lambda: self.now[0])
        media = settings.approved_fixtures[next(iter(settings.video.fixtures))]
        sid = store.submit("author", media, Scenario.HOLD, "held-video")
        asyncio.run(Worker(store).run_once())
        reviews = Reviews(store)
        task = reviews.queue(self.one)["items"][0]
        reviews.claim(self.one, task["id"], task["generation"], "a" * 64, "video-claim")
        frames, info = Video(settings).prepare(media)
        info["proxy_sha256"] = "0" * 64
        client = self.client_for(settings)
        base = "/v1/review/" + task["id"]
        with patch.object(Video, "prepare", return_value=(frames, info)):
            self.assertEqual(
                client.get(base + "/preview/0", headers=self.headers()).status_code, 503
            )
            self.assertEqual(
                client.post(
                    base + "/reveal", headers=self.headers("reveal"), json={"frame_id": "0"}
                ).status_code,
                503,
            )
        self.assertFalse(self.access_rows())
        self.assertEqual(store.get(sid)["state"], "HELD")

    def test_format_bidi_controls_refused_and_ordinary_multilingual_notes_allowed(self):
        sid, claim = self.claimed()
        for char in ("\u202e", "\u2066", "\u200b", "\u200d", "\x00"):
            value = {**self.payload(claim), "note": "text" + char}
            with self.assertRaisesRegex(WorkflowError, "INVALID_NOTE"):
                self.reviews.resolve(self.one, claim["id"], "a" * 64, "bad", value)
        value = {**self.payload(claim), "note": "à¤¹à¤¿à¤‚à¤¦à¥€ cafÃ©\nchecked\tâœ“"}
        self.reviews.resolve(self.one, claim["id"], "a" * 64, "good", value)
        self.assertEqual(self.store.get(sid)["state"], "APPROVED")

    def test_live_maintenance_owner_cannot_be_unlocked_and_legacy_guard_needs_exact_hash(self):
        identity = maintenance.register(self.settings)["instance_id"]
        lock = self.settings.data_dir / maintenance.LOCK
        with maintenance.offline(self.settings):
            owner = json.loads(lock.read_bytes())
            self.assertEqual(owner["pid"], os.getpid())
            self.assertIsInstance(owner["created_at"], float)
            with self.assertRaisesRegex(ValueError, "alive"):
                maintenance.recover_lock(self.settings, identity)
        lock.write_bytes(b"")
        preview = maintenance.recover_lock(self.settings, identity)
        self.assertFalse(preview["applied"])
        with self.assertRaises(ValueError):
            maintenance.recover_lock(self.settings, identity, "wrong", apply=True)
        self.assertTrue(lock.exists())
        result = maintenance.recover_lock(
            self.settings, identity, preview["lock_sha256"], apply=True
        )
        self.assertTrue(result["applied"])
        self.assertFalse(lock.exists())
        Store(self.settings)

    def test_dead_guard_recovery_preserves_pending_crash_state_and_unknown_files(self):
        sid = self.store.submit("author", self.media, Scenario.APPROVE, "crash")
        self.store.claim()
        lock = self.settings.data_dir / maintenance.LOCK
        maintenance.write_json(lock, {"pid": 123, "created_at": 1000.0, "nonce": "a" * 32})
        original = lock.read_bytes()
        unexpected = self.settings.data_dir / "keep.txt"
        unexpected.write_text("keep", encoding="utf8")
        with patch.object(maintenance, "_pid_alive", return_value=False):
            with self.assertRaises(ValueError):
                maintenance.recover_lock(self.settings)
            self.assertEqual(lock.read_bytes(), original)
            unexpected.unlink()
            preview = maintenance.recover_lock(self.settings)
            maintenance.recover_lock(self.settings, lock_sha256=preview["lock_sha256"], apply=True)
        self.now[0] += self.settings.lease_seconds + 1
        self.store.recover_expired()
        self.assertEqual(self.store.get(sid)["state"], "HELD")

    def test_unsafe_or_shared_storage_target_is_rejected_before_any_chmod_or_creation(self):
        directory = Path(self.temp.name) / "shared"
        directory.mkdir()
        keep = directory / "unrelated.txt"
        keep.write_text("keep", encoding="utf8")
        mode = directory.stat().st_mode
        for target in (directory, ROOT, ROOT.parent, Path.home(), Path(ROOT.anchor)):
            with patch.object(Path, "chmod") as chmod:
                with self.assertRaises(ValueError):
                    Store(replace(self.settings, data_dir=target))
                chmod.assert_not_called()
        self.assertEqual(keep.read_text(), "keep")
        self.assertFalse((directory / "airlock.sqlite3").exists())
        self.assertEqual(directory.stat().st_mode, mode)

    def test_transient_sqlite_journal_disappearing_during_startup_is_tolerated(self):
        directory = Path(self.temp.name) / "startup"
        directory.mkdir()
        journal = directory / "airlock.sqlite3-shm"
        journal.touch()
        actual = Path.lstat

        def vanish(path, *args, **kwargs):
            if path == journal:
                journal.unlink()
                raise FileNotFoundError
            return actual(path, *args, **kwargs)

        with patch.object(Path, "lstat", vanish):
            store = Store(replace(self.settings, data_dir=directory))
        self.assertTrue(store.path.exists())

    def test_tampered_or_unknown_backup_entries_refuse_cleanup_without_deleting(self):
        self.held()
        identity = maintenance.register(self.settings)["instance_id"]
        backup = maintenance.backup(self.settings, Path(self.temp.name) / "backups")
        directory = Path(backup["directory"])
        database = directory / maintenance.DB
        original = database.read_bytes()
        database.write_bytes(original + b"tamper")
        with self.assertRaises(ValueError):
            maintenance.cleanup_backup(self.settings, directory, identity, apply=True)
        self.assertEqual(database.read_bytes(), original + b"tamper")
        database.write_bytes(original)
        keep = directory / "unrelated.txt"
        keep.write_text("keep", encoding="utf8")
        with self.assertRaises(ValueError):
            maintenance.cleanup_backup(self.settings, directory, identity, apply=True)
        self.assertEqual(keep.read_text(), "keep")
        self.assertEqual(database.read_bytes(), original)

    def test_concurrent_writer_refuses_maintenance_and_releases_only_its_own_guard(self):
        maintenance.register(self.settings)
        with self.store.connection() as writer:
            writer.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):
                maintenance.status(replace(self.settings, sqlite_seconds=0.01))
            self.assertFalse((self.settings.data_dir / maintenance.LOCK).exists())
            writer.rollback()
        self.assertIn("instance_id", maintenance.status(self.settings))

    def test_foreign_health_nonce_never_satisfies_launcher_readiness(self):
        process = Mock(airlock_nonce="owned")
        process.poll.return_value = None
        seen = []

        def foreign(request):
            seen.append(request)
            return httpx.Response(200, json={"instance_nonce": "foreign"})

        with httpx.Client(
            base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(foreign)
        ) as client:
            with self.assertRaisesRegex(RuntimeError, "did not become ready"):
                wait_for_api(
                    client,
                    [process],
                    replace(self.settings, startup_seconds=0.02, poll_seconds=0.001),
                )
        self.assertTrue(seen)
        self.assertTrue(
            all(r.url.path == "/health" and "Authorization" not in r.headers for r in seen)
        )

    def test_pending_jobs_wait_for_timed_out_preprocessing_slot_then_resume(self):
        settings = self.video_settings()
        settings = replace(
            settings,
            video=replace(settings.video, limits={**settings.video.limits, "layer1_seconds": 0.03}),
        )
        store = Store(settings, lambda: self.now[0])
        media = settings.approved_fixtures[next(iter(settings.video.fixtures))]
        first = store.submit("author", media, Scenario.APPROVE, "first")
        second = store.submit("author", self.media, Scenario.APPROVE, "next")
        release = threading.Event()
        finished = threading.Event()
        worker = Worker(store)

        def blocked(*_):
            try:
                release.wait(2)
                raise TimeoutError
            finally:
                finished.set()

        async def exercise():
            with patch.object(Video, "prepare", side_effect=blocked):
                try:
                    self.assertTrue(await worker.run_once())
                    self.assertEqual(store.get(first)["state"], "HELD")
                    self.assertFalse(await worker.run_once())
                    self.assertEqual(store.get(second)["state"], "QUARANTINED")
                    with store.connection() as connection:
                        self.assertEqual(
                            connection.execute(
                                "SELECT status FROM jobs WHERE submission_id=?", (second,)
                            ).fetchone()[0],
                            "pending",
                        )
                finally:
                    release.set()
            await asyncio.to_thread(finished.wait, 2)
            # prepare's finally releases its worker slot immediately after the test signal.
            while worker._video_slot.locked():
                await asyncio.sleep(0)
            self.assertTrue(await worker.run_once())
            self.assertEqual(store.get(second)["state"], "PUBLISHED")

        asyncio.run(exercise())
