"""Compare the exposure workflow and scene model on the approved nursing sculpture."""

import argparse
import asyncio
import base64
import hashlib
import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from airlock.api import create_app
from airlock.browser_demo import demo_environment
from airlock.config import ROOT, load_settings
from airlock.worker import Worker
from scripts import breastfeeding_context_smoke as context

SCULPTURE_SHA256 = "2c67b32c43f80593743849f720e1486bd52cb6b889ffc2425e0076a0b7f90f21"


def exposure_run(media: bytes) -> tuple[dict, bytes]:
    port = 8001
    with demo_environment(port, detector="exposure") as env:
        settings = load_settings(env=env)
        app = create_app(settings, demo_port=port)
        worker = Worker(app.state.store)
        headers = {"Authorization": "Bearer " + env["AIRLOCK_AUTHOR_TOKEN"]}
        with TestClient(app, base_url=f"http://127.0.0.1:{port}") as client:
            upload = client.post(
                "/v1/images/submissions",
                headers={**headers, "Idempotency-Key": "e4-sculpture-diagnostic"},
                content=media,
            )
            upload.raise_for_status()
            identifier = upload.json()["id"]
            if not asyncio.run(worker.run_once()):
                raise RuntimeError("The worker did not process the diagnostic submission")
            response = client.get(f"/v1/submissions/{identifier}", headers=headers)
            response.raise_for_status()
            status = response.json()
            with app.state.store.connection() as connection:
                row = app.state.store._row(connection, identifier)
                normalized = bytes(row["media"])
            return {
                "config_sha256": settings.config_sha256,
                "model_version": settings.model_version,
                "policy_version": settings.policy_version,
                "prediction": status.get("detector_prediction"),
                "state": status["state"],
                "reason_codes": status["reason_codes"],
            }, normalized


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--record-date", required=True)
    args = parser.parse_args()
    media = context.verified_media(args.image, SCULPTURE_SHA256)
    exposure, normalized = exposure_run(media)
    normalized_sha256 = hashlib.sha256(normalized).hexdigest()
    scene = {"cases": []}
    # Run the scene probe on the same image regardless of the exposure outcome.
    context.run(
        scene,
        [
            (
                "e4-04.jpg (normalized)",
                normalized_sha256,
                "infant_feeding_scene_v1",
                "breastfeeding",
                base64.b64encode(normalized).decode("ascii"),
            )
        ],
    )
    report = {
        "date": args.record_date,
        "scope": "Offline comparison on one approved public artwork",
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "dataset_version": "airlock-e4-sculpture-diagnostic/v1",
        "policy_version": "airlock-content-policy-v0.3, exception E4",
        "source_sha256": SCULPTURE_SHA256,
        "normalized_sha256": normalized_sha256,
        "exposure": exposure,
        "context": {
            "model": context.MODEL,
            "model_digest": context.MODEL_DIGEST,
            "config_sha256": hashlib.sha256(Path(context.__file__).read_bytes()).hexdigest(),
            "seed": context.SEED,
            **scene,
        },
        "context_gate": "Untested: No suitable confirmatory evaluation was run.",
    }
    with args.report.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    print(json.dumps({"exposure": exposure["state"], "context": scene["cases"][0]["actual"]}))


if __name__ == "__main__":
    main()
