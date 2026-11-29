"""The convenience bootstrap is isolated from ordinary authenticated stores."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from airlock.__main__ import failure_message, wait_for_api
from airlock.api import create_app
from airlock.browser_demo import demo_environment, demo_socket, launch
from airlock.config import load_settings
from airlock.storage_paths import canonical_temporary_directory
from airlock.store import schema_snapshot
from tests import test_phase2 as prior


class BrowserDemoTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows 8.3 alias regression")
    def test_short_name_temp_parent_starts_and_cleans_demo(self):
        import ctypes

        with tempfile.TemporaryDirectory(prefix="airlock-long-temp-parent-") as parent:
            buffer = ctypes.create_unicode_buffer(32768)
            result = ctypes.windll.kernel32.GetShortPathNameW(parent, buffer, len(buffer))
            self.assertTrue(result)
            alias = Path(buffer.value)
            canonical = Path(parent).resolve()
            if alias == canonical:
                self.skipTest("This filesystem has no distinct short alias")
            with patch("tempfile.tempdir", str(alias)):
                with demo_environment(8001) as env:
                    settings = load_settings(env=env)
                    self.assertEqual(settings.data_dir, settings.data_dir.resolve())
                    app = create_app(settings, demo_port=8001)
                    with TestClient(app, base_url="http://127.0.0.1:8001") as client:
                        self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(list(canonical.iterdir()), [])

    def test_temp_canonicalization_still_refuses_reparse_paths(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            actual = Path.lstat

            def reparse(path, *args, **kwargs):
                info = actual(path, *args, **kwargs)
                return (
                    SimpleNamespace(st_file_attributes=1024, st_mode=info.st_mode)
                    if path == target
                    else info
                )

            with patch.object(Path, "lstat", reparse):
                with self.assertRaisesRegex(ValueError, "reparse"):
                    canonical_temporary_directory(target)

    def test_known_setup_diagnostic_is_visible_but_arbitrary_error_text_is_not(self):
        with patch(
            "airlock.browser_demo._launch",
            side_effect=ValueError("Data directory must be canonical"),
        ):
            with self.assertRaises(ValueError) as caught:
                launch(8001, open_browser=False)
        self.assertIn("Data directory must be canonical", failure_message(caught.exception))
        with patch("airlock.browser_demo._launch", side_effect=ValueError("secret-do-not-print")):
            with self.assertRaises(ValueError) as caught:
                launch(8001, open_browser=False)
        self.assertNotIn("secret-do-not-print", failure_message(caught.exception))

    def test_child_failure_names_role_and_exit_code_without_credential_dump(self):
        settings = load_settings(
            env={"AIRLOCK_AUTHOR_TOKEN": "a" * 32, "AIRLOCK_OPERATOR_TOKEN": "b" * 32}
        )
        api = Mock(airlock_role="api")
        api.poll.return_value = None
        worker = Mock(airlock_role="worker")
        worker.poll.return_value = 7
        with self.assertRaises(RuntimeError) as caught:
            wait_for_api(Mock(), [api, worker], settings)
        message = failure_message(caught.exception)
        self.assertIn("worker exited during startup (exit code 7)", message)
        self.assertNotIn("a" * 32, message)
        self.assertNotIn("b" * 32, message)

    def test_busy_port_falls_back_without_touching_existing_listener(self):
        with demo_socket(0) as first:
            occupied = first.getsockname()[1]
            with demo_socket(occupied) as second:
                self.assertNotEqual(second.getsockname()[1], occupied)
                self.assertEqual(first.getsockname()[1], occupied)

    def test_schema_version_and_table_presence_share_one_read_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "race.sqlite3"
            writer = sqlite3.connect(path, isolation_level=None)
            self.addCleanup(writer.close)
            writer.execute("PRAGMA journal_mode=WAL")
            reader = sqlite3.connect(path, isolation_level=None)
            self.addCleanup(reader.close)
            # Reproduce the old mixed observation deterministically.
            self.assertEqual(reader.execute("PRAGMA user_version").fetchone()[0], 0)
            writer.executescript("BEGIN;CREATE TABLE example(value);PRAGMA user_version=3;COMMIT")
            self.assertIsNotNone(
                reader.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone()
            )
            writer.executescript("DROP TABLE example;PRAGMA user_version=0")

            class Interleaved:
                def execute(self, sql):
                    cursor = reader.execute(sql)
                    if sql == "PRAGMA user_version":
                        writer.executescript(
                            "BEGIN;CREATE TABLE example(value);PRAGMA user_version=3;COMMIT"
                        )
                    return cursor

                def rollback(self):
                    reader.rollback()

            self.assertEqual(schema_snapshot(Interleaved()), (0, False))
            self.assertEqual(schema_snapshot(reader), (3, True))
            reader.close()
            writer.close()

    def test_normal_server_never_exposes_demo_sessions_or_home(self):
        prior.Phase2Tests.setUp(self)
        with patch.dict(os.environ):
            os.environ.pop("AIRLOCK_UI_DEMO_PORT", None)
            with TestClient(create_app(self.settings)) as client:
                for path in (
                    "/",
                    "/demo.js",
                    "/demo/fixture",
                    "/demo/session/author",
                    "/demo/session/reviewer",
                ):
                    self.assertEqual(client.get(path).status_code, 404)

    def test_accidental_demo_flag_on_normal_store_refuses_startup(self):
        prior.Phase2Tests.setUp(self)
        with patch.dict(os.environ, {"AIRLOCK_UI_DEMO_PORT": "8001"}):
            with self.assertRaisesRegex(ValueError, "ephemeral"):
                create_app(self.settings)

    def test_demo_bootstrap_origin_role_and_fixture_restrictions(self):
        with demo_environment(8001) as env, patch.dict(os.environ, env):
            settings = load_settings(env=env)
            with TestClient(create_app(settings), base_url="http://127.0.0.1:8001") as client:
                self.assertEqual(client.get("/").status_code, 200)
                self.assertEqual(client.get("/demo/session/author").status_code, 403)
                headers = {"X-Airlock-Demo": "1", "Sec-Fetch-Site": "same-origin"}
                for extra in (
                    {"Origin": "https://foreign.invalid"},
                    {"Sec-Fetch-Site": "cross-site"},
                    {"Host": "foreign.invalid:8001"},
                ):
                    self.assertEqual(
                        client.get(
                            "/demo/session/author", headers={**headers, **extra}
                        ).status_code,
                        403,
                    )
                self.assertEqual(
                    client.get("/demo/session/administrator", headers=headers).status_code, 404
                )
                self.assertEqual(
                    client.options(
                        "/demo/session/author",
                        headers={
                            "Origin": "https://foreign.invalid",
                            "Access-Control-Request-Headers": "X-Airlock-Demo",
                        },
                    ).headers.get("access-control-allow-origin"),
                    None,
                )
                a = client.get("/demo/session/author", headers=headers)
                r = client.get("/demo/session/reviewer", headers=headers)
                o = client.get("/demo/session/operator", headers=headers)
                self.assertEqual(o.status_code, 200)
                self.assertEqual(o.headers["cache-control"], "no-store")
                operator = o.json()["token"]
                self.assertEqual(settings.actor(operator).role, "operator")
                self.assertNotIn(operator, (a.json()["token"], r.json()["token"]))
                self.assertEqual(client.get("/demo/session/operator").status_code, 403)
                self.assertEqual(
                    client.get(
                        "/demo/session/operator",
                        headers={**headers, "Origin": "https://foreign.invalid"},
                    ).status_code,
                    403,
                )
                self.assertEqual(a.headers["cache-control"], "no-store")
                author, reviewer = a.json()["token"], r.json()["token"]
                self.assertNotEqual(author, reviewer)
                self.assertEqual(settings.actor(author).role, "author")
                self.assertEqual(settings.actor(reviewer).role, "reviewer")
                for path in (
                    "/",
                    "/demo.js",
                    "/review?demo=1",
                    "/review.js",
                    "/operator?demo=1",
                    "/operator.js",
                ):
                    body = client.get(path).text
                    self.assertNotIn(author, body)
                    self.assertNotIn(reviewer, body)
                    self.assertNotIn(operator, body)
                fixture = client.get("/demo/fixture").content
                self.assertIn(fixture, settings.approved_fixtures.values())
                self.assertEqual(
                    client.post("/v1/submissions", files={"file": ("x", fixture)}).status_code, 401
                )
                self.assertEqual(
                    client.post(
                        "/v1/submissions",
                        headers={
                            "Authorization": "Bearer " + reviewer,
                            "Idempotency-Key": "wrong-role",
                        },
                        files={"file": ("x", fixture)},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        "/v1/submissions",
                        headers={"Authorization": "Bearer " + author, "Idempotency-Key": "unknown"},
                        files={"file": ("x", b"not admitted")},
                    ).status_code,
                    422,
                )
            directory = settings.data_dir.parent
        self.assertFalse(directory.exists())
