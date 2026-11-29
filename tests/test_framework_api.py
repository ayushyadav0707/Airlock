"""Operator HTTP replay and post-publication contracts on disposable harmless fixtures."""

import copy
import json
from dataclasses import replace
from unittest import TestCase

from fastapi.testclient import TestClient

from airlock.api import create_app
from airlock.domain import Scenario
from airlock.replay import fixture_packet
from scripts.validation_prep import digest
from tests import test_phase2 as prior
from tests import test_workflow as baseline


class FrameworkApiTests(TestCase):
    setUp = prior.Phase2Tests.setUp
    held = prior.Phase2Tests.held

    def client(self):
        app = create_app(self.settings)
        app.state.store.clock = lambda: self.now[0]
        self.api_store = app.state.store
        client = TestClient(app)
        self.addCleanup(client.close)
        return client

    def headers(self, token=baseline.OPERATOR, key=None):
        headers = {"Authorization": "Bearer " + token}
        if key is not None:
            headers["Idempotency-Key"] = key
        return headers

    def snapshot(self):
        with self.store.connection() as connection:
            return list(connection.iterdump())

    def replay_body(self, packet=None):
        packet = fixture_packet() if packet is None else packet
        return {"packet": packet, "proposed_policy": copy.deepcopy(packet["original_policy"])}

    def binding(self, client, sid):
        response = client.get(f"/v1/operator/layer2/{sid}", headers=self.headers())
        self.assertEqual(response.status_code, 200, response.text)
        return {k: response.json()[k] for k in ("published_decision_id", "revision")}

    def test_replay_http_authority_and_original_reproduction_without_writes(self):
        client = self.client()
        body = self.replay_body()
        before = self.snapshot()
        for token, code in ((None, 401), (baseline.AUTHOR, 403), ("r" * 32, 403)):
            headers = {} if token is None else self.headers(token)
            self.assertEqual(
                client.get("/v1/operator/replay-fixture", headers=headers).status_code, code
            )
            self.assertEqual(
                client.post("/v1/policy/replay", headers=headers, json=body).status_code, code
            )
        fixture = client.get("/v1/operator/replay-fixture", headers=self.headers())
        self.assertEqual(fixture.status_code, 200)
        self.assertEqual(fixture.json(), body["packet"])
        response = client.post("/v1/policy/replay", headers=self.headers(), json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["original_reproduction"]["passed"])
        self.assertFalse(response.json()["routing_changed"])
        self.assertFalse(any(response.json()["authorization"].values()))
        self.assertEqual(before, self.snapshot())

    def test_locked_calibration_and_wrong_source_replay_refuse_whole_input(self):
        client = self.client()
        before = self.snapshot()
        for change in ("test_locked", "calibration", "wrong_source"):
            packet = fixture_packet()
            for collection in ("inventory", "complete_inventory"):
                for row in packet[collection]:
                    if change == "wrong_source":
                        row["source_id"] = "unapproved-source"
                    else:
                        row["split"] = change
            packet["inventory_sha256"] = digest(packet["inventory"])
            with self.subTest(change=change):
                response = client.post(
                    "/v1/policy/replay", headers=self.headers(), json=self.replay_body(packet)
                )
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()["detail"], "INVALID_OR_LOCKED_REPLAY")
                self.assertEqual(before, self.snapshot())

    def test_http_duplicate_oversized_and_extra_replay_bodies_refuse(self):
        client = self.client()
        body = self.replay_body()
        before = self.snapshot()
        response = client.post(
            "/v1/policy/replay",
            headers={**self.headers(), "Content-Type": "application/json"},
            content='{"packet":{},"packet":{},"proposed_policy":{}}',
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            client.post(
                "/v1/policy/replay", headers=self.headers(), json={**body, "actor": "operator"}
            ).status_code,
            422,
        )
        oversized = '{"padding":"' + "x" * self.settings.max_request_bytes + '"}'
        self.assertEqual(
            client.post(
                "/v1/policy/replay",
                headers={**self.headers(), "Content-Type": "application/json"},
                content=oversized,
            ).status_code,
            413,
        )
        self.assertEqual(before, self.snapshot())

    def test_layer2_operator_authority_across_history_views_and_rescan(self):
        sid = self.held(Scenario.APPROVE)
        client = self.client()
        binding = self.binding(client, sid)
        before = self.snapshot()
        for token, code in ((None, 401), (baseline.AUTHOR, 403), ("r" * 32, 403)):
            headers = {} if token is None else self.headers(token, "forbidden")
            self.assertEqual(
                client.get(f"/v1/operator/layer2/{sid}", headers=headers).status_code, code
            )
            self.assertEqual(
                client.post(f"/v1/operator/views/{sid}", headers=headers, json=binding).status_code,
                code,
            )
            self.assertEqual(
                client.post(
                    f"/v1/operator/rescan/{sid}",
                    headers=headers,
                    json={**binding, "scenario": "reject"},
                ).status_code,
                code,
            )
        self.assertEqual(before, self.snapshot())

    def test_layer2_views_retry_retain_then_remove_preserves_original_approval(self):
        sid = self.held(Scenario.APPROVE)
        client = self.client()
        binding = self.binding(client, sid)
        with self.store.connection() as connection:
            original = [
                tuple(r)
                for r in connection.execute(
                    "SELECT * FROM decision_history WHERE submission_id=?", (sid,)
                )
            ]
        first = client.post(
            f"/v1/operator/views/{sid}", headers=self.headers(key="view1"), json=binding
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(
            client.post(
                f"/v1/operator/views/{sid}", headers=self.headers(key="view1"), json=binding
            ).json(),
            first.json(),
        )
        self.assertEqual(
            client.post(
                f"/v1/operator/views/{sid}", headers=self.headers(key="view2"), json=binding
            ).json()["recorded_demo_view_events"],
            2,
        )
        retained = client.post(
            f"/v1/operator/rescan/{sid}",
            headers=self.headers(key="retain"),
            json={**binding, "scenario": "approve"},
        )
        self.assertEqual(retained.status_code, 200, retained.text)
        self.assertEqual(retained.json()["state"], "PUBLISHED")
        self.assertEqual(client.get(f"/v1/published/{sid}/media").status_code, 200)
        stale = client.post(
            f"/v1/operator/rescan/{sid}",
            headers=self.headers(key="stale"),
            json={**binding, "scenario": "reject"},
        )
        self.assertEqual(stale.status_code, 409)
        fresh = self.binding(client, sid)
        removed = client.post(
            f"/v1/operator/rescan/{sid}",
            headers=self.headers(key="remove"),
            json={**fresh, "scenario": "reject"},
        )
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["state"], "REMOVED")
        self.assertEqual(removed.json()["exposure_before_removal"], 2)
        self.assertEqual(
            client.post(
                f"/v1/operator/rescan/{sid}",
                headers=self.headers(key="remove"),
                json={**fresh, "scenario": "reject"},
            ).json(),
            removed.json(),
        )
        self.assertEqual(client.get(f"/v1/published/{sid}/media").status_code, 404)
        author = client.get(f"/v1/submissions/{sid}", headers=self.headers(baseline.AUTHOR)).json()
        self.assertEqual(author["reason_codes"], ["POST_PUBLICATION_REMOVAL"])
        history = client.get(f"/v1/operator/layer2/{sid}", headers=self.headers()).json()
        self.assertEqual(len(history["decisions"]), 2)
        self.assertEqual(history["recorded_demo_view_events"], 2)
        self.assertEqual(history["published_decision_id"], binding["published_decision_id"])
        with self.store.connection() as connection:
            self.assertEqual(
                [
                    tuple(r)
                    for r in connection.execute(
                        "SELECT * FROM decision_history WHERE submission_id=?", (sid,)
                    )
                ],
                original,
            )

    def test_layer2_strict_body_keys_idempotency_headers_and_duplicates(self):
        sid = self.held(Scenario.APPROVE)
        client = self.client()
        body = self.binding(client, sid)
        before = self.snapshot()
        for bad in (
            {**body, "revision": True},
            {**body, "actor": "operator"},
            {**body, "published_decision_id": "not-a-decision"},
        ):
            self.assertEqual(
                client.post(
                    f"/v1/operator/views/{sid}", headers=self.headers(key="invalid"), json=bad
                ).status_code,
                422,
            )
        self.assertEqual(
            client.post(f"/v1/operator/views/{sid}", headers=self.headers(), json=body).status_code,
            400,
        )
        duplicate_headers = [
            ("Authorization", "Bearer " + baseline.OPERATOR),
            ("Idempotency-Key", "one"),
            ("Idempotency-Key", "two"),
        ]
        self.assertEqual(
            client.post(
                f"/v1/operator/views/{sid}", headers=duplicate_headers, json=body
            ).status_code,
            400,
        )
        raw = json.dumps(body)[:-1] + ',"revision":999}'
        self.assertEqual(
            client.post(
                f"/v1/operator/views/{sid}",
                headers={**self.headers(key="duplicate"), "Content-Type": "application/json"},
                content=raw,
            ).status_code,
            422,
        )
        self.assertEqual(
            client.post(
                f"/v1/operator/rescan/{sid}",
                headers=self.headers(key="invalid"),
                json={**body, "scenario": "real-detector"},
            ).status_code,
            422,
        )
        self.assertEqual(before, self.snapshot())

    def test_real_mode_refuses_fixture_replay_and_layer2_without_loading_detector(self):
        sid = self.held(Scenario.APPROVE)
        client = self.client()
        body = self.binding(client, sid)
        before = self.snapshot()
        # Change only the in-memory mode declaration on an already-created mock
        # store; constructing a real detector/model is deliberately unnecessary.
        self.api_store.settings = replace(
            self.settings, detector=replace(self.settings.detector, enabled=True)
        )
        self.assertEqual(
            client.get("/v1/operator/replay-fixture", headers=self.headers()).status_code, 403
        )
        self.assertEqual(
            client.post(
                "/v1/policy/replay", headers=self.headers(), json=self.replay_body()
            ).status_code,
            403,
        )
        self.assertEqual(
            client.get(f"/v1/operator/layer2/{sid}", headers=self.headers()).status_code, 403
        )
        self.assertEqual(
            client.post(
                f"/v1/operator/views/{sid}", headers=self.headers(key="no"), json=body
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                f"/v1/operator/rescan/{sid}",
                headers=self.headers(key="no"),
                json={**body, "scenario": "reject"},
            ).status_code,
            403,
        )
        self.assertEqual(before, self.snapshot())
