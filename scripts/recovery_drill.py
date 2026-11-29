"""Exercise a current-schema backup restore using only disposable color fixtures.

No existing store is accepted. The drill restores a managed backup into a fresh
directory, starts real loopback API/worker processes on the restored copy, checks
history and publication boundaries, and processes a new upload. It measures no
recovery-time objective and grants no production or study authorization.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import httpx

from airlock import maintenance
from airlock.__main__ import demo_storage, services, wait_for_api
from airlock.config import ROOT, load_settings
from airlock.domain import Scenario
from airlock.schema import CURRENT_SCHEMA
from airlock.store import Store
from airlock.worker import Worker


def logical_identity(path: Path) -> str:
    # Hash the complete logical snapshot; never return rows or raw media.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
        return hashlib.sha256("\n".join(connection.iterdump()).encode()).hexdigest()


def require(condition: bool, code: str) -> None:
    if not condition:
        raise RuntimeError(code)


def run() -> dict:
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("AIRLOCK_")
    }
    environment.update(
        AIRLOCK_AUTHOR_TOKEN=secrets.token_urlsafe(32),
        AIRLOCK_OPERATOR_TOKEN=secrets.token_urlsafe(32),
    )
    with demo_storage(prefix="airlock-recovery-drill-") as temporary:
        root = Path(temporary)
        environment["AIRLOCK_DATA_DIR"] = str(root / "source")
        settings = load_settings(env=environment)
        require(settings.mode == "framework_mock", "MOCK_MODE_REQUIRED")
        store = Store(settings)
        media = next(iter(settings.approved_fixtures.values()))
        expected = {
            Scenario.APPROVE: "PUBLISHED",
            Scenario.HOLD: "HELD",
            Scenario.REJECT: "REJECTED",
        }
        identifiers = {}
        for scenario, state in expected.items():
            identifier = store.submit("author", media, scenario, "seed-" + scenario.value)
            asyncio.run(Worker(store).run_once())
            require(store.get(identifier)["state"] == state, "SOURCE_STATE_MISMATCH")
            identifiers[scenario] = identifier
        instance = maintenance.register(settings)["instance_id"]
        saved = maintenance.backup(settings, root / "backups")
        backup_path = Path(saved["directory"]) / maintenance.DB
        maintenance.validate_backup(settings, backup_path.parent, instance)
        source_identity = logical_identity(store.path)
        backup_identity = logical_identity(backup_path)
        require(source_identity == backup_identity, "BACKUP_CONTENT_MISMATCH")

        restored_dir = root / "restored"
        restored_dir.mkdir(mode=0o700)
        restored_path = restored_dir / maintenance.DB
        with (
            closing(
                sqlite3.connect(backup_path.as_uri() + "?mode=ro&immutable=1", uri=True)
            ) as source,
            closing(sqlite3.connect(restored_path)) as destination,
        ):
            source.backup(destination)
        if os.name == "posix":
            restored_path.chmod(0o600)
        require(logical_identity(restored_path) == source_identity, "RESTORE_CONTENT_MISMATCH")
        environment["AIRLOCK_DATA_DIR"] = str(restored_dir)
        restored = load_settings(env=environment)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with services(port, environment) as processes:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=restored.http_seconds, trust_env=False
            ) as client:
                wait_for_api(client, processes, restored)
                author = {"Authorization": "Bearer " + environment["AIRLOCK_AUTHOR_TOKEN"]}
                operator = {"Authorization": "Bearer " + environment["AIRLOCK_OPERATOR_TOKEN"]}
                for scenario, identifier in identifiers.items():
                    response = client.get(f"/v1/submissions/{identifier}", headers=author)
                    require(response.status_code == 200, "RESTORED_STATUS_UNAVAILABLE")
                    require(
                        response.json()["state"] == expected[scenario], "RESTORED_STATE_MISMATCH"
                    )
                    audit = client.get(f"/v1/submissions/{identifier}/audit", headers=operator)
                    require(audit.status_code == 200, "RESTORED_AUDIT_UNAVAILABLE")
                    require(
                        audit.json()["events"] == store.audit(identifier), "RESTORED_AUDIT_MISMATCH"
                    )
                    public = client.get(f"/v1/published/{identifier}/media")
                    if scenario == Scenario.APPROVE:
                        require(
                            public.status_code == 200 and public.content == media,
                            "RESTORED_MEDIA_MISMATCH",
                        )
                    else:
                        require(public.status_code == 404, "PRIVATE_MEDIA_EXPOSED")
                        refusal = client.post(
                            f"/v1/submissions/{identifier}/publish", headers=author
                        )
                        require(refusal.status_code == 409, "PUBLICATION_GUARD_FAILED")
                upload = client.post(
                    "/v1/submissions",
                    headers={**author, "Idempotency-Key": "post-restore-upload"},
                    files={"file": ("fixture.ppm", media)},
                    data={"scenario": "approve"},
                )
                require(upload.status_code == 202, "POST_RESTORE_UPLOAD_FAILED")
                import time

                deadline = time.monotonic() + restored.startup_seconds
                identifier = upload.json()["id"]
                while time.monotonic() < deadline:
                    status = client.get(f"/v1/submissions/{identifier}", headers=author)
                    if status.status_code == 200 and status.json()["state"] == "PUBLISHED":
                        break
                    time.sleep(restored.poll_seconds)
                else:
                    raise RuntimeError("POST_RESTORE_WORKER_FAILED")
        require(logical_identity(store.path) == source_identity, "SOURCE_CHANGED_DURING_RESTORE")
        require(logical_identity(backup_path) == backup_identity, "BACKUP_CHANGED_DURING_RESTORE")
        with Store(restored).connection() as connection:
            maintenance.validate(connection, restored)
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        return {
            "date": datetime.now(timezone.utc).isoformat(),
            "status": "PASSED",
            "scope": "Disposable current-schema color-fixture backup/restore drill",
            "base_commit": revision,
            "python": sys.version.split()[0],
            "schema": CURRENT_SCHEMA,
            "config_sha256": settings.config_sha256,
            "policy_version": settings.policy_version,
            "model_version": settings.model_version,
            "dataset_versions": ["airlock-harmless-colors:v1"],
            "seed": None,
            "seed_note": "No statistical experiment; credentials and identifiers are ephemeral random values.",
            "checks": {
                "complete_logical_snapshot_preserved": True,
                "audit_history_preserved": True,
                "approved_media_restored": True,
                "held_rejected_media_private": True,
                "unapproved_publication_refused": True,
                "restored_api_and_worker_processes_started": True,
                "new_upload_processed_after_restore": True,
                "source_and_backup_unchanged": True,
                "restored_integrity_and_foreign_keys_valid": True,
            },
            "owner_store_used": False,
            "ml_result_state": "Untested",
            "limitations": [
                "No actual disaster, volume failure, offsite backup, or recovery-time objective measured.",
                "Same-user local custody; no production identity, load, or distributed guarantees.",
                "Real detector outputs remain HOLD; no study admission or automatic enablement.",
            ],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report", type=Path, help="New JSON report file; existing files are refused"
    )
    args = parser.parse_args()
    try:
        if args.report and args.report.exists():
            raise ValueError("REPORT_ALREADY_EXISTS")
        report = run()
        raw = json.dumps(report, indent=2) + "\n"
        if args.report:
            with args.report.open("x", encoding="utf8", newline="\n") as stream:
                stream.write(raw)
        print(raw, end="")
    except (ValueError, RuntimeError, OSError, sqlite3.Error, httpx.HTTPError) as error:
        # Exception values can contain paths, media or credentials from libraries.
        parser.exit(
            1, f"Recovery drill failed ({type(error).__name__}); no success report written.\n"
        )


if __name__ == "__main__":
    main()
