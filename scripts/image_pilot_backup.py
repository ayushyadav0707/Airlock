"""Back up the private image pilot or restore a verified snapshot to a new store."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from airlock.config import Settings
from airlock.domain import State
from airlock.local_detector import exposure_workflow_decision, validated_evidence
from airlock.maintenance import DB, LOCK
from airlock.schema import CURRENT_SCHEMA, validate_history
from airlock.storage_paths import validate_data_directory
from airlock.store import Store
from scripts.deployment_preflight import regular
from scripts.staging_service import private_parent, validate_environment


@contextmanager
def temporary_file(directory: Path):
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".airlock-snapshot", delete=False) as f:
        path = Path(f.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_snapshot(path: Path, settings: Settings) -> None:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        if (
            connection.execute("PRAGMA user_version").fetchone()[0] != CURRENT_SCHEMA
            or connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        ):
            raise ValueError("Invalid pilot database")
        store = object.__new__(Store)
        store.settings = settings
        store._check_image_pilot_identity(connection)
        if not connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name='image_pilot_publication_guard'"
        ).fetchone():
            raise ValueError("Missing private publication guard")
        if connection.execute("SELECT 1 FROM jobs WHERE status='running'").fetchone():
            raise ValueError("Drain running scans before backup")
        count, size = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(length(media)), 0) FROM submissions"
        ).fetchone()
        if (
            count > settings.images.limits["max_session_images"]
            or size > settings.images.limits["max_session_bytes"]
        ):
            raise ValueError("Pilot snapshot exceeds configured storage quota")
        for row in connection.execute("SELECT * FROM submissions"):
            profile = settings.image_pilot_profile(row["config_sha256"])
            if (
                row["state"] in ("PUBLISHED", "REMOVED", "ESCALATED")
                or row["published_at"] is not None
                or row["published_decision_id"] is not None
                or row["model_version"] != profile.model_version
                or row["policy_version"] != profile.policy_version
                or not store.admitted(bytes(row["media"]), row["media_sha256"])
            ):
                raise ValueError("Invalid pilot submission")
        validate_history(connection, settings)
        evidence_rows = connection.execute("""SELECT d.media_sha256, d.config_sha256, d.reason,
                d.source, d.target, d.sequence, d.simulated_score, e.payload FROM decision_history d
                LEFT JOIN scan_evidence e ON d.id=e.decision_id
                WHERE e.decision_id IS NOT NULL
                    OR d.reason IN ('LOCAL_SCORES_UNVALIDATED', 'EXPOSURE_NOT_DETECTED',
                                    'EXPOSURE_BELOW_REVIEW_THRESHOLD', 'EXPOSURE_DETECTED',
                                    'EXPOSURE_BREAST_ONLY_REVIEW',
                                    'EXPOSURE_UNCERTAIN')
                    OR (d.source='automatic' AND d.target IN ('APPROVED', 'REJECTED'))""")
        for row in evidence_rows:
            if (
                row["source"] != "automatic"
                or row["sequence"] != 1
                or row["simulated_score"] is not None
                or row["payload"] is None
            ):
                raise ValueError("Invalid pilot detector evidence binding")
            profile = settings.image_pilot_profile(row["config_sha256"])
            evidence = validated_evidence(json.loads(row["payload"]), profile, row["media_sha256"])
            if exposure_workflow_decision(evidence, profile) != (
                State(row["target"]),
                row["reason"],
            ):
                raise ValueError("Pilot decision does not match detector evidence")


def publish_file(source: Path, destination: Path) -> None:
    # The temporary file is on the destination filesystem. Neither operation
    # replaces an existing pathname, including one created by a concurrent run.
    with source.open("r+b") as stream:
        os.fsync(stream.fileno())
    if os.name == "nt":
        source.rename(destination)
    else:
        os.link(source, destination)


def pilot_paths(settings: Settings, file: Path) -> Path:
    if not settings.image_pilot:
        raise ValueError("Image pilot settings required")
    validate_data_directory(settings.data_dir)
    file = file.absolute()
    private_parent(file)
    registry = settings.revocations_file
    if file.is_relative_to(settings.data_dir) or (
        registry is not None and file in (registry, registry.with_name(registry.name + ".lock"))
    ):
        raise ValueError("Snapshot must be separate from moderation storage and credentials")
    return file


def backup(settings: Settings, file: Path) -> str:
    file = pilot_paths(settings, file)
    if file.exists() or (settings.data_dir / LOCK).exists():
        raise ValueError("Use a fresh destination after stopping maintenance")
    source = settings.data_dir / DB
    regular(source)
    deadline = time.monotonic() + settings.startup_seconds

    def check_deadline(*_: int) -> None:
        if time.monotonic() >= deadline:
            raise TimeoutError("SQLite backup deadline")

    with temporary_file(file.parent) as snapshot:
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as current,
            closing(sqlite3.connect(snapshot)) as saved,
        ):
            current.backup(saved, pages=128, progress=check_deadline, sleep=0.1)
            saved.execute("PRAGMA journal_mode=DELETE")
        validate_snapshot(snapshot, settings)
        digest = sha256(snapshot)
        publish_file(snapshot, file)
    return digest


def restore(settings: Settings, file: Path, expected_sha256: str) -> str:
    file = pilot_paths(settings, file)
    target = settings.data_dir
    private_parent(target)
    if target.exists() or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("Fresh target and expected snapshot digest required")
    regular(file)
    if any(file.with_name(file.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Restore requires a standalone snapshot")
    with temporary_file(target.parent) as snapshot:
        shutil.copyfile(file, snapshot)
        if sha256(snapshot) != expected_sha256:
            raise ValueError("Snapshot checksum mismatch")
        validate_snapshot(snapshot, settings)
        target.mkdir(mode=0o700)
        try:
            publish_file(snapshot, target / DB)
        except OSError:
            target.rmdir()
            raise
    return expected_sha256


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("--file", required=True, type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args(argv)
    if args.action == "restore" and args.sha256 is None:
        parser.error("restore requires --sha256")
    if args.action == "backup" and args.sha256 is not None:
        parser.error("backup does not accept --sha256")
    try:
        settings = validate_environment(
            {"AIRLOCK_IMAGE_PILOT": "1", **os.environ}, image_pilot=True
        )
        heartbeat = Path(os.environ["AIRLOCK_HEARTBEAT_FILE"])
        if args.file.absolute() in (
            heartbeat,
            heartbeat.with_name(heartbeat.name + ".supervisor.lock"),
        ):
            raise ValueError("Snapshot path overlaps worker runtime state")
        digest = (
            backup(settings, args.file)
            if args.action == "backup"
            else restore(settings, args.file, args.sha256)
        )
    except (OSError, ValueError, sqlite3.Error):
        print(json.dumps({"status": "REFUSED", "action": args.action}))
        return 1
    print(json.dumps({"status": "OK", "action": args.action, "sha256": digest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
