"""Opt-in local worker signals and operator-only bounded database aggregates.

A fresh signal means a matching worker completed an iteration recently. It does
not prove process identity, independent custody, detector quality or capacity.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import stat
import time
import uuid
from pathlib import Path
from typing import Callable, Mapping

import yaml
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from airlock.config import ROOT, Settings, StrictLoader
from airlock.domain import State, WorkflowError
from airlock.schema import CURRENT_SCHEMA
from airlock.store import Store

STATES = {"ready", "blocked", "storage_error"}
FIELDS = {
    "schema_version",
    "data_sha256",
    "config_sha256",
    "instance_sha256",
    "observed_at",
    "state",
}


def regular_path(path: Path, *, absent_leaf: bool = False) -> None:
    """Reject links/reparse ancestors without creating or repairing anything."""
    if path != path.absolute() or path.resolve() != path:
        raise ValueError("Invalid monitoring path")
    for candidate in (path, *path.parents):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            if absent_leaf and candidate == path:
                continue
            raise ValueError("Missing monitoring directory") from None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
        ):
            raise ValueError("Invalid monitoring path")
        if candidate == path:
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Expected monitoring file")
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError("Invalid monitoring ancestor")


def configuration(path: Path) -> dict:
    regular_path(path.absolute())
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("Monitoring configuration too large")
    value = yaml.load(raw, Loader=StrictLoader)
    names = {
        "heartbeat_max_bytes",
        "heartbeat_min_interval_seconds",
        "heartbeat_max_age_seconds",
        "heartbeat_future_tolerance_seconds",
        "database_query_seconds",
        "database_max_progress_callbacks",
        "database_progress_instructions",
    }
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "limits"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or not isinstance(value["limits"], dict)
        or set(value["limits"]) != names
    ):
        raise ValueError("Invalid monitoring configuration")
    limits = value["limits"]
    ceilings = {
        "heartbeat_max_bytes": 65536,
        "heartbeat_min_interval_seconds": 60,
        "heartbeat_max_age_seconds": 86400,
        "heartbeat_future_tolerance_seconds": 60,
        "database_query_seconds": 30,
        "database_max_progress_callbacks": 1000000,
        "database_progress_instructions": 1000000,
    }
    for key, number in limits.items():
        if type(number) not in (int, float) or not 0 < number <= ceilings[key]:
            raise ValueError("Invalid monitoring limit")
    for name in (
        "heartbeat_max_bytes",
        "database_max_progress_callbacks",
        "database_progress_instructions",
    ):
        if type(limits[name]) is not int:
            raise ValueError("Invalid integer monitoring limit")
    if not 512 <= limits["heartbeat_max_bytes"] <= 65536:
        raise ValueError("Unsupported heartbeat bound")
    if limits["heartbeat_min_interval_seconds"] >= limits["heartbeat_max_age_seconds"]:
        raise ValueError("Heartbeat interval must be shorter than freshness limit")
    return limits


def unique_fields(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate signal field")
        result[key] = value
    return result


def valid_timestamp(value: object) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


class Monitor:
    def __init__(
        self,
        settings: Settings,
        env: Mapping[str, str] | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        environment = os.environ if env is None else env
        self.settings, self.clock = settings, clock
        self._published_at: float | None = None
        self._published_state: str | None = None
        self.limits = configuration(
            Path(
                environment.get("AIRLOCK_OBSERVABILITY_CONFIG")
                or ROOT / "configs/observability.yaml"
            )
        )
        configured = environment.get("AIRLOCK_HEARTBEAT_FILE")
        self.path = Path(configured).absolute() if configured else None
        self.data_sha256 = hashlib.sha256(str(settings.data_dir.resolve()).encode()).hexdigest()
        self.instance_sha256 = hashlib.sha256(
            environment.get("AIRLOCK_INSTANCE_NONCE", "").encode()
        ).hexdigest()
        if self.path:
            if self.path.is_relative_to(settings.data_dir.resolve()):
                raise ValueError("Heartbeat must be outside moderation storage")
            if self.path.parent in {ROOT, Path.home(), Path(self.path.anchor)}:
                raise ValueError("Heartbeat needs a dedicated runtime directory")
            regular_path(self.path, absent_leaf=True)
            self._privacy()

    def _privacy(self) -> None:
        if self.path is None or os.name != "posix":
            return
        if self.path.parent.stat().st_mode & 0o077:
            raise ValueError("Heartbeat parent must be private")
        if self.path.exists() and self.path.stat().st_mode & 0o077:
            raise ValueError("Heartbeat file must be private")

    def _read(self) -> dict:
        if self.path is None:
            raise ValueError("Monitoring disabled")
        regular_path(self.path)
        self._privacy()
        with self.path.open("rb") as stream:
            raw = stream.read(self.limits["heartbeat_max_bytes"] + 1)
        if len(raw) > self.limits["heartbeat_max_bytes"]:
            raise ValueError("Signal too large")
        try:
            value = json.loads(raw, object_pairs_hook=unique_fields)
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError("Invalid signal JSON") from None
        if (
            not isinstance(value, dict)
            or set(value) != FIELDS
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
            or type(value["state"]) is not str
            or value["state"] not in STATES
            or not valid_timestamp(value["observed_at"])
        ):
            raise ValueError("Invalid signal")
        for key in ("data_sha256", "config_sha256", "instance_sha256"):
            digest = value[key]
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)
            ):
                raise ValueError("Invalid signal identity")
        return value

    def publish(self, state: str = "ready") -> None:
        if self.path is None:
            return
        if state not in STATES:
            raise ValueError("Invalid worker state")
        if (
            state == self._published_state
            and self._published_at is not None
            and time.monotonic() - self._published_at
            < self.limits["heartbeat_min_interval_seconds"]
        ):
            return
        regular_path(self.path, absent_leaf=True)
        self._privacy()
        if self.path.exists():
            previous = self._read()
            if previous["data_sha256"] != self.data_sha256:
                raise ValueError("Refused unrelated heartbeat replacement")
            if previous["config_sha256"] != self.settings.config_sha256:
                try:
                    self.settings.image_pilot_profile(previous["config_sha256"])
                except ValueError:
                    raise ValueError("Refused unrelated heartbeat replacement") from None
        value = {
            "schema_version": 1,
            "data_sha256": self.data_sha256,
            "config_sha256": self.settings.config_sha256,
            "instance_sha256": self.instance_sha256,
            "observed_at": self.clock(),
            "state": state,
        }
        if not valid_timestamp(value["observed_at"]):
            raise ValueError("Invalid worker clock")
        raw = (json.dumps(value, sort_keys=True) + "\n").encode()
        if len(raw) > self.limits["heartbeat_max_bytes"]:
            raise ValueError("Signal exceeds configured bound")
        temporary = self.path.with_name(self.path.name + ".new-" + uuid.uuid4().hex)
        descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            for attempt in range(3):
                regular_path(self.path, absent_leaf=True)
                try:
                    os.replace(temporary, self.path)
                    break
                except PermissionError as error:
                    # A Windows readiness reader can briefly block replacement.
                    if attempt == 2 or getattr(error, "winerror", None) not in (5, 32, 33):
                        raise
                    time.sleep(0.02)
            self._published_at, self._published_state = time.monotonic(), state
        finally:
            if temporary.exists():
                temporary.unlink()

    def signal(self) -> str:
        if self.path is None:
            return "DISABLED"
        try:
            value = self._read()
            if (
                value["data_sha256"] != self.data_sha256
                or value["config_sha256"] != self.settings.config_sha256
                or value["instance_sha256"] != self.instance_sha256
            ):
                return "IDENTITY_MISMATCH"
            now = self.clock()
            if not valid_timestamp(now):
                return "CLOCK_INVALID"
            age = now - value["observed_at"]
            if not math.isfinite(age) or age < -self.limits["heartbeat_future_tolerance_seconds"]:
                return "CLOCK_INVALID"
            if age > self.limits["heartbeat_max_age_seconds"]:
                return "STALE"
            return "RECENT_COMPLETED_ITERATION" if value["state"] == "ready" else "WORKER_DEGRADED"
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            return "UNAVAILABLE_OR_INVALID"

    def snapshot(self, store: Store, *, metrics: bool = False) -> dict:
        result = {
            "ready": False,
            "database_queryable": False,
            "monitoring_enabled": self.path is not None,
            "worker_signal": self.signal(),
            "scope": "local runtime signal; not production capacity, detector validation or process proof",
        }
        try:
            with store.connection() as connection:
                connection.execute("PRAGMA query_only=ON")
                connection.execute(
                    "PRAGMA busy_timeout="
                    + str(max(1, int(self.limits["database_query_seconds"] * 1000)))
                )
                start, callbacks = time.monotonic(), 0

                def bounded_query() -> int:
                    nonlocal callbacks
                    callbacks += 1
                    return int(
                        callbacks > self.limits["database_max_progress_callbacks"]
                        or time.monotonic() - start > self.limits["database_query_seconds"]
                    )

                connection.set_progress_handler(
                    bounded_query, self.limits["database_progress_instructions"]
                )
                connection.execute("BEGIN")
                if connection.execute("PRAGMA user_version").fetchone()[0] != CURRENT_SCHEMA:
                    raise ValueError("Unexpected schema")
                connection.execute("SELECT id,status FROM jobs LIMIT 1").fetchone()
                if metrics:
                    states = {state.value: 0 for state in State}
                    jobs = {name: 0 for name in ("pending", "running", "done")}
                    for row in connection.execute(
                        "SELECT state,count(*) FROM submissions GROUP BY state"
                    ):
                        if row[0] not in states:
                            raise ValueError("Unexpected state")
                        states[row[0]] = row[1]
                    for row in connection.execute(
                        "SELECT status,count(*) FROM jobs GROUP BY status"
                    ):
                        if row[0] not in jobs:
                            raise ValueError("Unexpected job status")
                        jobs[row[0]] = row[1]
                    result["submissions_by_state"] = states
                    result["jobs_by_status"] = jobs
                result["database_queryable"] = True
                result["ready"] = result["worker_signal"] == "RECENT_COMPLETED_ITERATION"
        except (sqlite3.Error, WorkflowError, ValueError, OSError):
            # Fixed failure output: never echo DB errors, file paths or media.
            result.pop("submissions_by_state", None)
            result.pop("jobs_by_status", None)
        return result


def install_routes(app: FastAPI, store: Store) -> None:
    monitor = Monitor(store.settings)
    app.state.monitor = monitor

    def operator(request: Request) -> None:
        if request.state.actor.role != "operator":
            raise WorkflowError("OPERATOR_REQUIRED", 403)

    @app.get("/v1/operator/readiness")
    def readiness(request: Request) -> JSONResponse:
        operator(request)
        result = monitor.snapshot(store)
        return JSONResponse(result, status_code=200 if result["ready"] else 503)

    @app.get("/v1/operator/metrics")
    def metrics(request: Request) -> JSONResponse:
        operator(request)
        result = monitor.snapshot(store, metrics=True)
        return JSONResponse(result, status_code=200 if result["database_queryable"] else 503)
