"""Exposure-mode workflow with a harmless PNG and mocked detections."""

import asyncio
import io
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from airlock.api import create_app
from airlock.browser_demo import demo_environment
from airlock.config import load_settings
from airlock.worker import Worker


def detection(category, box, score=0.9):
    return {"class": category, "score": score, "box": box}


class ExposureWorkflowTests(unittest.TestCase):
    def test_exposure_predictions_are_derived_from_localized_detections(self):
        covered = detection("FEMALE_GENITALIA_COVERED", [1, 1, 16, 16])
        covered_breast = detection("FEMALE_BREAST_COVERED", [4, 22, 4, 4])
        exposed_breast = detection("FEMALE_BREAST_EXPOSED", [4, 22, 4, 4])
        conflict = detection("FEMALE_GENITALIA_EXPOSED", [2, 2, 8, 8])
        exposed = detection("ANUS_EXPOSED", [20, 20, 8, 8])
        cases = (
            (
                [covered, covered_breast],
                {"label": "no_exposure_detected", "score": None},
                "APPROVE",
            ),
            ([covered, exposed_breast], {"label": "possible_exposure", "score": 0.9}, "HOLD"),
            ([covered_breast, exposed_breast], {"label": "uncertain", "score": None}, "HOLD"),
            ([covered, conflict], {"label": "uncertain", "score": None}, "HOLD"),
            ([covered, conflict, exposed], {"label": "possible_exposure", "score": 0.9}, "REJECT"),
            ([exposed_breast, exposed], {"label": "possible_exposure", "score": 0.9}, "REJECT"),
            ([detection("ANUS_EXPOSED", [-1, 0, 3, 3])], None, "HOLD"),
        )
        with ExitStack() as resources:
            env = resources.enter_context(demo_environment(8001, detector="exposure"))
            settings = load_settings(env=env)
            app = create_app(settings, demo_port=8001)
            client = resources.enter_context(TestClient(app, base_url="http://127.0.0.1:8001"))
            headers = {"Authorization": "Bearer " + env["AIRLOCK_AUTHOR_TOKEN"]}
            reviewer = {"Authorization": "Bearer " + env["AIRLOCK_REVIEWER_ONE_TOKEN"]}
            worker = Worker(app.state.store)
            image = io.BytesIO()
            Image.new("RGB", (32, 32), "blue").save(image, format="PNG")
            self.assertIn('data-detector="exposure"', client.get("/").text)
            versions = {
                "opencv-python-headless": settings.exposure.opencv_version,
                "onnxruntime": settings.detector.runtime_version,
                "numpy": settings.detector.numpy_version,
            }
            for index, (detections, prediction, verdict) in enumerate(cases):
                upload = client.post(
                    "/v1/images/submissions",
                    headers={**headers, "Idempotency-Key": str(index)},
                    content=image.getvalue(),
                )
                self.assertEqual(upload.status_code, 202)
                identifier = upload.json()["id"]
                with (
                    patch(
                        "airlock.local_detector.importlib.metadata.version",
                        side_effect=versions.__getitem__,
                    ),
                    patch.object(
                        worker._local.adapter, "detect", AsyncMock(return_value=detections)
                    ),
                ):
                    self.assertTrue(asyncio.run(worker.run_once()))
                state = client.get(f"/v1/submissions/{identifier}", headers=headers).json()
                self.assertEqual(state.get("detector_prediction"), prediction)
                self.assertNotIn("detector_scores", state)
                if detections == [covered, exposed_breast]:
                    breastfeeding_id = identifier
                    (task,) = client.get("/v1/review/queue", headers=reviewer).json()["items"]
                self.assertEqual(state["verdict"], verdict)
                self.assertEqual(
                    state["state"],
                    {"APPROVE": "APPROVED", "REJECT": "REJECTED", "HOLD": "HELD"}[verdict],
                )
                self.assertEqual(client.get(f"/v1/published/{identifier}/media").status_code, 404)
                if verdict == "APPROVE":
                    self.assertEqual(
                        client.post(
                            f"/v1/submissions/{identifier}/publish", headers=headers
                        ).status_code,
                        409,
                    )

            route = f"/v1/review/{task['id']}"
            reviewer["X-Airlock-Review-Claim"] = "a" * 64
            claim = client.post(
                route + "/claim",
                headers={**reviewer, "Idempotency-Key": "claim-breastfeeding"},
                json={"generation": task["generation"]},
            )
            self.assertEqual(claim.status_code, 200, claim.text)
            claim = claim.json()
            inspection = client.get(route + "/inspection", headers=reviewer)
            self.assertEqual(inspection.status_code, 200, inspection.text)
            self.assertIs(inspection.json()["breastfeeding_exception_available"], True)
            decision = {
                "generation": claim["generation"],
                "revision": claim["revision"],
                "base_decision_id": claim["base_decision_id"],
                "reason": "BREASTFEEDING_EXCEPTION",
            }
            for verdict, expected in (("REJECT", 422), ("APPROVE", 200)):
                response = client.post(
                    route + "/decision",
                    headers={**reviewer, "Idempotency-Key": verdict},
                    json={**decision, "verdict": verdict},
                )
                self.assertEqual(response.status_code, expected, response.text)
            status = client.get(f"/v1/submissions/{breastfeeding_id}", headers=headers).json()
            self.assertEqual(status["state"], "APPROVED")
            self.assertEqual(status["reason_codes"], ["BREASTFEEDING_EXCEPTION"])
            self.assertEqual(
                client.post(
                    f"/v1/submissions/{breastfeeding_id}/publish", headers=headers
                ).status_code,
                409,
            )
