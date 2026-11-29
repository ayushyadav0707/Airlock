"""Detector/stack integration can emit scores but can never authorize publication."""

import asyncio
import math
import threading
import time
import unittest

from airlock import modeling
from airlock.scoring import FEATURE_MAP, ScoreOnlyPipeline, load_scoring_config
from tests.test_modeling import configuration, rows, targets


class FakeAdapter:
    def __init__(self, feature, value=0.6):
        self.id, self.categories = FEATURE_MAP[feature]
        self.value = value
        self.calls = 0

    async def score(self, _):
        self.calls += 1
        return {
            "detector_id": self.id,
            "scores": {name: self.value for name in self.categories},
            "latency_ms": 0.0,
            "error": None,
        }


class ScoreOnlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.artifact = modeling.develop(
            rows("train"),
            rows("calibration"),
            rows("validation"),
            config=configuration(),
            targets=targets(),
        )

    def config(self):
        value = load_scoring_config()
        value.update(
            enabled=True, model_sha256=self.artifact["sha256"], features=configuration()["features"]
        )
        return value

    def adapters(self):
        return {feature: FakeAdapter(feature) for feature in configuration()["features"]}

    def pipeline(self, **kwargs):
        return ScoreOnlyPipeline(
            kwargs.pop("config", self.config()),
            adapters=kwargs.pop("adapters", self.adapters()),
            artifact=kwargs.pop("artifact", self.artifact),
        )

    def test_disabled_pipeline_never_calls_adapters_or_needs_model(self):
        adapters = self.adapters()
        value = asyncio.run(
            ScoreOnlyPipeline(load_scoring_config(), adapters=adapters, artifact={}).score(
                b"fixture"
            )
        )
        self.assertEqual(value["verdict"], "HOLD")
        self.assertEqual(value["reason"], "SCORING_DISABLED")
        self.assertNotIn("content_score", value)
        self.assertTrue(all(adapter.calls == 0 for adapter in adapters.values()))

    def test_valid_fixed_stack_score_still_holds_with_exact_provenance(self):
        value = asyncio.run(self.pipeline().score(b"safe-fixture-frame"))
        self.assertEqual(value["verdict"], "HOLD")
        self.assertEqual(value["reason"], "SCORES_UNVALIDATED")
        self.assertIs(value["serving_authorized"], False)
        self.assertTrue(0 <= value["content_score"] <= 1)
        self.assertEqual(value["provenance"]["model_sha256"], self.artifact["sha256"])
        self.assertEqual(len(value["provenance"]["detector_observations"]), 3)

    def test_breast_only_nudenet_category_cannot_increase_explicit_feature(self):
        adapters = self.adapters()

        async def breast_only(_):
            return {
                "detector_id": "nudenet",
                "scores": {
                    "FEMALE_GENITALIA_EXPOSED": 0.0,
                    "MALE_GENITALIA_EXPOSED": 0.0,
                    "ANUS_EXPOSED": 0.0,
                    "FEMALE_BREAST_EXPOSED": 1.0,
                },
                "latency_ms": 0.0,
                "error": None,
            }

        adapters["nudenet_explicit"].score = breast_only
        value = asyncio.run(self.pipeline(adapters=adapters).score(b"fixture"))
        self.assertEqual(value["features"]["nudenet_explicit"], 0.0)

    def test_manifest_features_protocol_or_routing_mismatch_refuses_before_calls(self):
        for update in (
            {"model_sha256": "0" * 64},
            {"features": ["account_risk"]},
            {"routing": "approve"},
        ):
            config = {**self.config(), **update}
            with self.assertRaises(ValueError):
                self.pipeline(config=config)
        adapters = self.adapters()
        adapters["openai_sexual"].score = lambda _: {}
        with self.assertRaisesRegex(ValueError, "ASYNC"):
            self.pipeline(adapters=adapters)

    def test_malformed_missing_nonfinite_and_error_results_have_no_numeric_fallback(self):
        bad = [
            None,
            {},
            {"detector_id": "wrong", "scores": {"sexual": 0.9}, "latency_ms": 0, "error": None},
            {"detector_id": "openai_moderation", "scores": {}, "latency_ms": 0, "error": None},
            {
                "detector_id": "openai_moderation",
                "scores": {"sexual": math.nan},
                "latency_ms": 0,
                "error": None,
            },
            {
                "detector_id": "openai_moderation",
                "scores": {"sexual": 0.9},
                "latency_ms": 0,
                "error": "private-exception-detail",
            },
        ]
        for result in bad:
            adapters = self.adapters()

            async def broken(_, result=result):
                return result

            adapters["openai_sexual"].score = broken
            value = asyncio.run(self.pipeline(adapters=adapters).score(b"fixture"))
            self.assertEqual(value["verdict"], "HOLD")
            self.assertNotIn("content_score", value)
            self.assertNotIn("private", str(value))

    def test_blocking_async_callback_cannot_block_outer_loop_or_accumulate_threads(self):
        release = threading.Event()
        adapters = self.adapters()

        async def blocks(_):
            release.wait(timeout=2)
            return {}

        adapters["nudenet_explicit"].score = blocks
        config = self.config()
        config["limits"].update(per_detector_seconds=0.02, total_seconds=0.1)
        pipeline = self.pipeline(config=config, adapters=adapters)
        try:
            before = time.monotonic()
            result = asyncio.run(pipeline.score(b"fixture"))
            self.assertLess(time.monotonic() - before, 0.5)
            self.assertEqual(result["reason"], "SCORING_TIMEOUT")
            second = asyncio.run(pipeline.score(b"fixture"))
            self.assertEqual(second["reason"], "DETECTOR_UNAVAILABLE_OR_BUSY")
            self.assertEqual(len(pipeline._threads), 1)
        finally:
            release.set()
            for thread in pipeline._threads.values():
                thread.join(timeout=2)

    def test_multiple_frames_use_declared_aggregation_and_input_bounds(self):
        async def exercise(method, top_k):
            adapters = self.adapters()
            for adapter in adapters.values():

                async def scores(frame, adapter=adapter):
                    return {
                        "detector_id": adapter.id,
                        "scores": {name: frame[0] / 100 for name in adapter.categories},
                        "latency_ms": 0,
                        "error": None,
                    }

                adapter.score = scores
            config = self.config()
            config["aggregation"].update(method=method, top_k=top_k)
            return await self.pipeline(config=config, adapters=adapters).score_frames(
                [bytes([20]), bytes([80]), bytes([50])]
            )

        for method, top_k, expected in (("max", 1, 0.8), ("mean", 1, 0.5), ("top_k_mean", 2, 0.65)):
            value = asyncio.run(exercise(method, top_k))
            self.assertAlmostEqual(value["features"]["openai_sexual"], expected)
        for frames in ([], [b""], [b"a"] * 65, ["not-bytes"]):
            value = asyncio.run(self.pipeline().score_frames(frames))
            self.assertEqual(value["reason"], "SCORING_INPUT_BOUND")
            self.assertNotIn("content_score", value)

    def test_total_budget_can_refuse_later_frames_even_when_each_adapter_is_fast(self):
        adapters = self.adapters()
        for adapter in adapters.values():
            original = adapter.score

            async def delayed(frame, original=original):
                await asyncio.sleep(0.015)
                return await original(frame)

            adapter.score = delayed
        config = self.config()
        config["limits"].update(per_detector_seconds=0.1, total_seconds=0.03)
        value = asyncio.run(
            self.pipeline(config=config, adapters=adapters).score_frames([b"a", b"b"])
        )
        self.assertEqual(value["reason"], "SCORING_TIMEOUT")
        self.assertNotIn("content_score", value)


if __name__ == "__main__":
    unittest.main()
