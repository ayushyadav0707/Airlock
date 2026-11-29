"""Local follow-up audit regressions; only disposable harmless fixtures."""

import asyncio
import json
import threading
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from airlock import maintenance
from airlock.domain import Scenario
from airlock.worker import MockDetector, Worker
from tests import test_phase2 as prior


class SelfAuditTests(TestCase):
    setUp = prior.Phase2Tests.setUp

    def test_busy_detector_leaves_next_image_pending_then_resumes(self):
        self.store.settings = replace(self.settings, detector_seconds=0.05, layer1_seconds=0.05)
        first = self.store.submit("author", self.media, Scenario.APPROVE, "first")
        second = self.store.submit("author", self.media, Scenario.APPROVE, "second")
        release = threading.Event()
        calls = []

        class BlockingOnce(MockDetector):
            async def score(inner, frame):
                calls.append(frame)
                if len(calls) == 1:
                    release.wait(3)
                return await super().score(frame)

        worker = Worker(self.store, BlockingOnce)

        async def exercise():
            try:
                self.assertTrue(await worker.run_once())
                self.assertEqual(self.store.get(first)["state"], "HELD")
                self.assertFalse(await worker.run_once())
                self.assertEqual(self.store.get(second)["state"], "QUARANTINED")
                with self.store.connection() as connection:
                    self.assertEqual(
                        connection.execute(
                            "SELECT status FROM jobs WHERE submission_id=?", (second,)
                        ).fetchone()[0],
                        "pending",
                    )
            finally:
                release.set()
                worker._detector_thread.join(timeout=1)
            self.assertTrue(await worker.run_once())
            self.assertEqual(self.store.get(second)["state"], "PUBLISHED")
            self.assertEqual(self.store.media(second, public=True), self.media)
            self.assertEqual(self.store.get(first)["state"], "HELD")

        asyncio.run(exercise())

    def reparse_probe(self, *, adoption, missing_root):
        identity = maintenance.register(self.settings)["instance_id"]
        source = None
        if adoption:
            original = maintenance.backup(self.settings, Path(self.temp.name) / "original")
            source = Path(original["directory"]) / maintenance.DB
            before = source.read_bytes()
        root = Path(self.temp.name) / ("adopt" if adoption else "backup")
        root.mkdir()
        flagged = root if missing_root else root / identity
        if not missing_root:
            flagged.mkdir()
        base = root / "new" if missing_root else root
        actual = Path.lstat

        def reparse(path, *args, **kwargs):
            info = actual(path, *args, **kwargs)
            if path == flagged:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=1024)
            return info

        with patch.object(Path, "lstat", reparse):
            with self.assertRaisesRegex(ValueError, "reparse"):
                if adoption:
                    maintenance.adopt_backup(self.settings, source, identity, base)
                else:
                    maintenance.backup(self.settings, base)
        self.assertEqual(list(flagged.iterdir()), [])
        if adoption:
            self.assertEqual(source.read_bytes(), before)
        self.assertTrue(self.store.path.exists())

    def test_backup_refuses_instance_reparse_before_writing(self):
        self.reparse_probe(adoption=False, missing_root=False)

    def test_backup_and_adoption_refuse_to_create_files_inside_the_runtime_store(self):
        instance = maintenance.register(self.settings)["instance_id"]
        output = self.settings.data_dir / "nested-backups"
        with self.assertRaisesRegex(ValueError, "Backup must be outside the data directory"):
            maintenance.backup(self.settings, output)
        self.assertFalse(output.exists())

        original = maintenance.backup(self.settings, Path(self.temp.name) / "backups")
        source = Path(original["directory"]) / maintenance.DB
        with self.assertRaisesRegex(ValueError, "Backup must be outside the data directory"):
            maintenance.adopt_backup(self.settings, source, instance, output)
        self.assertFalse(output.exists())

    def test_adoption_refuses_instance_reparse_before_writing(self):
        self.reparse_probe(adoption=True, missing_root=False)

    def test_new_backup_root_is_checked_before_creation(self):
        for adoption in (False, True):
            with self.subTest(adoption=adoption):
                self.reparse_probe(adoption=adoption, missing_root=True)

    def test_malformed_guard_metadata_is_preserved_without_pid_probe(self):
        identity = maintenance.register(self.settings)["instance_id"]
        lock = self.settings.data_dir / maintenance.LOCK
        valid = {"pid": 123, "created_at": 1000.0, "nonce": "a" * 32}
        malformed = [
            None,
            {**valid, "created_at": "yesterday"},
            {**valid, "created_at": True},
            {**valid, "created_at": float("nan")},
            {**valid, "created_at": float("inf")},
            {**valid, "created_at": -1},
            {**valid, "nonce": None},
            {**valid, "nonce": ""},
            {**valid, "nonce": "g" * 32},
        ]
        for value in malformed:
            with self.subTest(value=value):
                raw = json.dumps(value).encode()
                lock.write_bytes(raw)
                with patch.object(maintenance, "_pid_alive", return_value=False) as alive:
                    with self.assertRaisesRegex(ValueError, "Malformed"):
                        maintenance.recover_lock(self.settings, identity)
                    alive.assert_not_called()
                self.assertEqual(lock.read_bytes(), raw)
        lock.unlink()
