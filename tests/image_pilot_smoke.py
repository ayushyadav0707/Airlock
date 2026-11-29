"""Exercise the private image pilot with generated images and real local inference."""

from __future__ import annotations

import argparse
import hashlib
import io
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

import httpx
from PIL import Image, PngImagePlugin

from airlock.__main__ import demo_storage
from airlock.config import ROOT, Settings, load_settings
from airlock.credentials import initialize
from scripts import staging_service


def require_status(response: httpx.Response, expected: int) -> httpx.Response:
    if response.status_code != expected:
        raise RuntimeError(
            f"{response.request.method} {response.request.url.path} returned "
            f"{response.status_code}, expected {expected}"
        )
    return response


def wait_for(operator_check, stop: threading.Event, timeout: float, interval: float):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not stop.is_set():
        try:
            result = operator_check()
        except httpx.TransportError:
            result = None
        if result:
            return result
        stop.wait(interval)
    raise RuntimeError("IMAGE_PILOT_CONDITION_NOT_REACHED")


@contextmanager
def running_pilot(env: dict[str, str], settings: Settings, *, local_author: bool = False):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    stop = threading.Event()
    failures = []

    def run():
        try:
            staging_service.supervisor(
                port,
                env,
                stop,
                image_pilot=True,
                local_author=local_author,
                auto_exposure=settings.image_pilot_auto,
            )
        except Exception as error:
            failures.append(error)
        finally:
            stop.set()

    thread = threading.Thread(target=run, name="image-pilot-smoke-supervisor", daemon=True)
    thread.start()
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=settings.http_seconds
        ) as client:
            operator = {"Authorization": "Bearer " + env["AIRLOCK_OPERATOR_TOKEN"]}

            def ready():
                response = client.get("/v1/operator/readiness", headers=operator)
                return response.status_code == 200 and response.json()["ready"] is True

            wait_for(ready, stop, 45, settings.poll_seconds)
            yield client, stop
    finally:
        stop.set()
        thread.join(timeout=settings.shutdown_seconds * 2 + 10)
        if thread.is_alive():
            raise RuntimeError("IMAGE_PILOT_SUPERVISOR_DID_NOT_STOP")
        if failures:
            raise RuntimeError("IMAGE_PILOT_SUPERVISOR_FAILED") from failures[0]


def synthetic_image(format_: str) -> bytes:
    output = io.BytesIO()
    with Image.new("RGB", (480, 320), "blue") as image:
        image.paste("yellow", (0, 0, 240, 320))
        if format_ == "PNG":
            metadata = PngImagePlugin.PngInfo()
            metadata.add_text("Private", "synthetic metadata sentinel")
            image.save(output, format=format_, pnginfo=metadata)
        else:
            exif = Image.Exif()
            exif[270] = "synthetic metadata sentinel"
            image.save(output, format=format_, exif=exif)
    return output.getvalue()


def exercise_image(
    client: httpx.Client,
    stop: threading.Event,
    settings: Settings,
    *,
    author: dict[str, str],
    author_requests: dict[str, str],
    reviewer: dict[str, str],
    second: dict[str, str],
    format_: str,
    verdict: str,
) -> tuple[str, dict]:
    route = "/v1/images/submissions"
    media = synthetic_image(format_)
    upload_headers = {
        **author_requests,
        "Idempotency-Key": f"image-pilot-{format_}",
        "Content-Type": "application/octet-stream",
    }
    submitted = require_status(client.post(route, headers=upload_headers, content=media), 202)
    identifier = submitted.json()["id"]
    retry = require_status(client.post(route, headers=upload_headers, content=media), 202)
    assert retry.json()["id"] == identifier
    path = f"/v1/submissions/{identifier}"

    def scan_result():
        state = require_status(client.get(path, headers=author_requests), 200).json()
        if state["state"] in {"RECEIVED", "QUARANTINED", "SCANNING"}:
            return None
        assert state["simulation"] is False
        if settings.image_pilot_auto:
            assert state["state"] == "APPROVED" and state["verdict"] == "APPROVE"
            assert state["reason_codes"] == ["EXPOSURE_NOT_DETECTED"]
            assert state["automatic_routing"] == "exposure_triage"
        else:
            assert state["state"] == "HELD" and state["verdict"] == "HOLD"
            assert state["automatic_routing"] == "hold_all"
        assert state["model_version"] == settings.model_version
        assert state["detector_prediction"] == {"label": "no_exposure_detected", "score": None}
        assert "approval_context" not in state
        return state

    initial = wait_for(scan_result, stop, settings.startup_seconds, settings.poll_seconds)
    private_media = require_status(client.get(f"{path}/media", headers=author), 200)
    assert private_media.headers["content-type"] == "image/png"
    assert private_media.headers["cache-control"] == "no-store"
    require_status(client.get(f"{path}/media", headers=second), 404)
    require_status(client.get(path, headers=second), 404)
    public_path = f"/v1/published/{identifier}/media"
    require_status(client.get(public_path), 404)

    queue = require_status(client.get("/v1/review/queue", headers=reviewer), 200).json()
    if settings.image_pilot_auto:
        assert not queue["items"]
        require_status(client.post(f"{path}/publish", headers=author), 404)
        return identifier, initial
    assert len(queue["items"]) == 1
    task = queue["items"][0]
    review_path = f"/v1/review/{task['id']}"
    capability = {**reviewer, "X-Airlock-Review-Claim": secrets.token_hex(32)}
    claim = require_status(
        client.post(
            f"{review_path}/claim",
            headers={**capability, "Idempotency-Key": "claim"},
            json={"generation": task["generation"]},
        ),
        200,
    ).json()
    preview = require_status(client.get(f"{review_path}/preview/fixture", headers=capability), 200)
    reveal = require_status(
        client.post(
            f"{review_path}/reveal",
            headers={**capability, "Idempotency-Key": "reveal"},
            json={"frame_id": "fixture"},
        ),
        200,
    )
    with Image.open(io.BytesIO(preview.content)) as image:
        assert image.width < 480
    with Image.open(io.BytesIO(reveal.content)) as image:
        assert image.format == "PNG" and image.size == (480, 320) and not image.info
    decision = {
        "generation": claim["generation"],
        "revision": claim["revision"],
        "base_decision_id": claim["base_decision_id"],
        "verdict": verdict,
        "reason": "HUMAN_DECISION",
        "note": "",
    }
    require_status(
        client.post(
            f"{review_path}/decision",
            headers={**capability, "Idempotency-Key": "decision"},
            json=decision,
        ),
        200,
    )
    final = require_status(client.get(path, headers=author_requests), 200).json()
    assert final["state"] == {"APPROVE": "APPROVED", "REJECT": "REJECTED"}[verdict]
    assert final["verdict"] == verdict and final["reason_codes"] == ["HUMAN_DECISION"]
    assert final["detector_prediction"] == initial["detector_prediction"]
    require_status(client.get(public_path), 404)
    require_status(client.post(f"{path}/publish", headers=author), 404)
    require_status(client.get(f"{review_path}/preview/fixture", headers=capability), 404)
    return identifier, final


def local_author_headers(client: httpx.Client) -> dict[str, str]:
    return {
        "X-Airlock-Local-Author": "1",
        "Sec-Fetch-Site": "same-origin",
        "Referer": str(client.base_url.join("/")),
    }


def check(*, local_author: bool = False, auto_exposure: bool = False) -> dict:
    with demo_storage(prefix="airlock-image-pilot-check-", cleanup_seconds=5) as temporary:
        root = Path(temporary).resolve()
        registry = root / "revocations.json"
        initialize(registry)
        env = {name: value for name, value in os.environ.items() if not name.startswith("AIRLOCK_")}
        env.update(
            AIRLOCK_DATA_DIR=str(root / "data"),
            AIRLOCK_HEARTBEAT_FILE=str(root / "worker.json"),
            AIRLOCK_REVOCATIONS_FILE=str(registry),
            AIRLOCK_AUTHOR_TOKEN=secrets.token_urlsafe(32),
            AIRLOCK_SECOND_AUTHOR_TOKEN=secrets.token_urlsafe(32),
            AIRLOCK_OPERATOR_TOKEN=secrets.token_urlsafe(32),
            AIRLOCK_REVIEWER_ONE_TOKEN=secrets.token_urlsafe(32),
        )
        pilot_env = {**env, "AIRLOCK_IMAGE_PILOT": "1"}
        if auto_exposure:
            pilot_env["AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE"] = "1"
        settings = load_settings(env=pilot_env)
        author = {"Authorization": "Bearer " + env["AIRLOCK_AUTHOR_TOKEN"]}
        reviewer = {"Authorization": "Bearer " + env["AIRLOCK_REVIEWER_ONE_TOKEN"]}
        second = {"Authorization": "Bearer " + env["AIRLOCK_SECOND_AUTHOR_TOKEN"]}
        decisions = []
        with running_pilot(env, settings, local_author=local_author) as (client, stop):
            author_requests = local_author_headers(client) if local_author else author
            page = require_status(client.get("/"), 200)
            assert f'data-local-author="{str(local_author).lower()}"' in page.text
            assert f'data-auto-exposure="{str(auto_exposure).lower()}"' in page.text
            require_status(client.get("/demo/session/author"), 404)
            require_status(client.get("/v1/review/queue", headers=author), 403)
            if local_author:
                require_status(client.get("/v1/review/queue", headers=author_requests), 401)
            for route in ("/v1/submissions", "/v1/video/submissions"):
                require_status(client.post(route, headers=author), 404)
            require_status(
                client.post(
                    "/v1/images/submissions",
                    headers={
                        **author_requests,
                        "Idempotency-Key": "image-pilot-non-image",
                        "Content-Type": "application/octet-stream",
                    },
                    content=b"This payload is not an image.",
                ),
                422,
            )
            for format_, verdict in (("PNG", "APPROVE"), ("JPEG", "REJECT")):
                decisions.append(
                    exercise_image(
                        client,
                        stop,
                        settings,
                        author=author,
                        author_requests=author_requests,
                        reviewer=reviewer,
                        second=second,
                        format_=format_,
                        verdict=verdict,
                    )
                )
        with running_pilot(env, settings, local_author=local_author) as (client, _):
            author_requests = local_author_headers(client) if local_author else author
            for identifier, expected in decisions:
                status = require_status(
                    client.get(f"/v1/submissions/{identifier}", headers=author_requests), 200
                )
                assert status.json() == expected
                require_status(client.get(f"/v1/published/{identifier}/media"), 404)
        assert not (root / "worker.json.supervisor.lock").exists()
    assert not root.exists()
    return {
        "date": datetime.now(timezone.utc).isoformat(),
        "status": "PASSED",
        "scope": "Disposable loopback image pilot with real local ONNX inference",
        "local_author": local_author,
        "auto_exposure": auto_exposure,
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "config_sha256": settings.config_sha256,
        "policy_version": settings.policy_version,
        "model_version": settings.model_version,
        "model_sha256": settings.exposure.model_sha256,
        "dataset_versions": ["image-pilot-generated-two-color-rgb-v1"],
        "seed": None,
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "checks": {
            "persistent_live_api_worker_and_onnx": True,
            **(
                {"jpeg_png_approved_without_review_when_no_exposure_detected": True}
                if auto_exposure
                else {
                    "jpeg_png_normalized_and_held_for_review": True,
                    "reviewer_approval_and_rejection_with_original_prediction_preserved": True,
                    "private_preview_reveal_and_metadata_removed": True,
                }
            ),
            "cross_author_media_and_status_denied": True,
            "no_demo_bootstrap_non_image_routes_or_publication": True,
            "review_results_preserved_after_restart": True,
            "disposable_store_removed": True,
        },
        "ml_result_state": "Untested",
        "limitations": "Generated nonrepresentational inputs only. No detector accuracy or target-host validation.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--local-author", action="store_true")
    parser.add_argument("--auto-exposure", action="store_true")
    args = parser.parse_args()
    if args.report and args.report.exists():
        parser.error("Use a new report path")
    raw = (
        json.dumps(
            check(local_author=args.local_author, auto_exposure=args.auto_exposure), indent=2
        )
        + "\n"
    )
    if args.report:
        with args.report.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(raw)
    print(raw, end="")


if __name__ == "__main__":
    main()
