"""Archive verifier rejects additions, omissions, ambiguity and redirection."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.review_packet import verify


class ReviewPacketTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / "snapshot").mkdir()
        self.payload = self.root / "snapshot/code.py"
        self.payload.write_bytes(b"print('safe')\n")
        self.entries = {
            "snapshot/code.py": {
                "bytes": self.payload.stat().st_size,
                "sha256": hashlib.sha256(self.payload.read_bytes()).hexdigest(),
            }
        }
        self.manifest()

    def manifest(self):
        (self.root / "REVIEW_MANIFEST.json").write_text(
            json.dumps({"files": self.entries}), encoding="utf8"
        )

    def test_pristine_and_cli_pass_without_executing_payload(self):
        self.assertEqual(verify(self.root), 1)
        result = subprocess.run(
            [sys.executable, "-m", "scripts.review_packet", str(self.root)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("safe\n", result.stdout)

    def test_extra_hidden_file_refused(self):
        (self.root / ".env").write_bytes(b"test only")
        with self.assertRaisesRegex(ValueError, "Unlisted file"):
            verify(self.root)

    def test_extra_empty_directory_refused(self):
        (self.root / "unexpected").mkdir()
        with self.assertRaisesRegex(ValueError, "Unlisted directory"):
            verify(self.root)

    def test_missing_file_refused(self):
        self.payload.unlink()
        with self.assertRaisesRegex(ValueError, "Missing manifest"):
            verify(self.root)

    def test_same_size_changed_bytes_refused(self):
        self.payload.write_bytes(b"print('evil')\n")
        with self.assertRaisesRegex(ValueError, "Hash mismatch"):
            verify(self.root)

    def test_duplicate_manifest_keys_refused(self):
        (self.root / "REVIEW_MANIFEST.json").write_text('{"files":{},"files":{}}', encoding="utf8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            verify(self.root)

    def test_unsafe_and_case_colliding_paths_refused(self):
        original = dict(self.entries)
        for name in (
            "../outside.py",
            "/absolute.py",
            "snapshot\\code.py",
            "snapshot/./code.py",
            "C:/code.py",
            "snapshot//code.py",
        ):
            self.entries = {name: next(iter(original.values()))}
            self.manifest()
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(self.root)
        self.entries = {**original, "snapshot/CODE.py": next(iter(original.values()))}
        self.manifest()
        with self.assertRaisesRegex(ValueError, "Case-colliding"):
            verify(self.root)

    def test_reparse_file_refused_before_read(self):
        real = Path.lstat

        def redirected(path):
            info = real(path)
            if path == self.payload:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=1024)
            return info

        with patch.object(Path, "lstat", redirected), self.assertRaisesRegex(ValueError, "reparse"):
            verify(self.root)

    def test_invalid_size_or_hash_refused(self):
        for entry in (
            {"bytes": True, "sha256": "a" * 64},
            {"bytes": -1, "sha256": "a" * 64},
            {"bytes": 1, "sha256": "invalid"},
        ):
            self.entries = {"snapshot/code.py": entry}
            self.manifest()
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                verify(self.root)
