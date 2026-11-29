"""Supervise a private loopback fixture service or explicit image review pilot.

No cloud deployment or public listener. Requires explicit dedicated data/runtime
paths and existing credentials. The image pilot checks the local detector before
starting either service process and leaves moderation decisions to reviewers.
SIGINT/SIGTERM stop owned children. A supervisor crash needs host process-group
management (the supplied systemd template uses KillMode=control-group).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import signal
import sqlite3
import stat
import sys
import threading
import time
import uuid
from contextlib import closing, contextmanager, suppress
from pathlib import Path

import httpx
import yaml

from airlock.__main__ import services, wait_for_api
from airlock.config import ROOT, Settings, StrictLoader, load_settings
from airlock.domain import Scenario, State
from airlock.observability import Monitor
from airlock.storage_paths import validate_data_directory
from airlock.store import Claim


def verify_image_detector(settings: Settings) -> None:
    """Exercise the bounded real inference path without a Store or any user media."""
    from PIL import Image

    from airlock.local_detector import ExposureDetector

    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "#6e9270").save(buffer, format="PNG")
    media = buffer.getvalue()
    claim = Claim(
        job_id=0,
        submission_id="startup-probe",
        lease_token="startup-probe",
        scenario=Scenario.HOLD,
        config_sha256=settings.config_sha256,
        media_sha256=hashlib.sha256(media).hexdigest(),
        media=media,
    )
    outcome = asyncio.run(ExposureDetector(settings).scan(claim))
    expected = State.APPROVED if settings.image_pilot_auto else State.HELD
    if outcome.evidence is None or outcome.state != expected:
        raise RuntimeError("IMAGE_PILOT_LOCAL_DETECTOR_UNAVAILABLE")


def prepare_auto_exposure_store(settings: Settings) -> None:
    from airlock.maintenance import DB, LOCK
    from airlock.schema import image_pilot_routing_schema_ready, upgrade_image_pilot_routing
    from scripts.deployment_preflight import regular
    from scripts.image_pilot_backup import backup

    path = settings.data_dir / DB
    if not path.exists():
        return
    regular(path)
    if (settings.data_dir / LOCK).exists():
        raise ValueError("Stop maintenance before changing image pilot routing")
    with closing(sqlite3.connect(path, timeout=settings.sqlite_seconds)) as connection:
        if image_pilot_routing_schema_ready(connection):
            return
        if connection.execute("SELECT 1 FROM jobs WHERE status!='done' LIMIT 1").fetchone():
            raise ValueError("Finish existing scans before changing image pilot routing")
        if settings.image_pilot_review_sha256 is None:
            raise ValueError("Missing image pilot review-only identity")
        review_profile = settings.image_pilot_profile(settings.image_pilot_review_sha256)
        snapshot = settings.data_dir.parent / f"before-exposure-routing-{uuid.uuid4().hex}.sqlite3"
        backup(review_profile, snapshot)
        upgrade_image_pilot_routing(connection)


def configuration(environment: dict[str, str]) -> dict:
    path = Path(environment.get("AIRLOCK_STAGING_CONFIG") or ROOT / "configs/staging.yaml")
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("STAGING_CONFIG_INVALID")
    value = yaml.load(raw, Loader=StrictLoader)
    expected = {
        "readiness_timeout_seconds": (1, 300),
        "monitor_interval_seconds": (0.1, 30),
        "unhealthy_checks_before_exit": (1, 20),
        "api_limit_concurrency": (2, 256),
    }
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "limits"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or not isinstance(value["limits"], dict)
        or set(value["limits"]) != set(expected)
    ):
        raise ValueError("STAGING_CONFIG_INVALID")
    for key, (minimum, maximum) in expected.items():
        number = value["limits"][key]
        if (
            type(number) not in (int, float)
            or not minimum <= number <= maximum
            or (
                key in {"unhealthy_checks_before_exit", "api_limit_concurrency"}
                and type(number) is not int
            )
        ):
            raise ValueError("STAGING_CONFIG_INVALID")
    return value["limits"]


def private_parent(path: Path) -> None:
    if not path.is_absolute() or path.absolute() != path.resolve():
        raise ValueError("STAGING_PATH_INVALID")
    for candidate in (path, *path.parents):
        if candidate.exists() or candidate.is_symlink():
            info = candidate.lstat()
            if candidate.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
            ):
                raise ValueError("STAGING_PATH_INVALID")
    if not path.parent.is_dir():
        raise ValueError("STAGING_PARENT_REQUIRED")
    if os.name == "posix" and path.parent.stat().st_mode & 0o077:
        raise ValueError("STAGING_PRIVATE_PARENT_REQUIRED")


def validate_environment(environment: dict[str, str], *, image_pilot: bool = False) -> Settings:
    if environment.get("AIRLOCK_IMAGE_PILOT") != ("1" if image_pilot else None):
        raise ValueError("STAGING_PROFILE_MISMATCH")
    required = ("AIRLOCK_DATA_DIR", "AIRLOCK_REVOCATIONS_FILE", "AIRLOCK_HEARTBEAT_FILE")
    if any(not environment.get(name) for name in required):
        raise ValueError("STAGING_EXPLICIT_PATHS_REQUIRED")
    if environment.get("AIRLOCK_UI_DEMO_PORT"):
        raise ValueError("STAGING_DEMO_BOOTSTRAP_REFUSED")
    paths = [Path(environment[name]) for name in required]
    for path in paths:
        private_parent(path)
    data, revocations, heartbeat = paths
    credential_paths = {revocations, revocations.with_name(revocations.name + ".lock")}
    signal_paths = {heartbeat, heartbeat.with_name(heartbeat.name + ".supervisor.lock")}
    if (
        revocations.is_relative_to(data)
        or heartbeat.is_relative_to(data)
        or not credential_paths.isdisjoint(signal_paths)
    ):
        raise ValueError("STAGING_PATH_OVERLAP")
    validate_data_directory(data)
    settings = load_settings(env=environment)
    if image_pilot:
        if (
            settings.mode != "experimental_local"
            or not settings.images.enabled
            or not settings.exposure
            or not settings.review.enabled
            or settings.video.enabled
            or not any(actor.role == "reviewer" for _, actor in settings.credentials)
        ):
            raise ValueError("IMAGE_PILOT_IMAGES_AND_REVIEW_REQUIRED")
    elif settings.mode != "framework_mock" or settings.images.enabled or settings.video.enabled:
        raise ValueError("STAGING_FIXTURE_MODE_REQUIRED")
    for token, actor in settings.credentials:
        if settings.actor(token) != actor:
            raise ValueError("STAGING_ACTIVE_CREDENTIALS_REQUIRED")
    Monitor(settings, environment)  # Validate opt-in monitoring metadata, without writing a signal.
    return settings


@contextmanager
def owned_lock(path: Path):
    private_parent(path)
    content = json.dumps(
        {"pid": os.getpid(), "nonce": __import__("secrets").token_hex(32)}
    ).encode()
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
        yield
    finally:
        # Never delete a replacement lock. Stale locks need explicit operator review.
        with suppress(FileNotFoundError):
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and not (
                getattr(info, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
            ):
                with path.open("rb") as stream:
                    owned = stream.read(len(content) + 1) == content
                if owned:
                    path.unlink()


def supervisor(
    port: int,
    environment: dict[str, str],
    stop: threading.Event,
    *,
    image_pilot: bool = False,
    local_author: bool = False,
    auto_exposure: bool = False,
) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("STAGING_PORT_INVALID")
    if "AIRLOCK_LOCAL_AUTHOR_PORT" in environment or (local_author and not image_pilot):
        raise ValueError("STAGING_LOCAL_AUTHOR_REQUIRES_IMAGE_PILOT")
    if "AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE" in environment or (auto_exposure and not image_pilot):
        raise ValueError("STAGING_AUTO_EXPOSURE_REQUIRES_IMAGE_PILOT")
    if image_pilot:
        environment = {"AIRLOCK_IMAGE_PILOT": "1", **environment}
    if auto_exposure:
        environment["AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE"] = "1"
    limits = configuration(environment)
    settings = validate_environment(environment, image_pilot=image_pilot)
    environment = {
        **environment,
        "AIRLOCK_API_LIMIT_CONCURRENCY": str(limits["api_limit_concurrency"]),
    }
    if local_author:
        environment["AIRLOCK_LOCAL_AUTHOR_PORT"] = str(port)
    lock = Path(environment["AIRLOCK_HEARTBEAT_FILE"])
    lock = lock.with_name(lock.name + ".supervisor.lock")
    with owned_lock(lock):
        if image_pilot:
            verify_image_detector(settings)
        if auto_exposure:
            prepare_auto_exposure_store(settings)
        if stop.is_set():
            return
        with (
            services(port, environment) as processes,
            httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=settings.http_seconds, trust_env=False
            ) as client,
        ):
            wait_for_api(client, processes, settings)
            headers = {"Authorization": "Bearer " + environment["AIRLOCK_OPERATOR_TOKEN"]}

            def ready() -> bool:
                if any(process.poll() is not None for process in processes):
                    raise RuntimeError("STAGING_CHILD_EXITED")
                try:
                    response = client.get("/v1/operator/readiness", headers=headers)
                    if response.status_code != 200:
                        return False
                    body = response.json()
                    return isinstance(body, dict) and body.get("ready") is True
                except (httpx.HTTPError, ValueError):
                    return False

            deadline = time.monotonic() + limits["readiness_timeout_seconds"]
            while not ready():
                if stop.wait(limits["monitor_interval_seconds"]):
                    return
                if time.monotonic() >= deadline:
                    raise RuntimeError("STAGING_NOT_READY")
            service = "image review pilot" if image_pilot else "fixture service"
            print(f"Private {service} ready on loopback.", flush=True)
            failures = 0
            while not stop.wait(limits["monitor_interval_seconds"]):
                failures = 0 if ready() else failures + 1
                if failures >= limits["unhealthy_checks_before_exit"]:
                    raise RuntimeError("STAGING_READINESS_LOST")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--image-pilot", action="store_true")
    parser.add_argument(
        "--local-author", action="store_true", help="Allow direct local image uploads"
    )
    parser.add_argument(
        "--auto-exposure", action="store_true", help="Enable experimental three-way image routing"
    )
    args = parser.parse_args(argv)
    stop = threading.Event()
    previous = {}
    for signum in (signal.SIGINT, signal.SIGTERM):
        previous[signum] = signal.signal(signum, lambda *_: stop.set())
    try:
        supervisor(
            args.port,
            dict(os.environ),
            stop,
            image_pilot=args.image_pilot,
            local_author=args.local_author,
            auto_exposure=args.auto_exposure,
        )
        return 0
    except (ValueError, RuntimeError, OSError, httpx.HTTPError, yaml.YAMLError):
        # Libraries may include environment/path details in exception messages.
        print(
            "Private service refused or stopped; inspect configuration and readiness.",
            file=sys.stderr,
        )
        return 1
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    raise SystemExit(main())
