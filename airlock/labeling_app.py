"""Loopback-only score-free fixture practice UI, isolated from moderation routes."""

from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from airlock.labeling import ROOT, LabelError, LabelStore, settings
from scripts.validation_prep import encoded


def create_labeling_app(store: LabelStore, port: int) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{host}" for host in hosts}
    session, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    assets = Path(__file__).parent / "web"
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    }

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        try:
            if request.headers.getlist("host") not in [[host] for host in hosts]:
                raise LabelError("LOCAL_HOST_REQUIRED", 403)
            if (
                request.headers.get("origin") is not None
                and request.headers["origin"] not in origins
            ):
                raise LabelError("SAME_ORIGIN_REQUIRED", 403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                raise LabelError("SAME_ORIGIN_REQUIRED", 403)
            if request.url.path.startswith("/api/"):
                if not secrets.compare_digest(
                    request.cookies.get("airlock_label_session", ""), session
                ) or not secrets.compare_digest(request.headers.get("x-label-csrf", ""), csrf):
                    raise LabelError("SESSION_REQUIRED", 403)
            response = await call_next(request)
        except LabelError as error:
            response = JSONResponse({"detail": error.code}, status_code=error.status)
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            response = JSONResponse({"detail": "WORKSPACE_UNAVAILABLE_OR_INVALID"}, status_code=503)
        for name, value in headers.items():
            response.headers[name] = value
        return response

    async def body(request: Request) -> dict:
        if request.headers.get("content-type") != "application/json":
            raise LabelError("JSON_REQUIRED", 415)
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > store.config["max_request_bytes"]:
                raise LabelError("BODY_LIMIT", 413)

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise LabelError("DUPLICATE_FIELD", 422)
                result[key] = value
            return result

        def invalid(_):
            raise LabelError("INVALID_JSON", 422)

        try:
            result = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
        except (ValueError, UnicodeError, RecursionError):
            raise LabelError("INVALID_JSON", 422) from None
        if not isinstance(result, dict):
            raise LabelError("JSON_OBJECT_REQUIRED", 422)
        return result

    @app.get("/")
    def index():
        return HTMLResponse((assets / "label.html").read_text(encoding="utf8"))

    @app.get("/label.js")
    def javascript():
        return Response((assets / "label.js").read_bytes(), media_type="text/javascript")

    @app.get("/label.css")
    def stylesheet():
        return Response((assets / "label.css").read_bytes(), media_type="text/css")

    @app.post("/session")
    async def bootstrap(request: Request):
        if request.headers.get("x-label-bootstrap") != "1" or await body(request) != {}:
            raise LabelError("LOCAL_BOOTSTRAP_REQUIRED", 403)
        response = JSONResponse({"csrf": csrf})
        response.set_cookie(
            "airlock_label_session", session, httponly=True, samesite="strict", path="/"
        )
        return response

    @app.post("/logout")
    async def logout(request: Request):
        if not secrets.compare_digest(
            request.cookies.get("airlock_label_session", ""), session
        ) or not secrets.compare_digest(request.headers.get("x-label-csrf", ""), csrf):
            raise LabelError("SESSION_REQUIRED", 403)
        response = JSONResponse({"logged_out": True})
        response.delete_cookie("airlock_label_session", path="/")
        return response

    @app.get("/api/state")
    def state():
        return store.status()

    @app.get("/api/instructions")
    def instructions():
        store.status()  # refuse changed instruction context before delivering text
        return store.instructions

    @app.post("/api/action/{kind}")
    async def action(kind: str, request: Request):
        if kind not in {"start", "record", "seal", "adjudicate", "exposure", "preview", "reveal"}:
            raise LabelError("UNKNOWN_ACTION", 404)
        data = await body(request)
        if set(data) != {"command_id", "payload"} or not isinstance(data["payload"], dict):
            raise LabelError("INVALID_COMMAND", 422)
        if kind in ("preview", "reveal"):
            if set(data["payload"]) != {"item_id"}:
                raise LabelError("CURRENT_ITEM_REQUIRED", 422)
            content = await run_in_threadpool(
                store.render,
                data["payload"]["item_id"],
                reveal=kind == "reveal",
                command_id=data["command_id"],
            )
            return Response(content, media_type="image/png")
        return await run_in_threadpool(store.perform, kind, data["payload"], data["command_id"])

    @app.get("/api/export")
    def export():
        return Response(
            encoded(store.export()),
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="airlock-fixture-practice-export.json"'
            },
        )

    return app


async def run(directory: Path, port: int, *, open_browser: bool = True) -> None:
    from airlock.browser_demo import demo_socket

    store = LabelStore(directory)
    with demo_socket(port) as listener:
        selected = listener.getsockname()[1]
        app = create_labeling_app(store, selected)
        server = uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", port=selected, access_log=False, log_level="warning"
            )
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Labeling workspace stopped during startup")
                await asyncio.sleep(0.05)
            url = f"http://127.0.0.1:{selected}/"
            print(
                f"Score-free fixture practice ready: {url}\nPersistent workspace: {store.directory}\nOnly admitted color fixtures. No study labeling or automatic decisions. Ctrl+C stops the server.",
                flush=True,
            )
            if open_browser:
                try:
                    webbrowser.open(url)
                except (OSError, webbrowser.Error):
                    print("Open the address above in your browser.", flush=True)
            await task
        finally:
            server.should_exit = True
            await asyncio.gather(task, return_exceptions=True)


def launch(directory: Path | None, port: int | None, *, open_browser: bool = True) -> None:
    config = settings()
    selected = config["default_port"] if port is None else port
    if not 1 <= selected <= 65535:
        raise LabelError("INVALID_PORT")
    target = directory or ROOT / "storage" / "labeling-workspace"
    asyncio.run(run(target, selected, open_browser=open_browser))
