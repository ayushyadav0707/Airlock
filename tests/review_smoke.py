"""Live API/worker acceptance for held review, PNG inspection and publication."""

import json
import os
import secrets
import socket
import time
from pathlib import Path

import httpx
import yaml

from airlock.__main__ import demo_storage, services, wait_for_api
from airlock.config import ROOT, load_settings


def check_review(video=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIRLOCK_")}
    for name in ("AUTHOR", "OPERATOR", "REVIEWER_ONE", "REVIEWER_TWO"):
        env["AIRLOCK_" + name + "_TOKEN"] = secrets.token_urlsafe(32)
    initial = load_settings(env=env)
    with demo_storage(
        prefix="airlock-review-check-",
        cleanup_seconds=initial.shutdown_seconds,
        poll_seconds=initial.poll_seconds,
    ) as directory:
        config = yaml.safe_load((ROOT / "configs/review.yaml").read_bytes())
        config["enabled"] = True
        path = Path(directory) / "review.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf8")
        env.update(AIRLOCK_REVIEW_CONFIG=str(path), AIRLOCK_DATA_DIR=str(Path(directory) / "data"))
        if video:
            video_config = yaml.safe_load((ROOT / "configs/video.yaml").read_bytes())
            video_config["enabled"] = True
            video_path = Path(directory) / "video.yaml"
            video_path.write_text(yaml.safe_dump(video_config), encoding="utf8")
            env["AIRLOCK_VIDEO_CONFIG"] = str(video_path)
        settings = load_settings(env=env)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with services(port, env) as processes:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=settings.http_seconds, trust_env=False
            ) as client:
                wait_for_api(client, processes, settings)
                author = {"Authorization": "Bearer " + env["AIRLOCK_AUTHOR_TOKEN"]}
                reviewer = {"Authorization": "Bearer " + env["AIRLOCK_REVIEWER_ONE_TOKEN"]}
                operator = {"Authorization": "Bearer " + env["AIRLOCK_OPERATOR_TOKEN"]}

                def wait_state(sid, target):
                    end = time.monotonic() + settings.startup_seconds
                    while time.monotonic() < end:
                        status = client.get("/v1/submissions/" + sid, headers=operator)
                        status.raise_for_status()
                        if status.json()["state"] == target:
                            return status.json()
                        time.sleep(settings.poll_seconds)
                    raise RuntimeError("Review smoke state deadline exceeded")

                records = []
                for index, verdict in enumerate(("APPROVE", "REJECT")):
                    uploaded = client.post(
                        ("/v1/video/submissions" if video else "/v1/submissions"),
                        headers={**author, "Idempotency-Key": str(index)},
                        files={
                            "file": (
                                "fixture.ppm",
                                (
                                    settings.approved_fixtures[list(settings.video.fixtures)[index]]
                                    if video
                                    else next(iter(settings.approved_fixtures.values()))
                                ),
                            )
                        },
                        data={"scenario": "hold"},
                    )
                    uploaded.raise_for_status()
                    sid = uploaded.json()["id"]
                    wait_state(sid, "HELD")
                    queue = client.get("/v1/review/queue", headers=reviewer)
                    queue.raise_for_status()
                    task = queue.json()["items"][0]
                    cap = secrets.token_hex(32)
                    headers = {
                        **reviewer,
                        "X-Airlock-Review-Claim": cap,
                        "Idempotency-Key": "claim",
                    }
                    claimed = client.post(
                        "/v1/review/" + task["id"] + "/claim",
                        headers=headers,
                        json={"generation": task["generation"]},
                    )
                    claimed.raise_for_status()
                    claim = claimed.json()
                    inspected = client.get(
                        "/v1/review/" + task["id"] + "/inspection", headers=headers
                    )
                    inspected.raise_for_status()
                    if len(inspected.json()["history"]) != 1:
                        raise RuntimeError("Original HOLD history missing")
                    preview = client.get(
                        "/v1/review/"
                        + task["id"]
                        + ("/preview/0" if video else "/preview/fixture"),
                        headers=headers,
                    )
                    if preview.status_code != 200 or not preview.content.startswith(b"\x89PNG"):
                        raise RuntimeError("Preview failed")
                    headers["Idempotency-Key"] = "reveal"
                    revealed = client.post(
                        "/v1/review/" + task["id"] + "/reveal",
                        headers=headers,
                        json={"frame_id": "0" if video else "fixture"},
                    )
                    if revealed.status_code != 200 or not revealed.content.startswith(b"\x89PNG"):
                        raise RuntimeError("Reveal failed")
                    headers["Idempotency-Key"] = "decision"
                    payload = {
                        key: claim[key] for key in ("generation", "revision", "base_decision_id")
                    }
                    payload.update(
                        verdict=verdict, reason="HUMAN_DECISION", note="Harmless fixture review"
                    )
                    decided = client.post(
                        "/v1/review/" + task["id"] + "/decision", headers=headers, json=payload
                    )
                    decided.raise_for_status()
                    retry = client.post(
                        "/v1/review/" + task["id"] + "/decision", headers=headers, json=payload
                    )
                    retry.raise_for_status()
                    if decided.json()["decision_id"] != retry.json()["decision_id"]:
                        raise RuntimeError("Decision duplicated")
                    target = "PUBLISHED" if verdict == "APPROVE" else "REJECTED"
                    wait_state(sid, target)
                    public = client.get("/v1/published/" + sid + "/media")
                    if public.status_code != (200 if verdict == "APPROVE" else 404):
                        raise RuntimeError("Review publication guard failed")
                    if (
                        client.get(
                            "/v1/review/" + task["id"] + "/inspection", headers=headers
                        ).status_code
                        != 404
                    ):
                        raise RuntimeError("Completed claim retained access")
                    records.append(
                        {
                            "verdict": verdict,
                            "state": target,
                            "preview_status": preview.status_code,
                            "video_evidence": inspected.json().get("evidence") if video else None,
                            "public_status": public.status_code,
                            "exact_retry_same_decision": True,
                        }
                    )
                if client.get("/v1/review/queue", headers=author).status_code != 403:
                    raise RuntimeError("Author gained review role")
                page = client.get("/review")
                page.raise_for_status()
                if "frame-ancestors" not in page.headers.get("content-security-policy", ""):
                    raise RuntimeError("Inspector CSP missing")
    return {
        "label": "workflow verification, not ML evidence",
        "schema": 5,
        "video": video,
        "config_sha256": settings.config_sha256,
        "review_policy_sha256": settings.review.policy_sha256,
        "records": records,
        "author_review_denied": True,
        "completed_claim_access_denied": True,
        "inspector_html_http_status": 200,
    }


if __name__ == "__main__":
    print(json.dumps(check_review(), indent=2))
