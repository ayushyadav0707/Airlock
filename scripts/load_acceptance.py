"""Bounded concurrent acceptance on a disposable local color-fixture service.

There is no target URL or existing-store option. The script starts its own
loopback API and worker, uses memory-only synthetic credentials and removes its
temporary store. Upload-request latency percentiles describe this finite local
sample, not moderation latency, classifier accuracy or production capacity.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

from airlock.__main__ import demo_storage, services, wait_for_api
from airlock.config import ROOT, StrictLoader, load_settings
from airlock.credentials import initialize
from scripts.staging_service import configuration as staging_configuration

EXPECTED = {
    "approve": "PUBLISHED",
    "hold": "HELD",
    "reject": "REJECTED",
    "error": "HELD",
    "timeout": "HELD",
}


class AcceptanceError(RuntimeError):
    """Only fixed, credential-free invariant codes are raised by this script."""


def require(condition: bool, code: str) -> None:
    if not condition:
        raise AcceptanceError(code)


def percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile, with an explicit finite nonempty denominator."""
    if (
        not values
        or isinstance(fraction, bool)
        or not isinstance(fraction, (int, float))
        or not math.isfinite(fraction)
        or not 0 < fraction <= 1
    ):
        raise ValueError("INVALID_PERCENTILE_INPUT")
    if any(
        isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0
        for x in values
    ):
        raise ValueError("INVALID_LATENCY_SAMPLE")
    return sorted(values)[math.ceil(fraction * len(values)) - 1]


def read_config(path: Path) -> tuple[dict, str]:
    with path.open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError("LOAD_CONFIG_TOO_LARGE")
    config = yaml.load(raw, Loader=StrictLoader)
    fields = {
        "schema_version",
        "authors",
        "scenarios",
        "copies_per_upload",
        "concurrency",
        "request_timeout_seconds",
        "drain_timeout_seconds",
        "poll_seconds",
    }
    if not isinstance(config, dict) or set(config) != fields:
        raise ValueError("INVALID_LOAD_CONFIG_FIELDS")
    # Safety envelope prevents this local diagnostic from becoming a stress tool.
    # There is no external target argument; even altered configs stay bounded.
    if type(config["schema_version"]) is not int or config["schema_version"] != 1:
        raise ValueError("INVALID_LOAD_SCHEMA")
    if type(config["authors"]) is not int or config["authors"] != 2:
        raise ValueError("TWO_SYNTHETIC_AUTHORS_REQUIRED")
    if config["scenarios"] != list(EXPECTED):
        raise ValueError("ALL_CANONICAL_SCENARIOS_REQUIRED")
    for field, low, high in (("copies_per_upload", 2, 5), ("concurrency", 2, 8)):
        if type(config[field]) is not int or not low <= config[field] <= high:
            raise ValueError("INVALID_BOUNDED_WORKLOAD")
    for field, low, high in (
        ("request_timeout_seconds", 1, 10),
        ("drain_timeout_seconds", 5, 120),
        ("poll_seconds", 0.05, 1),
    ):
        value = config[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("INVALID_LOAD_DEADLINE")
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError("INVALID_LOAD_DEADLINE")
    return config, hashlib.sha256(raw).hexdigest()


def unique_uploads(
    rows: list[tuple[int, str, str, int]], copies: int
) -> dict[tuple[int, str], str]:
    """Require every accepted retry group to resolve to one distinct submission."""
    grouped: dict[tuple[int, str], list[str]] = {}
    for author, scenario, identifier, status in rows:
        require(status == 202 and bool(identifier), "UPLOAD_REQUEST_FAILED")
        grouped.setdefault((author, scenario), []).append(identifier)
    require(set(grouped) == {(a, s) for a in range(2) for s in EXPECTED}, "UPLOAD_GROUP_MISSING")
    for identifiers in grouped.values():
        require(len(identifiers) == copies, "UPLOAD_COPY_COUNT_MISMATCH")
        require(len(set(identifiers)) == 1, "DUPLICATE_SUBMISSION_CREATED")
    unique = {key: identifiers[0] for key, identifiers in grouped.items()}
    require(len(set(unique.values())) == len(unique), "AUTHOR_OR_SCENARIO_ID_COLLISION")
    return unique


async def exercise(url: str, config: dict, environment: dict, settings) -> dict:
    tokens = [environment["AIRLOCK_AUTHOR_TOKEN"], environment["AIRLOCK_SECOND_AUTHOR_TOKEN"]]
    headers = [{"Authorization": "Bearer " + token} for token in tokens]
    media = next(iter(settings.approved_fixtures.values()))
    semaphore = asyncio.Semaphore(config["concurrency"])
    latencies = []
    started = time.monotonic()
    async with httpx.AsyncClient(
        base_url=url,
        timeout=config["request_timeout_seconds"],
        trust_env=False,
        limits=httpx.Limits(max_connections=config["concurrency"]),
    ) as client:

        async def upload(author: int, scenario: str):
            async with semaphore:
                before = time.monotonic()
                response = await client.post(
                    "/v1/submissions",
                    headers={**headers[author], "Idempotency-Key": "shared-" + scenario},
                    files={"file": ("fixture.ppm", media)},
                    data={"scenario": scenario},
                )
                latencies.append((time.monotonic() - before) * 1000)
                identifier = response.json().get("id", "") if response.status_code == 202 else ""
                return author, scenario, identifier, response.status_code

        rows = await asyncio.gather(
            *(
                upload(author, scenario)
                for author in range(config["authors"])
                for scenario in config["scenarios"]
                for _ in range(config["copies_per_upload"])
            )
        )
        upload_seconds = time.monotonic() - started
        unique = unique_uploads(rows, config["copies_per_upload"])
        deadline = time.monotonic() + config["drain_timeout_seconds"]
        while True:
            states = {}
            for (author, scenario), identifier in unique.items():
                response = await client.get(
                    f"/v1/submissions/{identifier}", headers=headers[author]
                )
                require(response.status_code == 200, "OWNER_STATUS_UNAVAILABLE")
                states[(author, scenario)] = response.json()["state"]
            if all(states[key] == EXPECTED[key[1]] for key in unique):
                break
            require(time.monotonic() < deadline, "QUEUE_DRAIN_DEADLINE_EXCEEDED")
            await asyncio.sleep(config["poll_seconds"])
        drain_seconds = time.monotonic() - started - upload_seconds
        isolation_checks = 0
        private_checks = 0
        for (author, scenario), identifier in unique.items():
            other = headers[1 - author]
            for suffix in ("", "/media"):
                response = await client.get(f"/v1/submissions/{identifier}{suffix}", headers=other)
                require(response.status_code == 404, "CROSS_AUTHOR_PRIVATE_ACCESS")
                isolation_checks += 1
            response = await client.post(f"/v1/submissions/{identifier}/publish", headers=other)
            require(response.status_code == 404, "CROSS_AUTHOR_PUBLICATION_ACCESS")
            isolation_checks += 1
            public = await client.get(f"/v1/published/{identifier}/media")
            if scenario == "approve":
                require(
                    public.status_code == 200 and public.content == media, "APPROVED_MEDIA_MISMATCH"
                )
            else:
                require(public.status_code == 404, "UNAPPROVED_PUBLIC_MEDIA")
                response = await client.post(
                    f"/v1/submissions/{identifier}/publish", headers=headers[author]
                )
                require(response.status_code == 409, "UNAPPROVED_PUBLICATION_ACCEPTED")
                private_checks += 1
        conflict = await client.post(
            "/v1/submissions",
            headers={**headers[0], "Idempotency-Key": "shared-approve"},
            files={"file": ("fixture.ppm", media)},
            data={"scenario": "hold"},
        )
        require(conflict.status_code == 409, "IDEMPOTENCY_CONFLICT_ACCEPTED")
        require(
            (await client.get(f"/v1/submissions/{next(iter(unique.values()))}")).status_code == 401,
            "UNAUTHENTICATED_PRIVATE_ACCESS",
        )
        with closing(
            sqlite3.connect((settings.data_dir / "airlock.sqlite3").as_uri() + "?mode=ro", uri=True)
        ) as connection:
            queued = connection.execute(
                "SELECT COUNT(*) FROM jobs WHERE status!='done'"
            ).fetchone()[0]
            total = connection.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
            decisions = connection.execute(
                "SELECT COUNT(*) FROM decision_history WHERE source='automatic'"
            ).fetchone()[0]
        require(
            queued == 0 and total == len(unique) and decisions == len(unique),
            "DURABLE_QUEUE_OR_DECISION_MISMATCH",
        )
        return {
            "upload_request_count": len(rows),
            "successful_upload_responses": sum(row[3] == 202 for row in rows),
            "upload_failure_count": sum(row[3] != 202 for row in rows),
            "unique_submission_count": total,
            "automatic_decision_count": decisions,
            "queue_remaining_count": queued,
            "upload_request_latency_ms": {
                "sample_count": len(latencies),
                "method": "nearest rank",
                "p50": round(percentile(latencies, 0.5), 6),
                "p95": round(percentile(latencies, 0.95), 6),
                "maximum": round(max(latencies), 6),
            },
            "concurrent_upload_elapsed_seconds": round(upload_seconds, 6),
            "post_upload_drain_elapsed_seconds": round(drain_seconds, 6),
            "cross_author_refusals_checked": isolation_checks,
            "held_rejected_failure_publication_refusals_checked": private_checks,
            "idempotency_conflict_refused": True,
            "unauthenticated_private_access_refused": True,
            "terminal_state_counts": {
                state: sum(value == state for value in states.values())
                for state in sorted(set(EXPECTED.values()))
            },
        }


def run(config_path: Path) -> dict:
    config, config_sha = read_config(config_path)
    environment = {
        key: value for key, value in os.environ.items() if not key.upper().startswith("AIRLOCK_")
    }
    environment.update(
        AIRLOCK_AUTHOR_TOKEN=secrets.token_urlsafe(32),
        AIRLOCK_SECOND_AUTHOR_TOKEN=secrets.token_urlsafe(32),
        AIRLOCK_OPERATOR_TOKEN=secrets.token_urlsafe(32),
    )
    with demo_storage(prefix="airlock-load-acceptance-") as temporary:
        runtime = Path(temporary).resolve()
        registry = runtime / "revocations.json"
        initialize(registry)
        environment.update(
            AIRLOCK_DATA_DIR=str(runtime / "data"),
            AIRLOCK_REVOCATIONS_FILE=str(registry),
            AIRLOCK_HEARTBEAT_FILE=str(runtime / "worker.json"),
            AIRLOCK_API_LIMIT_CONCURRENCY=str(
                staging_configuration(environment)["api_limit_concurrency"]
            ),
        )
        settings = load_settings(env=environment)
        require(
            settings.mode == "framework_mock" and not settings.detector.enabled,
            "MOCK_MODE_REQUIRED",
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with services(port, environment) as processes:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=settings.http_seconds, trust_env=False
            ) as client:
                wait_for_api(client, processes, settings)
            observations = asyncio.run(
                exercise(f"http://127.0.0.1:{port}", config, environment, settings)
            )
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=settings.http_seconds, trust_env=False
            ) as client:
                operator = {"Authorization": "Bearer " + environment["AIRLOCK_OPERATOR_TOKEN"]}
                deadline = time.monotonic() + settings.startup_seconds
                while time.monotonic() < deadline:
                    readiness = client.get("/v1/operator/readiness", headers=operator)
                    if readiness.status_code == 200 and readiness.json().get("ready") is True:
                        break
                    time.sleep(settings.poll_seconds)
                else:
                    raise AcceptanceError("WORKER_NOT_READY_AFTER_LOAD")
                metrics = client.get("/v1/operator/metrics", headers=operator)
                require(metrics.status_code == 200, "METRICS_UNAVAILABLE_AFTER_LOAD")
                require(
                    metrics.json()["jobs_by_status"]
                    == {"pending": 0, "running": 0, "done": config["authors"] * len(EXPECTED)},
                    "METRICS_QUEUE_MISMATCH",
                )
                observations["live_revocation_checks_enabled"] = True
                observations["configured_api_concurrency_bound_enabled"] = True
                observations["matching_worker_ready_after_load"] = True
                observations["operator_metrics_match_drained_queue"] = True
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        return {
            "date": datetime.now(timezone.utc).isoformat(),
            "status": "PASSED",
            "scope": "Bounded disposable concurrent local color-fixture acceptance",
            "base_commit": revision,
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "load_config_sha256": config_sha,
            "workload": config,
            "runtime_config_sha256": settings.config_sha256,
            "policy_version": settings.policy_version,
            "model_version": settings.model_version,
            "dataset_versions": ["airlock-harmless-colors:v1"],
            "seed": None,
            "seed_note": "Workload ordering is fixed; identifiers and memory-only tokens are securely random.",
            "observations": observations,
            "owner_store_used": False,
            "external_target_used": False,
            "ml_result_state": "Untested",
            "ml_wording": "No suitable confirmatory evaluation was run.",
            "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "limitations": [
                "Finite single-machine loopback sample; no production throughput or capacity claim.",
                "Upload latencies exclude queue drain and moderation completion; no latency SLO is asserted.",
                "Mock detector fixture outcomes are not real-world accuracy or validation measurements.",
                "Two synthetic authors test ownership boundaries, not a production tenant identity provider.",
            ],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/load_acceptance.yaml")
    parser.add_argument("--report", type=Path, help="New JSON report file; parent must exist")
    args = parser.parse_args()
    try:
        if args.report and args.report.exists():
            raise ValueError("REPORT_ALREADY_EXISTS")
        report = run(args.config)
        raw = json.dumps(report, indent=2) + "\n"
        if args.report:
            with args.report.open("x", encoding="utf8", newline="\n") as stream:
                stream.write(raw)
        print(raw, end="")
    except (
        ValueError,
        RuntimeError,
        OSError,
        sqlite3.Error,
        httpx.HTTPError,
        yaml.YAMLError,
        subprocess.SubprocessError,
    ) as error:
        code = str(error) if isinstance(error, AcceptanceError) else type(error).__name__
        parser.exit(
            1,
            json.dumps({"status": "FAILED", "error_code": code, "success_report_written": False})
            + "\n",
        )


if __name__ == "__main__":
    main()
