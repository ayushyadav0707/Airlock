"""Opt-in live revocation for the existing environment bearer credentials.

The registry holds SHA256 digests only. It does not create identities, roles or
sessions. A configured unavailable/invalid registry denies authentication. OS
owner custody is trusted; path checks are not race-proof filesystem isolation.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
from pathlib import Path

MAX_BYTES = 262144
MAX_ENTRIES = 4096
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class CredentialError(ValueError):
    """Fixed, credential/path-free error for an operational refusal."""


def _safe_parent(path: Path) -> Path:
    absolute = path.absolute()
    if absolute.resolve() != absolute or absolute.parent == absolute:
        raise CredentialError("UNSAFE_REVOCATION_PATH")
    for candidate in absolute.parents:
        info = candidate.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
        ):
            raise CredentialError("UNSAFE_REVOCATION_PATH")
    parent = absolute.parent.stat()
    if os.name == "posix" and (parent.st_uid != os.getuid() or parent.st_mode & 0o077):
        raise CredentialError("REVOCATION_PARENT_NOT_PRIVATE")
    return absolute


def _regular(path: Path) -> os.stat_result:
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
    ):
        raise CredentialError("UNSAFE_REVOCATION_FILE")
    if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise CredentialError("REVOCATION_FILE_NOT_PRIVATE")
    return info


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise CredentialError("INVALID_REVOCATION_REGISTRY")
        result[key] = value
    return result


def read_registry(path: Path) -> frozenset[str]:
    """Read a bounded private ordinary file without mutating it or any store."""
    absolute = _safe_parent(path)
    before = _regular(absolute)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(absolute, flags)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise CredentialError("REVOCATION_FILE_CHANGED")
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise CredentialError("REVOCATION_REGISTRY_TOO_LARGE")
    value = json.loads(raw, object_pairs_hook=_unique)
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "revoked_sha256"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or not isinstance(value["revoked_sha256"], list)
        or len(value["revoked_sha256"]) > MAX_ENTRIES
    ):
        raise CredentialError("INVALID_REVOCATION_REGISTRY")
    digests = value["revoked_sha256"]
    if not all(isinstance(item, str) and DIGEST.fullmatch(item) for item in digests):
        raise CredentialError("INVALID_REVOCATION_REGISTRY")
    if len(set(digests)) != len(digests):
        raise CredentialError("INVALID_REVOCATION_REGISTRY")
    return frozenset(digests)


def credential_allowed(path: Path, token: str) -> bool:
    """Authentication fails closed; registry errors never expose their content."""
    try:
        return hashlib.sha256(token.encode("ascii")).hexdigest() not in read_registry(path)
    except (OSError, ValueError, UnicodeError, RecursionError):
        return False


def _encoded(digests: set[str] | frozenset[str]) -> bytes:
    raw = (
        json.dumps({"schema_version": 1, "revoked_sha256": sorted(digests)}, indent=2) + "\n"
    ).encode()
    if len(digests) > MAX_ENTRIES or len(raw) > MAX_BYTES:
        raise CredentialError("REVOCATION_REGISTRY_FULL")
    return raw


def initialize(path: Path) -> dict:
    """Create an empty denylist exclusively in an existing private directory."""
    absolute = _safe_parent(path)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(absolute, flags, 0o600), "wb") as stream:
        stream.write(_encoded(set()))
        stream.flush()
        os.fsync(stream.fileno())
    return {"status": "INITIALIZED", "revoked_count": 0}


def revoke(path: Path, token: str) -> dict:
    """Atomically add a digest, serializing cooperating writers with a lock.

    A crash-left sibling .lock is preserved for manual diagnosis. Never delete
    another writer's lock or overwrite an invalid/unrelated registry.
    """
    if len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        raise CredentialError("INVALID_CREDENTIAL_ENVIRONMENT")
    absolute = _safe_parent(path)
    lock = absolute.with_name(absolute.name + ".lock")
    nonce = secrets.token_hex(16).encode()
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(lock, flags, 0o600), "wb") as stream:
        stream.write(nonce)
    temporary: Path | None = None
    try:
        original = read_registry(absolute)
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        updated = original | {digest}
        if updated == original:
            return {"status": "ALREADY_REVOKED", "revoked_count": len(original)}
        raw = _encoded(updated)
        descriptor, name = tempfile.mkstemp(prefix=".airlock-revocations-", dir=absolute.parent)
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        _safe_parent(absolute)
        if read_registry(absolute) != original:
            raise CredentialError("REVOCATION_FILE_CHANGED")
        os.replace(temporary, absolute)
        temporary = None
        if os.name == "posix":
            descriptor = os.open(absolute.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        return {"status": "REVOKED", "revoked_count": len(updated)}
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        # Compare identity/content before removing only this operation's lock.
        _regular(lock)
        with lock.open("rb") as stream:
            owned = stream.read(len(nonce) + 1) == nonce
        if owned:
            lock.unlink()
