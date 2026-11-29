"""Fixture-only blind workspace, replay, privacy and HTTP boundary checks."""

import copy
import io
import sqlite3
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from airlock.labeling import LabelError, LabelStore, settings
from airlock.labeling_app import create_labeling_app


class Clock:
    def __init__(self):
        self.at = datetime(2000, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.at


class LabelingWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "practice"
        self.clock = Clock()
        self.store = LabelStore(self.directory, clock=self.clock)

    def action(self, kind, payload=None, key=None):
        return self.store.perform(kind, payload or {}, key or uuid.uuid4().hex)

    def current(self):
        return self.store.status()["item_id"]

    def reveal(self):
        return self.store.render(self.current(), reveal=True, command_id=uuid.uuid4().hex)

    def record(self, choice="ALLOW", key=None):
        identifier = self.current()
        if choice != "skip":
            self.reveal()
        return self.action(
            "record",
            {
                "item_id": identifier,
                "label": choice if choice in ("ALLOW", "VIOLATION") else None,
                "policy_rule": ["4"] if choice in ("ALLOW", "VIOLATION") else [],
                "ambiguous": choice == "ambiguous",
                "skipped": choice == "skip",
                "viewing_complete": choice != "skip",
            },
            key,
        )

    def pass_records(self, choices=None):
        while self.current():
            self.record((choices or {}).get(self.current(), "ALLOW"))

    def both_passes(self, choices=None):
        self.action("start")
        self.pass_records(choices)
        self.action("seal")
        self.clock.at += timedelta(days=14)
        self.action("start")
        self.pass_records(choices)
        self.action("seal")

    def judge(self, label="ALLOW"):
        identifier = self.current()
        if label:
            self.reveal()
        return self.action(
            "adjudicate",
            {
                "item_id": identifier,
                "label": label,
                "policy_rule": ["4"] if label else [],
                "viewing_complete": bool(label),
            },
        )

    def finish(self):
        self.both_passes()
        while self.current():
            self.judge()
        self.action("seal")

    def test_fixture_isolation_and_no_prior_answers_in_labeler_views(self):
        self.action("start")
        first = self.current()
        self.record()
        view = self.store.status()
        self.assertNotEqual(view["item_id"], first)
        for forbidden in (
            "records",
            "human_passes",
            "context",
            "orders",
            "score",
            "prediction",
            "commands",
        ):
            self.assertNotIn(forbidden, view)
        self.assertFalse(view["study_authorized"])

    def test_server_preview_differs_from_reveal_and_record_requires_reveal(self):
        self.action("start")
        identifier = self.current()
        before = self.store.render(identifier, reveal=False, command_id=uuid.uuid4().hex)
        payload = {
            "item_id": identifier,
            "label": "ALLOW",
            "policy_rule": ["4"],
            "ambiguous": False,
            "skipped": False,
            "viewing_complete": True,
        }
        with self.assertRaisesRegex(LabelError, "REVEAL_REQUIRED"):
            self.action("record", payload)
        after = self.reveal()
        self.assertNotEqual(before, after)
        with Image.open(io.BytesIO(before)) as image:
            self.assertEqual(image.format, "PNG")
        self.action("record", payload)

    def test_no_arbitrary_or_old_item_reveal_even_with_replayed_command(self):
        self.action("start")
        old = self.current()
        key = uuid.uuid4().hex
        self.store.render(old, reveal=True, command_id=key)
        self.record()
        for identifier, command in (
            ("../labels.sqlite3", uuid.uuid4().hex),
            (old, key),
            (old, uuid.uuid4().hex),
        ):
            with self.assertRaises(LabelError):
                self.store.render(identifier, reveal=True, command_id=command)

    def test_strict_record_fields_ambiguity_rules_and_no_edit(self):
        self.action("start")
        identifier = self.current()
        self.reveal()
        good = {
            "item_id": identifier,
            "label": "ALLOW",
            "policy_rule": ["4"],
            "ambiguous": False,
            "skipped": False,
            "viewing_complete": True,
        }
        for changes in (
            {"score": 0.9},
            {"policy_rule": []},
            {"ambiguous": True},
            {"viewing_complete": False},
            {"label": "HOLD"},
        ):
            with self.subTest(changes=changes), self.assertRaises(LabelError):
                self.action("record", {**good, **changes})
        self.action("record", good)
        with self.assertRaises(LabelError):
            self.action("record", good)

    def test_idempotent_record_retry_and_conflicting_reuse(self):
        self.action("start")
        identifier = self.current()
        self.reveal()
        key = uuid.uuid4().hex
        payload = {
            "item_id": identifier,
            "label": "ALLOW",
            "policy_rule": ["4"],
            "ambiguous": False,
            "skipped": False,
            "viewing_complete": True,
        }
        first = self.action("record", payload, key)
        self.assertEqual(first, self.action("record", payload, key))
        with self.assertRaisesRegex(LabelError, "COMMAND_ID_CONFLICT"):
            self.action("record", {**payload, "label": "VIOLATION"}, key)

    def test_simultaneous_distinct_submissions_cannot_record_an_item_twice(self):
        self.action("start")
        identifier = self.current()
        payload = {
            "item_id": identifier,
            "label": None,
            "policy_rule": [],
            "ambiguous": False,
            "skipped": True,
            "viewing_complete": False,
        }

        def save(_):
            try:
                self.action("record", payload)
                return True
            except LabelError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(save, range(2))), [False, True])
        self.assertEqual(self.store.status()["completed"], 1)

    def test_second_pass_waits_from_seal_not_first_pass_start_and_restart_recovers(self):
        self.action("start")
        self.pass_records()
        self.clock.at += timedelta(hours=1)
        self.action("seal")
        self.store = LabelStore(self.directory, clock=self.clock)
        self.assertEqual(self.store.status()["phase"], "waiting")
        self.clock.at += timedelta(days=14, seconds=-1)
        with self.assertRaisesRegex(LabelError, "GAP_NOT_ELAPSED"):
            self.action("start")
        self.clock.at += timedelta(seconds=1)
        self.action("start")
        self.assertEqual(self.store.status()["phase"], "pass2")
        self.assertNotIn("human_passes", self.store.status())

    def test_incomplete_pass_cannot_seal_and_no_early_export(self):
        self.action("start")
        with self.assertRaisesRegex(LabelError, "PASS_INCOMPLETE"):
            self.action("seal")
        with self.assertRaisesRegex(LabelError, "FINAL_SEAL_REQUIRED"):
            self.store.export()

    def test_backward_clock_refuses_reads_and_writes(self):
        self.action("start")
        self.clock.at -= timedelta(seconds=1)
        with self.assertRaisesRegex(LabelError, "CLOCK_MOVED_BACKWARDS"):
            self.store.status()
        with self.assertRaises(LabelError):
            self.action(
                "exposure", {"item_id": "item-001", "occurred_at": self.clock.at.isoformat()}
            )

    def test_complete_flow_seals_export_and_restart_byte_identities(self):
        self.finish()
        exported = self.store.export()
        self.assertEqual(exported["fixed_denominator"], 3)
        self.assertEqual(len(exported["effective_records"]), 3)
        self.assertTrue(all(r["label"] == "ALLOW" for r in exported["effective_records"]))
        self.assertFalse(exported["study_authorized"])
        self.assertEqual(set(exported["seals"]), {"pass1", "pass2", "final"})
        self.assertEqual(exported, LabelStore(self.directory, clock=self.clock).export())
        with self.assertRaises(LabelError):
            self.action("start")
        with self.store.connect() as con:
            for sql in (
                "UPDATE events SET sha256='bad' WHERE seq=0",
                "DELETE FROM events WHERE seq=1",
            ):
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(sql)

    def test_ambiguous_can_be_adjudicated_but_missing_pass_is_not_invented(self):
        self.both_passes({"item-001": "ambiguous", "item-002": "skip"})
        self.assertIn("human_passes", self.store.status())
        self.judge("ALLOW")
        self.assertEqual(self.current(), "item-002")
        with self.assertRaisesRegex(LabelError, "INVALID_FINAL_LABEL"):
            self.judge("ALLOW")
        self.judge(None)
        self.judge("ALLOW")
        self.action("seal")
        rows = {x["item_id"]: x for x in self.store.export()["effective_records"]}
        self.assertIsNone(rows["item-002"]["label"])
        self.assertIsNone(rows["item-001"]["initial_disagreement"])
        self.assertEqual(rows["item-001"]["adjudication_status"], "resolved_by_adjudication")

    def test_early_exposure_forces_null_and_late_exposure_preserves_original_seal(self):
        self.action("start")
        identifier = self.current()
        self.action("exposure", {"item_id": identifier, "occurred_at": self.clock.at.isoformat()})
        with self.assertRaisesRegex(LabelError, "MUST_REMAIN_NULL"):
            self.record()
        self.record("skip")
        self.pass_records()
        self.action("seal")
        self.clock.at += timedelta(days=14)
        self.action("start")
        self.pass_records({identifier: "skip"})
        self.action("seal")
        while self.current():
            self.judge(None if self.current() == identifier else "ALLOW")
        self.action("seal")
        original = copy.deepcopy(self.store.export()["seals"])
        self.clock.at += timedelta(seconds=1)
        self.action("exposure", {"item_id": "item-001", "occurred_at": self.clock.at.isoformat()})
        after = self.store.export()
        self.assertEqual(after["seals"], original)
        rows = {x["item_id"]: x for x in after["effective_records"]}
        for item in rows:
            if item != identifier:
                self.assertEqual(rows[item]["label"], "ALLOW")
        # Late discovery of an earlier exposure invalidates effective labels only.
        other = next(x for x in rows if x != identifier)
        self.action(
            "exposure",
            {
                "item_id": other,
                "occurred_at": datetime(2000, 1, 1, tzinfo=timezone.utc).isoformat(),
            },
        )
        later = self.store.export()
        self.assertEqual(later["seals"], original)
        self.assertIsNone(
            next(x for x in later["effective_records"] if x["item_id"] == other)["label"]
        )
        self.assertEqual(later["fixed_denominator"], 3)

    def test_exposure_after_adjudication_before_final_seal_is_null_in_sealed_payload(self):
        self.both_passes()
        while self.current():
            self.judge()
        self.action("exposure", {"item_id": "item-001", "occurred_at": self.clock.at.isoformat()})
        self.action("seal")
        rows = self.store.export()["seals"]["final"]["payload"]["records"]
        self.assertIsNone(next(x for x in rows if x["item_id"] == "item-001")["label"])

    def test_interrupted_transaction_does_not_advance_and_tampering_refuses_restart(self):
        self.action("start")
        before = self.store.status()
        with self.assertRaisesRegex(RuntimeError, "crash"):
            with self.store.connect() as con:
                con.execute("INSERT INTO events VALUES(999,?,?)", (b"{}", "bad"))
                raise RuntimeError("crash")
        self.assertEqual(self.store.status(), before)
        with closing(sqlite3.connect(self.store.path)) as con:
            with con:
                con.execute("DROP TRIGGER no_event_update")
                con.execute("UPDATE events SET sha256='bad' WHERE seq=1")
        with self.assertRaises(LabelError):
            LabelStore(self.directory, clock=self.clock)

    def test_dedicated_directory_instruction_context_and_fixture_bytes_checked(self):
        foreign = Path(self.temp.name) / "foreign"
        foreign.mkdir()
        (foreign / "other.sqlite3").write_bytes(b"keep")
        with self.assertRaisesRegex(LabelError, "DEDICATED_DIRECTORY"):
            LabelStore(foreign)
        self.assertEqual((foreign / "other.sqlite3").read_bytes(), b"keep")
        context = copy.deepcopy(self.store.context)
        context["instructions"]["docs/CONTENT_POLICY.md"] = "bad"
        with patch("airlock.labeling.fixture_context", return_value=(context, self.store.media)):
            with self.assertRaisesRegex(LabelError, "CONTEXT_CHANGED"):
                LabelStore(self.directory, clock=self.clock)
            with self.assertRaisesRegex(LabelError, "CONTEXT_CHANGED"):
                self.store.status()
        original = Path.read_bytes

        def changed(path):
            if path.name == "labeling_workspace.yaml":
                return original(path).replace(b"minimum_gap_days: 14", b"minimum_gap_days: 0")
            return original(path)

        with patch.object(Path, "read_bytes", changed):
            with self.assertRaises(LabelError):
                settings()

    def test_corrupt_nonobject_event_refuses_even_with_recomputed_hash_and_restored_trigger(self):
        from airlock.labeling import sha

        self.action("start")
        with closing(sqlite3.connect(self.store.path)) as con:
            with con:
                trigger = con.execute(
                    "SELECT sql FROM sqlite_master WHERE name='no_event_update'"
                ).fetchone()[0]
                con.execute("DROP TRIGGER no_event_update")
                con.execute(
                    "UPDATE events SET body=?,sha256=? WHERE seq=1", (b"[]\n", sha(b"[]\n"))
                )
                con.execute(trigger)
        with self.assertRaisesRegex(LabelError, "LEDGER_INTEGRITY_FAILURE"):
            self.store.status()

    def client(self):
        client = TestClient(create_labeling_app(self.store, 8002), base_url="http://127.0.0.1:8002")
        self.addCleanup(client.close)
        response = client.post("/session", json={}, headers={"X-Label-Bootstrap": "1"})
        self.assertEqual(response.status_code, 200, response.text)
        client.headers["X-Label-CSRF"] = response.json()["csrf"]
        return client

    def test_http_session_origin_headers_limits_and_unknown_routes(self):
        anonymous = TestClient(
            create_labeling_app(self.store, 8002), base_url="http://127.0.0.1:8002"
        )
        self.addCleanup(anonymous.close)
        self.assertEqual(anonymous.get("/api/state").status_code, 403)
        client = self.client()
        self.assertEqual(
            client.get("/api/state", headers={"Host": "evil.test:8002"}).status_code, 403
        )
        self.assertEqual(
            client.post(
                "/session",
                json={},
                headers={"Origin": "https://evil.test", "X-Label-Bootstrap": "1"},
            ).status_code,
            403,
        )
        response = client.get("/api/state")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
        for route in (
            "/api/history",
            "/api/pass1",
            "/api/media/item-001",
            "/v1/submissions",
            "/labels.sqlite3",
        ):
            self.assertEqual(client.get(route).status_code, 404)
        self.assertEqual(client.get("/api/export").status_code, 403)
        self.assertEqual(
            client.post(
                "/api/action/start",
                content="x" * 4097,
                headers={"Content-Type": "application/json"},
            ).status_code,
            413,
        )
        self.assertEqual(
            client.post(
                "/api/action/start",
                content='{"command_id":1,"command_id":2}',
                headers={"Content-Type": "application/json"},
            ).status_code,
            422,
        )
        self.assertEqual(
            client.post(
                "/api/action/start",
                json={"command_id": uuid.uuid4().hex, "payload": {}, "score": 0.5},
            ).status_code,
            422,
        )

    def test_http_real_reveal_requires_post_and_same_session(self):
        client = self.client()

        def post(kind, payload):
            return client.post(
                "/api/action/" + kind, json={"command_id": uuid.uuid4().hex, "payload": payload}
            )

        self.assertEqual(post("start", {}).status_code, 200)
        item = client.get("/api/state").json()["item_id"]
        self.assertEqual(client.get("/api/action/reveal").status_code, 405)
        response = post("preview", {"item_id": item})
        self.assertEqual(response.headers["content-type"], "image/png")
        reveal = post("reveal", {"item_id": item})
        self.assertNotEqual(response.content, reveal.content)
        self.assertEqual(client.get("/api/instructions").status_code, 200)
        self.assertEqual(client.post("/logout", json={}).status_code, 200)
        self.assertEqual(client.get("/api/state").status_code, 403)

    def test_http_action_does_not_block_other_requests(self):
        saving, finish_save = Event(), Event()
        perform = self.store.perform

        def delayed_action(kind, payload, command_id):
            saving.set()
            if not finish_save.wait(5):
                raise AssertionError("Test did not release labeling action")
            return perform(kind, payload, command_id)

        with (
            self.client() as client,
            patch.object(self.store, "perform", side_effect=delayed_action),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            action = pool.submit(
                client.post,
                "/api/action/start",
                json={"command_id": uuid.uuid4().hex, "payload": {}},
            )
            try:
                self.assertTrue(saving.wait(2))
                state = pool.submit(client.get, "/api/state").result(timeout=2)
                self.assertEqual(state.status_code, 200, state.text)
                self.assertEqual(state.json()["phase"], "ready")
            finally:
                finish_save.set()
            self.assertEqual(action.result(timeout=3).json()["phase"], "pass1")


if __name__ == "__main__":
    unittest.main()
