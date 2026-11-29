"""Exercise private supervisor, readiness, revocation and child-loss shutdown locally."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

from airlock.__main__ import demo_storage
from airlock.config import load_settings
from airlock.credentials import initialize, revoke
from scripts import staging_service as staging


def require(value: bool, code: str):
    if not value:
        raise RuntimeError(code)


def check() -> dict:
    with demo_storage(prefix="airlock-staging-check-") as temporary:
        root = Path(temporary).resolve()
        registry = root / "revocations.json"
        initialize(registry)
        env = {key: value for key, value in os.environ.items() if not key.startswith("AIRLOCK_")}
        env.update(
            AIRLOCK_DATA_DIR=str(root / "data"),
            AIRLOCK_HEARTBEAT_FILE=str(root / "worker.json"),
            AIRLOCK_REVOCATIONS_FILE=str(registry),
            AIRLOCK_AUTHOR_TOKEN=secrets.token_urlsafe(32),
            AIRLOCK_SECOND_AUTHOR_TOKEN=secrets.token_urlsafe(32),
            AIRLOCK_OPERATOR_TOKEN=secrets.token_urlsafe(32),
        )
        settings = load_settings(env=env)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        processes = []
        errors = []
        stop = threading.Event()
        original_services = staging.services

        @contextmanager
        def capture_services(*args):
            with original_services(*args) as owned:
                processes.extend(owned)
                yield owned

        def run():
            try:
                staging.supervisor(port, env, stop)
            except Exception as error:
                errors.append(type(error).__name__)

        with patch.object(staging, "services", capture_services):
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            try:
                with httpx.Client(
                    base_url=f"http://127.0.0.1:{port}",
                    timeout=settings.http_seconds,
                    trust_env=False,
                ) as client:
                    operator = {"Authorization": "Bearer " + env["AIRLOCK_OPERATOR_TOKEN"]}
                    author = {"Authorization": "Bearer " + env["AIRLOCK_AUTHOR_TOKEN"]}
                    second = {"Authorization": "Bearer " + env["AIRLOCK_SECOND_AUTHOR_TOKEN"]}
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        require(not errors, "SUPERVISOR_START_FAILED")
                        try:
                            response = client.get("/v1/operator/readiness", headers=operator)
                            if response.status_code == 200 and response.json()["ready"]:
                                break
                        except httpx.HTTPError:
                            pass
                        time.sleep(settings.poll_seconds)
                    else:
                        raise RuntimeError("SUPERVISOR_READINESS_TIMEOUT")
                    require(client.get("/v1/operator/metrics").status_code == 401, "METRICS_PUBLIC")
                    require(
                        client.get("/v1/operator/readiness", headers=author).status_code == 403,
                        "READINESS_ROLE_BYPASS",
                    )
                    require(
                        client.get("/demo/session/operator").status_code == 404,
                        "DEMO_BOOTSTRAP_ENABLED",
                    )
                    upload = client.post(
                        "/v1/submissions",
                        headers={**author, "Idempotency-Key": "staging-check"},
                        files={
                            "file": ("fixture.ppm", next(iter(settings.approved_fixtures.values())))
                        },
                        data={"scenario": "approve"},
                    )
                    require(upload.status_code == 202, "UPLOAD_FAILED")
                    identifier = upload.json()["id"]
                    deadline = time.monotonic() + settings.startup_seconds
                    while time.monotonic() < deadline:
                        response = client.get(f"/v1/submissions/{identifier}", headers=author)
                        if response.status_code == 200 and response.json()["state"] == "PUBLISHED":
                            break
                        time.sleep(settings.poll_seconds)
                    else:
                        raise RuntimeError("PROCESSING_FAILED")
                    require(
                        client.get(f"/v1/submissions/{identifier}", headers=second).status_code
                        == 404,
                        "AUTHOR_ISOLATION_FAILED",
                    )
                    revoke(registry, env["AIRLOCK_AUTHOR_TOKEN"])
                    require(
                        client.get(f"/v1/submissions/{identifier}", headers=author).status_code
                        == 401,
                        "REVOCATION_FAILED",
                    )
                    metrics = client.get("/v1/operator/metrics", headers=operator)
                    require(metrics.status_code == 200, "METRICS_FAILED")
                    require(
                        metrics.json()["submissions_by_state"]["PUBLISHED"] == 1,
                        "METRICS_COUNT_FAILED",
                    )
                    require(len(processes) == 2, "PROCESS_COUNT_FAILED")
                    processes[1].terminate()
                    processes[1].wait(timeout=settings.shutdown_seconds)
                    thread.join(timeout=15)
                    require(
                        not thread.is_alive() and errors == ["RuntimeError"],
                        "CHILD_LOSS_NOT_DETECTED",
                    )
            finally:
                stop.set()
                thread.join(timeout=15)
                # Only these explicitly captured owned children can be terminated.
                for process in processes:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=settings.shutdown_seconds)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                thread.join(timeout=5)
        require(not (root / "worker.json.supervisor.lock").exists(), "SUPERVISOR_LOCK_LEFT")
        require(all(process.poll() is not None for process in processes), "CHILD_LEFT_RUNNING")
        return {
            "date": datetime.now(timezone.utc).isoformat(),
            "status": "PASSED",
            "scope": "Disposable private fixture service supervision acceptance",
            "config_sha256": settings.config_sha256,
            "policy_version": settings.policy_version,
            "model_version": settings.model_version,
            "dataset_versions": ["airlock-harmless-colors:v1"],
            "seed": None,
            "checks": {
                "fresh_worker_and_queryable_database_ready": True,
                "operator_metrics_and_readiness_protected": True,
                "credential_bootstrap_absent": True,
                "real_api_worker_upload_processed": True,
                "cross_author_access_refused": True,
                "live_author_revocation_enforced": True,
                "operator_credential_unaffected": True,
                "actual_worker_termination_stops_supervisor_and_api": True,
                "owned_children_stopped_and_lock_removed": True,
            },
            "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "owner_store_used": False,
            "ml_result_state": "Untested",
            "limitations": [
                "Single-host local fixture check, not production identity/capacity or detector validation.",
                "systemd template and host hardening not executed in this Windows environment.",
                "Host process-group manager is required to clean up a hard-killed supervisor.",
            ],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report and args.report.exists():
        parser.error("Use a new report path")
    result = check()
    raw = json.dumps(result, indent=2) + "\n"
    if args.report:
        with args.report.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(raw)
    print(raw, end="")


if __name__ == "__main__":
    main()
