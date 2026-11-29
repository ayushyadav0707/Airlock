"""Mocked inference boundary tests; no content assessment or accuracy evaluation."""

import asyncio
import copy
import hashlib
import json
import os
import unittest
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import yaml
from fastapi.testclient import TestClient

from airlock.api import create_app
from airlock.browser_demo import demo_environment
from airlock.config import load_settings
from airlock.domain import Outcome, Scenario, State, WorkflowError
from airlock.local_detector import LocalDetector, validated_evidence
from airlock.store import Store
from airlock.worker import Worker


def evidence(settings, media, score=0.5):
    c = settings.detector
    return {
        "kind": "local_detector",
        "simulation": False,
        "calibrated": False,
        "routing": "hold_all",
        "scores": {"normal": 1 - score, "nsfw": score},
        "media_sha256": hashlib.sha256(media).hexdigest(),
        "model_sha256": c.model_sha256,
        "processor_sha256": c.processor_sha256,
        "model_revision": c.revision,
        "runtime_version": c.runtime_version,
        "numpy_version": c.numpy_version,
        "provider": "CPUExecutionProvider",
        "preprocessing": "RGB;224x224 bilinear;/255;mean/std .5",
    }


class LocalDetectorTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.env = stack.enter_context(demo_environment(8001, detector="local"))
        self.settings = load_settings(env=self.env)
        self.app = create_app(self.settings, demo_port=8001)
        self.client = stack.enter_context(TestClient(self.app, base_url="http://127.0.0.1:8001"))
        self.store = self.app.state.store
        self.media = next(iter(self.settings.approved_fixtures.values()))
        self.headers = {"Authorization": "Bearer " + self.env["AIRLOCK_AUTHOR_TOKEN"]}
        self.reviewer = {"Authorization": "Bearer " + self.env["AIRLOCK_REVIEWER_ONE_TOKEN"]}

    def claim(self):
        sid = self.store.submit("author", self.media, Scenario.HOLD, "one")
        return sid, self.store.claim()

    def fake_process(self, output):
        return SimpleNamespace(returncode=0, communicate=AsyncMock(return_value=(output, b"")))

    def test_extreme_scores_hold_and_no_legacy_score(self):
        for score in (0.0, 0.1, 0.5, 0.9, 1.0):
            with self.subTest(score=score):
                value = evidence(self.settings, self.media, score)
                proc = self.fake_process(json.dumps(value).encode())
                with (
                    patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)) as spawn,
                    patch.dict(os.environ, {"AIRLOCK_AUTHOR_TOKEN": "do-not-forward"}),
                ):
                    result = asyncio.run(
                        LocalDetector(self.settings).scan(SimpleNamespace(media=self.media))
                    )
                self.assertEqual(result.state, State.HELD)
                self.assertEqual(result.reason, "LOCAL_SCORES_UNVALIDATED")
                self.assertIsNone(result.simulated_score)
                self.assertNotIn("AIRLOCK_AUTHOR_TOKEN", spawn.call_args.kwargs["env"])

    def test_provenance_score_and_json_corruption_fail_closed(self):
        good = evidence(self.settings, self.media)
        values = []
        for key, value in (
            ("simulation", True),
            ("model_sha256", "0" * 64),
            ("media_sha256", "0" * 64),
            ("routing", "approve"),
            ("provider", "CUDA"),
        ):
            wrong = copy.deepcopy(good)
            wrong[key] = value
            values.append(json.dumps(wrong).encode())
        for score in (float("nan"), -0.1, 1.1, True):
            wrong = copy.deepcopy(good)
            wrong["scores"]["nsfw"] = score
            values.append(json.dumps(wrong).encode())
        values += [b'{"kind":1,"kind":2}', b"not json", b"x" * 16385]
        for value in values:
            with (
                self.subTest(value=value[:50]),
                patch(
                    "asyncio.create_subprocess_exec",
                    AsyncMock(return_value=self.fake_process(value)),
                ),
            ):
                result = asyncio.run(
                    LocalDetector(self.settings).scan(SimpleNamespace(media=self.media))
                )
                self.assertEqual(result.reason, "LOCAL_DETECTOR_ERROR")
                self.assertIsNone(result.evidence)

    def test_timeout_kills_child_and_releases_slot(self):
        async def run():
            proc = SimpleNamespace(
                returncode=None,
                communicate=AsyncMock(side_effect=TimeoutError),
                kill=Mock(),
                wait=AsyncMock(),
            )
            detector = LocalDetector(self.settings)
            with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)):
                result = await detector.scan(SimpleNamespace(media=self.media))
            self.assertEqual(result.reason, "LOCAL_DETECTOR_TIMEOUT")
            proc.kill.assert_called_once()
            proc.wait.assert_awaited_once()
            self.assertFalse(detector.slot.locked())

        asyncio.run(run())

    def test_cancellation_kills_child(self):
        async def run():
            proc = SimpleNamespace(
                returncode=None,
                communicate=AsyncMock(side_effect=asyncio.CancelledError),
                kill=Mock(),
                wait=AsyncMock(),
            )
            detector = LocalDetector(self.settings)
            with (
                patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)),
                self.assertRaises(asyncio.CancelledError),
            ):
                await detector.scan(SimpleNamespace(media=self.media))
            proc.kill.assert_called_once()
            proc.wait.assert_awaited_once()
            self.assertFalse(detector.slot.locked())

        asyncio.run(run())

    def test_busy_and_failed_child_have_no_mock_fallback(self):
        async def run():
            detector = LocalDetector(self.settings)
            async with detector.slot:
                self.assertEqual(
                    (await detector.scan(SimpleNamespace(media=self.media))).reason,
                    "LOCAL_DETECTOR_BUSY",
                )
            with patch("asyncio.create_subprocess_exec", AsyncMock(side_effect=OSError)):
                self.assertEqual(
                    (await detector.scan(SimpleNamespace(media=self.media))).reason,
                    "LOCAL_DETECTOR_ERROR",
                )

        asyncio.run(run())

    def test_automatic_decisive_verdicts_and_fake_evidence_refused(self):
        sid, claim = self.claim()
        for state in (State.APPROVED, State.REJECTED):
            with self.assertRaisesRegex(WorkflowError, "AUTOMATIC_DETECTOR_VERDICTS_DISABLED"):
                self.store.complete(claim, Outcome(state, "MOCK_APPROVE", 0.01))
        with self.assertRaisesRegex(WorkflowError, "INVALID_LOCAL_DETECTOR_EVIDENCE"):
            self.store.complete(claim, Outcome(State.HELD, "LOCAL_SCORES_UNVALIDATED", evidence={}))
        self.assertEqual(self.client.get(f"/v1/published/{sid}/media").status_code, 404)

    def test_real_evidence_persists_immutable_and_status_is_real(self):
        sid, claim = self.claim()
        value = evidence(self.settings, self.media)
        self.assertTrue(
            self.store.complete(
                claim, Outcome(State.HELD, "LOCAL_SCORES_UNVALIDATED", evidence=value)
            )
        )
        status = self.store.get(sid, "author")
        self.assertFalse(status["simulation"])
        self.assertEqual(status["detector_scores"], value["scores"])
        self.assertEqual(status["detector_prediction"], {"label": "uncertain", "score": None})
        with self.store.connection() as connection:
            row = connection.execute(
                "SELECT * FROM decision_history WHERE submission_id=?", (sid,)
            ).fetchone()
            self.assertIsNone(row["simulated_score"])
            with self.assertRaises(Exception):
                connection.execute("UPDATE scan_evidence SET payload='{}'")
        self.assertEqual(
            len(self.client.get("/v1/review/queue", headers=self.reviewer).json()["items"]), 1
        )

    def test_status_and_detector_evidence_share_a_snapshot(self):
        sid, claim = self.claim()
        value = evidence(self.settings, self.media)
        writer = Store(self.settings)
        before = self.store.connection

        @contextmanager
        def racing_connection():
            with before() as connection:

                def execute(statement, *parameters):
                    if "SELECT e.payload FROM scan_evidence" in statement:
                        self.assertTrue(
                            writer.complete(
                                claim,
                                Outcome(State.HELD, "LOCAL_SCORES_UNVALIDATED", evidence=value),
                            )
                        )
                    return connection.execute(statement, *parameters)

                yield SimpleNamespace(execute=execute)

        with patch.object(self.store, "connection", racing_connection):
            status = self.store.get(sid)
        self.assertEqual(status["state"], "SCANNING")
        self.assertNotIn("detector_prediction", status)
        status = self.store.get(sid)
        self.assertEqual(status["state"], "HELD")
        self.assertEqual(status["detector_scores"], value["scores"])

    def test_failures_never_enter_review_queue(self):
        sid, claim = self.claim()
        with self.assertRaisesRegex(WorkflowError, "INVALID_LOCAL_DETECTOR_EVIDENCE"):
            self.store.complete(claim, Outcome(State.HELD, "LOCAL_DETECTOR_ERROR", evidence={}))
        self.store.complete(claim, Outcome(State.HELD, "LOCAL_DETECTOR_ERROR"))
        self.assertEqual(
            self.client.get("/v1/review/queue", headers=self.reviewer).json()["items"], []
        )
        status = self.store.get(sid)
        self.assertEqual(status["state"], "HELD")
        self.assertNotIn("detector_prediction", status)

    def test_author_receives_top_model_class_without_moderation_approval(self):
        for score, label in ((0.2, "normal"), (0.8, "nsfw")):
            with self.subTest(label=label):
                sid = self.store.submit("author", self.media, Scenario.HOLD, label)
                path = f"/v1/submissions/{sid}"
                self.assertNotIn(
                    "detector_prediction", self.client.get(path, headers=self.headers).json()
                )
                self.store.complete(
                    self.store.claim(),
                    Outcome(
                        State.HELD,
                        "LOCAL_SCORES_UNVALIDATED",
                        evidence=evidence(self.settings, self.media, score),
                    ),
                )
                status = self.client.get(path, headers=self.headers).json()
                self.assertEqual(status["detector_prediction"], {"label": label, "score": 0.8})
                self.assertEqual(status["verdict"], "HOLD")
                self.assertIs(status["calibrated"], False)
                self.assertEqual(self.client.get(path, headers=self.reviewer).status_code, 403)
                self.assertEqual(self.client.get(f"/v1/published/{sid}/media").status_code, 404)

    def test_mock_scenarios_disabled_and_pages_mark_real_mode(self):
        response = self.client.post(
            "/v1/submissions",
            headers={**self.headers, "Idempotency-Key": "bad"},
            data={"scenario": "approve"},
            files={"file": ("fixture.ppm", self.media)},
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"], "MOCK_SCENARIO_DISABLED")
        for path in ("/", "/review"):
            self.assertIn('data-mode="experimental_local"', self.client.get(path).text)
        self.assertFalse(self.client.get("/health").json()["simulation"])

    def test_thresholds_pins_and_persistent_mode_refused(self):
        from pathlib import Path

        path = Path(self.env["AIRLOCK_DETECTOR_CONFIG"])
        original = path.read_bytes()
        config = yaml.safe_load(original)
        for key, value in (
            ("approve_threshold", 0.1),
            ("reject_threshold", 0.9),
            ("routing", "thresholds"),
            ("model_sha256", "0" * 64),
        ):
            modified = dict(config)
            modified[key] = value
            path.write_text(yaml.safe_dump(modified), encoding="utf8")
            with self.assertRaises(ValueError):
                load_settings(env=self.env)
        path.write_bytes(original)
        with self.assertRaises(ValueError):
            load_settings(
                env={
                    **self.env,
                    "AIRLOCK_DATA_DIR": str(self.settings.data_dir.parent / "persistent"),
                }
            )
        self.assertFalse(
            load_settings(
                env={"AIRLOCK_AUTHOR_TOKEN": "a" * 32, "AIRLOCK_OPERATOR_TOKEN": "b" * 32}
            ).detector.enabled
        )

    def test_worker_calls_local_instead_of_mock(self):
        _, claim = self.claim()
        worker = Worker(self.store, detector_factory=Mock(side_effect=AssertionError))
        worker._local.scan = AsyncMock(return_value=Outcome(State.HELD, "LOCAL_DETECTOR_ERROR"))
        self.assertEqual(asyncio.run(worker.scan(claim)).reason, "LOCAL_DETECTOR_ERROR")
        worker._local.scan.assert_awaited_once()

    def test_validator_rejects_non_normalized_scores(self):
        value = evidence(self.settings, self.media)
        value["scores"] = {"normal": 0.8, "nsfw": 0.8}
        with self.assertRaises(ValueError):
            validated_evidence(value, self.settings, hashlib.sha256(self.media).hexdigest())

    def test_child_refuses_missing_corrupt_model_and_runtime_mismatch(self):
        from pathlib import Path

        from airlock.local_inference import infer

        config = {
            "runtime_version": "reviewed",
            "numpy_version": "reviewed",
            "model_path": str(self.settings.data_dir.parent / "missing.onnx"),
            "model_bytes": 4,
            "model_sha256": "0" * 64,
        }
        with (
            patch.dict("sys.modules", {"numpy": Mock(), "onnxruntime": Mock()}),
            patch("importlib.metadata.version", return_value="wrong"),
        ):
            with self.assertRaisesRegex(ValueError, "Runtime identity"):
                infer(self.media, config)
        with (
            patch.dict("sys.modules", {"numpy": Mock(), "onnxruntime": Mock()}),
            patch("importlib.metadata.version", return_value="reviewed"),
        ):
            with self.assertRaises(FileNotFoundError):
                infer(self.media, config)
            Path(config["model_path"]).write_bytes(b"fake")
            with self.assertRaisesRegex(ValueError, "Model identity"):
                infer(self.media, config)
