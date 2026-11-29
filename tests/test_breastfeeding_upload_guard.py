"""Upload decision precedence with harmless pixels and mocked detector outputs."""

import asyncio
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from airlock.api import create_app
from airlock.browser_demo import demo_environment
from airlock.config import load_settings
from airlock.credentials import initialize
from airlock.domain import State, WorkflowError
from airlock.worker import Worker


def detection(category, box):
    return {"class": category, "score": 0.9, "box": box}


class BreastfeedingUploadGuardTests(unittest.TestCase):
    def setUp(self):
        env = self.enterContext(demo_environment(8001, detector="exposure"))
        self.configure(env, demo_port=8001)

    def configure(self, env, *, demo_port=None):
        settings = load_settings(env=env)
        app = create_app(settings, demo_port=demo_port)
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8001"))
        self.store = app.state.store
        self.worker = Worker(self.store)
        self.author = {"Authorization": "Bearer " + env["AIRLOCK_AUTHOR_TOKEN"]}
        self.reviewer = {
            "Authorization": "Bearer " + env["AIRLOCK_REVIEWER_ONE_TOKEN"],
            "X-Airlock-Review-Claim": "a" * 64,
        }
        self.runtime_versions = {
            "opencv-python-headless": settings.exposure.opencv_version,
            "onnxruntime": settings.detector.runtime_version,
            "numpy": settings.detector.numpy_version,
        }
        image = io.BytesIO()
        Image.new("RGB", (32, 32), "blue").save(image, format="PNG")
        self.image = image.getvalue()

    def scan_upload(self, name, detected):
        upload = self.client.post(
            "/v1/images/submissions",
            headers={**self.author, "Idempotency-Key": name},
            content=self.image,
        )
        self.assertEqual(upload.status_code, 202, upload.text)
        identifier = upload.json()["id"]
        claim = self.store.claim()
        self.assertIsNotNone(claim)
        self.assertEqual(claim.submission_id, identifier)
        mock_detector = (
            AsyncMock(side_effect=detected)
            if isinstance(detected, Exception)
            else AsyncMock(return_value=detected)
        )
        with (
            patch(
                "airlock.local_detector.importlib.metadata.version",
                side_effect=self.runtime_versions.__getitem__,
            ),
            patch.object(self.worker._local.adapter, "detect", mock_detector),
        ):
            outcome = asyncio.run(self.worker.scan(claim))
        mock_detector.assert_awaited_once()
        return claim, outcome

    def status(self, identifier):
        result = self.client.get(f"/v1/submissions/{identifier}", headers=self.author)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def assert_private(self, identifier, *, publish_status=409):
        publish = self.client.post(f"/v1/submissions/{identifier}/publish", headers=self.author)
        self.assertEqual(publish.status_code, publish_status, publish.text)
        self.assertEqual(self.client.get(f"/v1/published/{identifier}/media").status_code, 404)

    def test_automatic_context_cannot_replace_an_independent_or_indeterminate_result(self):
        breast = detection("FEMALE_BREAST_EXPOSED", [4, 4, 4, 4])
        other_region = [20, 20, 8, 8]
        cases = [
            (
                category,
                [breast, detection(category, other_region)],
                State.REJECTED,
                "EXPOSURE_DETECTED",
            )
            for category in (
                "FEMALE_GENITALIA_EXPOSED",
                "MALE_GENITALIA_EXPOSED",
                "ANUS_EXPOSED",
                "BUTTOCKS_EXPOSED",
            )
        ]
        cases.extend(
            (
                (
                    "conflicting_coverage",
                    [
                        breast,
                        detection("FEMALE_GENITALIA_EXPOSED", other_region),
                        detection("FEMALE_GENITALIA_COVERED", other_region),
                    ],
                    State.HELD,
                    "LOCAL_SCORES_UNVALIDATED",
                ),
                (
                    "separate_breast_regions",
                    [breast, detection("FEMALE_BREAST_EXPOSED", other_region)],
                    State.HELD,
                    "LOCAL_SCORES_UNVALIDATED",
                ),
                ("detector_timeout", TimeoutError(), State.HELD, "LOCAL_DETECTOR_TIMEOUT"),
                ("detector_error", RuntimeError(), State.HELD, "LOCAL_DETECTOR_ERROR"),
            )
        )
        for name, detected, state, reason in cases:
            with self.subTest(case=name):
                claim, outcome = self.scan_upload(name, detected)
                identifier = claim.submission_id
                self.assertEqual((outcome.state, outcome.reason), (state, reason))
                audit = self.store.audit(identifier)
                for approval_reason in ("BREASTFEEDING_EXCEPTION", "EXPOSURE_NOT_DETECTED"):
                    attempted = replace(outcome, state=State.APPROVED, reason=approval_reason)
                    with self.assertRaisesRegex(WorkflowError, "^INVALID_LOCAL_DETECTOR_EVIDENCE$"):
                        self.store.complete(claim, attempted)
                self.assertEqual(self.status(identifier)["state"], State.SCANNING)
                self.assertEqual(self.store.audit(identifier), audit)
                self.assertTrue(self.store.complete(claim, outcome))
                status = self.status(identifier)
                self.assertEqual(status["state"], state)
                self.assertEqual(status["reason_codes"], [reason])
                self.assertNotIn("approval_context", status)
                self.assert_private(identifier)

    def test_human_breastfeeding_reason_cannot_overturn_independent_exposure_on_appeal(self):
        claim, outcome = self.scan_upload(
            "appeal-exposure",
            [
                detection("FEMALE_BREAST_EXPOSED", [4, 4, 4, 4]),
                detection("ANUS_EXPOSED", [20, 20, 8, 8]),
            ],
        )
        identifier = claim.submission_id
        self.assertTrue(self.store.complete(claim, outcome))
        status = self.status(identifier)
        self.assertEqual(status["state"], State.REJECTED)
        appeal = self.client.post(
            f"/v1/submissions/{identifier}/appeals",
            headers={**self.author, "Idempotency-Key": "appeal"},
            json={key: status["appeal"][key] for key in ("base_decision_id", "revision")},
        )
        self.assertEqual(appeal.status_code, 202, appeal.text)
        route = f"/v1/review/{appeal.json()['task_id']}"
        (task,) = self.client.get("/v1/review/queue", headers=self.reviewer).json()["items"]
        rv_claim = self.client.post(
            route + "/claim",
            headers={**self.reviewer, "Idempotency-Key": "claim"},
            json={"generation": task["generation"]},
        )
        self.assertEqual(rv_claim.status_code, 200, rv_claim.text)
        inspection = self.client.get(route + "/inspection", headers=self.reviewer)
        self.assertEqual(inspection.status_code, 200, inspection.text)
        self.assertIs(inspection.json()["breastfeeding_exception_available"], False)
        payload = {
            key: rv_claim.json()[key] for key in ("base_decision_id", "generation", "revision")
        }
        response = self.client.post(
            route + "/decision",
            headers={**self.reviewer, "Idempotency-Key": "breastfeeding"},
            json={**payload, "verdict": "APPROVE", "reason": "BREASTFEEDING_EXCEPTION"},
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(response.json()["detail"], "INVALID_REVIEW_DECISION")
        self.assertEqual(self.status(identifier)["state"], State.APPEALED)
        self.assert_private(identifier)

        # Reviewers can correct erroneous detector evidence with a general appeal decision.
        response = self.client.post(
            route + "/decision",
            headers={**self.reviewer, "Idempotency-Key": "appeal-correction"},
            json={**payload, "verdict": "APPROVE", "reason": "HUMAN_DECISION"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        corrected = self.status(identifier)
        self.assertEqual(corrected["state"], State.APPROVED)
        self.assertEqual(corrected["reason_codes"], ["HUMAN_APPEAL_DECISION"])
        self.assertNotIn("approval_context", corrected)
        self.assert_private(identifier)

    def test_image_pilot_requires_separate_findings_to_be_reviewed(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        revocations = directory / "revocations.json"
        initialize(revocations)
        self.configure(
            {
                "AIRLOCK_IMAGE_PILOT": "1",
                "AIRLOCK_DATA_DIR": str(directory / "data"),
                "AIRLOCK_REVOCATIONS_FILE": str(revocations),
                "AIRLOCK_AUTHOR_TOKEN": "a" * 40,
                "AIRLOCK_OPERATOR_TOKEN": "o" * 40,
                "AIRLOCK_REVIEWER_ONE_TOKEN": "r" * 40,
            }
        )
        breast = detection("FEMALE_BREAST_EXPOSED", [4, 4, 4, 4])
        independent = detection("ANUS_EXPOSED", [20, 20, 8, 8])
        for name, findings, available in (
            ("independent-exposure", [breast, independent], False),
            ("breast-only", [breast], True),
        ):
            with self.subTest(case=name):
                claim, outcome = self.scan_upload(name, findings)
                self.assertEqual(
                    (outcome.state, outcome.reason), (State.HELD, "LOCAL_SCORES_UNVALIDATED")
                )
                self.assertTrue(self.store.complete(claim, outcome))
                (task,) = self.client.get("/v1/review/queue", headers=self.reviewer).json()["items"]
                route = f"/v1/review/{task['id']}"
                reviewer_claim = self.client.post(
                    route + "/claim",
                    headers={**self.reviewer, "Idempotency-Key": name},
                    json={"generation": task["generation"]},
                )
                self.assertEqual(reviewer_claim.status_code, 200, reviewer_claim.text)
                inspection = self.client.get(route + "/inspection", headers=self.reviewer)
                self.assertEqual(inspection.status_code, 200, inspection.text)
                self.assertIs(inspection.json()["breastfeeding_exception_available"], available)
                payload = {
                    key: reviewer_claim.json()[key]
                    for key in ("base_decision_id", "generation", "revision")
                }
                response = self.client.post(
                    route + "/decision",
                    headers={**self.reviewer, "Idempotency-Key": "exception"},
                    json={**payload, "verdict": "APPROVE", "reason": "BREASTFEEDING_EXCEPTION"},
                )
                self.assertEqual(response.status_code, 200 if available else 422, response.text)
                if not available:
                    response = self.client.post(
                        route + "/decision",
                        headers={**self.reviewer, "Idempotency-Key": "general-review"},
                        json={**payload, "verdict": "APPROVE", "reason": "HUMAN_DECISION"},
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                status = self.status(claim.submission_id)
                self.assertEqual(status["state"], State.APPROVED)
                self.assertEqual(
                    status["reason_codes"],
                    ["BREASTFEEDING_EXCEPTION" if available else "HUMAN_DECISION"],
                )
                self.assert_private(claim.submission_id, publish_status=404)
