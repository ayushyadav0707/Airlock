"""Explicit offline maintenance for registered fixture-only stores. Never recursive."""

import hashlib
import json
import math
import os
import sqlite3
import stat
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from airlock.config import ROOT, Settings
from airlock.schema import CURRENT_SCHEMA
from airlock.storage_paths import validate_data_directory
from airlock.store import Store

MARKER = ".airlock-demo.json"
LOCK = ".airlock-maintenance"
DB = "airlock.sqlite3"
FILES = {DB, DB + "-wal", DB + "-shm", DB + "-journal", MARKER, LOCK}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_directory(path: Path, *, existing: bool = True) -> Path:
    absolute = path.absolute()
    if absolute in (Path(absolute.anchor), Path.home(), ROOT, ROOT.parent):
        raise ValueError("Refused unsafe maintenance root")
    for candidate in (absolute, *absolute.parents):
        if candidate.exists() or candidate.is_symlink():
            info = candidate.lstat()
            if candidate.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
            ):
                raise ValueError("Refused symlink/junction/reparse path")
            if not candidate.is_dir():
                raise ValueError("Maintenance directory ancestor is not a directory")
    if (existing and not absolute.is_dir()) or absolute.resolve() != absolute:
        raise ValueError("Maintenance needs an existing canonical dedicated directory")
    return absolute


def backup_directory(base: Path | None, identity: str, identifier: str, *, source: Path) -> Path:
    """Check all destination ancestors before creating any backup directories."""
    root = safe_directory(base or ROOT / "storage/backups", existing=False)
    target = safe_directory(root / identity / identifier, existing=False)
    if target.is_relative_to(source):
        raise ValueError("Backup must be outside the data directory")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    safe_directory(root)
    target.mkdir(parents=True, mode=0o700)
    return safe_directory(target)


def write_json(path: Path, value: dict, *, exclusive=False) -> None:
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    if exclusive:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
    else:
        temporary = path.with_name(path.name + ".new")
        write_json(temporary, value, exclusive=True)
        os.replace(temporary, path)


@contextmanager
def offline(settings: Settings, *, commit=True):
    directory = safe_directory(settings.data_dir)
    if any(
        p.name not in FILES
        or p.is_symlink()
        or p.is_dir()
        or getattr(p.lstat(), "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
        for p in directory.iterdir()
    ):
        raise ValueError("Unexpected files in dedicated data directory")
    lock = directory / LOCK
    owner = {"pid": os.getpid(), "created_at": time.time(), "nonce": uuid.uuid4().hex}
    write_json(lock, owner, exclusive=True)
    try:
        path = directory / DB
        if not path.is_file():
            raise ValueError("Missing database")
        with closing(
            sqlite3.connect(path, isolation_level=None, timeout=settings.sqlite_seconds)
        ) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN EXCLUSIVE")
            validate(connection, settings)
            yield directory, connection
            if commit:
                connection.commit()
    finally:
        # Never remove a replacement guard owned by another operation.
        if json.loads(lock.read_bytes()) != owner:
            raise ValueError("Maintenance guard changed; explicit recovery required")
        lock.unlink()


def validate(connection, settings, *, allow_running=False):
    if connection.execute("PRAGMA user_version").fetchone()[0] != CURRENT_SCHEMA:
        raise ValueError("Maintenance requires migrated schema 5")
    if (
        connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        or connection.execute("PRAGMA foreign_key_check").fetchall()
    ):
        raise ValueError("Database integrity validation failed")
    expected = {
        "submissions",
        "jobs",
        "decision_history",
        "review_tasks",
        "review_commands",
        "maintenance_commands",
        "audit_log",
        "allowed_transitions",
        "sqlite_sequence",
        "scan_evidence",
        "appeals",
        "view_events",
        "layer2_decisions",
        "layer2_commands",
    }
    tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables != expected:
        raise ValueError("Not a dedicated Airlock schema")
    from airlock.schema import validate_history

    validate_history(connection, settings)
    if (
        not allow_running
        and connection.execute("SELECT 1 FROM jobs WHERE status='running'").fetchone()
    ):
        raise ValueError("Finish or recover running scans before maintenance")
    store = object.__new__(Store)
    store.settings = settings
    for row in connection.execute("SELECT * FROM submissions"):
        content = bytes(row["media"])
        if (
            hashlib.sha256(content).hexdigest() != row["media_sha256"]
            or settings.approved_fixtures.get(row["media_sha256"]) != content
        ):
            raise ValueError("Store contains unadmitted or altered media")
        if row["state"] in ("PUBLISHED", "APPROVED", "REMOVED"):
            store._approved(connection, row, published=row["state"] in ("PUBLISHED", "REMOVED"))
        elif row["state"] in ("HELD", "REJECTED", "ESCALATED"):
            d = connection.execute(
                "SELECT target FROM decision_history WHERE id=? AND submission_id=?",
                (row["effective_decision_id"], row["id"]),
            ).fetchone()
            if not d or d["target"] != row["state"]:
                raise ValueError("Inconsistent stored decision")


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            # ERROR_INVALID_PARAMETER means the PID is absent. Access denied or
            # any ambiguous failure must conservatively block recovery.
            return ctypes.get_last_error() != 87
        try:
            code = wintypes.DWORD()
            return not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def recover_lock(settings: Settings, expected=None, lock_sha256=None, *, apply=False) -> dict:
    """Explicit stale-guard recovery; never auto-delete based on elapsed time."""
    directory = safe_directory(settings.data_dir)
    validate_data_directory(directory)
    if not (directory / DB).is_file():
        raise ValueError("Missing database; preserve guard for manual diagnosis")
    lock = directory / LOCK
    raw = lock.read_bytes()
    observed_hash = hashlib.sha256(raw).hexdigest()
    identity = marker(directory, expected) if (directory / MARKER).exists() else None
    if expected is not None and identity is None:
        raise ValueError("Expected instance marker missing")
    owner = json.loads(raw) if raw else None  # legacy guards were empty
    if raw:
        if (
            not isinstance(owner, dict)
            or set(owner) != {"pid", "created_at", "nonce"}
            or type(owner["pid"]) is not int
            or not 0 < owner["pid"] <= 0xFFFFFFFF
            or type(owner["created_at"]) not in (int, float)
            or (type(owner["created_at"]) is float and not math.isfinite(owner["created_at"]))
            or owner["created_at"] < 0
            or not isinstance(owner["nonce"], str)
            or len(owner["nonce"]) != 32
            or any(c not in "0123456789abcdef" for c in owner["nonce"])
        ):
            raise ValueError("Malformed guard; preserve it for manual diagnosis")
        if _pid_alive(owner["pid"]):
            raise ValueError("Maintenance owner is alive or inaccessible; stop it first")
    result = {
        "directory": str(directory),
        "instance_id": identity["instance_id"] if identity else None,
        "lock_sha256": observed_hash,
        "owner": owner,
        "applied": False,
    }
    if not apply:
        return result
    if (identity and expected != identity["instance_id"]) or lock_sha256 != observed_hash:
        raise ValueError("Apply requires exact observed lock hash and registered instance")
    # No application constructor here: it deliberately refuses a present guard.
    # Stopped writers are still a caller responsibility, especially under WAL.
    with closing(
        sqlite3.connect(directory / DB, isolation_level=None, timeout=settings.sqlite_seconds)
    ) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN EXCLUSIVE")
        validate(connection, settings, allow_running=True)
        if lock.read_bytes() != raw:
            raise ValueError("Maintenance guard changed")
        validate_data_directory(directory)
        lock.unlink()
    return {**result, "applied": True}


def marker(directory: Path, expected: str | None = None) -> dict:
    value = json.loads((directory / MARKER).read_bytes())
    if (
        not isinstance(value, dict)
        or set(value) != {"instance_id", "scope"}
        or value["scope"] != "local-fixtures-only"
        or not isinstance(value["instance_id"], str)
        or len(value["instance_id"]) != 32
        or any(c not in "0123456789abcdef" for c in value["instance_id"])
    ):
        raise ValueError("Invalid instance marker")
    if expected is not None and value["instance_id"] != expected:
        raise ValueError("Instance mismatch")
    return value


def register(settings: Settings) -> dict:
    with offline(settings) as (directory, connection):
        if (directory / MARKER).exists():
            return marker(directory)
        value = {"instance_id": uuid.uuid4().hex, "scope": "local-fixtures-only"}
        write_json(directory / MARKER, value, exclusive=True)
        return value


def status(settings: Settings) -> dict:
    with offline(settings) as (directory, connection):
        identity = marker(directory)
        rows = connection.execute("""SELECT t.id,t.submission_id,t.status,t.generation,
          t.policy_version,t.policy_sha256,s.revision FROM review_tasks t
          JOIN submissions s ON s.id=t.submission_id ORDER BY t.created_at,t.id""").fetchall()
        return {**identity, "directory": str(directory), "tasks": [dict(row) for row in rows]}


def reset(settings: Settings, expected: str, *, apply: bool = False) -> dict:
    # Close the validation connection before any Windows unlink. Keep the lock
    # in place until deletion ends; normal application connections refuse it.
    directory = safe_directory(settings.data_dir)
    with offline(settings) as (_, connection):
        marker(directory, expected)
        names = sorted(p.name for p in directory.iterdir() if p.name not in (LOCK, MARKER)) + [
            MARKER
        ]
    if not apply:
        return {
            "instance_id": expected,
            "directory": str(directory),
            "destroy_history": True,
            "files": names,
            "applied": False,
        }
    # Revalidate under a fresh guard immediately before the explicit operation.
    with offline(settings, commit=False) as (_, connection):
        marker(directory, expected)
        connection.commit()
        connection.close()
        for name in names:
            target = directory / name
            if target.exists():
                safe_directory(directory)
                if target.is_symlink() or getattr(
                    target.lstat(), "st_file_attributes", 0
                ) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024):
                    raise ValueError("Refused reparse target")
                if target.resolve().parent != directory:
                    raise ValueError("Target escaped data directory")
                target.unlink()
        return {
            "instance_id": expected,
            "directory": str(directory),
            "destroy_history": True,
            "files": names,
            "applied": True,
        }


def refresh(
    settings: Settings,
    identifier: str,
    revision: int,
    generation: int,
    old_hash: str,
    command_id: str,
) -> dict:
    from airlock.reviews import Reviews

    if not settings.review.enabled:
        raise ValueError("Review must be explicitly enabled")
    settings.review.verify_policy()
    if not command_id or len(command_id) > 128:
        raise ValueError("Invalid maintenance command ID")
    fp = hashlib.sha256(
        json.dumps(
            [identifier, revision, generation, old_hash, settings.review.policy_sha256]
        ).encode()
    ).hexdigest()
    with offline(settings) as (directory, connection):
        marker(directory)
        previous = connection.execute(
            "SELECT * FROM maintenance_commands WHERE id=?", (command_id,)
        ).fetchone()
        if previous:
            if previous["fingerprint"] != fp:
                raise ValueError("Maintenance command conflict")
            return json.loads(previous["result"])
        task = connection.execute(
            """SELECT t.*,s.revision,s.state,s.effective_decision_id,d.reason FROM review_tasks t
        JOIN submissions s ON s.id=t.submission_id JOIN decision_history d ON d.id=t.base_decision_id WHERE t.id=?""",
            (identifier,),
        ).fetchone()
        if (
            not task
            or not (
                (
                    task["kind"] == "hold"
                    and task["state"] == "HELD"
                    and task["reason"] == "MOCK_UNCERTAIN"
                )
                or (task["kind"] == "appeal" and task["state"] == "APPEALED")
            )
            or task["effective_decision_id"] != task["base_decision_id"]
            or task["revision"] != revision
            or task["generation"] != generation
            or task["policy_sha256"] != old_hash
            or task["status"] not in ("OPEN", "CLAIMED")
        ):
            raise ValueError("Stale or ineligible task refresh")
        if old_hash == settings.review.policy_sha256:
            raise ValueError("Refresh needs a changed policy identity")
        connection.execute(
            "UPDATE review_tasks SET status='CANCELLED',generation=generation+1,capability_hash=NULL,expires_at=NULL WHERE id=?",
            (identifier,),
        )
        connection.execute(
            "UPDATE submissions SET revision=revision+1 WHERE id=?", (task["submission_id"],)
        )
        replacement = uuid.uuid4().hex
        connection.execute(
            """INSERT INTO review_tasks(id,submission_id,kind,base_decision_id,base_revision,policy_version,policy_sha256,status,created_at)
        VALUES(?,?,?,?,?,?,?,'OPEN',?)""",
            (
                replacement,
                task["submission_id"],
                task["kind"],
                task["base_decision_id"],
                revision + 1,
                settings.review.policy_version,
                settings.review.policy_sha256,
                time.time(),
            ),
        )
        store = object.__new__(Store)
        store.settings = settings
        store.clock = time.time
        Reviews(store)._event(connection, task, "REVIEW_POLICY_REFRESH", "maintenance")
        result = {
            "old_task_id": identifier,
            "replacement_task_id": replacement,
            "revision": revision + 1,
            "state": task["state"],
        }
        connection.execute(
            "INSERT INTO maintenance_commands VALUES(?,?,?)", (command_id, fp, json.dumps(result))
        )
        return result


def backup(settings: Settings, base: Path | None = None) -> dict:
    # SQLite read snapshot is validated before the backup file is opened.
    migration_id = uuid.uuid4().hex
    with offline(settings) as (directory, connection):
        identity = marker(directory)["instance_id"]
        if connection.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
            raise ValueError("Start schema-5 service once to enable WAL before managed backup")
        target = backup_directory(base, identity, migration_id, source=directory)
        file = target / DB
        # The exclusive source transaction is a write transaction; a separate
        # read-only snapshot is used for backup after writers have been stopped.
        with closing(sqlite3.connect((directory / DB).as_uri() + "?mode=ro", uri=True)) as reader:
            with closing(sqlite3.connect(file)) as destination:
                reader.backup(destination)
        if os.name == "posix":
            file.chmod(0o600)
        with closing(sqlite3.connect(file)) as saved:
            if list(connection.iterdump()) != list(saved.iterdump()):
                raise ValueError("Backup snapshot mismatch")
        value = {
            "instance_id": identity,
            "migration_id": migration_id,
            "source_schema": CURRENT_SCHEMA,
            "backup_schema": CURRENT_SCHEMA,
            "sha256": digest(file),
            "validated": False,
        }
        write_json(target / "manifest.json", value, exclusive=True)
    return {**value, "directory": str(target)}


def adopt_backup(settings: Settings, source: Path, expected: str, base: Path | None = None) -> dict:
    """Copy a validated legacy migration backup into the managed lifecycle.

    Never deletes or alters the caller's original backup.
    """
    safe_directory(source.absolute().parent)
    if (
        not source.is_file()
        or source.is_symlink()
        or getattr(source.lstat(), "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
    ):
        raise ValueError("Invalid backup source")
    if source.resolve() == (settings.data_dir / DB).resolve() or any(
        source.with_name(source.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")
    ):
        raise ValueError("Adoption requires a closed standalone backup")
    with (
        offline(settings) as (directory, current),
        closing(
            sqlite3.connect(source.absolute().as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as saved,
    ):
        marker(directory, expected)
        version = saved.execute("PRAGMA user_version").fetchone()[0]
        if (
            version not in (1, 2, 3, 4, CURRENT_SCHEMA)
            or saved.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or saved.execute("PRAGMA foreign_key_check").fetchall()
        ):
            raise ValueError("Invalid migration backup")
        expected_tables = {
            "submissions",
            "jobs",
            "audit_log",
            "allowed_transitions",
            "sqlite_sequence",
        }
        expected_tables.update(
            {"decisions"}
            if version == 1
            else {"decision_history", "review_tasks", "review_commands", "maintenance_commands"}
        )
        if version >= 3:
            expected_tables.add("scan_evidence")
        if version >= 4:
            expected_tables.add("appeals")
        if version == CURRENT_SCHEMA:
            expected_tables.update({"view_events", "layer2_decisions", "layer2_commands"})
        actual_tables = {
            row[0] for row in saved.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if actual_tables != expected_tables:
            raise ValueError("Backup contains unrelated tables")
        for identifier, content, media_hash in saved.execute(
            "SELECT id,media,media_sha256 FROM submissions"
        ):
            if hashlib.sha256(
                bytes(content)
            ).hexdigest() != media_hash or settings.approved_fixtures.get(media_hash) != bytes(
                content
            ):
                raise ValueError("Backup contains unadmitted media")
            row = current.execute(
                "SELECT media_sha256 FROM submissions WHERE id=?", (identifier,)
            ).fetchone()
            if not row or row[0] != media_hash:
                raise ValueError("Backup does not belong to this instance")
        identifier = uuid.uuid4().hex
        target = backup_directory(base, expected, identifier, source=directory)
        with closing(sqlite3.connect(target / DB)) as destination:
            saved.backup(destination)
        if os.name == "posix":
            (target / DB).chmod(0o600)
        value = {
            "instance_id": expected,
            "migration_id": identifier,
            "source_schema": version,
            "backup_schema": version,
            "sha256": digest(target / DB),
            "original_sha256": digest(source),
            "validated": False,
        }
        write_json(target / "manifest.json", value, exclusive=True)
        return {**value, "directory": str(target)}


def validate_legacy_restore(settings: Settings, path: Path) -> None:
    """Exercise migration/recovery on an owned copy, never on the backup itself."""
    import tempfile
    from dataclasses import replace

    from airlock.schema import migrate

    with tempfile.TemporaryDirectory(prefix="airlock-restore-check-") as directory:
        data = Path(directory) / "data"
        data.mkdir(mode=0o700)
        with (
            closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as source,
            closing(sqlite3.connect(data / DB)) as destination,
        ):
            source.backup(destination)
        restored = replace(settings, data_dir=data)
        migrate(restored, Path(directory) / "pre-upgrade.sqlite3")
        store = Store(restored, clock=lambda: 1e30)
        store.recover_expired()
        with store.connection() as connection:
            validate(connection, restored)


def validate_backup(
    settings: Settings, directory: Path, expected: str, *, service_verified: bool = False
) -> dict:
    directory = safe_directory(directory)
    if {p.name for p in directory.iterdir()} != {DB, "manifest.json"}:
        raise ValueError("Unexpected backup entries")
    for p in directory.iterdir():
        if p.is_symlink() or getattr(p.lstat(), "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
        ):
            raise ValueError("Refused reparse backup")
    value = json.loads((directory / "manifest.json").read_bytes())
    required = {
        "instance_id",
        "migration_id",
        "source_schema",
        "backup_schema",
        "sha256",
        "validated",
    }
    if (
        not isinstance(value, dict)
        or not required <= set(value)
        or set(value) - required not in (set(), {"original_sha256"})
        or type(value["backup_schema"]) is not int
        or value["backup_schema"] not in (1, 2, 3, 4, CURRENT_SCHEMA)
        or type(value["source_schema"]) is not int
        or value["source_schema"] != value["backup_schema"]
        or type(value["validated"]) is not bool
        or not isinstance(value["sha256"], str)
        or len(value["sha256"]) != 64
        or any(c not in "0123456789abcdef" for c in value["sha256"])
    ):
        raise ValueError("Invalid backup manifest")

    marker(safe_directory(settings.data_dir), expected)
    if (
        value["instance_id"] != expected
        or directory.name != value["migration_id"]
        or directory.parent.name != expected
        or digest(directory / DB) != value["sha256"]
    ):
        raise ValueError("Backup identity/hash mismatch")
    if value["backup_schema"] in (1, 2, 3, 4):
        validate_legacy_restore(settings, directory / DB)
    else:
        with closing(
            sqlite3.connect((directory / DB).as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as c:
            c.row_factory = sqlite3.Row
            validate(c, settings)
    if service_verified:
        # Caller is the bounded owned-service restart verifier below, never an
        # untrusted HTTP request or a user-supplied manifest flag.
        value["validated"] = True
        write_json(directory / "manifest.json", value)
    return value


def verify_backup(settings: Settings, directory: Path, expected: str) -> dict:
    import secrets
    import socket
    import subprocess
    import sys

    import httpx

    validate_backup(settings, directory, expected)
    env = {
        **os.environ,
        "AIRLOCK_DATA_DIR": str(settings.data_dir),
        "AIRLOCK_INSTANCE_NONCE": secrets.token_hex(32),
    }
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        [sys.executable, "-m", "airlock", "api", "--port", str(port)],
        cwd=ROOT,
        env=env,
        creationflags=flags,
    )
    try:
        end = time.monotonic() + settings.startup_seconds
        with httpx.Client(timeout=settings.http_seconds, trust_env=False) as client:
            while time.monotonic() < end:
                if process.poll() is not None:
                    raise ValueError("Restart verification service exited")
                try:
                    response = client.get(f"http://127.0.0.1:{port}/health")
                    if (
                        response.status_code == 200
                        and response.json().get("instance_nonce") == env["AIRLOCK_INSTANCE_NONCE"]
                    ):
                        break
                except (httpx.HTTPError, ValueError):
                    pass
                time.sleep(settings.poll_seconds)
            else:
                raise ValueError("Restart verification timed out")
    finally:
        process.terminate()
        try:
            process.wait(timeout=settings.shutdown_seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    with offline(settings):
        return validate_backup(settings, directory, expected, service_verified=True)


def cleanup_backup(
    settings: Settings, directory: Path, expected: str, *, apply: bool = False
) -> dict:
    with offline(settings):
        value = validate_backup(settings, directory, expected)
        if value.get("validated") is not True:
            raise ValueError("Backup needs successful restart verification")
        result = {
            "instance_id": expected,
            "migration_id": value["migration_id"],
            "files": [str(directory / DB), str(directory / "manifest.json")],
            "applied": apply,
        }
        if apply:
            (directory / DB).unlink()
            (directory / "manifest.json").unlink()
        return result
