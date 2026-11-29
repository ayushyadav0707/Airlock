"""Explicit ephemeral browser demo. Never enable credential bootstrap on normal stores."""

import asyncio
import errno
import hashlib
import json
import os
import secrets
import socket
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path

import uvicorn
import yaml
from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from airlock.config import ROOT, load_settings
from airlock.domain import WorkflowError
from airlock.storage_paths import canonical_temporary_directory


@contextmanager
def demo_environment(port, detector="mock"):
    from airlock.__main__ import demo_storage

    env = {k: v for k, v in os.environ.items() if not k.startswith("AIRLOCK_")}
    env["AIRLOCK_CONFIG"] = str(ROOT / "configs/framework.yaml")
    env["AIRLOCK_VIDEO_CONFIG"] = str(ROOT / "configs/video.yaml")
    env["AIRLOCK_DETECTOR_CONFIG"] = str(ROOT / "configs/local_detector.yaml")
    if detector not in ("mock", "local", "exposure"):
        raise ValueError("Unknown demo detector mode")
    for role in ("AUTHOR", "OPERATOR", "REVIEWER_ONE"):
        env["AIRLOCK_" + role + "_TOKEN"] = secrets.token_urlsafe(32)
    initial = load_settings(env=env)
    with demo_storage(
        prefix="airlock-browser-demo-",
        cleanup_seconds=initial.shutdown_seconds,
        poll_seconds=initial.poll_seconds,
    ) as directory:
        base = canonical_temporary_directory(Path(directory))
        review = yaml.safe_load((ROOT / "configs/review.yaml").read_bytes())
        review["enabled"] = True
        if detector != "mock":
            review["policy_path"] = "configs/local_review_policy.yaml"
            review["policy_sha256"] = (
                __import__("hashlib")
                .sha256((ROOT / review["policy_path"]).read_bytes())
                .hexdigest()
            )
            configuration = yaml.safe_load((ROOT / "configs/local_detector.yaml").read_bytes())
            configuration["enabled"] = True
            (base / "detector.yaml").write_text(yaml.safe_dump(configuration), encoding="utf8")
            env["AIRLOCK_DETECTOR_CONFIG"] = str(base / "detector.yaml")
            if detector == "exposure":
                env["AIRLOCK_EXPOSURE_DETECTOR"] = "1"
        (base / "review.yaml").write_text(yaml.safe_dump(review), encoding="utf8")
        images = yaml.safe_load((ROOT / "configs/images.yaml").read_bytes())
        images["enabled"] = True
        (base / "images.yaml").write_text(yaml.safe_dump(images), encoding="utf8")
        (base / "demo.json").write_text(
            json.dumps({"port": port, "scope": "ephemeral-fixtures"}), encoding="utf8"
        )
        env.update(
            AIRLOCK_DATA_DIR=str(base / "data"),
            AIRLOCK_REVIEW_CONFIG=str(base / "review.yaml"),
            AIRLOCK_UI_DEMO_PORT=str(port),
            AIRLOCK_IMAGE_CONFIG=str(base / "images.yaml"),
        )
        yield env


def install_author_page(app, settings, *, check_origin=None, local_author=False):
    assets = Path(__file__).parent / "web"
    safe = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }

    @app.get("/")
    def page(request: Request):
        if check_origin is not None:
            check_origin(request)
        return HTMLResponse(
            (assets / "demo.html")
            .read_text(encoding="utf8")
            .replace("{{MODE}}", settings.mode)
            .replace("{{DETECTOR}}", "exposure" if settings.exposure else "general")
            .replace("{{IMAGE_PILOT}}", "true" if settings.image_pilot else "false")
            .replace("{{AUTO_EXPOSURE}}", "true" if settings.image_pilot_auto else "false")
            .replace("{{LOCAL_AUTHOR}}", "true" if local_author else "false"),
            headers={
                **safe,
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            },
        )

    @app.get("/demo.js")
    def javascript(request: Request):
        if check_origin is not None:
            check_origin(request)
        return FileResponse(assets / "demo.js", media_type="text/javascript", headers=safe)


def install_demo_routes(app, settings, *, port=None):
    value = port if port is not None else os.environ.get("AIRLOCK_UI_DEMO_PORT")
    if value is None:
        return
    try:
        port = int(value)
        base = settings.data_dir.parent
        marker = json.loads((base / "demo.json").read_bytes())
        valid = (
            1 <= port <= 65535
            and settings.review.enabled
            and not settings.video.enabled
            and settings.data_dir.name == "data"
            and base.name.startswith("airlock-browser-demo-")
            and marker == {"port": port, "scope": "ephemeral-fixtures"}
        )
    except (OSError, ValueError):
        valid = False
    if not valid:
        raise ValueError("Browser demo requires its dedicated ephemeral launcher environment")
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    from airlock.images import install_image_upload

    safe = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }

    def local(request):
        if request.headers.getlist("host") not in [[host] for host in hosts]:
            raise WorkflowError("DEMO_ORIGIN_REQUIRED", 403)

    install_author_page(app, settings, check_origin=local)

    @app.get("/demo/session/{role}")
    def session(request: Request, role: str):
        local(request)
        # A custom header requires preflight from a foreign browser origin; no
        # CORS is enabled. Host validation also refuses DNS rebinding. Local OS
        # clients can still use both synthetic roles: this is a solo demo only.
        if (
            request.headers.getlist("x-airlock-demo") != ["1"]
            or request.headers.get("sec-fetch-site") not in (None, "same-origin")
            or request.headers.get("origin") not in (None, "http://" + request.headers["host"])
        ):
            raise WorkflowError("DEMO_ORIGIN_REQUIRED", 403)
        identity = {"author": "author", "reviewer": "reviewer-one", "operator": "operator"}.get(
            role
        )
        if identity is None:
            raise WorkflowError("NOT_FOUND", 404)
        token = next(secret for secret, actor in settings.credentials if actor.id == identity)
        return JSONResponse(
            {"token": token, "simulation": not settings.detector.enabled}, headers=safe
        )

    @app.get("/demo/fixture")
    def fixture(request: Request):
        local(request)
        # Only the already-public bundled fixture; never a submission lookup.
        return Response(
            (ROOT / "tests/fixtures/phase0_colors/color-blue.ppm").read_bytes(),
            media_type="image/x-portable-pixmap",
            headers=safe,
        )

    install_image_upload(app, settings)


@contextmanager
def demo_socket(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        # Reserve and retain ownership of the socket through startup. Never
        # terminate another process or trust a foreign service on the default port.
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as error:
            if error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) != 10048:
                raise
            listener.bind(("127.0.0.1", 0))
        listener.listen(socket.SOMAXCONN)
        yield listener


async def run_server(settings, port, listener, *, open_browser=True, on_ready=None):
    from airlock.api import create_app
    from airlock.worker import Worker

    app = create_app(settings, demo_port=port)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, log_level="warning")
    )
    worker_task = asyncio.create_task(Worker(app.state.store).run())
    api_task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        deadline = time.monotonic() + settings.startup_seconds
        while not server.started:
            if api_task.done() or worker_task.done():
                raise RuntimeError("Demo API or worker stopped before readiness")
            if time.monotonic() >= deadline:
                raise RuntimeError("Demo startup exceeded its configured deadline")
            await asyncio.sleep(settings.poll_seconds)
        url = f"http://127.0.0.1:{port}/"
        print(
            f"Browser demo ready: {url}\nMode: {settings.mode}. Temporary local workflow session; Ctrl+C stops it and removes its data.",
            flush=True,
        )
        if on_ready is not None:
            await on_ready(server, url)
        if open_browser:
            try:
                if not webbrowser.open(url):
                    print("Open the address above in your browser.", flush=True)
            except (webbrowser.Error, OSError):
                print("Open the address above in your browser.", flush=True)
        done, _ = await asyncio.wait((api_task, worker_task), return_when=asyncio.FIRST_COMPLETED)
        if worker_task in done:
            raise RuntimeError("Demo worker stopped; API is shutting down")
        await api_task
    finally:
        server.should_exit = True
        worker_task.cancel()
        await asyncio.gather(worker_task, return_exceptions=True)
        try:
            await asyncio.wait_for(asyncio.shield(api_task), settings.shutdown_seconds)
        except (TimeoutError, asyncio.CancelledError):
            api_task.cancel()
            await asyncio.gather(api_task, return_exceptions=True)


def launch(port, *, open_browser=True, detector="mock", breastfeeding_reference=None):
    try:
        _launch(
            port,
            open_browser=open_browser,
            detector=detector,
            breastfeeding_reference=breastfeeding_reference,
        )
    except ValueError as error:
        # Only known literal diagnostics may be shown without --diagnose. Never
        # echo arbitrary decoder/config exceptions that could contain secrets.
        safe = {
            "Data directory must be canonical",
            "Refused unsafe data directory root",
            "Refused populated/shared data directory",
            "Refused symlink/junction/reparse data directory",
            "Refused symlink/junction/reparse temporary directory",
            "Temporary demo path is not a directory",
            "Browser demo requires its dedicated ephemeral launcher environment",
            "Invalid image configuration",
            "Image limit outside reviewed bounds",
            "Image request limit is smaller than upload limit",
            "Invalid review configuration",
            "Breastfeeding reference requires the temporary exposure demo",
            "Could not read or normalize the breastfeeding reference image",
        }
        if str(error) in safe:
            error.add_note("Airlock operation: " + str(error))
        raise


def _launch(port, *, open_browser=True, detector="mock", breastfeeding_reference=None):
    # Convenience mode uses one process and one initialized Store. The normal
    # serve/API/worker paths remain separate processes for framework verification.
    with demo_socket(port) as listener:
        actual = listener.getsockname()[1]
        if actual != port:
            print(f"Port {port} is busy; using port {actual}.", flush=True)
        with demo_environment(actual, detector=detector) as env:
            settings = load_settings(env=env)
            if breastfeeding_reference is not None:
                from airlock.images import ImageNormalizer

                if settings.exposure is None:
                    raise ValueError("Breastfeeding reference requires the temporary exposure demo")
                try:
                    with breastfeeding_reference.open("rb") as source:
                        content = source.read(settings.images.limits["max_upload_bytes"] + 1)
                    normalized = asyncio.run(ImageNormalizer(settings).normalize(content))
                except (OSError, WorkflowError):
                    raise ValueError(
                        "Could not read or normalize the breastfeeding reference image"
                    ) from None
                env["AIRLOCK_BREASTFEEDING_REFERENCE_SHA256"] = hashlib.sha256(
                    normalized
                ).hexdigest()
                settings = load_settings(env=env)
            asyncio.run(run_server(settings, actual, listener, open_browser=open_browser))
