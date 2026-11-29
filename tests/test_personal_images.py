"""Benign generated patterns only: personal-image codecs, admission and permissions."""

import asyncio
import io
import os
import unittest
from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from airlock.api import create_app
from airlock.browser_demo import demo_environment
from airlock.config import ROOT, load_images, load_settings
from airlock.domain import WorkflowError
from airlock.image_decode import canonical_shape
from airlock.images import ImageNormalizer
from airlock.store import Store
from airlock.worker import Worker


def pattern(format="PNG", size=(80, 60), **options):
    image = Image.new("RGB", size, "white")
    image.paste("black", (0, 0, size[0] // 2, size[1]))
    output = io.BytesIO()
    image.save(output, format=format, **options)
    return output.getvalue()


class PersonalImageTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.env = stack.enter_context(demo_environment(8001))
        stack.enter_context(patch.dict(os.environ, self.env))
        self.settings = load_settings(env=self.env)
        self.app = create_app(self.settings)
        self.client = stack.enter_context(TestClient(self.app, base_url="http://127.0.0.1:8001"))
        self.store = self.app.state.store
        self.author = {"Authorization": "Bearer " + self.env["AIRLOCK_AUTHOR_TOKEN"]}
        self.reviewer = {"Authorization": "Bearer " + self.env["AIRLOCK_REVIEWER_ONE_TOKEN"]}
        self.count = 0

    def upload(self, content, key=None, scenario="hold"):
        self.count += 1
        return self.client.post(
            "/v1/images/submissions?scenario=" + scenario,
            headers={
                **self.author,
                "Idempotency-Key": key or str(self.count),
                "Content-Type": "application/octet-stream",
            },
            content=content,
        )

    def review(self, sid, verdict):
        asyncio.run(Worker(self.store).run_once())
        self.assertEqual(self.store.get(sid)["state"], "HELD")
        self.assertEqual(self.client.get(f"/v1/published/{sid}/media").status_code, 404)
        task = self.client.get("/v1/review/queue", headers=self.reviewer).json()["items"][0]
        base = "/v1/review/" + task["id"]
        headers = {**self.reviewer, "X-Airlock-Review-Claim": "a" * 64}
        claim = self.client.post(
            base + "/claim",
            headers={**headers, "Idempotency-Key": "claim"},
            json={"generation": task["generation"]},
        ).json()
        preview = self.client.get(base + "/preview/fixture", headers=headers)
        reveal = self.client.post(
            base + "/reveal",
            headers={**headers, "Idempotency-Key": "reveal"},
            json={"frame_id": "fixture"},
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(reveal.status_code, 200)
        with (
            Image.open(io.BytesIO(preview.content)) as p,
            Image.open(io.BytesIO(reveal.content)) as r,
        ):
            self.assertNotEqual(p.tobytes(), r.tobytes())
            self.assertEqual(r.info, {})
        decision = {
            "generation": claim["generation"],
            "revision": claim["revision"],
            "base_decision_id": claim["base_decision_id"],
            "verdict": verdict,
            "reason": "HUMAN_DECISION",
            "note": "manual workflow",
        }
        response = self.client.post(
            base + "/decision", headers={**headers, "Idempotency-Key": "decide"}, json=decision
        )
        self.assertEqual(response.status_code, 200)
        if verdict == "APPROVE":
            self.store.publish(sid)
        public = self.client.get(f"/v1/published/{sid}/media")
        self.assertEqual(public.status_code, 200 if verdict == "APPROVE" else 404)
        if verdict == "APPROVE":
            self.assertEqual(public.headers["content-type"], "image/png")
        self.assertEqual(
            self.client.get(base + "/preview/fixture", headers=headers).status_code, 404
        )

    def test_jpeg_and_png_each_cover_human_approval_and_rejection(self):
        for format in ("JPEG", "PNG"):
            for verdict in ("APPROVE", "REJECT"):
                with self.subTest(format=format, verdict=verdict):
                    response = self.upload(pattern(format))
                    self.assertEqual(response.status_code, 202, response.text)
                    self.review(response.json()["id"], verdict)

    def test_exif_orientation_metadata_alpha_and_resize(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = "private metadata marker"
        response = self.upload(pattern("JPEG", (1200, 800), exif=exif))
        content = self.store.media(response.json()["id"], owner="author")
        self.assertNotIn(b"private metadata marker", content)
        with Image.open(io.BytesIO(content)) as image:
            self.assertGreater(image.height, image.width)
            self.assertLessEqual(max(image.size), 1024)
            self.assertEqual(image.info, {})
        alpha = Image.new("RGBA", (4, 4), (255, 0, 0, 0))
        output = io.BytesIO()
        text = PngImagePlugin.PngInfo()
        text.add_text("Private", "secret metadata marker")
        alpha.save(output, format="PNG", pnginfo=text)
        response = self.upload(output.getvalue())
        content = self.store.media(response.json()["id"], owner="author")
        self.assertNotIn(b"secret metadata marker", content)
        with Image.open(io.BytesIO(content)) as image:
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
            self.assertEqual(image.mode, "RGB")
            self.assertEqual(image.info, {})

    def test_corruption_unsupported_animation_dimension_and_size_refused_before_storage(self):
        animated = io.BytesIO()
        Image.new("RGB", (4, 4), "blue").save(
            animated,
            format="PNG",
            save_all=True,
            append_images=[Image.new("RGB", (4, 4), "red")],
            duration=100,
        )
        samples = [
            b"not an image",
            pattern("GIF"),
            pattern("JPEG")[:-20],
            b"<svg>unsafe input</svg>",
            animated.getvalue(),
            pattern("PNG", (8193, 1)),
        ]
        text = PngImagePlugin.PngInfo()
        text.add_text(
            "Compressed", "x" * (self.settings.images.limits["max_text_bytes"] + 1), zip=True
        )
        samples.append(pattern("PNG", pnginfo=text))
        for content in samples:
            self.assertEqual(self.upload(content).status_code, 422)
        self.assertEqual(
            self.upload(b"x" * (self.settings.images.limits["max_upload_bytes"] + 1)).status_code,
            413,
        )
        with self.store.connection() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 0
            )
        self.assertFalse(self.store._accepted_images)

    def test_role_and_missing_key_refused_before_decoder_and_normal_servers_disable_intake(self):
        with patch.object(ImageNormalizer, "normalize", new_callable=AsyncMock) as decode:
            self.assertEqual(
                self.client.post("/v1/images/submissions", content=b"x").status_code, 401
            )
            self.assertEqual(
                self.client.post(
                    "/v1/images/submissions",
                    headers={**self.reviewer, "Idempotency-Key": "x"},
                    content=b"x",
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    "/v1/images/submissions", headers=self.author, content=b"x"
                ).status_code,
                400,
            )
            decode.assert_not_called()
        settings = load_settings(
            env={**self.env, "AIRLOCK_IMAGE_CONFIG": str(ROOT / "configs/images.yaml")}
        )
        with patch.dict(os.environ):
            os.environ.pop("AIRLOCK_UI_DEMO_PORT", None)
            with TestClient(create_app(settings)) as normal:
                self.assertEqual(
                    normal.post(
                        "/v1/images/submissions",
                        headers={**self.author, "Idempotency-Key": "x"},
                        content=pattern(),
                    ).status_code,
                    404,
                )

    def test_canonical_cache_does_not_survive_restart_or_approve_changed_bytes(self):
        response = self.upload(pattern())
        sid = response.json()["id"]
        content = self.store.media(sid, owner="author")
        self.assertTrue(self.store.admitted(content))
        self.assertFalse(Store(self.settings).admitted(content))
        altered = content[:-1] + bytes([content[-1] ^ 1])
        self.assertFalse(self.store.admitted(altered))
        with self.assertRaises(ValueError):
            canonical_shape(altered, self.settings.images.limits)
        self.assertNotIn(content, self.settings.approved_fixtures.values())

    def test_quota_idempotency_and_conflicting_retry(self):
        self.store.settings = replace(
            self.settings,
            images=replace(
                self.settings.images,
                limits={**self.settings.images.limits, "max_session_images": 1},
            ),
        )
        first = self.upload(pattern(), "same")
        self.assertEqual(first.status_code, 202)
        self.assertEqual(self.upload(pattern(), "same").json()["id"], first.json()["id"])
        self.assertEqual(self.upload(pattern(), "different").status_code, 413)
        self.assertEqual(self.upload(pattern(), "same", scenario="reject").status_code, 409)
        self.assertEqual(len(self.store._accepted_images), 1)

    def test_decoder_timeout_kills_process_and_releases_slot(self):
        settings = replace(
            self.settings,
            images=replace(
                self.settings.images, limits={**self.settings.images.limits, "decode_seconds": 0.01}
            ),
        )
        normalizer = ImageNormalizer(settings)

        class Process:
            returncode = None
            killed = False

            async def communicate(self, content):
                await asyncio.sleep(1)

            def kill(self):
                self.killed = True
                self.returncode = -1

            async def wait(self):
                return self.returncode

        process = Process()

        async def exercise():
            await normalizer.slot.acquire()
            try:
                with self.assertRaisesRegex(WorkflowError, "BUSY"):
                    await normalizer.normalize(pattern())
            finally:
                normalizer.slot.release()
            with patch(
                "airlock.images.asyncio.create_subprocess_exec", AsyncMock(return_value=process)
            ) as spawn:
                with self.assertRaisesRegex(WorkflowError, "TIMEOUT"):
                    await normalizer.normalize(pattern())
                self.assertTrue(
                    all(not k.startswith("AIRLOCK_") for k in spawn.call_args.kwargs["env"])
                )
                self.assertNotIn("OPENAI_API_KEY", spawn.call_args.kwargs["env"])
            self.assertTrue(process.killed)
            self.assertFalse(normalizer.slot.locked())

        asyncio.run(exercise())

    def test_unavailable_decoder_has_a_safe_retryable_response(self):
        start = AsyncMock(side_effect=OSError("private decoder details"))
        with patch("airlock.images.asyncio.create_subprocess_exec", start):
            response = self.upload(pattern(), "decoder-unavailable")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "IMAGE_DECODER_UNAVAILABLE"})
        self.assertFalse(self.store._accepted_images)

    def test_strict_config_limits_and_enabled_hash_are_not_silently_ignored(self):
        baseline = load_settings(
            env={**self.env, "AIRLOCK_IMAGE_CONFIG": str(ROOT / "configs/images.yaml")}
        )
        self.assertNotEqual(self.settings.config_sha256, baseline.config_sha256)
        self.assertFalse(baseline.images.enabled)
        path = self.settings.data_dir.parent / "invalid-images.yaml"
        for raw in ("enabled: true\nenabled: false\nlimits: {}", "enabled: true\nlimits: {}"):
            path.write_text(raw, encoding="utf8")
            with self.assertRaises(ValueError):
                load_images({"AIRLOCK_IMAGE_CONFIG": str(path)})

    def test_personal_detector_failure_remains_private_and_cannot_enter_review(self):
        response = self.upload(pattern("JPEG"), scenario="error")
        sid = response.json()["id"]
        asyncio.run(Worker(self.store).run_once())
        self.assertEqual(self.store.get(sid)["reason_codes"], ["DETECTOR_ERROR"])
        self.assertEqual(
            self.client.get("/v1/review/queue", headers=self.reviewer).json()["items"], []
        )
        with self.assertRaises(WorkflowError):
            self.store.publish(sid)
        self.assertEqual(self.client.get(f"/v1/published/{sid}/media").status_code, 404)

    def test_normalized_byte_quota_rolls_back_admission(self):
        canonical = asyncio.run(ImageNormalizer(self.settings).normalize(pattern()))
        self.store.settings = replace(
            self.settings,
            images=replace(
                self.settings.images,
                limits={**self.settings.images.limits, "max_session_bytes": len(canonical) - 1},
            ),
        )
        self.assertEqual(self.upload(pattern()).status_code, 413)
        self.assertFalse(self.store._accepted_images)
        with self.store.connection() as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 0
            )
