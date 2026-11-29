"""Operator-only fixture replay and post-publication demonstration contracts."""

from typing import Literal

from fastapi import FastAPI, Request
from pydantic import Field

from airlock.domain import WorkflowError
from airlock.replay import fixture_packet, replay
from airlock.review_api import Body
from airlock.store import Store


class ReplayBody(Body):
    packet: dict
    proposed_policy: dict


class PublishedBody(Body):
    published_decision_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: int = Field(ge=0)


class RescanBody(PublishedBody):
    scenario: Literal["approve", "hold", "reject", "error", "timeout", "escalate"]


def install_framework_routes(app: FastAPI, store: Store) -> None:
    def operator(request, *, mock=False):
        actor = request.state.actor
        if actor.role != "operator":
            raise WorkflowError("OPERATOR_REQUIRED", 403)
        if mock and (store.settings.mode != "framework_mock" or store.settings.detector.enabled):
            raise WorkflowError("MOCK_ONLY", 403)
        return actor

    def key(request):
        values = request.headers.getlist("Idempotency-Key")
        if len(values) != 1:
            raise WorkflowError("INVALID_IDEMPOTENCY_KEY", 400)
        return values[0]

    @app.get("/v1/operator/replay-fixture")
    def replay_fixture(request: Request):
        operator(request, mock=True)
        return fixture_packet()

    @app.post("/v1/policy/replay")
    def replay_policy(request: Request, body: ReplayBody):
        operator(request, mock=True)
        try:
            return replay(body.packet, body.proposed_policy)
        except (ValueError, TypeError, KeyError, RecursionError):
            raise WorkflowError("INVALID_OR_LOCKED_REPLAY", 422) from None

    @app.get("/v1/operator/layer2/{submission_id}")
    def layer2_history(request: Request, submission_id: str):
        from airlock.layer2 import Layer2

        return Layer2(store).history(operator(request, mock=True), submission_id)

    @app.post("/v1/operator/views/{submission_id}")
    def demo_view(request: Request, submission_id: str, body: PublishedBody):
        from airlock.layer2 import Layer2

        return Layer2(store).record_view(
            operator(request, mock=True), submission_id, key(request), **body.model_dump()
        )

    @app.post("/v1/operator/rescan/{submission_id}")
    def mock_rescan(request: Request, submission_id: str, body: RescanBody):
        from airlock.layer2 import Layer2

        return Layer2(store).rescan(
            operator(request, mock=True),
            submission_id,
            body.scenario,
            key(request),
            published_decision_id=body.published_decision_id,
            revision=body.revision,
        )
