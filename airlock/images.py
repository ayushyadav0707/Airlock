"""Authenticated, bounded image intake and isolated normalization."""

import asyncio
import json
import os
import subprocess
import sys
from contextlib import suppress

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool

from airlock.config import ROOT, Settings
from airlock.domain import Scenario, WorkflowError
from airlock.image_decode import canonical_shape


def install_image_upload(app: FastAPI, settings: Settings) -> None:
    normalizer = ImageNormalizer(settings)

    @app.post("/v1/images/submissions", status_code=202)
    async def image_upload(request: Request, scenario: Scenario = Scenario.HOLD):
        actor = request.state.actor
        if actor.role != "author":
            raise WorkflowError("AUTHOR_REQUIRED", 403)
        keys = request.headers.getlist("idempotency-key")
        if len(keys) != 1 or not keys[0].isascii() or not 1 <= len(keys[0]) <= 128:
            raise WorkflowError("INVALID_IDEMPOTENCY_KEY", 400)
        if not settings.images.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        if settings.detector.enabled and scenario != Scenario.HOLD:
            raise WorkflowError("MOCK_SCENARIO_DISABLED", 422)
        content = await normalizer.normalize(await request.body())
        store = app.state.store
        identifier = await run_in_threadpool(
            store.submit_image, actor.id, content, scenario, keys[0]
        )
        return await run_in_threadpool(store.get, identifier, actor.id)


class ImageNormalizer:
    def __init__(self, settings):
        self.settings = settings
        self.slot = asyncio.Lock()

    async def normalize(self, content):
        limits = self.settings.images.limits
        if not self.settings.images.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        if not content or len(content) > limits["max_upload_bytes"]:
            raise WorkflowError("IMAGE_SIZE_EXCEEDED", 413)
        if self.slot.locked():
            raise WorkflowError("IMAGE_DECODER_BUSY", 503)
        async with self.slot:
            process = None
            try:
                async with asyncio.timeout(limits["decode_seconds"]):
                    process = await asyncio.create_subprocess_exec(
                        sys.executable,
                        "-m",
                        "airlock.image_decode",
                        json.dumps(dict(limits)),
                        cwd=ROOT,
                        env={
                            k: v
                            for k, v in os.environ.items()
                            if k.upper()
                            in {
                                "SYSTEMROOT",
                                "WINDIR",
                                "PATH",
                                "TEMP",
                                "TMP",
                                "PATHEXT",
                                "PYTHONUTF8",
                                "PYTHONIOENCODING",
                            }
                        },
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                    output, _ = await process.communicate(content)
                if process.returncode:
                    raise WorkflowError("IMAGE_UNREADABLE_OR_UNSUPPORTED", 422)
                canonical_shape(output, limits)
                return output
            except TimeoutError:
                raise WorkflowError("IMAGE_DECODE_TIMEOUT", 503) from None
            except OSError:
                raise WorkflowError("IMAGE_DECODER_UNAVAILABLE", 503) from None
            except ValueError:
                raise WorkflowError("IMAGE_UNREADABLE_OR_UNSUPPORTED", 422) from None
            finally:
                if process is not None and process.returncode is None:
                    with suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
