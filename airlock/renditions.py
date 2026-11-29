"""Bounded, fixture-only server renditions. No input decoder is exposed publicly."""

import asyncio
import hashlib
import io
import threading
import time
import warnings

from PIL import Image, ImageFilter

from airlock.config import Settings
from airlock.domain import WorkflowError


class Renderer:
    def __init__(self, settings: Settings, personal_image=None):
        self.settings = settings
        self.personal_image = personal_image or (lambda media: False)
        self.slot = threading.Lock()

    def transform(
        self, media: bytes, reveal: bool, frame_index: int = 0, expected_proxy_sha256=None
    ) -> bytes:
        limits = self.settings.review.limits
        personal = self.personal_image(media)
        if media not in self.settings.approved_fixtures.values() and not personal:
            raise WorkflowError("FIXTURE_NOT_APPROVED", 422)
        if hashlib.sha256(media).hexdigest() in self.settings.video.fixtures:
            from airlock.video import Video

            media = Video(self.settings).frame(media, frame_index, expected_proxy_sha256)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(media), formats=["PNG"] if personal else ["PPM"]) as source:
                pixel_limit = (
                    self.settings.images.limits["normalized_edge"] ** 2
                    if personal
                    else limits["max_decoded_pixels"]
                )
                if source.width * source.height > pixel_limit:
                    raise WorkflowError("RENDITION_TOO_LARGE", 413)
                source.load()
                image = source.convert("RGB")
        if not reveal:
            image.thumbnail(
                (limits["preview_max_edge"], limits["preview_max_edge"]), Image.Resampling.LANCZOS
            )
            image = image.filter(ImageFilter.GaussianBlur(limits["preview_blur_radius"]))
        clean = Image.new("RGB", image.size)
        clean.paste(image)
        output = io.BytesIO()
        clean.save(output, format="PNG")
        content = output.getvalue()
        bound = (
            self.settings.images.limits["max_normalized_bytes"]
            if personal
            else limits["max_rendition_bytes"]
        )
        if len(content) > bound:
            raise WorkflowError("RENDITION_TOO_LARGE", 413)
        return content

    async def render(
        self,
        media: bytes,
        *,
        reveal: bool = False,
        frame_index: int = 0,
        expected_proxy_sha256=None,
    ) -> bytes:
        if not self.slot.acquire(blocking=False):
            raise WorkflowError("RENDERER_BUSY", 503)
        done = threading.Event()
        output = []

        def invoke():
            try:
                output.append(self.transform(media, reveal, frame_index, expected_proxy_sha256))
            except Exception:
                pass
            finally:
                self.slot.release()
                done.set()

        started = time.monotonic()
        try:
            threading.Thread(target=invoke, daemon=True).start()
        except BaseException:
            self.slot.release()
            raise
        while not done.is_set():
            if time.monotonic() - started >= self.settings.review.limits["rendition_seconds"]:
                raise WorkflowError("RENDITION_TIMEOUT", 503)
            await asyncio.sleep(0.005)
        if time.monotonic() - started >= self.settings.review.limits["rendition_seconds"]:
            raise WorkflowError("RENDITION_TIMEOUT", 503)
        if not output:
            raise WorkflowError("RENDITION_FAILED", 503)
        return output[0]
