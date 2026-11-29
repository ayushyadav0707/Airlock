"""Profile and decision boundaries for persistent image-only intake."""

import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import yaml
from fastapi.testclient import TestClient
from PIL import Image

from airlock.api import create_app
from airlock.config import ROOT, load_settings
from airlock.credentials import initialize, revoke
from airlock.domain import Outcome, Scenario, State, WorkflowError
from airlock.exposure import interpret_exposure
from airlock.images import ImageNormalizer
from airlock.local_detector import exposure_identity, exposure_workflow_decision
from airlock.store import Store
from scripts.image_pilot_backup import backup, restore, validate_snapshot
from scripts.staging_service import prepare_auto_exposure_store


class ImagePilotBoundaries(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.env = {
            "AIRLOCK_DATA_DIR": str(Path(directory) / "data"),
            "AIRLOCK_REVOCATIONS_FILE": str(Path(directory) / "revocations.json"),
            "AIRLOCK_AUTHOR_TOKEN": "A" * 32,
            "AIRLOCK_SECOND_AUTHOR_TOKEN": "B" * 32,
            "AIRLOCK_OPERATOR_TOKEN": "O" * 32,
            "AIRLOCK_REVIEWER_ONE_TOKEN": "R" * 32,
        }

    def pilot(self, **overrides):
        return load_settings(env={**self.env, "AIRLOCK_IMAGE_PILOT": "1", **overrides})

    def test_store_profile_mixing_and_config_drift_are_refused(self):
        Store(self.pilot())
        with self.assertRaisesRegex(ValueError, "storage profile or configuration differs"):
            Store(load_settings(env=self.env))
        with self.assertRaisesRegex(ValueError, "storage profile or configuration differs"):
            Store(replace(self.pilot(), config_sha256="wrong"))

    def test_pilot_cannot_adopt_an_existing_fixture_store(self):
        Store(load_settings(env=self.env))
        with self.assertRaisesRegex(ValueError, "storage profile or configuration differs"):
            Store(self.pilot())

    def test_pilot_cannot_activate_demo_or_image_registration(self):
        with self.assertRaisesRegex(ValueError, "explicit private storage"):
            self.pilot(AIRLOCK_UI_DEMO_PORT="8000")
        with self.assertRaisesRegex(ValueError, "explicit private storage"):
            self.pilot(AIRLOCK_BREASTFEEDING_REFERENCE_SHA256="0" * 64)

    def capacity_path(self, *, images: int, bytes_: int) -> Path:
        path = Path(self.env["AIRLOCK_DATA_DIR"]).parent / "storage.yaml"
        path.write_text(
            f"max_session_images: {images}\nmax_session_bytes: {bytes_}\n", encoding="utf8"
        )
        return path

    def test_pilot_storage_defaults_and_override_are_separate_from_demo_limits(self):
        default = self.pilot().images.limits
        self.assertEqual(default["max_session_images"], 512)
        self.assertEqual(default["max_session_bytes"], 256 * 1024 * 1024)

        env = {"AIRLOCK_IMAGE_PILOT_STORAGE_CONFIG": str(self.capacity_path(images=3, bytes_=1000))}
        configured = self.pilot(**env).images.limits
        demo_limits = load_settings(env={**self.env, **env}).images.limits
        self.assertEqual(configured["max_session_images"], 3)
        self.assertEqual(configured["max_session_bytes"], 1000)
        self.assertEqual(demo_limits["max_session_images"], 32)
        self.assertEqual(demo_limits["max_session_bytes"], 64 * 1024 * 1024)
        self.assertEqual(configured["max_normalized_bytes"], demo_limits["max_normalized_bytes"])

    def test_byte_capacity_admits_exact_limit_and_keeps_idempotent_retries(self):
        image = self.image_bytes()
        total_bytes = 2 * len(image)
        settings = self.pilot(
            AIRLOCK_IMAGE_PILOT_STORAGE_CONFIG=str(self.capacity_path(images=4, bytes_=total_bytes))
        )
        store = Store(settings)
        first = store.submit_image("author", image, Scenario.HOLD, "first")
        store.submit_image("author", image, Scenario.HOLD, "second")
        with self.assertRaisesRegex(WorkflowError, "^IMAGE_PILOT_STORAGE_FULL$") as failure:
            store.submit_image("author", image, Scenario.HOLD, "overflow")
        self.assertEqual(failure.exception.status, 413)
        self.assertEqual(store.submit_image("author", image, Scenario.HOLD, "first"), first)
        with store.connection() as connection:
            saved = connection.execute("SELECT COUNT(*), SUM(length(media)) FROM submissions")
            self.assertEqual(tuple(saved.fetchone()), (2, total_bytes))

    def test_raised_count_capacity_preserves_policy_history_and_backup(self):
        env = {"AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE": "1"}
        original_settings = self.pilot(
            **env,
            AIRLOCK_IMAGE_PILOT_STORAGE_CONFIG=str(
                self.capacity_path(images=32, bytes_=64 * 1024 * 1024)
            ),
        )
        original = Store(original_settings)
        image = self.image_bytes()
        first = original.submit_image("author", image, Scenario.HOLD, "first")
        claim = original.claim()
        self.assertIsNotNone(claim)
        evidence = self.exposure_evidence(original, claim.media_sha256, [])
        state, reason = exposure_workflow_decision(evidence, original_settings)
        self.assertTrue(original.complete(claim, Outcome(state, reason, evidence=evidence)))
        first_status = original.get(first, "author")
        first_audit = original.audit(first)
        self.assertEqual(first_status["state"], State.APPROVED)

        for index in range(31):
            original.submit_image("author", image, Scenario.HOLD, f"upload-{index}")
        with self.assertRaisesRegex(WorkflowError, "^IMAGE_PILOT_STORAGE_FULL$"):
            original.submit_image("author", image, Scenario.HOLD, "overflow")
        self.assertEqual(original.submit_image("author", image, Scenario.HOLD, "first"), first)

        raised_settings = self.pilot(
            **env,
            AIRLOCK_IMAGE_PILOT_STORAGE_CONFIG=str(
                self.capacity_path(images=33, bytes_=64 * 1024 * 1024)
            ),
        )
        self.assertEqual(raised_settings.config_sha256, original_settings.config_sha256)
        self.assertEqual(
            raised_settings.image_pilot_auto_profiles, original_settings.image_pilot_auto_profiles
        )
        raised = Store(raised_settings)
        final_upload = raised.submit_image("author", image, Scenario.HOLD, "overflow")
        with self.assertRaisesRegex(WorkflowError, "^IMAGE_PILOT_STORAGE_FULL$"):
            raised.submit_image("author", image, Scenario.HOLD, "over-raised-limit")
        self.assertEqual(
            raised.submit_image("author", image, Scenario.HOLD, "overflow"), final_upload
        )
        self.assertEqual(raised.get(first, "author"), first_status)
        self.assertEqual(raised.audit(first), first_audit)

        snapshot = raised_settings.data_dir.parent / "raised-capacity.sqlite3"
        digest = backup(raised_settings, snapshot)
        with self.assertRaisesRegex(ValueError, "exceeds configured storage quota"):
            validate_snapshot(snapshot, original_settings)
        restored_settings = replace(
            raised_settings, data_dir=raised_settings.data_dir.parent / "restored"
        )
        self.assertEqual(restore(restored_settings, snapshot, digest), digest)
        restored = Store(restored_settings)
        self.assertEqual(restored.get(first, "author"), first_status)
        self.assertEqual(restored.get(final_upload, "author")["state"], State.QUARANTINED)
        with restored.connection() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 33
            )

    def test_store_rejects_decisive_automatic_outcomes(self):
        store = Store(self.pilot())
        submission = store.submit_image("author", self.image_bytes(), Scenario.HOLD, "key")
        claim = store.claim()
        self.assertIsNotNone(claim)
        for state in (State.APPROVED, State.REJECTED, State.ESCALATED):
            with (
                self.subTest(state=state),
                self.assertRaisesRegex(WorkflowError, "AUTOMATIC_DETECTOR_VERDICTS_DISABLED"),
            ):
                store.complete(claim, Outcome(state, "EXPOSURE_DETECTED"))
        self.assertTrue(store.complete(claim, Outcome(State.HELD, "LOCAL_DETECTOR_ERROR")))
        self.assertEqual(store.get(submission, "author")["state"], "HELD")

    def test_three_way_routing_keeps_only_ambiguous_findings_in_review(self):
        store = Store(self.pilot(AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE="1"))
        detection = {"class": "BUTTOCKS_EXPOSED", "box": [0, 0, 16, 16], "score": 0.95}
        covered = {**detection, "class": "BUTTOCKS_COVERED"}
        breast = {**detection, "class": "FEMALE_BREAST_EXPOSED"}
        independent_findings = (
            {**detection, "score": 0.790},
            {**detection, "class": "FEMALE_GENITALIA_EXPOSED", "score": 0.751},
            {**detection, "class": "ANUS_EXPOSED", "score": 0.590},
            {**detection, "score": 0.422},
            {**detection, "score": 0.350},
        )
        weak_finding = {**detection, "class": "MALE_GENITALIA_EXPOSED", "score": 0.286}
        below_review = "EXPOSURE_BELOW_REVIEW_THRESHOLD"
        cases = (
            ([], State.APPROVED, "EXPOSURE_NOT_DETECTED"),
            ([covered], State.APPROVED, "EXPOSURE_NOT_DETECTED"),
            ([detection], State.REJECTED, "EXPOSURE_DETECTED"),
            *(([finding], State.REJECTED, "EXPOSURE_DETECTED") for finding in independent_findings),
            ([weak_finding], State.APPROVED, below_review),
            ([{**weak_finding, "score": 0.2999}], State.APPROVED, below_review),
            ([{**weak_finding, "score": 0.30}], State.HELD, "EXPOSURE_UNCERTAIN"),
            ([{**weak_finding, "score": 0.3499}], State.HELD, "EXPOSURE_UNCERTAIN"),
            (
                [weak_finding, {**weak_finding, "class": "ANUS_EXPOSED"}],
                State.HELD,
                "EXPOSURE_UNCERTAIN",
            ),
            (
                [weak_finding, {**weak_finding, "class": "FEMALE_GENITALIA_COVERED"}],
                State.HELD,
                "EXPOSURE_UNCERTAIN",
            ),
            ([detection, covered, weak_finding], State.HELD, "EXPOSURE_UNCERTAIN"),
            ([detection, covered], State.HELD, "EXPOSURE_UNCERTAIN"),
            ([breast], State.HELD, "EXPOSURE_BREAST_ONLY_REVIEW"),
            ([{**breast, "score": 0.286}], State.HELD, "EXPOSURE_BREAST_ONLY_REVIEW"),
            ([breast, weak_finding], State.HELD, "EXPOSURE_UNCERTAIN"),
            ([breast, {**detection, "score": 0.422}], State.REJECTED, "EXPOSURE_DETECTED"),
        )
        for index, (detections, expected_state, expected_reason) in enumerate(cases):
            with self.subTest(index=index):
                submission = store.submit_image(
                    "author", self.image_bytes(), Scenario.HOLD, str(index)
                )
                claim = store.claim()
                self.assertIsNotNone(claim)
                evidence = self.exposure_evidence(store, claim.media_sha256, detections)
                state, reason = exposure_workflow_decision(evidence, store.settings)
                self.assertTrue(store.complete(claim, Outcome(state, reason, evidence=evidence)))
                status = store.get(submission, "author")
                self.assertEqual(status["state"], expected_state)
                self.assertEqual(status["reason_codes"], [expected_reason])
                if expected_reason == below_review:
                    self.assertEqual(status["detector_prediction"]["label"], "possible_exposure")
                with store.connection() as connection:
                    count = connection.execute(
                        "SELECT COUNT(*) FROM review_tasks WHERE submission_id=?", (submission,)
                    ).fetchone()[0]
                self.assertEqual(count, int(expected_state == State.HELD))

        failed = store.submit_image("author", self.image_bytes(), Scenario.HOLD, "failed scan")
        claim = store.claim()
        self.assertIsNotNone(claim)
        self.assertTrue(store.complete(claim, Outcome(State.HELD, "LOCAL_DETECTOR_TIMEOUT")))
        self.assertEqual(store.get(failed, "author")["reason_codes"], ["LOCAL_DETECTOR_TIMEOUT"])

    def test_upgrade_retains_old_decisions_and_idempotent_uploads(self):
        legacy = self.pilot()
        original = Store(legacy)
        image = self.image_bytes()
        submission = original.submit_image("author", image, Scenario.HOLD, "existing")
        claim = original.claim()
        self.assertIsNotNone(claim)
        evidence = self.exposure_evidence(original, claim.media_sha256, [])
        self.assertTrue(
            original.complete(
                claim, Outcome(State.HELD, "LOCAL_SCORES_UNVALIDATED", evidence=evidence)
            )
        )
        old_status = original.get(submission, "author")
        old_audit = original.audit(submission)

        auto = self.pilot(AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE="1")
        prepare_auto_exposure_store(auto)
        prepare_auto_exposure_store(auto)
        self.assertEqual(
            len(list(auto.data_dir.parent.glob("before-exposure-routing-*.sqlite3"))), 1
        )
        upgraded = Store(auto)
        self.assertEqual(upgraded.get(submission, "author"), old_status)
        self.assertEqual(upgraded.audit(submission), old_audit)
        self.assertEqual(
            upgraded.submit_image("author", image, Scenario.HOLD, "existing"), submission
        )

        new_id = upgraded.submit_image("author", image, Scenario.HOLD, "new")
        new_claim = upgraded.claim()
        self.assertIsNotNone(new_claim)
        evidence = self.exposure_evidence(upgraded, new_claim.media_sha256, [])
        self.assertTrue(
            upgraded.complete(
                new_claim, Outcome(State.APPROVED, "EXPOSURE_NOT_DETECTED", evidence=evidence)
            )
        )
        self.assertEqual(Store(legacy).get(new_id, "author")["state"], "APPROVED")
        with self.assertRaises(WorkflowError):
            upgraded.publish(new_id, "author", "author")

    def test_new_exposure_rule_preserves_historical_decisions_and_retries(self):
        current = self.pilot(AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE="1")
        image = self.image_bytes()
        held = (State.HELD, "EXPOSURE_UNCERTAIN")
        rejected = (State.REJECTED, "EXPOSURE_DETECTED")
        approved = (State.APPROVED, "EXPOSURE_BELOW_REVIEW_THRESHOLD")
        for old_cutoff, score, expected_old, expected_new in (
            (0.80, 0.590, held, rejected),
            (None, 0.286, rejected, approved),
            (0.35, 0.286, held, approved),
        ):
            with self.subTest(old_cutoff=old_cutoff, score=score):
                (historical_hash,) = (
                    config_hash
                    for config_hash, routing in current.image_pilot_auto_profiles.items()
                    if routing.reject_min_score == old_cutoff
                    and routing.approve_below_score is None
                )
                historical = current.image_pilot_profile(historical_hash)
                self.assertNotEqual(historical.config_sha256, current.config_sha256)
                finding = [
                    {"class": "MALE_GENITALIA_EXPOSED", "box": [0, 0, 16, 16], "score": score}
                ]
                original = Store(historical)
                old_key = f"original-{old_cutoff}-{score}"
                old_id = original.submit_image("author", image, Scenario.HOLD, old_key)
                old_claim = original.claim()
                self.assertIsNotNone(old_claim)
                evidence = self.exposure_evidence(original, old_claim.media_sha256, finding)
                state, reason = exposure_workflow_decision(evidence, historical)
                self.assertTrue(
                    original.complete(old_claim, Outcome(state, reason, evidence=evidence))
                )
                old_status = original.get(old_id, "author")
                old_audit = original.audit(old_id)
                self.assertEqual((old_status["state"], old_status["reason_codes"][0]), expected_old)

                upgraded = Store(current)
                self.assertEqual(
                    upgraded.submit_image("author", image, Scenario.HOLD, old_key), old_id
                )
                self.assertIsNone(upgraded.claim())
                self.assertEqual(upgraded.get(old_id, "author"), old_status)
                self.assertEqual(upgraded.audit(old_id), old_audit)

                new_id = upgraded.submit_image(
                    "author", image, Scenario.HOLD, f"new-{old_cutoff}-{score}"
                )
                new_claim = upgraded.claim()
                self.assertIsNotNone(new_claim)
                self.assertEqual(new_claim.media_sha256, old_claim.media_sha256)
                evidence = self.exposure_evidence(upgraded, new_claim.media_sha256, finding)
                state, reason = exposure_workflow_decision(evidence, current)
                self.assertTrue(
                    upgraded.complete(new_claim, Outcome(state, reason, evidence=evidence))
                )
                new_status = upgraded.get(new_id, "author")
                self.assertEqual((new_status["state"], new_status["reason_codes"][0]), expected_new)

    @staticmethod
    def exposure_evidence(store, media_hash, detections):
        return {
            **exposure_identity(store.settings, media_hash),
            "width": 16,
            "height": 16,
            "detections": detections,
            "prediction": interpret_exposure(detections, width=16, height=16),
        }

    def local_client(self, *, enabled: bool = True, **overrides: str) -> TestClient:
        initialize(Path(self.env["AIRLOCK_REVOCATIONS_FILE"]))
        app = create_app(self.pilot(**overrides), local_author_port=8000 if enabled else None)
        return self.enterContext(
            TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
        )

    @staticmethod
    def browser_headers() -> dict[str, str]:
        return {
            "Origin": "http://127.0.0.1:8000",
            "Sec-Fetch-Site": "same-origin",
            "X-Airlock-Local-Author": "1",
        }

    def bearer(self, role: str) -> dict[str, str]:
        return {"Authorization": "Bearer " + self.env[f"AIRLOCK_{role}_TOKEN"]}

    @staticmethod
    def image_bytes() -> bytes:
        with io.BytesIO() as stream:
            Image.new("RGB", (16, 16), "blue").save(stream, format="PNG")
            return stream.getvalue()

    def test_local_upload_uses_primary_author_and_preserves_bearer_access(self):
        client = self.local_client()
        image = self.image_bytes()
        headers = {**self.browser_headers(), "Idempotency-Key": "direct-local-upload"}
        with patch.object(ImageNormalizer, "normalize", return_value=image) as normalize:
            unauthenticated = client.post(
                "/v1/images/submissions",
                headers={**headers, "Origin": "http://other.test"},
                content=image,
            )
            self.assertEqual(unauthenticated.status_code, 401, unauthenticated.text)
            normalize.assert_not_awaited()
            upload = client.post("/v1/images/submissions", headers=headers, content=image)
        self.assertEqual(upload.status_code, 202, upload.text)
        normalize.assert_awaited_once_with(image)
        path = f"/v1/submissions/{upload.json()['id']}"
        self.assertEqual(client.get(path, headers=self.bearer("AUTHOR")).json(), upload.json())
        self.assertEqual(client.get(path, headers=self.bearer("SECOND_AUTHOR")).status_code, 404)

        referer_headers = {
            "Referer": "http://localhost:8000/",
            "Sec-Fetch-Site": "same-origin",
            "X-Airlock-Local-Author": "1",
        }
        status = client.get("http://localhost:8000" + path, headers=referer_headers)
        self.assertEqual(status.status_code, 200, status.text)
        self.assertEqual(status.json(), upload.json())

        other = client.app.state.store.submit_image(
            "second-author", image, Scenario.HOLD, "second-author-upload"
        )
        other_path = f"/v1/submissions/{other}"
        self.assertEqual(client.get(other_path, headers=self.browser_headers()).status_code, 404)
        self.assertEqual(
            client.get(other_path, headers=self.bearer("SECOND_AUTHOR")).status_code, 200
        )

    def test_local_author_requires_exact_loopback_browser_context(self):
        client = self.local_client()
        path = f"/v1/submissions/{'a' * 32}"
        valid = self.browser_headers()
        for overrides in (
            {"Host": "localhost:8000"},
            {"Host": "127.0.0.1:8001"},
            {"Host": "example.test:8000", "Origin": "http://example.test:8000"},
            {"Origin": "http://127.0.0.1:8000.example.test"},
            {"Origin": "null"},
            {"Referer": "http://127.0.0.1:8001/"},
            {"Sec-Fetch-Site": "same-site"},
            {"Sec-Fetch-Site": "cross-site"},
            {"X-Airlock-Local-Author": "0"},
        ):
            with self.subTest(overrides=overrides):
                self.assertEqual(client.get(path, headers={**valid, **overrides}).status_code, 401)
        for key in valid:
            with self.subTest(missing=key):
                without = {name: value for name, value in valid.items() if name != key}
                self.assertEqual(client.get(path, headers=without).status_code, 401)
        for key, value in {**valid, "Host": "127.0.0.1:8000"}.items():
            with self.subTest(duplicate=key):
                duplicate = [*valid.items(), ("Host", "127.0.0.1:8000"), (key, value)]
                self.assertEqual(client.get(path, headers=duplicate).status_code, 401)
        self.assertEqual(
            client.get(path, headers={**valid, "Authorization": "Bearer invalid"}).status_code,
            401,
        )
        with TestClient(
            client.app, base_url="http://127.0.0.1:8000", client=("192.0.2.1", 50000)
        ) as remote:
            response = remote.get(path, headers={**valid, "X-Forwarded-For": "127.0.0.1"})
            self.assertEqual(response.status_code, 401, response.text)
            response = remote.get(path, headers=self.bearer("AUTHOR"))
            self.assertEqual(response.status_code, 404, response.text)

    def test_direct_author_requires_opt_in_and_respects_live_revocation(self):
        client = self.local_client(enabled=False)
        status_path = f"/v1/submissions/{'a' * 32}"
        valid = self.browser_headers()
        self.assertEqual(client.get(status_path, headers=valid).status_code, 401)
        self.assertEqual(client.get(status_path, headers=self.bearer("AUTHOR")).status_code, 404)
        with self.assertRaisesRegex(ValueError, "requires the local image pilot"):
            create_app(load_settings(env=self.env), local_author_port=8000)

        app = create_app(self.pilot(), local_author_port=8000)
        identifier = app.state.store.submit_image(
            "author", self.image_bytes(), Scenario.HOLD, "already-submitted"
        )
        status_path = f"/v1/submissions/{identifier}"
        with TestClient(app, base_url=str(client.base_url), client=("127.0.0.1", 50000)) as live:
            self.assertEqual(live.get(status_path, headers=valid).status_code, 200)
            revoke(Path(self.env["AIRLOCK_REVOCATIONS_FILE"]), self.env["AIRLOCK_AUTHOR_TOKEN"])
            self.assertEqual(live.get(status_path, headers=valid).status_code, 401)
            self.assertEqual(live.get(status_path, headers=self.bearer("AUTHOR")).status_code, 401)

    def test_direct_author_cannot_access_other_methods_or_private_routes(self):
        client = self.local_client()
        identifier = client.app.state.store.submit_image(
            "author", self.image_bytes(), Scenario.HOLD, "private-image"
        )
        path = f"/v1/submissions/{identifier}"
        for method, route, code in (
            ("GET", f"{path}/media", 401),
            ("GET", f"{path}/audit", 401),
            ("GET", "/v1/review/queue", 401),
            ("GET", "/v1/operator/readiness", 401),
            ("POST", f"{path}/publish", 404),
            ("GET", f"/v1/published/{identifier}/media", 404),
            ("GET", "/v1/images/submissions", 401),
            ("HEAD", path, 401),
            ("POST", path, 401),
            ("GET", f"{path}/appeals", 401),
            ("GET", "/v1/submissions/invalid-id", 401),
        ):
            with self.subTest(method=method, route=route):
                response = client.request(method, route, headers=self.browser_headers())
                self.assertEqual(response.status_code, code, response.text)
        self.assertEqual(
            client.get(f"{path}/media", headers=self.bearer("AUTHOR")).status_code, 200
        )
        self.assertEqual(
            client.get("/v1/review/queue", headers=self.bearer("REVIEWER_ONE")).status_code, 200
        )
        self.assertEqual(
            client.get(f"{path}/audit", headers=self.bearer("OPERATOR")).status_code, 200
        )

    def claim_held_image(self, client: TestClient, upload_key: str):
        store = client.app.state.store
        identifier = store.submit_image("author", self.image_bytes(), Scenario.HOLD, upload_key)
        scan = store.claim()
        self.assertIsNotNone(scan)
        evidence = self.exposure_evidence(store, scan.media_sha256, [])
        self.assertTrue(
            store.complete(scan, Outcome(State.HELD, "LOCAL_SCORES_UNVALIDATED", evidence=evidence))
        )
        review_path, review_headers, decision_data = self.claim_open_review(client)
        return identifier, review_path, review_headers, decision_data

    def claim_open_review(self, client: TestClient):
        reviewer = self.bearer("REVIEWER_ONE")
        queue = client.get("/v1/review/queue", headers=reviewer)
        self.assertEqual(queue.status_code, 200, queue.text)
        (task,) = queue.json()["items"]
        review_path = f"/v1/review/{task['id']}"
        review_headers = {**reviewer, "X-Airlock-Review-Claim": "a" * 64}
        claim = client.post(
            f"{review_path}/claim",
            headers={**review_headers, "Idempotency-Key": "claim"},
            json={"generation": task["generation"]},
        )
        self.assertEqual(claim.status_code, 200, claim.text)
        decision_data = {
            key: claim.json()[key] for key in ("base_decision_id", "generation", "revision")
        }
        return review_path, review_headers, decision_data

    def test_training_label_requires_current_reveal_and_stays_private(self):
        client = self.local_client()
        store = client.app.state.store
        for verdict, state, label in (
            ("REJECT", "REJECTED", "breastfeeding"),
            ("APPROVE", "APPROVED", "skin_to_skin"),
        ):
            with self.subTest(verdict=verdict, label=label):
                identifier, path, review_headers, decision_data = self.claim_held_image(
                    client, f"upload-{verdict}"
                )
                inspected = client.get(f"{path}/inspection", headers=review_headers)
                self.assertEqual(inspected.status_code, 200, inspected.text)
                self.assertIsNone(inspected.json()["evidence"])

                decision_headers = {**review_headers, "Idempotency-Key": "decision"}
                body = {
                    **decision_data,
                    "verdict": verdict,
                    "reason": "HUMAN_DECISION",
                    "training_label": label,
                }
                before_reveal = client.post(f"{path}/decision", headers=decision_headers, json=body)
                self.assertEqual(before_reveal.status_code, 422, before_reveal.text)
                self.assertEqual(before_reveal.json()["detail"], "TRAINING_LABEL_REQUIRES_REVEAL")

                reveal = client.post(
                    f"{path}/reveal",
                    headers={**review_headers, "Idempotency-Key": "reveal"},
                    json={"frame_id": "fixture"},
                )
                self.assertEqual(reveal.status_code, 200, reveal.text)
                self.assertEqual(reveal.headers["content-type"], "image/png")

                if verdict == "REJECT":
                    release = client.post(
                        f"{path}/release",
                        headers={**review_headers, "Idempotency-Key": "release"},
                        json={key: body[key] for key in ("generation", "revision")},
                    )
                    self.assertEqual(release.status_code, 200, release.text)
                    review_headers = {**review_headers, "X-Airlock-Review-Claim": "b" * 64}
                    reclaimed = client.post(
                        f"{path}/claim",
                        headers={**review_headers, "Idempotency-Key": "reclaim"},
                        json={"generation": body["generation"]},
                    )
                    self.assertEqual(reclaimed.status_code, 200, reclaimed.text)
                    body.update({key: reclaimed.json()[key] for key in ("generation", "revision")})
                    decision_headers = {**review_headers, "Idempotency-Key": "decision"}
                    before_reveal = client.post(
                        f"{path}/decision", headers=decision_headers, json=body
                    )
                    self.assertEqual(before_reveal.status_code, 422, before_reveal.text)
                    self.assertEqual(
                        before_reveal.json()["detail"], "TRAINING_LABEL_REQUIRES_REVEAL"
                    )
                    second_reveal = client.post(
                        f"{path}/reveal",
                        headers={**review_headers, "Idempotency-Key": "second-reveal"},
                        json={"frame_id": "fixture"},
                    )
                    self.assertEqual(second_reveal.status_code, 200, second_reveal.text)

                decided = client.post(f"{path}/decision", headers=decision_headers, json=body)
                self.assertEqual(decided.status_code, 200, decided.text)
                receipt = decided.json()
                self.assertEqual(receipt["training_label"], label)
                self.assertEqual(receipt["state"], state)
                replayed = client.post(f"{path}/decision", headers=decision_headers, json=body)
                self.assertEqual(replayed.status_code, 200, replayed.text)
                self.assertEqual(replayed.json(), receipt)
                changed = client.post(
                    f"{path}/decision",
                    headers=decision_headers,
                    json={**body, "training_label": "unclear"},
                )
                self.assertEqual(changed.status_code, 409, changed.text)
                self.assertEqual(changed.json()["detail"], "IDEMPOTENCY_CONFLICT")

                with store.connection() as connection:
                    (stored,) = connection.execute(
                        "SELECT result FROM review_commands WHERE task_id=? AND kind='decision'",
                        (receipt["id"],),
                    ).fetchall()
                    self.assertEqual(json.loads(stored["result"]), receipt)
                    decision = connection.execute(
                        "SELECT submission_id, source, target, reason FROM decision_history WHERE id=?",
                        (receipt["decision_id"],),
                    ).fetchone()
                    self.assertEqual(
                        tuple(decision), (identifier, "human", state, "HUMAN_DECISION")
                    )
                status = client.get(f"/v1/submissions/{identifier}", headers=self.bearer("AUTHOR"))
                self.assertEqual(status.status_code, 200, status.text)
                self.assertEqual(status.json()["state"], state)
                self.assertEqual(status.json()["reason_codes"], ["HUMAN_DECISION"])
                self.assertNotIn("training_label", status.json())

    def test_nonpilot_review_refuses_training_label(self):
        initialize(Path(self.env["AIRLOCK_REVOCATIONS_FILE"]))
        review_config = Path(self.env["AIRLOCK_DATA_DIR"]).with_name("review.yaml")
        review = yaml.safe_load((ROOT / "configs/review.yaml").read_bytes())
        review["enabled"] = True
        review_config.write_text(yaml.safe_dump(review), encoding="utf8")
        settings = load_settings(env={**self.env, "AIRLOCK_REVIEW_CONFIG": str(review_config)})
        app = create_app(settings)
        client = self.enterContext(TestClient(app))
        store = app.state.store
        fixture = next(iter(settings.approved_fixtures.values()))
        store.submit("author", fixture, Scenario.HOLD, "fixture")
        self.assertTrue(store.complete(store.claim(), Outcome(State.HELD, "MOCK_UNCERTAIN", 0.5)))
        path, review_headers, decision_data = self.claim_open_review(client)
        headers = {**review_headers, "Idempotency-Key": "decision"}
        body = {**decision_data, "verdict": "APPROVE", "reason": "HUMAN_DECISION"}
        refused = client.post(
            f"{path}/decision", headers=headers, json={**body, "training_label": "other"}
        )
        self.assertEqual(refused.status_code, 422, refused.text)
        self.assertEqual(refused.json()["detail"], "INVALID_TRAINING_LABEL")
        decided = client.post(f"{path}/decision", headers=headers, json=body)
        self.assertEqual(decided.status_code, 200, decided.text)

    def scan_pilot_image(
        self, store: Store, key: str, findings: list[dict], *, owner: str = "author"
    ) -> str:
        identifier = store.submit_image(owner, self.image_bytes(), Scenario.HOLD, key)
        claim = store.claim()
        self.assertIsNotNone(claim)
        self.assertEqual(claim.submission_id, identifier)
        evidence = self.exposure_evidence(store, claim.media_sha256, findings)
        result = exposure_workflow_decision(evidence, store.settings)
        self.assertTrue(store.complete(claim, Outcome(*result, evidence=evidence)))
        return identifier

    def test_auto_approved_training_label_requires_reviewer_reveal_and_preserves_decision(self):
        self.env["AIRLOCK_REVIEWER_TWO_TOKEN"] = "S" * 32
        client = self.local_client(AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE="1")
        store = client.app.state.store
        identifier = self.scan_pilot_image(store, "auto-approved", [])
        status_path = f"/v1/submissions/{identifier}"
        path = f"/v1/review/training/{identifier}"
        author = self.bearer("AUTHOR")
        reviewer = self.bearer("REVIEWER_ONE")
        body = {"training_label": "swimwear"}
        initial = client.get(status_path, headers=author).json()
        self.assertEqual(initial["state"], "APPROVED")
        self.assertEqual(initial["reason_codes"], ["EXPOSURE_NOT_DETECTED"])
        with store.connection() as connection:
            decision_id, config_hash, policy_version = connection.execute(
                "SELECT effective_decision_id, config_sha256, policy_version FROM submissions WHERE id=?",
                (identifier,),
            ).fetchone()

        for operation, payload in (("label", body), ("reveal", {})):
            with self.subTest(operation=operation):
                forbidden = client.post(f"{path}/{operation}", headers=author, json=payload)
                self.assertEqual(forbidden.status_code, 403, forbidden.text)
        before_reveal = client.post(f"{path}/label", headers=reviewer, json=body)
        self.assertEqual(before_reveal.status_code, 422, before_reveal.text)
        self.assertEqual(before_reveal.json()["detail"], "TRAINING_LABEL_REQUIRES_REVEAL")

        shown = client.post(f"{path}/reveal", headers=reviewer, json={})
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertEqual(shown.headers["content-type"], "image/png")
        self.assertEqual(shown.headers["cache-control"], "no-store")
        with Image.open(io.BytesIO(shown.content)) as image:
            self.assertEqual((image.format, image.size), ("PNG", (16, 16)))
        second_reviewer = client.post(
            f"{path}/label", headers=self.bearer("REVIEWER_TWO"), json=body
        )
        self.assertEqual(second_reviewer.status_code, 422, second_reviewer.text)
        self.assertEqual(second_reviewer.json()["detail"], "TRAINING_LABEL_REQUIRES_REVEAL")

        recorded = client.post(f"{path}/label", headers=reviewer, json=body)
        self.assertEqual(recorded.status_code, 200, recorded.text)
        expected = {"id": identifier, "training_label": "swimwear", "state": "APPROVED"}
        self.assertEqual(recorded.json(), expected)
        retry = client.post(f"{path}/label", headers=reviewer, json=body)
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertEqual(retry.json(), expected)
        changed = client.post(f"{path}/label", headers=reviewer, json={"training_label": "other"})
        self.assertEqual(changed.status_code, 409, changed.text)
        self.assertEqual(changed.json()["detail"], "TRAINING_LABEL_ALREADY_SAVED")

        status = client.get(status_path, headers=author)
        self.assertEqual(status.status_code, 200, status.text)
        self.assertEqual(status.json(), initial)
        (label_event,) = [
            event for event in store.audit(identifier) if event["event"] == "TRAINING_LABEL"
        ]
        self.assertEqual(label_event["actor"], "reviewer-one")
        self.assertEqual(label_event["decision_id"], decision_id)
        self.assertEqual(label_event["config_sha256"], config_hash)
        self.assertEqual(label_event["policy_version"], policy_version)
        self.assertEqual(label_event["reason_codes"], ["swimwear"])
        revealed = client.post(f"{path}/reveal", headers=reviewer, json={})
        self.assertEqual(revealed.headers["x-airlock-training-label"], "swimwear")
        version = int(revealed.headers["x-airlock-training-label-version"])
        change = {"training_label": "other", "label_version": version}
        updated = client.post(f"{path}/label", headers=reviewer, json=change)
        self.assertEqual(updated.json(), {**expected, "training_label": "other"})
        self.assertEqual(
            client.post(f"{path}/label", headers=reviewer, json=change).json(), updated.json()
        )
        stale = client.post(
            f"{path}/label", headers=reviewer, json={**body, "label_version": version}
        )
        self.assertEqual(stale.json()["detail"], "STALE_TRAINING_LABEL")
        reopened = client.post(f"{path}/reveal", headers=reviewer, json={})
        self.assertEqual(reopened.headers["x-airlock-training-label"], "other")
        restore_label = {
            **body,
            "label_version": int(reopened.headers["x-airlock-training-label-version"]),
        }
        self.assertEqual(
            client.post(f"{path}/label", headers=reviewer, json=restore_label).json(), expected
        )
        self.assertEqual(client.get(status_path, headers=author).json(), initial)
        with store.connection() as connection:
            history = connection.execute(
                "SELECT id FROM decision_history WHERE submission_id=?", (identifier,)
            ).fetchall()
            self.assertEqual([row["id"] for row in history], [decision_id])
            self.assertFalse(
                connection.execute(
                    "SELECT 1 FROM review_tasks WHERE submission_id=?", (identifier,)
                ).fetchone()
            )

    def test_selective_labels_only_offer_automatically_approved_primary_author_images(self):
        client = self.local_client(AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE="1")
        store = client.app.state.store
        breast = {"class": "FEMALE_BREAST_EXPOSED", "box": [0, 0, 12, 12], "score": 0.75}
        held = self.scan_pilot_image(store, "held", [breast])
        rejected = self.scan_pilot_image(
            store, "rejected", [{**breast, "class": "BUTTOCKS_EXPOSED"}]
        )
        second_author = self.scan_pilot_image(store, "second-author", [], owner="second-author")
        reviewer = self.bearer("REVIEWER_ONE")

        def assert_ineligible(identifier: str):
            path = f"/v1/review/training/{identifier}"
            for operation, payload in (("reveal", {}), ("label", {"training_label": "other"})):
                response = client.post(f"{path}/{operation}", headers=reviewer, json=payload)
                self.assertEqual(response.status_code, 404, response.text)

        self.assertEqual(store.get(held, "author")["state"], "HELD")
        self.assertEqual(store.get(rejected, "author")["state"], "REJECTED")
        self.assertEqual(store.get(second_author, "second-author")["state"], "APPROVED")
        assert_ineligible(held)
        assert_ineligible(rejected)
        assert_ineligible(second_author)
        path, review_headers, decision_data = self.claim_open_review(client)
        reviewed = client.post(
            f"{path}/decision",
            headers={**review_headers, "Idempotency-Key": "decision"},
            json={**decision_data, "verdict": "APPROVE", "reason": "HUMAN_DECISION"},
        )
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        self.assertEqual(store.get(held, "author")["state"], "APPROVED")
        assert_ineligible(held)

    def test_existing_primary_author_submission_can_be_appealed_without_bearer(self):
        client = self.local_client()
        identifier, review_path, review_headers, decision_data = self.claim_held_image(
            client, "old-submission"
        )
        rejection = {**decision_data, "verdict": "REJECT", "reason": "HUMAN_DECISION"}
        decision_headers = {**review_headers, "Idempotency-Key": "decision"}
        rejected = client.post(
            f"{review_path}/decision",
            headers=decision_headers,
            json=rejection,
        )
        self.assertEqual(rejected.status_code, 200, rejected.text)
        self.assertNotIn("training_label", rejected.json())
        retried = client.post(
            f"{review_path}/decision",
            headers=decision_headers,
            json={**rejection, "training_label": None},
        )
        self.assertEqual(retried.status_code, 200, retried.text)
        self.assertEqual(retried.json(), rejected.json())

        path = f"/v1/submissions/{identifier}"
        status = client.get(path, headers=self.browser_headers())
        self.assertEqual(status.status_code, 200, status.text)
        self.assertEqual(status.json()["state"], "REJECTED")
        appeal = status.json()["appeal"]
        payload = {key: appeal[key] for key in ("base_decision_id", "revision")}
        result = client.post(
            f"{path}/appeals",
            headers={**self.browser_headers(), "Idempotency-Key": "direct-local-appeal"},
            json=payload,
        )
        self.assertEqual(result.status_code, 202, result.text)
        self.assertEqual(result.json()["state"], "APPEALED")
