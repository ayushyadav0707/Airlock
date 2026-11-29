"""Local API/worker launcher and an end-to-end harmless-fixture demonstration."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import httpx
import uvicorn

from airlock.api import create_app
from airlock.config import ROOT, Settings, load_settings
from airlock.domain import Scenario
from airlock.store import Store
from airlock.worker import Worker


@contextmanager
def operation(name: str) -> Iterator[None]:
    """Attach a media/credential-free operation name without masking the OS error."""
    try:
        yield
    except OSError as error:
        error.add_note("Airlock operation: " + name)
        raise


@contextmanager
def demo_storage(
    base: Path | None = None,
    *,
    prefix: str = "airlock-demo-",
    cleanup_seconds: float = 0,
    poll_seconds: float = 0.1,
) -> Iterator[str]:
    with operation("creating temporary demo storage"):
        if base is not None:
            base.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = tempfile.TemporaryDirectory(prefix=prefix, dir=base)
    try:
        yield temporary.name
    finally:
        with operation("cleaning temporary demo storage"):
            deadline = time.monotonic() + cleanup_seconds
            while True:
                try:
                    temporary.cleanup()
                    break
                except PermissionError as error:
                    if getattr(error, "winerror", None) != 32 or time.monotonic() >= deadline:
                        raise
                    time.sleep(poll_seconds)


def failure_message(error: Exception) -> str:
    parts = [f"Airlock stopped: {type(error).__name__}"]
    notes = [
        note
        for note in getattr(error, "__notes__", [])
        if isinstance(note, str) and note.startswith("Airlock operation: ")
    ]
    parts.extend(notes)
    if isinstance(error, OSError):
        if getattr(error, "winerror", None) is not None:
            parts.append(f"Windows error: {error.winerror}")
        if error.errno is not None:
            parts.append(f"OS errno: {error.errno}")
        if error.filename is not None:
            parts.append("Affected path: " + json.dumps(str(error.filename)))
    return ". ".join(parts) + ". Run with --diagnose for a traceback.\n"


@contextmanager
def services(port: int, env: dict[str, str]) -> Iterator[list[subprocess.Popen]]:
    processes: list[subprocess.Popen] = []
    env = {**env, "AIRLOCK_INSTANCE_NONCE": secrets.token_hex(32)}
    settings = load_settings(env=env)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        for command in (("api", "--port", str(port)), ("worker",)):
            with operation(f"starting {command[0]} process"):
                processes.append(
                    subprocess.Popen(
                        [sys.executable, "-m", "airlock", *command],
                        cwd=ROOT,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        creationflags=flags,
                    )
                )
                processes[-1].airlock_role = command[0]
        processes[0].airlock_nonce = env["AIRLOCK_INSTANCE_NONCE"]
        yield processes
    finally:
        for process in processes:
            if process.poll() is None:
                with operation("stopping owned service process"):
                    process.terminate()
        for process in processes:
            try:
                process.wait(timeout=settings.shutdown_seconds)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def wait_for_api(
    client: httpx.Client, processes: list[subprocess.Popen], settings: Settings
) -> None:
    deadline = time.monotonic() + settings.startup_seconds
    while time.monotonic() < deadline:
        for index, process in enumerate(processes):
            code = process.poll()
            if code is not None:
                error = RuntimeError("A local service exited during startup")
                role = getattr(process, "airlock_role", None)
                label = role if role in ("api", "worker") else f"service {index}"
                error.add_note(
                    f"Airlock operation: {label} exited during startup (exit code {code})"
                )
                raise error
        try:
            response = client.get("/health")
            if response.status_code == 200:
                body = response.json()
                if (
                    isinstance(body, dict)
                    and body.get("instance_nonce") == processes[0].airlock_nonce
                ):
                    return
        except (httpx.RequestError, ValueError):
            pass
        time.sleep(settings.poll_seconds)
    raise RuntimeError("Local API did not become ready within the configured startup budget")


def demonstrate(report: Path | None, temp_dir: Path | None = None) -> dict:
    # Ephemeral credentials stay in memory/child environments and are never printed or saved.
    environment = dict(os.environ)
    environment["AIRLOCK_AUTHOR_TOKEN"] = secrets.token_urlsafe(32)
    environment["AIRLOCK_OPERATOR_TOKEN"] = secrets.token_urlsafe(32)
    environment.pop("AIRLOCK_SECOND_AUTHOR_TOKEN", None)
    with demo_storage(temp_dir) as temporary:
        environment["AIRLOCK_DATA_DIR"] = temporary
        with operation("reading demo configuration and approved fixtures"):
            settings = load_settings(env=environment)
        with operation("reserving a loopback port"), socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with services(port, environment) as processes:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=settings.http_seconds, trust_env=False
            ) as client:
                wait_for_api(client, processes, settings)
                author_headers = {"Authorization": "Bearer " + environment["AIRLOCK_AUTHOR_TOKEN"]}
                operator_headers = {
                    "Authorization": "Bearer " + environment["AIRLOCK_OPERATOR_TOKEN"]
                }
                records = []
                content = next(iter(settings.approved_fixtures.values()))
                expected = {
                    Scenario.APPROVE: "PUBLISHED",
                    Scenario.HOLD: "HELD",
                    Scenario.REJECT: "REJECTED",
                    Scenario.ERROR: "HELD",
                    Scenario.TIMEOUT: "HELD",
                    Scenario.ESCALATE: "ESCALATED",
                }
                for scenario, target in expected.items():
                    key = secrets.token_hex(16)
                    headers = {**author_headers, "Idempotency-Key": key}
                    response = client.post(
                        "/v1/submissions",
                        headers=headers,
                        files={"file": ("fixture.ppm", content)},
                        data={"scenario": scenario.value},
                    )
                    response.raise_for_status()
                    submission_id = response.json()["id"]
                    duplicate = client.post(
                        "/v1/submissions",
                        headers=headers,
                        files={"file": ("fixture.ppm", content)},
                        data={"scenario": scenario.value},
                    )
                    duplicate.raise_for_status()
                    if duplicate.json()["id"] != submission_id:
                        raise RuntimeError("Duplicate upload created a second submission")
                    deadline = time.monotonic() + settings.startup_seconds + settings.lease_seconds
                    status = response.json()
                    while time.monotonic() < deadline:
                        current = client.get(
                            f"/v1/submissions/{submission_id}", headers=operator_headers
                        )
                        current.raise_for_status()
                        status = current.json()
                        if status["state"] == target:
                            break
                        time.sleep(settings.poll_seconds)
                    if status["state"] != target:
                        raise RuntimeError("A simulated scenario did not reach its expected state")
                    public = client.get(f"/v1/published/{submission_id}/media")
                    if public.status_code != (200 if target == "PUBLISHED" else 404):
                        raise RuntimeError("Public media access did not match publication state")
                    history = client.get(
                        f"/v1/submissions/{submission_id}/audit", headers=operator_headers
                    )
                    history.raise_for_status()
                    records.append(
                        {
                            "scenario": scenario.value,
                            "state": status["state"],
                            "verdict": status["verdict"],
                            "reason_codes": status["reason_codes"],
                            "public_media_status": public.status_code,
                            "audit_events": len(history.json()["events"]),
                            "duplicate_upload_same_id": True,
                        }
                    )
    result = {
        "label": "workflow verification, not ML evidence",
        "mode": "framework_mock",
        "policy_version": settings.policy_version,
        "model_version": settings.model_version,
        "config_sha256": settings.config_sha256,
        "scenarios": records,
    }
    if report is not None:
        with operation("writing the requested report"):
            report.parent.mkdir(parents=True, exist_ok=True)
            with report.open("xb") as stream:
                stream.write((json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    label_demo = commands.add_parser(
        "label-demo", help="Persistent score-free admitted-fixture practice workspace"
    )
    label_demo.add_argument("--workspace", type=Path)
    label_demo.add_argument("--port", type=int)
    label_demo.add_argument("--no-browser", action="store_true")
    label_demo.add_argument("--diagnose", action="store_true")
    browser_demo = commands.add_parser(
        "ui-demo", help="Temporary one-command browser workflow demo"
    )
    browser_demo.add_argument("--port", type=int, default=8001)
    browser_demo.add_argument("--no-browser", action="store_true")
    browser_demo.add_argument("--diagnose", action="store_true")
    browser_demo.add_argument(
        "--breastfeeding-reference",
        type=Path,
        metavar="IMAGE",
        help="Use one confirmed breastfeeding image as an exact demo reference",
    )
    browser_demo.add_argument(
        "--detector",
        choices=("mock", "local", "exposure", "general"),
        default="mock",
        help="local/exposure checks visible anatomy; general runs the legacy NSFW model",
    )
    for name in ("api", "serve"):
        command = commands.add_parser(name)
        command.add_argument("--port", type=int, default=8000)
        command.add_argument("--diagnose", action="store_true")
    worker = commands.add_parser("worker")
    worker.add_argument("--diagnose", action="store_true")
    demo = commands.add_parser("demo")
    demo.add_argument("--report", type=Path)
    demo.add_argument("--diagnose", action="store_true")
    demo.add_argument(
        "--temp-dir", type=Path, help="Optional writable parent for temporary demo data"
    )
    migration = commands.add_parser(
        "migrate", help="Offline schema-1/2/3/4 to schema-5 migration; stop API/worker first"
    )
    migration.add_argument("--backup", type=Path, required=True)
    migration.add_argument("--diagnose", action="store_true")
    maintenance = commands.add_parser(
        "maintenance", help="Offline fixture-store maintenance; stop API/worker first"
    )
    maintenance.add_argument(
        "action",
        choices=[
            "register",
            "status",
            "reset",
            "backup",
            "adopt-backup",
            "verify-backup",
            "cleanup-backup",
            "refresh",
            "recover-lock",
        ],
    )
    maintenance.add_argument(
        "--offline", action="store_true", required=True, help="Confirm API and worker are stopped"
    )
    maintenance.add_argument("--instance")
    maintenance.add_argument("--backup", type=Path)
    maintenance.add_argument("--directory", type=Path)
    maintenance.add_argument(
        "--apply", action="store_true", help="Explicitly apply the printed reset/cleanup target"
    )
    maintenance.add_argument("--task")
    maintenance.add_argument("--revision", type=int)
    maintenance.add_argument("--generation", type=int)
    maintenance.add_argument("--old-policy-sha256")
    maintenance.add_argument("--command-id")
    maintenance.add_argument("--lock-sha256")
    maintenance.add_argument("--diagnose", action="store_true")
    args = parser.parse_args()
    try:
        if args.diagnose:
            print(
                json.dumps(
                    {
                        "python": sys.executable,
                        "base_python": getattr(sys, "_base_executable", None),
                    },
                    indent=2,
                ),
                file=sys.stderr,
            )
        if args.command == "demo":
            print(json.dumps(demonstrate(args.report, args.temp_dir), indent=2))
            return
        if args.command == "label-demo":
            from airlock.labeling_app import launch as launch_labels

            launch_labels(args.workspace, args.port, open_browser=not args.no_browser)
            return
        if args.command in ("api", "serve", "ui-demo") and not 1 <= args.port <= 65535:
            raise ValueError("Invalid loopback port")
        if args.command == "ui-demo":
            from airlock.browser_demo import launch

            detector = {"local": "exposure", "general": "local"}.get(args.detector, args.detector)
            launch(
                args.port,
                open_browser=not args.no_browser,
                detector=detector,
                breastfeeding_reference=args.breastfeeding_reference,
            )
            return
        settings = load_settings()
        if args.command == "maintenance":
            from airlock import maintenance as operations

            if args.action == "register":
                result = operations.register(settings)
            elif args.action == "status":
                result = operations.status(settings)
            elif args.action == "recover-lock":
                result = operations.recover_lock(
                    settings, args.instance, args.lock_sha256, apply=args.apply
                )
            elif args.action == "backup":
                result = operations.backup(settings)
            elif args.action == "adopt-backup":
                if not args.instance or not args.backup:
                    raise ValueError("Expected instance and original backup required")
                result = operations.adopt_backup(settings, args.backup, args.instance)
            elif args.action == "reset":
                if not args.instance:
                    raise ValueError("Expected instance required")
                result = operations.reset(settings, args.instance, apply=args.apply)
            elif args.action in ("verify-backup", "cleanup-backup"):
                if not args.instance or not args.directory:
                    raise ValueError("Instance and exact directory required")
                result = (
                    operations.verify_backup(settings, args.directory, args.instance)
                    if args.action == "verify-backup"
                    else operations.cleanup_backup(
                        settings, args.directory, args.instance, apply=args.apply
                    )
                )
            else:
                if not all(
                    value is not None
                    for value in (
                        args.task,
                        args.revision,
                        args.generation,
                        args.old_policy_sha256,
                        args.command_id,
                    )
                ):
                    raise ValueError("Task, revision, generation, old hash and command ID required")
                result = operations.refresh(
                    settings,
                    args.task,
                    args.revision,
                    args.generation,
                    args.old_policy_sha256,
                    args.command_id,
                )
            print(json.dumps(result, indent=2))
            return
        if args.command == "migrate":
            from airlock.schema import migrate

            print(json.dumps(migrate(settings, args.backup), indent=2))
            return
        if args.command == "api":
            concurrency = os.environ.get("AIRLOCK_API_LIMIT_CONCURRENCY")
            if concurrency is not None and (
                not concurrency.isascii()
                or not concurrency.isdigit()
                or not 2 <= int(concurrency) <= 256
            ):
                raise ValueError("Invalid API concurrency bound")
            local_author_port = os.environ.get("AIRLOCK_LOCAL_AUTHOR_PORT")
            if local_author_port is not None and local_author_port != str(args.port):
                raise ValueError("Direct author access must match the loopback API port")
            uvicorn.run(
                create_app(settings, local_author_port=args.port if local_author_port else None),
                host="127.0.0.1",
                port=args.port,
                access_log=False,
                log_level="warning",
                limit_concurrency=int(concurrency) if concurrency is not None else None,
                proxy_headers=False,
            )
        elif args.command == "worker":
            asyncio.run(Worker(Store(settings)).run())
        else:
            with services(args.port, dict(os.environ)) as processes:
                with httpx.Client(
                    base_url=f"http://127.0.0.1:{args.port}",
                    timeout=settings.http_seconds,
                    trust_env=False,
                ) as client:
                    wait_for_api(client, processes, settings)
                print(f"Fixture-only API and worker running at http://127.0.0.1:{args.port}")
                while all(process.poll() is None for process in processes):
                    time.sleep(settings.poll_seconds)
                raise RuntimeError("A local service exited; both services have been stopped")
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, RuntimeError, httpx.HTTPError, sqlite3.Error) as error:
        if args.diagnose:
            traceback.print_exception(error)
        from airlock.schema import MigrationRequired

        guidance = ""
        if isinstance(error, MigrationRequired):
            guidance = "Stop API/worker, then run: python -m airlock migrate --backup PATH. See docs/PHASE2_RUNBOOK.md.\n"
        parser.exit(1, failure_message(error) + guidance)


if __name__ == "__main__":
    main()
