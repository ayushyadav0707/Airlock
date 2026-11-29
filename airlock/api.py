"""Authenticated moderation API. Private media is never mounted as static files."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sqlite3
from typing import Annotated

from fastapi import FastAPI, File, Form, Header, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from airlock.config import Actor, Settings, load_settings
from airlock.domain import Scenario, WorkflowError
from airlock.store import Store


class Gateway:
    """Authenticate before parsing uploads and bound the whole multipart request."""

    def __init__(
        self, app: ASGIApp, settings: Settings, local_author_port: int | None = None
    ) -> None:
        self.app, self.settings = app, settings
        self.local_author_port = local_author_port

    def local_author(self, scope: Scope) -> Actor | None:
        port = self.local_author_port
        peer = scope.get("client")
        if port is None or not peer or peer[0] != "127.0.0.1" or scope["scheme"] != "http":
            return None
        method, path = scope["method"], scope["path"]
        status = re.fullmatch(r"/v1/submissions/[0-9a-f]{32}", path)
        appeal = re.fullmatch(r"/v1/submissions/[0-9a-f]{32}/appeals", path)
        if not (
            (method == "GET" and status)
            or (method == "POST" and (path == "/v1/images/submissions" or appeal))
        ):
            return None

        headers = Headers(scope=scope)
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            hosts.update({"127.0.0.1", "localhost"})
        host_values = headers.getlist("host")
        if (
            len(host_values) != 1
            or host_values[0] not in hosts
            or headers.getlist("x-airlock-local-author") != ["1"]
            or headers.getlist("sec-fetch-site") != ["same-origin"]
        ):
            return None
        origin = "http://" + host_values[0]
        origins, referers = headers.getlist("origin"), headers.getlist("referer")
        if origins and origins != [origin]:
            return None
        if referers and (len(referers) != 1 or not referers[0].startswith(origin + "/")):
            return None
        if not origins and not referers:
            return None

        # Use the established primary author identity, including live revocation.
        for secret, actor in self.settings.credentials:
            if actor.id == "author" and actor.role == "author":
                return self.settings.actor(secret)
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        downstream_send = send

        async def safe_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                # Apply before authentication/body checks so rejected requests receive
                # the same cache boundary as private metadata and media responses.
                safety = {
                    b"cache-control": b"no-store",
                    b"x-content-type-options": b"nosniff",
                    b"referrer-policy": b"no-referrer",
                }
                message = {
                    **message,
                    "headers": [
                        (key, value)
                        for key, value in message.get("headers", [])
                        if key.lower() not in safety
                    ]
                    + list(safety.items()),
                }
            await downstream_send(message)

        send = safe_send
        headers = scope["headers"]
        path = scope["path"]
        if self.settings.image_pilot and (
            path.rstrip("/") == "/v1/submissions"
            or path.startswith(("/v1/video/", "/v1/published/"))
            or (path.startswith("/v1/submissions/") and path.rstrip("/").endswith("/publish"))
        ):
            await JSONResponse({"detail": "NOT_FOUND"}, status_code=404)(scope, receive, send)
            return
        operator_path = path.startswith("/v1/operator") or path == "/v1/policy/replay"
        review_path = path.startswith("/v1/review") or (
            path.startswith("/v1/submissions/") and path.endswith("/appeals")
        )
        protected = path.startswith("/v1/") and not (
            scope["method"] == "GET" and path.startswith("/v1/published/")
        )
        if protected:
            authorizations = [value for key, value in headers if key.lower() == b"authorization"]
            actor = None
            if len(authorizations) == 1:
                try:
                    scheme, token = authorizations[0].decode("ascii").split(" ", 1)
                    actor = self.settings.actor(token) if scheme.lower() == "bearer" else None
                except ValueError:
                    pass
            elif not authorizations:
                actor = self.local_author(scope)
            if actor is None:
                await JSONResponse({"detail": "AUTHENTICATION_REQUIRED"}, status_code=401)(
                    scope, receive, send
                )
                return
            scope.setdefault("state", {})["actor"] = actor
        claims = [value for key, value in headers if key.lower() == b"x-airlock-review-claim"]
        if len(claims) > 1:
            await JSONResponse({"detail": "INVALID_REVIEW_HEADER"}, status_code=400)(
                scope, receive, send
            )
            return
        if review_path and not self.settings.review.enabled:
            await JSONResponse({"detail": "NOT_FOUND"}, status_code=404)(scope, receive, send)
            return
        request_limit = self.settings.max_request_bytes
        receive_seconds = self.settings.http_seconds
        if path == "/v1/images/submissions":
            if not self.settings.images.enabled:
                await JSONResponse({"detail": "NOT_FOUND"}, status_code=404)(scope, receive, send)
                return
            request_limit = self.settings.images.limits["max_request_bytes"]
            receive_seconds = self.settings.images.limits["body_receive_seconds"]
        if review_path:
            request_limit = min(request_limit, self.settings.review.limits["max_request_bytes"])
            receive_seconds = min(
                receive_seconds, self.settings.review.limits["body_receive_seconds"]
            )
        if path == "/v1/video/submissions":
            if not self.settings.video.enabled:
                await JSONResponse({"detail": "NOT_FOUND"}, status_code=404)(scope, receive, send)
                return
            request_limit = int(self.settings.video.limits["max_request_bytes"])
        lengths = [value for key, value in headers if key.lower() == b"content-length"]
        if len(lengths) > 1 or (lengths and not lengths[0].isdigit()):
            await JSONResponse({"detail": "INVALID_CONTENT_LENGTH"}, status_code=400)(
                scope, receive, send
            )
            return
        if lengths and (len(lengths[0]) > 20 or int(lengths[0]) > request_limit):
            await JSONResponse({"detail": "REQUEST_TOO_LARGE"}, status_code=413)(
                scope, receive, send
            )
            return
        keys = [value for key, value in headers if key.lower() == b"idempotency-key"]
        if len(keys) > 1:
            await JSONResponse({"detail": "DUPLICATE_IDEMPOTENCY_KEY"}, status_code=400)(
                scope, receive, send
            )
            return
        body = bytearray()
        deadline = asyncio.get_running_loop().time() + receive_seconds
        while True:
            try:
                async with asyncio.timeout_at(deadline):
                    message = await receive()
            except TimeoutError:
                await JSONResponse({"detail": "REQUEST_TIMEOUT"}, status_code=408)(
                    scope, receive, send
                )
                return
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > request_limit:
                await JSONResponse({"detail": "REQUEST_TOO_LARGE"}, status_code=413)(
                    scope, receive, send
                )
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        if (review_path or operator_path) and body:

            def unique_fields(pairs):
                result = {}
                for key, value in pairs:
                    if key in result:
                        raise ValueError("Duplicate JSON field")
                    result[key] = value
                return result

            try:
                json.loads(bytes(body), object_pairs_hook=unique_fields)
            except (ValueError, UnicodeError, RecursionError):
                await JSONResponse({"detail": "INVALID_REQUEST"}, status_code=422)(
                    scope, receive, send
                )
                return
        delivered = False

        async def bounded_receive() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)


def create_app(
    settings: Settings | None = None,
    *,
    demo_port: int | None = None,
    local_author_port: int | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    if local_author_port is not None and (
        not settings.image_pilot or not 1 <= local_author_port <= 65535
    ):
        raise ValueError("Direct author access requires the local image pilot")
    if not (
        (settings.mode == "framework_mock" and settings.mock_scenarios)
        or (
            settings.mode == "experimental_local"
            and settings.detector.enabled
            and not settings.mock_scenarios
        )
    ):
        raise ValueError("Scenario selection is only supported in explicit framework_mock mode")
    store = Store(settings)
    app = FastAPI(
        title="Airlock private image pilot" if settings.image_pilot else "Airlock local workflow",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(Gateway, settings=settings, local_author_port=local_author_port)
    app.state.store = store

    @app.exception_handler(WorkflowError)
    async def workflow_error(request: Request, error: WorkflowError) -> JSONResponse:
        return JSONResponse({"detail": error.code}, status_code=error.status)

    @app.exception_handler(sqlite3.Error)
    async def database_error(request: Request, error: sqlite3.Error) -> JSONResponse:
        return JSONResponse({"detail": "STORAGE_UNAVAILABLE"}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "INVALID_REQUEST"}, status_code=422)

    def author(request: Request) -> Actor:
        actor = request.state.actor
        if actor.role != "author":
            raise WorkflowError("AUTHOR_REQUIRED", 403)
        return actor

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "mode": settings.mode,
            "simulation": not settings.detector.enabled,
            "instance_nonce": os.environ.get("AIRLOCK_INSTANCE_NONCE", ""),
        }

    @app.post("/v1/submissions", status_code=202)
    async def upload(
        request: Request,
        file: Annotated[UploadFile, File()],
        idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
        scenario: Annotated[Scenario | None, Form()] = None,
    ) -> dict:
        actor = author(request)
        scenario = scenario or (Scenario.HOLD if settings.detector.enabled else Scenario.APPROVE)
        if settings.detector.enabled and scenario != Scenario.HOLD:
            raise WorkflowError("MOCK_SCENARIO_DISABLED", 422)
        media = await file.read(settings.max_file_bytes + 1)
        submission_id = await run_in_threadpool(
            store.submit, actor.id, media, scenario, idempotency_key
        )
        return await run_in_threadpool(store.get, submission_id, actor.id)

    @app.post("/v1/video/submissions", status_code=202)
    async def video_upload(
        request: Request,
        file: Annotated[UploadFile, File()],
        idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
        scenario: Annotated[Scenario, Form()] = Scenario.APPROVE,
    ) -> dict:
        actor = author(request)
        if not settings.video.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        limit = int(settings.video.limits["max_file_bytes"])
        content = await file.read(limit + 1)
        if len(content) > limit:
            raise WorkflowError("FILE_SIZE_EXCEEDED", 413)
        if content and hashlib.sha256(content).hexdigest() not in settings.video.fixtures:
            raise WorkflowError("FIXTURE_NOT_APPROVED", 422)
        identifier = await run_in_threadpool(
            store.submit, actor.id, content, scenario, idempotency_key
        )
        return await run_in_threadpool(store.get, identifier, actor.id)

    @app.get("/v1/submissions/{submission_id}")
    def status(request: Request, submission_id: str) -> dict:
        actor = request.state.actor
        if actor.role not in ("author", "operator"):
            raise WorkflowError("AUTHOR_OR_OPERATOR_REQUIRED", 403)
        return store.get(submission_id, None if actor.role == "operator" else actor.id)

    @app.post("/v1/submissions/{submission_id}/publish")
    def publish(request: Request, submission_id: str) -> dict:
        actor = author(request)
        store.publish(submission_id, actor.id, actor.id)
        return store.get(submission_id, actor.id)

    def media_response(content: bytes) -> Response:
        return Response(
            content,
            media_type="video/x-matroska"
            if hashlib.sha256(content).hexdigest() in settings.video.fixtures
            else ("image/png" if store.personal_image(content) else "image/x-portable-pixmap"),
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/v1/submissions/{submission_id}/media")
    def private_media(request: Request, submission_id: str) -> Response:
        actor = author(request)
        return media_response(store.media(submission_id, owner=actor.id))

    @app.get("/v1/published/{submission_id}/media")
    def public_media(submission_id: str) -> Response:
        return media_response(store.media(submission_id, public=True))

    @app.get("/v1/submissions/{submission_id}/audit")
    def audit(request: Request, submission_id: str) -> dict:
        if request.state.actor.role != "operator":
            raise WorkflowError("OPERATOR_REQUIRED", 403)
        return {"simulation": not settings.detector.enabled, "events": store.audit(submission_id)}

    from airlock.review_api import install_review_routes

    install_review_routes(app, store)
    from airlock.observability import install_routes as install_observability_routes

    install_observability_routes(app, store)
    if settings.image_pilot:
        from airlock.browser_demo import install_author_page
        from airlock.images import install_image_upload

        install_author_page(app, settings, local_author=local_author_port is not None)
        install_image_upload(app, settings)
    else:
        from airlock.browser_demo import install_demo_routes
        from airlock.framework_api import install_framework_routes
        from airlock.operator_api import install_operator_routes

        install_framework_routes(app, store)
        install_operator_routes(app, store)
        install_demo_routes(app, settings, port=demo_port)
    return app
