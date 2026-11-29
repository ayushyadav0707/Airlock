"""Local operator aggregates and isolated harmless-fixture demonstrations."""

from __future__ import annotations

import asyncio
import hashlib
import math
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Literal

import yaml
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from airlock.config import ROOT, Settings, StrictLoader
from airlock.domain import Outcome, Scenario, State, WorkflowError
from airlock.maintenance import safe_directory
from airlock.storage_paths import canonical_temporary_directory
from airlock.store import Store
from airlock.video import sample_indices
from airlock.worker import Worker


class SamplingBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    frame_count: int
    source_fps: float
    sample_fps: float
    sample_cap: int
    marker_frames: int


class FailureBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case: Literal["error", "timeout", "restart", "duplicate"]


def operator_configuration() -> dict:
    path = ROOT / "configs/operator.yaml"
    with path.open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError("Operator configuration exceeds its bound")
    value = yaml.load(raw, Loader=StrictLoader)
    if not isinstance(value, dict) or set(value) != {
        "schema_version",
        "mode",
        "limits",
        "sampling_defaults",
    }:
        raise ValueError("Invalid operator configuration")
    if (
        type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or value["mode"] != "local_operator_framework"
    ):
        raise ValueError("Unsupported operator mode")
    ceilings = {
        "max_source_frames": 6000,
        "max_source_fps": 120,
        "max_sample_fps": 30,
        "max_samples": 600,
        "max_latency_samples": 10000,
    }
    limits = value["limits"]
    if not isinstance(limits, dict) or set(limits) != set(ceilings):
        raise ValueError("Invalid operator bounds")
    for name, ceiling in ceilings.items():
        if type(limits[name]) is not int or not 1 <= limits[name] <= ceiling:
            raise ValueError("Unsupported operator bound")
    if limits["max_samples"] < 2 or limits["max_source_frames"] < 2:
        raise ValueError("Sampling requires at least two frames")
    defaults = SamplingBody.model_validate(value["sampling_defaults"]).model_dump()
    sampling_summary(defaults, limits)
    return {**value, "sampling_defaults": defaults, "sha256": hashlib.sha256(raw).hexdigest()}


def sampling_summary(values: dict, limits: dict) -> dict:
    """Enumerate a finite start-position grid; never estimate classifier recall."""
    from bisect import bisect_left

    count, marker, cap = values["frame_count"], values["marker_frames"], values["sample_cap"]
    source_fps, sample_fps = values["source_fps"], values["sample_fps"]
    if (
        type(count) is not int
        or not 2 <= count <= limits["max_source_frames"]
        or type(marker) is not int
        or not 1 <= marker <= count
        or type(cap) is not int
        or not 2 <= cap <= limits["max_samples"]
        or any(
            type(v) not in (float, int) or not math.isfinite(v) or v <= 0
            for v in (source_fps, sample_fps)
        )
        or source_fps > limits["max_source_fps"]
        or sample_fps > limits["max_sample_fps"]
        or sample_fps > source_fps
    ):
        raise WorkflowError("INVALID_SAMPLING_INPUT", 422)
    selected = sample_indices(count, source_fps, sample_fps, cap)
    uncapped = sample_indices(count, source_fps, sample_fps, count + 1)
    starts = count - marker + 1
    missed = 0
    for start in range(starts):
        index = bisect_left(selected, start)
        missed += index == len(selected) or selected[index] >= start + marker
    capped = len(uncapped) > cap
    return {
        "scope": "deterministic synthetic temporal sampling demonstration; not classifier recall",
        **values,
        "sample_indices": selected,
        "sample_count": len(selected),
        "marker_start_positions": starts,
        "missed_positions": missed,
        "finite_grid_miss_fraction": missed / starts,
        "frame_cap_applied": capped,
        "continuous_uncapped_reference": None
        if capped
        else max(0.0, 1 - marker * sample_fps / source_fps),
        "reference_note": "Uniform-phase uncapped continuous approximation. Finite boundaries, mandatory first/last frames and frame quantization differ; cap-applied plans have no such reference here.",
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }


def ratio(numerator: int, denominator: int, definition: str) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
        "definition": definition,
    }


def observed_latency(rows: list, available: int) -> dict:
    valid, excluded = [], 0
    for start, end in rows:
        if all(type(v) in (int, float) and math.isfinite(v) for v in (start, end)) and end >= start:
            elapsed = (end - start) * 1000
            if math.isfinite(elapsed):
                valid.append(elapsed)
            else:
                excluded += 1
        else:
            excluded += 1
    valid.sort()

    def percentile(p: float) -> float | None:
        return valid[max(0, math.ceil(len(valid) * p) - 1)] if valid else None

    return {
        "p50_ms": percentile(0.5),
        "p95_ms": percentile(0.95),
        "valid_records": len(valid),
        "excluded_invalid_records": excluded,
        "selected_records": len(rows),
        "available_records": available,
        "truncated_to_recent_records": len(rows) < available,
        "method": "nearest-rank percentiles of observed timestamp differences; not a service benchmark",
    }


def statistics(store: Store, maximum: int) -> dict:
    with store.connection() as connection:
        connection.execute("BEGIN")
        states = {state.value: 0 for state in State}
        states.update(
            {
                r[0]: r[1]
                for r in connection.execute("SELECT state,count(*) FROM submissions GROUP BY state")
            }
        )
        total = sum(states.values())
        held = sum(states[k] for k in ("HELD", "APPEALED", "ESCALATED"))
        rejected = connection.execute(
            "SELECT count(DISTINCT submission_id) FROM decision_history WHERE target='REJECTED'"
        ).fetchone()[0]
        appeals = connection.execute("SELECT count(*) FROM appeals").fetchone()[0]
        decisions = connection.execute(
            """SELECT d.target,count(*) FROM decision_history d
               JOIN review_tasks t ON t.id=d.task_id
               WHERE d.source='human' AND t.kind='appeal' GROUP BY d.target"""
        ).fetchall()
        appeal_decisions = {row[0]: row[1] for row in decisions}
        automatic = "FROM submissions s JOIN decision_history d ON d.submission_id=s.id WHERE d.source='automatic' AND d.sequence=(SELECT min(h.sequence) FROM decision_history h WHERE h.submission_id=s.id AND h.source='automatic')"
        human = (
            "FROM review_tasks t JOIN decision_history d ON d.task_id=t.id WHERE d.source='human'"
        )
        auto_count = connection.execute("SELECT count(*) " + automatic).fetchone()[0]
        human_count = connection.execute("SELECT count(*) " + human).fetchone()[0]
        auto_rows = connection.execute(
            "SELECT s.created_at,d.created_at "
            + automatic
            + " ORDER BY d.created_at DESC,d.id DESC LIMIT ?",
            (maximum,),
        ).fetchall()
        human_rows = connection.execute(
            "SELECT t.created_at,d.created_at "
            + human
            + " ORDER BY d.created_at DESC,d.id DESC LIMIT ?",
            (maximum,),
        ).fetchall()
        events = connection.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    disposition = {
        "APPROVE": states["APPROVED"] + states["PUBLISHED"],
        "REJECT": states["REJECTED"],
        "HOLD": held,
        "REMOVED": states["REMOVED"],
        "PENDING": sum(states[k] for k in ("RECEIVED", "QUARANTINED", "SCANNING")),
    }
    return {
        "scope": "observed local workflow aggregates, not detector accuracy or population workload",
        "simulation": not store.settings.detector.enabled,
        "state_counts": states,
        "verdict_counts": disposition,
        "submissions": total,
        "audit_events": events,
        "hold_rate": ratio(
            held,
            total,
            "Current HELD/APPEALED/ESCALATED submissions divided by all submissions, including pending.",
        ),
        "appeal_rate": ratio(
            appeals,
            rejected,
            "Appealed submissions divided by distinct submissions ever receiving an initial/human REJECTED decision.",
        ),
        "reviewer_overturn_rate": ratio(
            appeal_decisions.get("APPROVED", 0),
            sum(appeal_decisions.values()),
            "Approved human appeal decisions divided by all completed human appeal decisions.",
        ),
        "latency": {
            "submission_to_first_automatic_decision": observed_latency(auto_rows, auto_count),
            "task_creation_to_human_decision": observed_latency(human_rows, human_count),
        },
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }


async def failure_demo(settings: Settings, case: str) -> dict:
    if settings.detector.enabled or settings.mode != "framework_mock":
        raise WorkflowError("MOCK_DEMONSTRATION_ONLY", 409)
    fixture = ROOT / "tests/fixtures/phase0_colors/color-blue.ppm"
    with fixture.open("rb") as stream:
        media = stream.read(settings.max_file_bytes + 1)
    if settings.approved_fixtures.get(hashlib.sha256(media).hexdigest()) != media:
        raise WorkflowError("FIXTURE_NOT_APPROVED", 422)
    parent = safe_directory(ROOT / "tmp", existing=False)
    parent.mkdir(exist_ok=True)
    safe_directory(parent)
    worker = None
    with tempfile.TemporaryDirectory(prefix="operator-failure-", dir=parent) as folder:
        owned = canonical_temporary_directory(Path(folder))
        if owned.parent != parent.resolve(strict=True):
            raise ValueError("Unexpected demonstration directory")
        now = [time.time()]
        demo = Store(replace(settings, data_dir=owned / "data"), lambda: now[0])
        scenario = {
            "error": Scenario.ERROR,
            "timeout": Scenario.TIMEOUT,
            "restart": Scenario.APPROVE,
            "duplicate": Scenario.HOLD,
        }[case]
        sid = demo.submit("isolated-operator-demo", media, scenario, "fixed-demo-key")
        duplicate, stale_accepted = None, None
        try:
            if case == "restart":
                claim = demo.claim()
                now[0] += settings.lease_seconds + 1
                demo.recover_expired()
                stale_accepted = demo.complete(
                    claim,
                    Outcome(State.APPROVED, "MOCK_APPROVE", settings.simulation["approve_score"]),
                )
                if stale_accepted:
                    raise RuntimeError("Stale worker was accepted")
            else:
                if case == "duplicate":
                    duplicate = (
                        demo.submit("isolated-operator-demo", media, scenario, "fixed-demo-key")
                        == sid
                    )
                worker = Worker(demo)
                await worker.run_once()
            value = demo.get(sid)
            try:
                demo.media(sid, public=True)
            except WorkflowError as error:
                if error.status != 404:
                    raise
                public_status = 404
            else:
                raise RuntimeError("Failure demonstration exposed media")
            with demo.connection() as connection:
                jobs = connection.execute("SELECT count(*) FROM jobs").fetchone()[0]
            result = {
                "case": case,
                "state": value["state"],
                "reason_codes": value["reason_codes"],
                "public_media_status": public_status,
                "job_count": jobs,
                "duplicate_upload_same_id": duplicate,
                "late_result_accepted": stale_accepted,
                "lease_clock_advance_simulated": case == "restart",
                "scope": "isolated harmless fixture workflow exercise; no source-store changes or real detector call",
                "simulation": True,
                "ml_result_state": "Untested",
                "ml_wording": "No suitable confirmatory evaluation was run.",
            }
        finally:
            if worker is not None and worker._detector_thread is not None:
                await run_in_threadpool(
                    worker._detector_thread.join,
                    settings.detector_seconds * 2 + settings.shutdown_seconds,
                )
                if worker._detector_thread.is_alive():
                    raise RuntimeError("Demonstration detector did not finish")
    result["owned_temporary_directory_removed"] = not owned.exists()
    return result


def install_operator_routes(app: FastAPI, store: Store) -> None:
    config = operator_configuration()
    assets = Path(__file__).parent / "web"
    slot = asyncio.Lock()
    app.state.operator_installed = True
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    }

    def operator(request):
        actor = request.state.actor
        if actor.role != "operator" or actor not in [a for _, a in store.settings.credentials]:
            raise WorkflowError("OPERATOR_REQUIRED", 403)
        return actor

    @app.get("/operator")
    def page():
        return HTMLResponse((assets / "operator.html").read_text(encoding="utf8"), headers=headers)

    @app.get("/operator.js")
    def javascript():
        return Response(
            (assets / "operator.js").read_bytes(), media_type="text/javascript", headers=headers
        )

    @app.get("/operator.css")
    def stylesheet():
        return Response(
            (assets / "operator.css").read_bytes(), media_type="text/css", headers=headers
        )

    @app.get("/v1/operator/options")
    def options(request: Request):
        operator(request)
        return {
            "sampling": config["sampling_defaults"],
            "limits": config["limits"],
            "config_sha256": config["sha256"],
            "mock_controls_available": not store.settings.detector.enabled,
        }

    @app.get("/v1/stats")
    def stats(request: Request):
        operator(request)
        return statistics(store, config["limits"]["max_latency_samples"])

    @app.post("/v1/operator/sampling")
    def sampling(request: Request, body: SamplingBody):
        operator(request)
        if store.settings.detector.enabled:
            raise WorkflowError("MOCK_DEMONSTRATION_ONLY", 409)
        return {
            **sampling_summary(body.model_dump(), config["limits"]),
            "config_sha256": config["sha256"],
        }

    @app.post("/v1/operator/failure-demo")
    async def failure(request: Request, body: FailureBody):
        operator(request)
        if store.settings.detector.enabled:
            raise WorkflowError("MOCK_DEMONSTRATION_ONLY", 409)
        if slot.locked():
            raise WorkflowError("DEMONSTRATION_BUSY", 503)
        async with slot:
            return {
                **await failure_demo(store.settings, body.case),
                "config_sha256": config["sha256"],
            }
