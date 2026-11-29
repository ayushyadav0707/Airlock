"""Detector boundaries use benign color PNGs and mocked inference/transports only."""

import asyncio
import copy
import hashlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
from PIL import Image

from airlock.detectors import (
    ENDPOINT,
    NUDENET_CATEGORIES,
    NudeNetAdapter,
    OpenAIModerationAdapter,
    load_detector_config,
    local_scores,
    validate_config,
)


class DetectorAdapterTests(unittest.TestCase):
    def setUp(self):
        output = io.BytesIO()
        Image.new("RGB", (2, 2), "blue").save(output, format="PNG")
        self.frame = output.getvalue()
        self.config = load_detector_config()

    def local(self):
        value = copy.deepcopy(self.config)
        value["nudenet"].update(
            enabled=True,
            package_version="3.4.2",
            model_path=str(Path(tempfile.gettempdir()).resolve() / "mock-unused-model.onnx"),
            model_sha256="a" * 64,
            model_bytes=1,
            license_reviewed_on="2026-11-24",
        )
        return value

    def hosted(self):
        value = copy.deepcopy(self.config)
        value["openai"].update(
            enabled=True,
            allow_hosted=True,
            terms_reviewed_on="2026-11-24",
            content_permission_reviewed_on="2026-11-24",
            allowed_media_sha256=[hashlib.sha256(self.frame).hexdigest()],
        )
        return value

    def response(self):
        return {
            "id": "mock-response",
            "model": self.config["openai"]["model"],
            "results": [
                {
                    "category_scores": {"sexual": 0.25, "sexual/minors": 0.0},
                    "category_applied_input_types": {"sexual": ["image"], "sexual/minors": []},
                }
            ],
        }

    def test_disabled_adapters_do_not_start_inference_import_or_transport(self):
        inference = AsyncMock(side_effect=AssertionError("No local call"))
        transport = httpx.MockTransport(lambda _: self.fail("No hosted request"))
        with patch("airlock.detectors.asyncio.create_subprocess_exec") as start:
            local = asyncio.run(NudeNetAdapter(self.config, inference=inference).score(self.frame))
            hosted = asyncio.run(
                OpenAIModerationAdapter(self.config, transport=transport).score(self.frame)
            )
        self.assertFalse(start.called)
        self.assertFalse(inference.called)
        for value in (local, hosted):
            self.assertEqual(value["error"], "DETECTOR_DISABLED")
            self.assertEqual(value["scores"], {})
            self.assertEqual(set(value), {"detector_id", "scores", "latency_ms", "error"})

    def test_explicit_reviews_and_model_pins_are_required_before_enablement(self):
        for field, bad in (
            ("allow_hosted", False),
            ("terms_reviewed_on", None),
            ("content_permission_reviewed_on", None),
            ("allowed_media_sha256", []),
            ("model", "omni-moderation-latest"),
            ("required_categories", ["sexual/minors"]),
        ):
            value = self.hosted()
            value["openai"][field] = bad
            with self.assertRaises(ValueError):
                validate_config(value)
        value = self.local()
        value["nudenet"]["model_sha256"] = None
        with self.assertRaises(ValueError):
            validate_config(value)

    def test_local_max_category_scores_and_empty_detection_are_not_policy_verdicts(self):
        async def inference(_):
            return [
                {"class": "BELLY_EXPOSED", "score": 0.3, "box": [0, 0, 1, 1]},
                {"class": "BELLY_EXPOSED", "score": 0.8, "box": [0, 0, 1, 1]},
            ]

        value = asyncio.run(NudeNetAdapter(self.local(), inference=inference).score(self.frame))
        self.assertIsNone(value["error"])
        self.assertEqual(value["scores"]["BELLY_EXPOSED"], 0.8)
        self.assertEqual(set(value["scores"]), set(NUDENET_CATEGORIES))
        self.assertEqual(set(local_scores([], 4).values()), {0.0})
        self.assertNotIn("verdict", value)

    def test_local_timeout_and_invalid_outputs_never_raise_or_leak_exception_details(self):
        async def slow(_):
            await asyncio.sleep(2)

        value = self.local()
        value["limits"]["timeout_seconds"] = 0.01
        result = asyncio.run(NudeNetAdapter(value, inference=slow).score(self.frame))
        self.assertEqual(result["error"], "DETECTOR_TIMEOUT")
        for row in (
            {"class": "unrecognized", "score": 0.1, "box": [0, 0, 1, 1]},
            {"class": "BELLY_EXPOSED", "score": math.nan, "box": [0, 0, 1, 1]},
            {"class": "BELLY_EXPOSED", "score": True, "box": [0, 0, 1, 1]},
        ):

            async def invalid(_, row=row):
                return [row]

            result = asyncio.run(NudeNetAdapter(self.local(), inference=invalid).score(self.frame))
            self.assertEqual(result["error"], "DETECTOR_ERROR")
            self.assertEqual(result["scores"], {})

    def test_local_busy_slot_is_bounded_and_cancellation_is_an_error_result(self):
        async def exercise():
            entered = asyncio.Event()

            async def inference(_):
                entered.set()
                await asyncio.Event().wait()

            adapter = NudeNetAdapter(self.local(), inference=inference)
            pending = asyncio.create_task(adapter.score(self.frame))
            await entered.wait()
            self.assertEqual((await adapter.score(self.frame))["error"], "DETECTOR_BUSY")
            pending.cancel()
            self.assertEqual((await pending)["error"], "DETECTOR_TIMEOUT")
            self.assertFalse(adapter.slot.locked())

        asyncio.run(exercise())

    def test_actual_local_subprocess_with_unavailable_pin_or_model_fails_without_download(self):
        # The deliberately nonexistent model path prevents inference even if a
        # compatible package happens to be installed on another developer host.
        config = self.local()
        config["nudenet"]["model_path"] = str(
            Path(tempfile.gettempdir()).resolve() / "airlock-deliberately-absent" / "model.onnx"
        )
        value = asyncio.run(NudeNetAdapter(config).score(self.frame))
        self.assertEqual(value["error"], "DETECTOR_ERROR")
        self.assertEqual(value["scores"], {})

    def test_local_subprocess_reads_complete_output_without_exceeding_the_bound(self):
        detected = [{"class": "BELLY_EXPOSED", "score": 0.8, "box": [0, 0, 1, 1]}]
        output = json.dumps(detected).encode()

        async def run(payload):
            streaming = asyncio.StreamReader()
            process = SimpleNamespace(
                stdin=Mock(drain=AsyncMock()),
                stdout=streaming,
                returncode=0,
                wait=AsyncMock(return_value=0),
            )

            async def start(*args, **kwargs):
                streaming.feed_data(payload[:1])
                loop = asyncio.get_running_loop()
                loop.call_soon(streaming.feed_data, payload[1:])
                loop.call_soon(streaming.feed_eof)
                return process

            config = self.local()
            config["limits"]["max_response_bytes"] = 256
            with patch("airlock.detectors.asyncio.create_subprocess_exec", start):
                return await NudeNetAdapter(config).score(self.frame)

        value = asyncio.run(run(output))
        self.assertIsNone(value["error"])
        self.assertEqual(value["scores"]["BELLY_EXPOSED"], 0.8)
        value = asyncio.run(run(output.ljust(257)))
        self.assertEqual(value["error"], "DETECTOR_ERROR")
        self.assertEqual(value["scores"], {})

    def test_real_local_process_is_killed_on_deadline_and_receives_no_hosted_credentials(self):
        class Input:
            def write(self, _):
                pass

            async def drain(self):
                pass

            def close(self):
                pass

        class Output:
            async def readexactly(self, _):
                await asyncio.sleep(2)

        class Process:
            stdin, stdout, returncode = Input(), Output(), None
            killed = False

            def kill(self):
                self.killed = True
                self.returncode = -1

            async def wait(self):
                return self.returncode

        process = Process()
        config = self.local()
        config["limits"]["timeout_seconds"] = 0.01
        with (
            patch(
                "airlock.detectors.asyncio.create_subprocess_exec", AsyncMock(return_value=process)
            ) as start,
            patch.dict(
                "os.environ",
                {"OPENAI_API_KEY": "private-test-key", "AIRLOCK_AUTHOR_TOKEN": "private-author"},
            ),
        ):
            value = asyncio.run(NudeNetAdapter(config).score(self.frame))
        self.assertEqual(value["error"], "DETECTOR_TIMEOUT")
        self.assertTrue(process.killed)
        self.assertNotIn("OPENAI_API_KEY", start.call_args.kwargs["env"])
        self.assertNotIn("AIRLOCK_AUTHOR_TOKEN", start.call_args.kwargs["env"])
        self.assertNotIn(self.frame, start.call_args.args)

    def test_hosted_fixed_endpoint_canonical_image_and_only_supported_image_scores(self):
        seen = []

        def handler(request):
            seen.append(request)
            self.assertEqual(str(request.url), ENDPOINT)
            self.assertEqual(
                request.headers["authorization"], "Bearer test-key-not-a-real-credential"
            )
            body = json.loads(request.content)
            self.assertEqual(body["model"], self.config["openai"]["model"])
            self.assertTrue(
                body["input"][0]["image_url"]["url"].startswith("data:image/png;base64,")
            )
            return httpx.Response(200, json=self.response())

        value = asyncio.run(
            OpenAIModerationAdapter(
                self.hosted(),
                env={"OPENAI_API_KEY": "test-key-not-a-real-credential"},
                transport=httpx.MockTransport(handler),
            ).score(self.frame)
        )
        self.assertEqual(len(seen), 1)
        self.assertIsNone(value["error"])
        self.assertEqual(value["scores"], {"sexual": 0.25})
        self.assertNotIn("sexual/minors", value["scores"])

    def test_unapproved_media_missing_key_or_bad_png_never_contacts_hosted_service(self):
        transport = httpx.MockTransport(lambda _: self.fail("No request permitted"))
        config = self.hosted()
        config["openai"]["allowed_media_sha256"] = ["0" * 64]
        value = asyncio.run(
            OpenAIModerationAdapter(
                config, env={"OPENAI_API_KEY": "test-credential-value"}, transport=transport
            ).score(self.frame)
        )
        self.assertEqual(value["error"], "MEDIA_NOT_AUTHORIZED_FOR_HOSTED")
        value = asyncio.run(
            OpenAIModerationAdapter(self.hosted(), env={}, transport=transport).score(self.frame)
        )
        self.assertEqual(value["error"], "HOSTED_CREDENTIAL_REQUIRED")
        value = asyncio.run(
            OpenAIModerationAdapter(self.hosted(), env={}, transport=transport).score(b"not-png")
        )
        self.assertEqual(value["error"], "DETECTOR_ERROR")

    def test_malformed_unsupported_alias_redirect_http_and_response_bounds_fail_closed(self):
        responses = []
        missing = self.response()
        missing["results"][0]["category_applied_input_types"]["sexual"] = []
        responses.append(httpx.Response(200, json=missing))
        nan = self.response()
        nan["results"][0]["category_scores"]["sexual"] = "private-response-value"
        responses.append(httpx.Response(200, json=nan))
        alias = self.response()
        alias["model"] = "omni-moderation-latest"
        responses.append(httpx.Response(200, json=alias))
        responses.extend(
            [
                httpx.Response(302, headers={"location": "https://other.invalid/steal"}),
                httpx.Response(429, text="private-provider-body"),
                httpx.Response(200, content=b'{"results":[],"results":[]}'),
                httpx.Response(200, content=b"x" * 65537),
            ]
        )
        for response in responses:
            requests = []

            def handler(request):
                requests.append(request)
                return response

            value = asyncio.run(
                OpenAIModerationAdapter(
                    self.hosted(),
                    env={"OPENAI_API_KEY": "test-credential-value"},
                    transport=httpx.MockTransport(handler),
                ).score(self.frame)
            )
            self.assertEqual(len(requests), 1)
            self.assertEqual(value["error"], "DETECTOR_ERROR")
            self.assertEqual(value["scores"], {})
            self.assertNotIn("private", json.dumps(value))

    def test_hosted_async_timeout_never_returns_a_successful_score(self):
        async def handler(_):
            await asyncio.sleep(2)
            return httpx.Response(200, json=self.response())

        config = self.hosted()
        config["limits"]["timeout_seconds"] = 0.01
        value = asyncio.run(
            OpenAIModerationAdapter(
                config,
                env={"OPENAI_API_KEY": "test-credential-value"},
                transport=httpx.MockTransport(handler),
            ).score(self.frame)
        )
        self.assertEqual(value["error"], "DETECTOR_TIMEOUT")

    def test_configuration_is_snapshotted_and_numeric_bounds_are_strict(self):
        config = self.hosted()
        adapter = OpenAIModerationAdapter(config, env={})
        config["openai"]["allow_hosted"] = False
        self.assertTrue(adapter.config["openai"]["allow_hosted"])
        for key, value in (
            ("max_input_bytes", True),
            ("timeout_seconds", math.inf),
            ("max_detections", 100000),
        ):
            config = copy.deepcopy(self.config)
            config["limits"][key] = value
            with self.assertRaises(ValueError):
                validate_config(config)


if __name__ == "__main__":
    unittest.main()
