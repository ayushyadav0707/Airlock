"""Verify the local scene preview with generated pixels and mocked exposure evidence."""

import argparse
import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from airlock.config import load_exposure_settings
from airlock.detectors import NudeNetAdapter
from scripts import scene_preview_site as site
from scripts.breastfeeding_siglip_classifier import digest, write_record

ORIGIN = f"http://127.0.0.1:{site.PORT}"
HEADERS = {
    "origin": ORIGIN,
    "sec-fetch-site": "same-origin",
    "x-airlock-scene-preview": "1",
    "content-type": "application/octet-stream",
}


def upload(client, image):
    reply = client.post("/v1/scene-preview", headers=HEADERS, content=image)
    assert reply.status_code == 200, reply.text
    result = reply.json()
    assert not {"verdict", "scores", "score", "detections", "alternatives"} & result.keys()
    return result


def check_live(image):
    with httpx.Client(base_url=ORIGIN, trust_env=False, timeout=15) as client:
        page = client.get("/")
        script = client.get("/scene-preview.js")
        assert page.status_code == script.status_code == 200
        assert "Scene estimates and exposure flags appear separately" in page.text
        assert "Possible intimate-area exposure" in script.text
        assert "Exposure check needs review" in script.text
        assert page.headers["cache-control"] == "no-store"
        assert upload(client, image)["message"]
        assert (
            client.post("/v1/images/submissions", headers=HEADERS, content=image).status_code == 404
        )


def check(image):
    exposed = {"class": "MALE_GENITALIA_EXPOSED", "box": [5, 5, 6, 6], "score": 0.8}
    covered = {"class": "FEMALE_GENITALIA_COVERED", "box": [4, 4, 12, 12], "score": 0.9}
    evidence = {
        "prediction": {"label": "possible_exposure"},
        "width": 32,
        "height": 32,
        "detections": [exposed],
    }
    fingerprint = digest(image)
    reviewed = {
        "canonical_sha256": fingerprint,
        "region": {"class": exposed["class"], "box": exposed["box"]},
    }
    assert site.preview_exposure_label(evidence, fingerprint, reviewed) == "no_exposure_detected"
    assert site.preview_exposure_label(evidence, digest(b"other"), reviewed) == "possible_exposure"
    second = {**exposed, "box": [20, 20, 5, 5]}
    for detections in ([second], [exposed, second]):
        assert (
            site.preview_exposure_label(
                {**evidence, "detections": detections}, fingerprint, reviewed
            )
            == "possible_exposure"
        )
    with TestClient(site.create_app(), base_url=ORIGIN, client=("127.0.0.1", 55555)) as client:
        with patch.object(site, "describe_embeddings") as scene:
            scene.return_value = {
                "scene": "swimwear",
                "needs_review": False,
                "message": "The classifier suggests swimwear.",
            }
            for detections, expected in (
                ([exposed], "possible_exposure"),
                ([exposed, covered], "uncertain"),
            ):
                with patch.object(NudeNetAdapter, "detect", AsyncMock(return_value=detections)):
                    result = upload(client, image)
                    assert result["scene"] is None and result["needs_review"]
                    assert result["exposure"] == expected
                    assert "scene_message" not in result
            scene.reset_mock()
            with patch.object(NudeNetAdapter, "detect", AsyncMock(side_effect=TimeoutError)):
                result = upload(client, image)
                assert result["scene"] is None and result["exposure"] == "unavailable"
            scene.assert_not_called()

            scene.return_value = {
                "scene": "holding_baby",
                "needs_review": False,
                "message": "The classifier suggests holding a baby.",
            }
            with patch.object(NudeNetAdapter, "detect", AsyncMock(return_value=[exposed])):
                result = upload(client, image)
                assert result["exposure"] == "possible_exposure" and result["needs_review"]
                assert result["scene"] == "holding_baby"
                assert result["scene_message"] == scene.return_value["message"]
                scene.side_effect = RuntimeError("scene failed")
                result = upload(client, image)
                assert result["exposure"] == "possible_exposure" and result["scene"] is None
                scene.side_effect = None

            with patch.object(NudeNetAdapter, "detect", AsyncMock(return_value=[])):
                scene.return_value = {
                    "scene": None,
                    "needs_review": True,
                    "alternatives": ["underwear", "swimwear"],
                    "message": "Review for underwear or swimwear.",
                }
                assert upload(client, image) == {
                    "scene": None,
                    "needs_review": True,
                    "message": "The scene could not be verified from the image.",
                }
                scene.return_value = {
                    "scene": "other",
                    "needs_review": False,
                    "message": "The classifier suggests a scene outside the listed categories.",
                }
                assert upload(client, image) == scene.return_value
        assert upload(client, image)["message"]
        wrong_origin = {**HEADERS, "origin": "http://outside.test"}
        assert (
            client.post("/v1/scene-preview", headers=wrong_origin, content=image).status_code == 403
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "teal").save(buffer, format="PNG")
    image = buffer.getvalue()
    check(image)
    if args.live:
        check_live(image)
    if args.report:
        scene = json.loads(site.REPORT.read_bytes())
        exposure = load_exposure_settings()
        keys = (
            "date",
            "base_commit",
            "policy_version",
            "model_version",
            "dataset_version",
            "config_sha256",
            "artifact_sha256",
            "seed",
            "reserved_image_count",
            "reserved_images_read_or_scored",
        )
        write_record(
            args.report,
            {
                **{key: scene[key] for key in keys},
                "status": "PASSED",
                "scope": "Generated PNG, mocked exposure evidence and actual local inference",
                "fixture_sha256": digest(image),
                "exposure_model_sha256": exposure.model_sha256,
                "exposure_config_sha256": exposure.config_sha256,
                "checked": [
                    "possible exposure and ambiguous exposure suppress garment guesses",
                    "a clear baby-holding estimate appears alongside the exposure flag",
                    "reviewed clothing correction requires an exact image and region match",
                    "additional exposure findings remain flagged",
                    "scene inference failure preserves the exposure flag",
                    "exposure timeout suppresses scene guesses",
                    "uncertain clothing guesses are omitted",
                    "a confident scene estimate is retained",
                    "real models can process a generated PNG",
                    "cross-origin upload is refused",
                ],
                "live_loopback_checked": args.live,
            },
        )
    print("Airlock scene preview exposure checks passed.")


if __name__ == "__main__":
    main()
