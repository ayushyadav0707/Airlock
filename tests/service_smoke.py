"""Explicit loopback integration check that force-kills and restarts a real worker."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import yaml

from airlock.__main__ import services, wait_for_api
from airlock.config import ROOT, load_settings


def check_crash_recovery() -> dict:
    environment = dict(os.environ)
    environment["AIRLOCK_AUTHOR_TOKEN"] = secrets.token_urlsafe(32)
    environment["AIRLOCK_OPERATOR_TOKEN"] = secrets.token_urlsafe(32)
    environment.pop("AIRLOCK_SECOND_AUTHOR_TOKEN", None)
    with tempfile.TemporaryDirectory(prefix="airlock-crash-check-") as directory:
        config = yaml.safe_load((ROOT / "configs/framework.yaml").read_bytes())
        # Fault-injection settings only; these are not measured latency targets.
        config["timeouts"].update(detector_seconds=2.0, layer1_seconds=2.5, lease_seconds=3.0)
        path = Path(directory) / "framework.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8", newline="\n")
        environment["AIRLOCK_CONFIG"] = str(path)
        environment["AIRLOCK_DATA_DIR"] = str(Path(directory) / "data")
        settings = load_settings(env=environment)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with services(port, environment) as processes:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=settings.http_seconds, trust_env=False
            ) as client:
                wait_for_api(client, processes, settings)
                headers = {
                    "Authorization": "Bearer " + environment["AIRLOCK_AUTHOR_TOKEN"],
                    "Idempotency-Key": "crash-check",
                }
                response = client.post(
                    "/v1/submissions",
                    headers=headers,
                    files={
                        "file": ("fixture.ppm", next(iter(settings.approved_fixtures.values())))
                    },
                    data={"scenario": "timeout"},
                )
                response.raise_for_status()
                submission_id = response.json()["id"]

                def wait_state(target: str) -> dict:
                    deadline = time.monotonic() + settings.startup_seconds + settings.lease_seconds
                    while time.monotonic() < deadline:
                        current = client.get(f"/v1/submissions/{submission_id}", headers=headers)
                        current.raise_for_status()
                        status = current.json()
                        if status["state"] == target:
                            return status
                        time.sleep(settings.poll_seconds)
                    raise RuntimeError("Crash check did not reach its expected state")

                wait_state("SCANNING")
                processes[1].kill()
                processes[1].wait(timeout=settings.shutdown_seconds)
                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                processes.append(
                    subprocess.Popen(
                        [sys.executable, "-m", "airlock", "worker"],
                        cwd=ROOT,
                        env=environment,
                        stdin=subprocess.DEVNULL,
                        creationflags=flags,
                    )
                )
                held = wait_state("HELD")
                if held["reason_codes"] != ["WORKER_INTERRUPTED"]:
                    raise RuntimeError("Recovery did not record the interrupted worker")
                public = client.get(f"/v1/published/{submission_id}/media")
                publish = client.post(f"/v1/submissions/{submission_id}/publish", headers=headers)
                if public.status_code != 404 or publish.status_code != 409:
                    raise RuntimeError("Interrupted scan became publishable")
                history = client.get(
                    f"/v1/submissions/{submission_id}/audit",
                    headers={"Authorization": "Bearer " + environment["AIRLOCK_OPERATOR_TOKEN"]},
                )
                history.raise_for_status()
                states = [row["to_state"] for row in history.json()["events"]]
                if states != ["RECEIVED", "QUARANTINED", "SCANNING", "HELD"]:
                    raise RuntimeError("Unexpected crash-recovery audit history")
    return {
        "label": "workflow verification, not ML evidence",
        "worker_force_killed": True,
        "worker_restarted": True,
        "final_state": "HELD",
        "reason_codes": held["reason_codes"],
        "public_media_status": public.status_code,
        "publish_status": publish.status_code,
        "audit_states": states,
        "config_sha256": settings.config_sha256,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = check_crash_recovery()
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("xb") as stream:
            stream.write((json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
