"""Observed operator statistics and bounded harmless demonstrations."""

import asyncio
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from airlock.api import create_app
from airlock.appeals import Appeals
from airlock.config import Actor
from airlock.domain import Scenario
from airlock.operator_api import (
    install_operator_routes,
    observed_latency,
    operator_configuration,
    sampling_summary,
    statistics,
)
from tests import test_phase2 as prior
from tests import test_workflow as baseline


class OperatorTests(TestCase):
    setUp = prior.Phase2Tests.setUp
    held = prior.Phase2Tests.held
    payload = prior.Phase2Tests.payload

    def client(self, settings=None):
        app = create_app(settings or self.settings)
        app.state.store.clock = lambda: self.now[0]
        if not getattr(app.state, "operator_installed", False):
            install_operator_routes(app, app.state.store)
        result = TestClient(app)
        self.addCleanup(result.close)
        return result

    def headers(self, token=baseline.OPERATOR):
        return {"Authorization": "Bearer " + token}

    def test_operator_authority_and_static_no_store_boundary(self):
        client = self.client()
        for path in ("/v1/stats", "/v1/operator/options"):
            self.assertEqual(client.get(path).status_code, 401)
            for token in (baseline.AUTHOR, "r" * 32):
                self.assertEqual(client.get(path, headers=self.headers(token)).status_code, 403)
            self.assertEqual(client.get(path, headers=self.headers()).status_code, 200)
        for path in ("/operator", "/operator.js", "/operator.css"):
            response = client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
            self.assertNotIn(baseline.OPERATOR, response.text)

    def test_empty_denominators_and_latency_are_null(self):
        value = self.client().get("/v1/stats", headers=self.headers()).json()
        self.assertEqual(value["submissions"], 0)
        for key in ("hold_rate", "appeal_rate", "reviewer_overturn_rate"):
            self.assertEqual(value[key]["denominator"], 0)
            self.assertIsNone(value[key]["value"])
        self.assertIsNone(value["latency"]["submission_to_first_automatic_decision"]["p95_ms"])
        self.assertEqual(value["ml_result_state"], "Untested")

    def test_observed_states_rates_appeal_overturn_and_no_credentials(self):
        self.held(Scenario.APPROVE)
        self.held(Scenario.HOLD)
        appealed = self.held(Scenario.REJECT)
        self.held(Scenario.REJECT)
        current = self.store.get(appealed)["appeal"]
        request = Appeals(self.store).request(
            Actor("author", "author"),
            appealed,
            {"base_decision_id": current["base_decision_id"], "revision": current["revision"]},
            "appeal",
        )
        claim = self.reviews.claim(self.one, request["task_id"], 0, "b" * 64, "claim")
        self.now[0] += 10
        self.reviews.resolve(self.one, claim["id"], "b" * 64, "resolve", self.payload(claim))
        data = statistics(self.store, 10000)
        self.assertEqual(data["submissions"], 4)
        self.assertEqual(data["hold_rate"]["value"], 1 / 4)
        self.assertEqual(data["appeal_rate"]["value"], 1 / 2)
        self.assertEqual(data["reviewer_overturn_rate"]["value"], 1)
        self.assertEqual(
            data["verdict_counts"],
            {"APPROVE": 2, "REJECT": 1, "HOLD": 1, "REMOVED": 0, "PENDING": 0},
        )
        self.assertEqual(data["latency"]["task_creation_to_human_decision"]["p50_ms"], 10000)
        self.assertNotIn(baseline.OPERATOR, str(data))
        self.assertNotIn("media_sha256", data)
        recent = statistics(self.store, 1)["latency"]["submission_to_first_automatic_decision"]
        self.assertEqual(recent["selected_records"], 1)
        self.assertEqual(recent["available_records"], 4)
        self.assertTrue(recent["truncated_to_recent_records"])

    def test_invalid_timestamp_records_are_excluded_not_zeroed(self):
        result = observed_latency(
            [(0, 1), (0, 3), (None, 1), (5, 4), (math.inf, 9), (-1e308, 1e308)], 6
        )
        self.assertEqual(result["p50_ms"], 1000)
        self.assertEqual(result["p95_ms"], 3000)
        self.assertEqual(result["valid_records"], 2)
        self.assertEqual(result["excluded_invalid_records"], 4)

    def test_sampling_matches_finite_grid_and_capped_reference_is_unavailable(self):
        config = operator_configuration()
        body = {
            "frame_count": 20,
            "source_fps": 10.0,
            "sample_fps": 1.0,
            "sample_cap": 20,
            "marker_frames": 1,
        }
        result = sampling_summary(body, config["limits"])
        self.assertEqual(result["sample_indices"], [0, 10, 19])
        self.assertEqual(result["missed_positions"], 17)
        self.assertEqual(result["marker_start_positions"], 20)
        all_frames = sampling_summary({**body, "sample_fps": 10.0}, config["limits"])
        self.assertEqual(all_frames["finite_grid_miss_fraction"], 0)
        capped = sampling_summary({**body, "sample_fps": 10.0, "sample_cap": 2}, config["limits"])
        self.assertTrue(capped["frame_cap_applied"])
        self.assertIsNone(capped["continuous_uncapped_reference"])
        self.assertEqual(capped["finite_grid_miss_fraction"], 18 / 20)

    def test_sampling_http_bounds_strict_types_and_operator_auth(self):
        client = self.client()
        body = operator_configuration()["sampling_defaults"]
        self.assertEqual(client.post("/v1/operator/sampling", json=body).status_code, 401)
        self.assertEqual(
            client.post(
                "/v1/operator/sampling", headers=self.headers(baseline.AUTHOR), json=body
            ).status_code,
            403,
        )
        for bad in (
            {**body, "frame_count": True},
            {**body, "frame_count": 6001},
            {**body, "marker_frames": 7000},
            {**body, "source_fps": "30"},
            {**body, "sample_fps": 200.0},
            {**body, "unknown": 1},
        ):
            self.assertEqual(
                client.post("/v1/operator/sampling", headers=self.headers(), json=bad).status_code,
                422,
            )
        self.assertEqual(
            client.post("/v1/operator/sampling", headers=self.headers(), json=body).status_code, 200
        )

    def test_failure_cases_are_private_and_do_not_change_source_store(self):
        client = self.client()
        self.held(Scenario.HOLD)
        with self.store.connection() as connection:
            before = list(connection.iterdump())
        expected = {
            "error": "DETECTOR_ERROR",
            "timeout": "SCAN_TIMEOUT",
            "restart": "WORKER_INTERRUPTED",
            "duplicate": "MOCK_UNCERTAIN",
        }
        for case, reason in expected.items():
            response = client.post(
                "/v1/operator/failure-demo", headers=self.headers(), json={"case": case}
            )
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual(data["state"], "HELD")
            self.assertEqual(data["reason_codes"], [reason])
            self.assertEqual(data["public_media_status"], 404)
            self.assertEqual(data["job_count"], 1)
            self.assertTrue(data["owned_temporary_directory_removed"])
            self.assertEqual(data["lease_clock_advance_simulated"], case == "restart")
            if case == "duplicate":
                self.assertTrue(data["duplicate_upload_same_id"])
        with self.store.connection() as connection:
            self.assertEqual(list(connection.iterdump()), before)

    def test_failure_slot_refuses_competing_demo_instead_of_accumulating_threads(self):
        client = self.client()
        entered, release = threading.Event(), threading.Event()

        async def blocked(settings, case):
            entered.set()
            while not release.is_set():
                await asyncio.sleep(0.005)
            return {"scope": "mock test", "simulation": True}

        with patch("airlock.operator_api.failure_demo", side_effect=blocked):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(
                    client.post,
                    "/v1/operator/failure-demo",
                    headers=self.headers(),
                    json={"case": "error"},
                )
                try:
                    self.assertTrue(entered.wait(2))
                    second = client.post(
                        "/v1/operator/failure-demo", headers=self.headers(), json={"case": "error"}
                    )
                    self.assertEqual(second.status_code, 503)
                    self.assertEqual(second.json()["detail"], "DEMONSTRATION_BUSY")
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=2).status_code, 200)

    def test_real_mode_retains_read_only_stats_and_refuses_mock_demonstrations(self):
        changed = replace(self.settings, detector=replace(self.settings.detector, enabled=True))
        client = self.client(changed)
        self.assertEqual(client.get("/v1/stats", headers=self.headers()).status_code, 200)
        self.assertFalse(
            client.get("/v1/operator/options", headers=self.headers()).json()[
                "mock_controls_available"
            ]
        )
        self.assertEqual(
            client.post(
                "/v1/operator/sampling",
                headers=self.headers(),
                json=operator_configuration()["sampling_defaults"],
            ).status_code,
            409,
        )
        self.assertEqual(
            client.post(
                "/v1/operator/failure-demo", headers=self.headers(), json={"case": "error"}
            ).status_code,
            409,
        )
