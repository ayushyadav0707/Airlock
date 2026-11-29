"""Live revocation preserves identity, fails closed and does not rewrite stores."""

import contextlib
import hashlib
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from airlock.api import create_app
from airlock.config import load_settings
from airlock.credentials import (
    MAX_BYTES,
    CredentialError,
    credential_allowed,
    initialize,
    read_registry,
    revoke,
)
from scripts.manage_credentials import main

AUTHOR = "a" * 40
OPERATOR = "o" * 40


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.path = self.root / "revocations.json"
        self.env = {
            "AIRLOCK_AUTHOR_TOKEN": AUTHOR,
            "AIRLOCK_OPERATOR_TOKEN": OPERATOR,
            "AIRLOCK_DATA_DIR": str(self.root / "data"),
        }

    def settings(self):
        return load_settings(env={**self.env, "AIRLOCK_REVOCATIONS_FILE": str(self.path)})

    def test_absent_opt_in_preserves_existing_authentication_without_registry_read(self):
        settings = load_settings(env=self.env)
        with patch(
            "airlock.credentials.read_registry", side_effect=AssertionError("Unexpected read")
        ):
            self.assertEqual(settings.actor(AUTHOR).id, "author")
        self.assertIsNone(settings.revocations_file)

    def test_hot_reload_revoke_only_matching_credential_and_rotation_keeps_owner(self):
        settings = self.settings()
        self.assertIsNone(settings.actor(AUTHOR))  # Explicit missing registry fails closed.
        initialize(self.path)
        self.assertEqual(settings.actor(AUTHOR).id, "author")
        self.assertEqual(revoke(self.path, AUTHOR)["status"], "REVOKED")
        self.assertIsNone(settings.actor(AUTHOR))
        self.assertEqual(settings.actor(OPERATOR).id, "operator")
        self.assertEqual(revoke(self.path, AUTHOR)["status"], "ALREADY_REVOKED")
        rotated = load_settings(
            env={
                **self.env,
                "AIRLOCK_AUTHOR_TOKEN": "n" * 40,
                "AIRLOCK_REVOCATIONS_FILE": str(self.path),
            }
        )
        self.assertEqual(rotated.actor("n" * 40).id, "author")
        self.assertIsNone(rotated.actor(AUTHOR))
        raw = self.path.read_text()
        self.assertNotIn(AUTHOR, raw)
        self.assertNotIn(OPERATOR, raw)
        self.assertEqual(read_registry(self.path), {hashlib.sha256(AUTHOR.encode()).hexdigest()})

    def test_http_auth_revokes_on_next_request_without_store_rewrite(self):
        initialize(self.path)
        settings = self.settings()
        with TestClient(create_app(settings)) as client:
            headers = {"Authorization": "Bearer " + AUTHOR}
            self.assertEqual(
                client.get("/v1/submissions/missing", headers=headers).status_code, 404
            )
            before = {p.name: p.read_bytes() for p in settings.data_dir.iterdir() if p.is_file()}
            revoke(self.path, AUTHOR)
            self.assertEqual(
                client.get("/v1/submissions/missing", headers=headers).status_code, 401
            )
            self.assertEqual(
                client.get(
                    "/v1/submissions/missing", headers={"Authorization": "Bearer " + OPERATOR}
                ).status_code,
                404,
            )
            after = {p.name: p.read_bytes() for p in settings.data_dir.iterdir() if p.is_file()}
            self.assertEqual(before, after)

    def test_malformed_missing_and_oversized_registry_denies_without_mutating(self):
        settings = self.settings()
        invalid = [
            b"not json",
            b"\xff",
            b'{"schema_version":1,"schema_version":1,"revoked_sha256":[]}',
            b'{"schema_version":true,"revoked_sha256":[]}',
            b'{"schema_version":1,"revoked_sha256":[],"extra":true}',
            b'{"schema_version":1,"revoked_sha256":[12]}',
            b'{"schema_version":1,"revoked_sha256":["invalid"]}',
            json.dumps({"schema_version": 1, "revoked_sha256": ["a" * 64] * 2}).encode(),
            b" " * (MAX_BYTES + 1),
        ]
        for raw in invalid:
            with self.subTest(raw=raw[:50]):
                self.path.write_bytes(raw)
                if os.name == "posix":
                    self.path.chmod(0o600)
                self.assertIsNone(settings.actor(AUTHOR))
                self.assertIsNone(settings.actor(OPERATOR))
                self.assertEqual(self.path.read_bytes(), raw)
        self.path.unlink()
        self.assertIsNone(settings.actor(AUTHOR))

    def test_registry_unavailable_and_unicode_token_fail_closed(self):
        initialize(self.path)
        with patch("airlock.credentials.os.open", side_effect=PermissionError("private path")):
            self.assertFalse(credential_allowed(self.path, AUTHOR))
        self.assertFalse(credential_allowed(self.path, "\u2603"))
        self.assertIsNone(self.settings().actor("\u2603"))

    def test_initialization_never_overwrites_and_lock_preserves_concurrent_writer(self):
        initialize(self.path)
        before = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            initialize(self.path)
        lock = self.path.with_name(self.path.name + ".lock")
        lock.write_bytes(b"other writer")
        with self.assertRaises(FileExistsError):
            revoke(self.path, AUTHOR)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(lock.read_bytes(), b"other writer")

    def test_failed_atomic_replace_preserves_registry_and_removes_own_temporary_files(self):
        initialize(self.path)
        before = self.path.read_bytes()
        with patch("airlock.credentials.os.replace", side_effect=PermissionError("private")):
            with self.assertRaises(PermissionError):
                revoke(self.path, AUTHOR)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_cli_reads_only_named_environment_and_never_echoes_secret_or_digest(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["init", "--file", str(self.path)]), 0)
            with patch.dict(os.environ, {"AIRLOCK_AUTHOR_TOKEN": AUTHOR}):
                self.assertEqual(
                    main(
                        ["revoke", "--file", str(self.path), "--token-env", "AIRLOCK_AUTHOR_TOKEN"]
                    ),
                    0,
                )
            self.assertEqual(
                main(["revoke", "--file", str(self.path), "--token-env", "UNRELATED_TOKEN"]), 1
            )
            self.assertEqual(main(["init", "--file", str(self.path)]), 1)
        text = output.getvalue()
        for private in (AUTHOR, str(self.path), hashlib.sha256(AUTHOR.encode()).hexdigest()):
            self.assertNotIn(private, text)
        self.assertIn('"status": "REVOKED"', text)
        self.assertIn('"status": "REFUSED"', text)

    def test_invalid_cli_arguments_never_echo_accidentally_pasted_secret(self):
        output = io.StringIO()
        with contextlib.redirect_stderr(output), self.assertRaises(SystemExit) as error:
            main(["revoke", "--file", str(self.path), "--token", AUTHOR])
        self.assertEqual(error.exception.code, 2)
        self.assertNotIn(AUTHOR, output.getvalue())
        self.assertNotIn(str(self.path), output.getvalue())

    @unittest.skipUnless(os.name == "posix", "POSIX modes do not establish Windows ACL privacy")
    def test_posix_file_and_parent_must_be_owner_private(self):
        initialize(self.path)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.path.chmod(0o644)
        self.assertFalse(credential_allowed(self.path, AUTHOR))
        self.path.chmod(0o600)
        self.root.chmod(0o755)
        try:
            self.assertFalse(credential_allowed(self.path, AUTHOR))
        finally:
            self.root.chmod(0o700)

    def test_linked_registry_is_refused_without_modifying_target(self):
        target = self.root / "target.json"
        initialize(target)
        before = target.read_bytes()
        try:
            self.path.symlink_to(target)
        except OSError:
            self.skipTest("Creating a symlink requires unavailable platform privilege")
        self.assertFalse(credential_allowed(self.path, AUTHOR))
        with self.assertRaises(CredentialError):
            revoke(self.path, AUTHOR)
        self.assertEqual(target.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
