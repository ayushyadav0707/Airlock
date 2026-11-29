"""Live JPG/PNG workflow using generated nonrepresentational patterns only."""

import asyncio
import io
import json
import secrets
import time

import httpx
from PIL import Image, PngImagePlugin

from airlock.browser_demo import demo_environment, demo_socket, run_server
from airlock.config import load_settings


def probe(url, settings, *, experimental=False):
    with httpx.Client(base_url=url, trust_env=False, timeout=settings.http_seconds) as client:
        bootstrap = {"X-Airlock-Demo": "1", "Sec-Fetch-Site": "same-origin"}
        a = {
            "Authorization": "Bearer "
            + client.get("/demo/session/author", headers=bootstrap).json()["token"]
        }
        r = {
            "Authorization": "Bearer "
            + client.get("/demo/session/reviewer", headers=bootstrap).json()["token"]
        }
        records = []
        for format in ("JPEG", "PNG"):
            image = Image.new("RGB", (600, 400), "white")
            image.paste("black", (0, 0, 300, 400))
            output = io.BytesIO()
            if format == "JPEG":
                metadata = Image.Exif()
                metadata[270] = "private test metadata"
                image.save(output, format=format, exif=metadata)
            else:
                metadata = PngImagePlugin.PngInfo()
                metadata.add_text("Private", "private test metadata")
                image.save(output, format=format, pnginfo=metadata)
            for verdict in ("APPROVE", "REJECT"):
                response = client.post(
                    "/v1/images/submissions",
                    headers={
                        **a,
                        "Idempotency-Key": secrets.token_hex(16),
                        "Content-Type": "application/octet-stream",
                    },
                    content=output.getvalue(),
                )
                assert response.status_code == 202, response.status_code
                sid = response.json()["id"]
                end = time.monotonic() + settings.startup_seconds
                while client.get(f"/v1/submissions/{sid}", headers=a).json()["state"] != "HELD":
                    assert time.monotonic() < end
                    time.sleep(settings.poll_seconds)
                status = client.get(f"/v1/submissions/{sid}", headers=a).json()
                if experimental:
                    assert status["simulation"] is False
                    assert status["reason_codes"] == ["LOCAL_SCORES_UNVALIDATED"]
                    assert set(status["detector_scores"]) == {"normal", "nsfw"}
                    scores = status["detector_scores"]
                    label = max(scores, key=scores.__getitem__)
                    expected_prediction = (
                        {"label": "uncertain", "score": None}
                        if scores["normal"] == scores["nsfw"]
                        else {"label": label, "score": scores[label]}
                    )
                    assert status["detector_prediction"] == expected_prediction
                    assert status["verdict"] == "HOLD"
                assert client.get(f"/v1/published/{sid}/media").status_code == 404
                task = client.get("/v1/review/queue", headers=r).json()["items"][0]
                base = "/v1/review/" + task["id"]
                h = {**r, "X-Airlock-Review-Claim": secrets.token_hex(32)}
                claim = client.post(
                    base + "/claim",
                    headers={**h, "Idempotency-Key": "claim"},
                    json={"generation": task["generation"]},
                ).json()
                inspection = client.get(base + "/inspection", headers=h).json()
                if experimental:
                    assert inspection["simulation"] is False and inspection["cutoffs"] is None
                    assert inspection["evidence"]["routing"] == "hold_all"
                    assert inspection["history"][0]["simulated_score"] is None
                preview = client.get(base + "/preview/fixture", headers=h)
                reveal = client.post(
                    base + "/reveal",
                    headers={**h, "Idempotency-Key": "reveal"},
                    json={"frame_id": "fixture"},
                )
                assert preview.status_code == reveal.status_code == 200
                assert b"private test metadata" not in reveal.content
                with (
                    Image.open(io.BytesIO(preview.content)) as p,
                    Image.open(io.BytesIO(reveal.content)) as v,
                ):
                    assert p.width <= 256 and v.size == (600, 400) and v.info == {}
                decision = {
                    "generation": claim["generation"],
                    "revision": claim["revision"],
                    "base_decision_id": claim["base_decision_id"],
                    "verdict": verdict,
                    "reason": "HUMAN_DECISION",
                    "note": "",
                }
                decision_response = client.post(
                    base + "/decision", headers={**h, "Idempotency-Key": "decision"}, json=decision
                )
                assert decision_response.status_code == 200, (
                    decision_response.status_code,
                    decision_response.text,
                )
                if experimental:
                    retry = client.post(
                        base + "/decision",
                        headers={**h, "Idempotency-Key": "decision"},
                        json=decision,
                    )
                    assert retry.status_code == 200 and retry.json() == decision_response.json()
                    assert client.get(base + "/preview/fixture", headers=h).status_code == 404
                expected = "PUBLISHED" if verdict == "APPROVE" else "REJECTED"
                end = time.monotonic() + settings.startup_seconds
                while client.get(f"/v1/submissions/{sid}", headers=a).json()["state"] != expected:
                    assert time.monotonic() < end
                    time.sleep(settings.poll_seconds)
                public = client.get(f"/v1/published/{sid}/media")
                assert public.status_code == (200 if verdict == "APPROVE" else 404)
                if verdict == "APPROVE":
                    assert public.headers["content-type"] == "image/png"
                records.append(
                    {
                        **(
                            {
                                "real_model_scores": status["detector_scores"],
                                "detector_prediction": status["detector_prediction"],
                                "automatic_state": "HELD",
                            }
                            if experimental
                            else {}
                        ),
                        "input_format": format,
                        "verdict": verdict,
                        "state": expected,
                        "public_status": public.status_code,
                        "preview_reveal": True,
                        "metadata_stripped": True,
                    }
                )
        return records


def check():
    records = []
    with demo_socket(0) as listener:
        port = listener.getsockname()[1]
        with demo_environment(port) as env:
            settings = load_settings(env=env)
            directory = settings.data_dir.parent

            async def ready(server, url):
                try:
                    records.extend(await asyncio.to_thread(probe, url, settings))
                finally:
                    server.should_exit = True

            asyncio.run(run_server(settings, port, listener, open_browser=False, on_ready=ready))
        assert not directory.exists()
    return {
        "personal_image_http": "PASS",
        "records": records,
        "temporary_data_removed": True,
        "source": "generated harmless patterns only",
        "actual_browser_run": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
