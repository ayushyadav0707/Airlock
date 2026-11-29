"""Strict review HTTP contracts; bodies never supply actor or policy authority."""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from airlock.domain import WorkflowError
from airlock.renditions import Renderer
from airlock.reviews import Reviews, ReviewTrainingLabel
from airlock.store import Store


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ClaimBody(Body):
    generation: int = Field(ge=0)


class ReleaseBody(ClaimBody):
    revision: int = Field(ge=0)


class DecisionBody(ReleaseBody):
    base_decision_id: str = Field(min_length=1, max_length=64)
    verdict: Literal["APPROVE", "REJECT"]
    reason: Literal["HUMAN_DECISION", "BREASTFEEDING_EXCEPTION"]
    note: str = Field(default="", max_length=1024)
    training_label: ReviewTrainingLabel | None = None


class RevealBody(Body):
    frame_id: str = Field(min_length=1, max_length=16)


class TrainingLabelBody(Body):
    training_label: ReviewTrainingLabel
    label_version: int | None = Field(default=None, ge=1)


class AppealBody(Body):
    base_decision_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: int = Field(ge=0)


def install_review_routes(app: FastAPI, store: Store) -> None:
    from airlock.appeals import Appeals

    reviews = Reviews(store)
    renderer = Renderer(store.settings, store.personal_image)

    @app.post("/v1/submissions/{submission_id}/appeals", status_code=202)
    def appeal(request: Request, submission_id: str, body: AppealBody):
        return Appeals(store).request(
            request.state.actor,
            submission_id,
            body.model_dump(),
            header(request, "Idempotency-Key"),
        )

    assets = Path(__file__).parent / "web"
    app.state.reviews = reviews
    safe = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}

    def actor(request):
        result = request.state.actor
        reviews.actor(result)
        return result

    def header(request, name):
        values = request.headers.getlist(name)
        if len(values) != 1:
            raise WorkflowError("INVALID_REVIEW_HEADER", 400)
        return values[0]

    @app.get("/review")
    def page():
        if not store.settings.review.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        return HTMLResponse(
            (assets / "review.html")
            .read_text(encoding="utf8")
            .replace("{{MODE}}", store.settings.mode)
            .replace("{{IMAGE_PILOT}}", "true" if store.settings.image_pilot else "false"),
            headers={
                **safe,
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            },
        )

    @app.get("/review.js")
    def javascript():
        if not store.settings.review.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        return FileResponse(assets / "review.js", headers=safe, media_type="text/javascript")

    @app.get("/review.css")
    def stylesheet():
        if not store.settings.review.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        return FileResponse(assets / "review.css", headers=safe, media_type="text/css")

    @app.get("/v1/review/queue")
    def queue(request: Request, limit: int | None = None, cursor: str | None = None):
        return reviews.queue(actor(request), limit, cursor)

    if store.settings.image_pilot:

        @app.post("/v1/review/training/{submission_id}/reveal")
        async def approved_training_reveal(request: Request, submission_id: str, body: Body):
            who = actor(request)
            media = await run_in_threadpool(reviews.approved_training_media, who, submission_id)
            content = await renderer.render(media=media, reveal=True)
            label_headers = await run_in_threadpool(
                reviews.record_approved_training_reveal, who, submission_id
            )
            return Response(content, media_type="image/png", headers={**safe, **label_headers})

        @app.post("/v1/review/training/{submission_id}/label")
        def approved_training_label(request: Request, submission_id: str, body: TrainingLabelBody):
            return reviews.label_approved_training_sample(
                actor(request), submission_id, body.training_label, body.label_version
            )

    @app.post("/v1/review/{identifier}/claim")
    def claim(request: Request, identifier: str, body: ClaimBody):
        return reviews.claim(
            actor(request),
            identifier,
            body.generation,
            header(request, "X-Airlock-Review-Claim"),
            header(request, "Idempotency-Key"),
        )

    @app.get("/v1/review/{identifier}/inspection")
    def inspection(request: Request, identifier: str):
        return reviews.inspect(
            actor(request), identifier, header(request, "X-Airlock-Review-Claim")
        )

    @app.get("/v1/review/{identifier}/preview/{frame_id}")
    async def preview(request: Request, identifier: str, frame_id: str):
        who = actor(request)
        capability = header(request, "X-Airlock-Review-Claim")
        rendition = await run_in_threadpool(
            reviews.rendition,
            who,
            identifier,
            capability,
            "preview",
            None,
            frame_id,
        )
        content = await renderer.render(
            **rendition, frame_index=0 if frame_id == "fixture" else int(frame_id)
        )
        # Recheck assignment/policy after rendering and commit an audit of
        # successful generation before returning bytes. This cannot attest to
        # delivery or viewing by the client.
        await run_in_threadpool(
            reviews.rendition,
            who,
            identifier,
            capability,
            "preview",
            None,
            frame_id,
            rendered=True,
        )
        return Response(
            content,
            media_type="image/png",
            headers=safe,
        )

    @app.post("/v1/review/{identifier}/reveal")
    async def reveal(request: Request, identifier: str, body: RevealBody):
        who = actor(request)
        capability = header(request, "X-Airlock-Review-Claim")
        key = header(request, "Idempotency-Key")
        rendition = await run_in_threadpool(
            reviews.rendition,
            who,
            identifier,
            capability,
            "reveal",
            key,
            body.frame_id,
        )
        content = await renderer.render(
            **rendition,
            reveal=True,
            frame_index=0 if body.frame_id == "fixture" else int(body.frame_id),
        )
        await run_in_threadpool(
            reviews.rendition,
            who,
            identifier,
            capability,
            "reveal",
            key,
            body.frame_id,
            rendered=True,
        )
        return Response(
            content,
            media_type="image/png",
            headers=safe,
        )

    @app.post("/v1/review/{identifier}/release")
    def release(request: Request, identifier: str, body: ReleaseBody):
        return reviews.resolve(
            actor(request),
            identifier,
            header(request, "X-Airlock-Review-Claim"),
            header(request, "Idempotency-Key"),
            body.model_dump(),
            release=True,
        )

    @app.post("/v1/review/{identifier}/decision")
    def decision(request: Request, identifier: str, body: DecisionBody):
        return reviews.resolve(
            actor(request),
            identifier,
            header(request, "X-Airlock-Review-Claim"),
            header(request, "Idempotency-Key"),
            body.model_dump(exclude_none=True),
        )
