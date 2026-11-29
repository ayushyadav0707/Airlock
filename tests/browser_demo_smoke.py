"""Live single-process convenience server and authenticated reviewer flow."""

import asyncio
import json
import secrets
import time

import httpx

from airlock.browser_demo import demo_environment, demo_socket, run_server
from airlock.config import load_settings


def probe(url, settings):
    with httpx.Client(base_url=url, trust_env=False, timeout=settings.http_seconds) as client:
        assert client.get("/").status_code == 200
        assert client.get("/demo/session/author").status_code == 403
        boot = {"X-Airlock-Demo": "1", "Sec-Fetch-Site": "same-origin"}
        author = client.get("/demo/session/author", headers=boot).json()["token"]
        reviewer = client.get("/demo/session/reviewer", headers=boot).json()["token"]
        a = {"Authorization": "Bearer " + author}
        r = {"Authorization": "Bearer " + reviewer}
        fixture = client.get("/demo/fixture").content
        for verdict in ("APPROVE", "REJECT"):
            upload = client.post(
                "/v1/submissions",
                headers={**a, "Idempotency-Key": secrets.token_hex(16)},
                files={"file": ("blue.ppm", fixture)},
                data={"scenario": "hold"},
            )
            assert upload.status_code == 202
            sid = upload.json()["id"]
            deadline = time.monotonic() + settings.startup_seconds
            while client.get(f"/v1/submissions/{sid}", headers=a).json()["state"] != "HELD":
                assert time.monotonic() < deadline
                time.sleep(settings.poll_seconds)
            assert client.get(f"/v1/published/{sid}/media").status_code == 404
            assert client.get("/v1/review/queue", headers=a).status_code == 403
            task = client.get("/v1/review/queue", headers=r).json()["items"][0]
            headers = {**r, "X-Airlock-Review-Claim": secrets.token_hex(32)}
            claim = client.post(
                f"/v1/review/{task['id']}/claim",
                headers={**headers, "Idempotency-Key": secrets.token_hex(16)},
                json={"generation": task["generation"]},
            ).json()
            assert (
                client.get(f"/v1/review/{task['id']}/preview/fixture", headers=headers).status_code
                == 200
            )
            assert (
                client.post(
                    f"/v1/review/{task['id']}/reveal",
                    headers={**headers, "Idempotency-Key": secrets.token_hex(16)},
                    json={"frame_id": "fixture"},
                ).status_code
                == 200
            )
            result = client.post(
                f"/v1/review/{task['id']}/decision",
                headers={**headers, "Idempotency-Key": secrets.token_hex(16)},
                json={
                    "generation": claim["generation"],
                    "revision": claim["revision"],
                    "base_decision_id": claim["base_decision_id"],
                    "verdict": verdict,
                    "reason": "HUMAN_DECISION",
                    "note": "",
                },
            )
            assert result.status_code == 200
            expected = "PUBLISHED" if verdict == "APPROVE" else "REJECTED"
            deadline = time.monotonic() + settings.startup_seconds
            while client.get(f"/v1/submissions/{sid}", headers=a).json()["state"] != expected:
                assert time.monotonic() < deadline
                time.sleep(settings.poll_seconds)
            assert client.get(f"/v1/published/{sid}/media").status_code == (
                200 if verdict == "APPROVE" else 404
            )


def check():
    with demo_socket(0) as listener:
        port = listener.getsockname()[1]
        with demo_environment(port) as env:
            settings = load_settings(env=env)
            directory = settings.data_dir.parent

            async def ready(server, url):
                try:
                    await asyncio.to_thread(probe, url, settings)
                finally:
                    server.should_exit = True

            asyncio.run(run_server(settings, port, listener, open_browser=False, on_ready=ready))
        assert not directory.exists()
    return {
        "browser_demo_http": "PASS",
        "approve_public_200": True,
        "reject_public_404": True,
        "role_checks_preserved": True,
        "preview_reveal": True,
        "single_process_server_stopped": True,
        "temporary_data_removed": True,
        "actual_browser_run": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
