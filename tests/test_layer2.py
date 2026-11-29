"""Mock fixture post-publication decisions, explicit view counts and schema-5 recovery."""

import asyncio
import hashlib
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from airlock import maintenance
from airlock.config import Actor, load_settings
from airlock.domain import TRANSITIONS, Scenario, WorkflowError
from airlock.layer2 import Layer2
from airlock.schema import (
    EVIDENCE_SCHEMA,
    GUARDS,
    HISTORY_SCHEMA,
    backfill,
    execute_script,
    migrate,
    upgrade_appeals,
    validate_history,
)
from airlock.store import SCHEMA, Store
from airlock.worker import Worker


class Layer2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = load_settings(
            env={
                "AIRLOCK_DATA_DIR": str(Path(self.temp.name) / "data"),
                "AIRLOCK_AUTHOR_TOKEN": "a" * 32,
                "AIRLOCK_OPERATOR_TOKEN": "o" * 32,
            }
        )
        self.now = [1000.0]
        self.store = Store(self.settings, lambda: self.now[0])
        self.layer2 = Layer2(self.store)
        self.operator = Actor("operator", "operator")
        self.media = next(iter(self.settings.approved_fixtures.values()))
        self.serial = 0

    def submission(self, scenario=Scenario.APPROVE):
        self.serial += 1
        sid = self.store.submit("author", self.media, scenario, str(self.serial))
        asyncio.run(Worker(self.store).run_once())
        return sid

    def binding(self, sid):
        value = self.layer2.history(self.operator, sid)
        return {k: value[k] for k in ("published_decision_id", "revision")}

    def test_removal_preserves_original_approval_and_exact_recorded_exposure(self):
        sid = self.submission()
        binding = self.binding(sid)
        with self.store.connection() as c:
            before = [tuple(r) for r in c.execute("SELECT * FROM decision_history")]
        first = self.layer2.record_view(self.operator, sid, "view1", **binding)
        self.assertEqual(self.layer2.record_view(self.operator, sid, "view1", **binding), first)
        self.layer2.record_view(self.operator, sid, "view2", **binding)
        result = self.layer2.rescan(self.operator, sid, "reject", "rescan", **binding)
        self.assertEqual(result["exposure_before_removal"], 2)
        self.assertEqual(result["state"], "REMOVED")
        with self.assertRaises(WorkflowError):
            self.store.media(sid, public=True)
        self.assertEqual(
            self.store.get(sid, "author")["reason_codes"], ["POST_PUBLICATION_REMOVAL"]
        )
        with self.store.connection() as c:
            self.assertEqual(
                [tuple(r) for r in c.execute("SELECT * FROM decision_history")], before
            )
            row = c.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone()
            self.assertEqual(row["effective_decision_id"], binding["published_decision_id"])
            self.assertEqual(row["published_decision_id"], binding["published_decision_id"])
            secondary = c.execute(
                "SELECT * FROM layer2_decisions WHERE id=?", (result["decision_id"],)
            ).fetchone()
            audit = c.execute(
                "SELECT * FROM audit_log WHERE layer2_decision_id=?", (result["decision_id"],)
            ).fetchone()
            self.assertEqual(audit["decision_id"], binding["published_decision_id"])
            for field in ("policy_version", "model_version", "config_sha256"):
                self.assertEqual(audit[field], secondary[field])
            validate_history(c, self.settings)
        self.assertEqual(
            self.layer2.rescan(self.operator, sid, "reject", "rescan", **binding), result
        )
        with self.assertRaisesRegex(WorkflowError, "LAYER2_REQUIRES_PUBLISHED"):
            self.layer2.record_view(self.operator, sid, "later", **binding)
        with self.assertRaises(WorkflowError):
            self.store.publish(sid)

    def test_approved_rescan_retains_publication_and_stale_binding_refuses(self):
        sid = self.submission()
        binding = self.binding(sid)
        result = self.layer2.rescan(self.operator, sid, "approve", "check", **binding)
        self.assertEqual(result["state"], "PUBLISHED")
        self.assertIsNone(result["exposure_before_removal"])
        self.assertEqual(self.store.media(sid, public=True), self.media)
        with self.assertRaisesRegex(WorkflowError, "STALE_LAYER2_COMMAND"):
            self.layer2.record_view(self.operator, sid, "stale", **binding)
        with self.assertRaisesRegex(WorkflowError, "IDEMPOTENCY_CONFLICT"):
            self.layer2.rescan(self.operator, sid, "hold", "check", **binding)
        self.layer2.record_view(self.operator, sid, "fresh", **self.binding(sid))
        self.layer2.rescan(self.operator, sid, "reject", "remove", **self.binding(sid))
        history = self.layer2.history(self.operator, sid)["decisions"]
        self.assertEqual([r["sequence"] for r in history], [1, 2])
        self.assertEqual(history[1]["parent_id"], history[0]["id"])

    def test_every_nonapproval_mock_outcome_conservatively_removes(self):
        for scenario in ("hold", "reject", "error", "timeout", "escalate"):
            with self.subTest(scenario=scenario):
                sid = self.submission()
                result = self.layer2.rescan(
                    self.operator, sid, scenario, "scan", **self.binding(sid)
                )
                self.assertEqual(result["state"], "REMOVED")
                self.assertTrue(result["simulation"])
                self.assertEqual(result["recorded_demo_view_events"], 0)
                with self.assertRaises(WorkflowError):
                    self.store.media(sid, public=True)

    def test_nopublication_or_wrong_binding_cannot_create_views_or_rescans(self):
        for scenario in (Scenario.HOLD, Scenario.REJECT, Scenario.ERROR, Scenario.ESCALATE):
            sid = self.submission(scenario)
            with self.assertRaises(WorkflowError):
                self.layer2.rescan(
                    self.operator,
                    sid,
                    "approve",
                    "scan",
                    published_decision_id="a" * 32,
                    revision=1,
                )
        sid = self.submission()
        binding = self.binding(sid)
        for bad in (
            {**binding, "revision": True},
            {**binding, "published_decision_id": "bad"},
            {**binding, "revision": binding["revision"] + 1},
        ):
            with self.assertRaises(WorkflowError):
                self.layer2.record_view(self.operator, sid, "bad", **bad)
        self.assertFalse(self.layer2.history(self.operator, sid)["decisions"])

    def test_only_configured_operator_and_mock_mode_are_allowed(self):
        sid = self.submission()
        for actor in (
            Actor("author", "author"),
            Actor("unknown", "operator"),
            Actor("operator", "reviewer"),
        ):
            with self.assertRaisesRegex(WorkflowError, "OPERATOR_REQUIRED"):
                self.layer2.history(actor, sid)
        for settings in (
            replace(self.settings, detector=replace(self.settings.detector, enabled=True)),
        ):
            guarded = Layer2(self.store)
            guarded.settings = settings
            with self.assertRaisesRegex(WorkflowError, "MOCK_LAYER2_ONLY"):
                guarded.rescan(self.operator, sid, "reject", "forbidden", **self.binding(sid))
        self.assertEqual(self.store.get(sid)["state"], "PUBLISHED")
        binding = self.binding(sid)
        with self.store.connection() as c:
            c.execute("UPDATE submissions SET model_version='local-test-origin' WHERE id=?", (sid,))
        with self.assertRaisesRegex(WorkflowError, "MOCK_LAYER2_ONLY"):
            self.layer2.rescan(self.operator, sid, "reject", "local-origin", **binding)

    def test_changed_fixture_bytes_refuse_without_new_records(self):
        sid = self.submission()
        binding = self.binding(sid)
        with self.store.connection() as c:
            c.execute(
                "UPDATE submissions SET media=? WHERE id=?", (b"different harmless bytes", sid)
            )
        with self.assertRaisesRegex(WorkflowError, "MOCK_LAYER2_REQUIRES_ADMITTED_FIXTURE"):
            self.layer2.rescan(self.operator, sid, "reject", "corrupt", **binding)
        with self.store.connection() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM layer2_decisions").fetchone()[0], 0)

    def test_concurrent_identical_views_and_rescans_deduplicate(self):
        sid = self.submission()
        binding = self.binding(sid)
        with ThreadPoolExecutor(max_workers=4) as pool:
            views = list(
                pool.map(
                    lambda _: self.layer2.record_view(self.operator, sid, "view", **binding),
                    range(8),
                )
            )
        self.assertTrue(all(r == views[0] for r in views))
        with ThreadPoolExecutor(max_workers=4) as pool:
            scans = list(
                pool.map(
                    lambda _: self.layer2.rescan(self.operator, sid, "reject", "scan", **binding),
                    range(8),
                )
            )
        self.assertTrue(all(r == scans[0] for r in scans))
        self.assertEqual(scans[0]["exposure_before_removal"], 1)
        self.assertEqual(len(self.layer2.history(self.operator, sid)["decisions"]), 1)

    def test_command_namespace_and_failed_commit_roll_back_everything(self):
        sid = self.submission()
        binding = self.binding(sid)
        self.layer2.record_view(self.operator, sid, "shared", **binding)
        with self.assertRaisesRegex(WorkflowError, "IDEMPOTENCY_CONFLICT"):
            self.layer2.rescan(self.operator, sid, "reject", "shared", **binding)
        before = self.store.get(sid)
        with patch.object(self.layer2, "_save", side_effect=sqlite3.OperationalError("injected")):
            with self.assertRaises(sqlite3.OperationalError):
                self.layer2.rescan(self.operator, sid, "reject", "failure", **binding)
        self.assertEqual(self.store.get(sid), before)
        self.assertFalse(self.layer2.history(self.operator, sid)["decisions"])
        self.assertEqual(self.layer2.history(self.operator, sid)["recorded_demo_view_events"], 1)

    def test_view_audit_failure_rolls_back_view_and_command(self):
        sid = self.submission()
        with patch.object(self.layer2, "_event", side_effect=sqlite3.OperationalError("injected")):
            with self.assertRaises(sqlite3.OperationalError):
                self.layer2.record_view(self.operator, sid, "failure", **self.binding(sid))
        self.assertEqual(self.layer2.history(self.operator, sid)["recorded_demo_view_events"], 0)

    def test_all_secondary_records_are_append_only(self):
        sid = self.submission()
        binding = self.binding(sid)
        self.layer2.record_view(self.operator, sid, "view", **binding)
        self.layer2.rescan(self.operator, sid, "approve", "scan", **binding)
        with self.store.connection() as c:
            for table in ("view_events", "layer2_decisions", "layer2_commands"):
                for sql in (
                    f"DELETE FROM {table}",
                    f"UPDATE {table} SET actor='other'",
                    f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
                ):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                        c.execute(sql)
            validate_history(c, self.settings)

    def test_maintenance_backup_and_restart_preserve_removal(self):
        sid = self.submission()
        self.layer2.rescan(self.operator, sid, "timeout", "scan", **self.binding(sid))
        identity = maintenance.register(self.settings)["instance_id"]
        backup = maintenance.backup(self.settings, Path(self.temp.name) / "backups")
        self.assertEqual(
            maintenance.validate_backup(self.settings, Path(backup["directory"]), identity)[
                "backup_schema"
            ],
            5,
        )
        restarted = Store(self.settings, lambda: self.now[0])
        self.assertEqual(restarted.get(sid)["state"], "REMOVED")
        self.assertEqual(len(Layer2(restarted).history(self.operator, sid)["decisions"]), 1)

    def schema_four(self):
        directory = Path(self.temp.name) / "schema4"
        directory.mkdir()
        settings = replace(self.settings, data_dir=directory)
        path = directory / "airlock.sqlite3"
        with closing(sqlite3.connect(path)) as c:
            execute_script(c, SCHEMA)
            c.executemany(
                "INSERT INTO allowed_transitions VALUES(?,?)",
                [(a.value, b.value) for a, targets in TRANSITIONS.items() for b in targets],
            )
            c.execute(
                "INSERT INTO submissions VALUES('legacy','author','RECEIVED',?,?,'approve','key','fingerprint',?,?,?,1000,NULL)",
                (
                    self.media,
                    hashlib.sha256(self.media).hexdigest(),
                    settings.policy_version,
                    settings.model_version,
                    settings.config_sha256,
                ),
            )
            for state in ("QUARANTINED", "SCANNING", "APPROVED"):
                c.execute("UPDATE submissions SET state=?", (state,))
            c.execute("INSERT INTO decisions VALUES('legacy','APPROVED','MOCK_APPROVE',0.1,1000)")
            c.execute("UPDATE submissions SET state='PUBLISHED',published_at=1000")
            execute_script(c, HISTORY_SCHEMA)
            backfill(c, settings)
            c.execute("DROP TABLE decisions")
            execute_script(c, GUARDS)
            execute_script(c, EVIDENCE_SCHEMA)
            upgrade_appeals(c)
            c.execute("PRAGMA user_version=4")
            c.commit()
        return settings

    def test_genuine_schema4_migration_preserves_publication_and_backup(self):
        settings = self.schema_four()
        path = settings.data_dir / "airlock.sqlite3"
        with self.assertRaisesRegex(ValueError, "explicit offline migration"):
            Store(settings)
        with closing(sqlite3.connect(path)) as c:
            before = list(c.execute("SELECT * FROM decision_history"))
        backup = Path(self.temp.name) / "before5.sqlite3"
        self.assertEqual(migrate(settings, backup)["schema"], 5)
        with closing(sqlite3.connect(backup)) as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 4)
        upgraded = Store(settings, lambda: self.now[0])
        with upgraded.connection() as c:
            self.assertEqual(
                [tuple(r) for r in c.execute("SELECT * FROM decision_history")], before
            )
            self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())
        layer2 = Layer2(upgraded)
        binding = layer2.history(self.operator, "legacy")
        result = layer2.rescan(
            self.operator,
            "legacy",
            "reject",
            "scan",
            **{k: binding[k] for k in ("published_decision_id", "revision")},
        )
        self.assertEqual(result["state"], "REMOVED")

    def test_failed_schema5_upgrade_keeps_source4_and_original_backup(self):
        settings = self.schema_four()
        path = settings.data_dir / "airlock.sqlite3"
        with closing(sqlite3.connect(path)) as c:
            before = list(c.iterdump())
        from airlock import schema

        actual = schema.execute_script

        def broken(connection, script):
            if script is schema.LAYER2_SCHEMA:
                connection.execute("CREATE TABLE interrupted(value)")
                raise RuntimeError("injected")
            return actual(connection, script)

        backup = Path(self.temp.name) / "failed5.sqlite3"
        with patch.object(schema, "execute_script", broken), self.assertRaises(RuntimeError):
            migrate(settings, backup)
        with closing(sqlite3.connect(path)) as c:
            self.assertEqual(list(c.iterdump()), before)
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 4)
        self.assertTrue(backup.exists())
