"""Bounded score-only detector/stack integration; every outcome remains HOLD.

No account/source inputs, threshold selection or serving enablement exists here.
Async adapters run in at most one daemon thread per feature with an external
monotonic deadline. A permanently blocking injected adapter keeps its slot busy
until it returns or the process exits; it cannot accumulate more live threads.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import re
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from airlock import modeling
from airlock.config import ROOT, StrictLoader

if TYPE_CHECKING:
    from airlock.worker import Detector

FEATURE_MAP = {
    "nudenet_explicit": (
        "nudenet",
        ("FEMALE_GENITALIA_EXPOSED", "MALE_GENITALIA_EXPOSED", "ANUS_EXPOSED"),
    ),
    "openai_sexual": ("openai_moderation", ("sexual",)),
    "falconsai_nsfw": ("falconsai_nsfw", ("nsfw",)),
}


def number(value: object, minimum: float, maximum: float) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum
    except OverflowError:
        return False


def validate_config(config: object) -> dict:
    if (
        not isinstance(config, dict)
        or set(config)
        != {
            "schema_version",
            "enabled",
            "routing",
            "model_sha256",
            "system",
            "features",
            "aggregation",
            "limits",
        }
        or type(config["schema_version"]) is not int
        or config["schema_version"] != 1
        or type(config["enabled"]) is not bool
        or config["routing"] != "hold_all"
        or config["system"] != "airlock_core"
        or not isinstance(config["features"], list)
        or not config["features"]
        or any(not isinstance(name, str) or name not in FEATURE_MAP for name in config["features"])
        or len(set(config["features"])) != len(config["features"])
    ):
        raise ValueError("INVALID_SCORE_ONLY_CONFIG")
    if config["enabled"] and (
        not isinstance(config["model_sha256"], str)
        or not re.fullmatch(r"[a-f0-9]{64}", config["model_sha256"])
    ):
        raise ValueError("SCORE_ONLY_MODEL_BINDING_REQUIRED")
    aggregation = config["aggregation"]
    if (
        not isinstance(aggregation, dict)
        or set(aggregation) != {"method", "top_k"}
        or aggregation["method"] not in ("max", "mean", "top_k_mean")
        or type(aggregation["top_k"]) is not int
        or not 1 <= aggregation["top_k"] <= 64
    ):
        raise ValueError("INVALID_FRAME_AGGREGATION")
    limits = config["limits"]
    bounds = {
        "max_frames": (1, 64),
        "max_frame_bytes": (1, 8388608),
        "max_total_bytes": (1, 67108864),
        "per_detector_seconds": (0.01, 120),
        "total_seconds": (0.01, 600),
    }
    if not isinstance(limits, dict) or set(limits) != set(bounds):
        raise ValueError("INVALID_SCORE_ONLY_LIMITS")
    for key, bound in bounds.items():
        if not number(limits[key], *bound) or (
            not key.endswith("seconds") and type(limits[key]) is not int
        ):
            raise ValueError("INVALID_SCORE_ONLY_LIMITS")
    return copy.deepcopy(config)


def load_scoring_config(path: Path = ROOT / "configs/scoring.yaml") -> dict:
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("SCORE_ONLY_CONFIG_TOO_LARGE")
    return validate_config(yaml.load(raw, Loader=StrictLoader))


class ScoreOnlyPipeline:
    def __init__(self, config: dict, *, adapters: dict[str, Detector], artifact: dict):
        self.config = validate_config(config)
        self.adapters = dict(adapters)
        self.artifact = None
        self.config_sha256 = hashlib.sha256(
            json.dumps(self.config, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()
        self._pipeline_slot = asyncio.Lock()
        self._threads: dict[str, threading.Thread] = {}
        if self.config["enabled"]:
            self.artifact = modeling.load_artifact(artifact)
            names = self.artifact["payload"]["config"]["features"]
            if (
                self.artifact["sha256"] != self.config["model_sha256"]
                or names != self.config["features"]
                or set(self.adapters) != set(names)
            ):
                raise ValueError("SCORE_ONLY_ARTIFACT_OR_FEATURE_MISMATCH")
            for feature, adapter in self.adapters.items():
                if getattr(adapter, "id", None) != FEATURE_MAP[feature][
                    0
                ] or not asyncio.iscoroutinefunction(getattr(adapter, "score", None)):
                    raise ValueError("EXPLICIT_ASYNC_DETECTOR_REQUIRED")

    def _hold(self, reason: str, **metadata) -> dict:
        return {
            "verdict": "HOLD",
            "reason": reason,
            "serving_authorized": False,
            "pipeline_config_sha256": self.config_sha256,
            **metadata,
        }

    async def score(self, frame: bytes) -> dict:
        return await self.score_frames([frame])

    async def _call(self, feature: str, frame: bytes, deadline: float) -> dict:
        prior = self._threads.get(feature)
        if prior is not None and prior.is_alive():
            raise RuntimeError("DETECTOR_SLOT_BUSY")
        done = threading.Event()
        aborted = threading.Event()
        returned: list = []
        pending: dict = {}

        def invoke():
            async def execute():
                pending["loop"] = asyncio.get_running_loop()
                pending["task"] = asyncio.current_task()
                if aborted.is_set() or time.monotonic() >= deadline:
                    raise TimeoutError
                return await self.adapters[feature].score(frame)

            try:
                returned.append(asyncio.run(execute()))
            except BaseException:
                pass
            finally:
                done.set()

        worker = threading.Thread(target=invoke, daemon=True)
        self._threads[feature] = worker
        worker.start()
        try:
            while not done.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                await asyncio.sleep(min(0.005, remaining))
            if time.monotonic() >= deadline:
                raise TimeoutError
            if len(returned) != 1:
                raise RuntimeError("DETECTOR_FAILED")
            return returned[0]
        finally:
            if not done.is_set():
                aborted.set()
                if "loop" in pending:
                    try:
                        pending["loop"].call_soon_threadsafe(pending["task"].cancel)
                    except RuntimeError:
                        pass

    def _feature(self, feature: str, result: object) -> tuple[float, dict]:
        identifier, categories = FEATURE_MAP[feature]
        if (
            not isinstance(result, dict)
            or set(result) != {"detector_id", "scores", "latency_ms", "error"}
            or result["detector_id"] != identifier
            or not isinstance(result["scores"], dict)
            or not number(result["latency_ms"], 0, 1e9)
            or result["error"] is not None
            or not all(
                isinstance(key, str) and number(value, 0, 1)
                for key, value in result["scores"].items()
            )
            or any(category not in result["scores"] for category in categories)
        ):
            raise ValueError("INVALID_OR_FAILED_DETECTOR_RESULT")
        value = max(float(result["scores"][category]) for category in categories)
        return value, {
            "feature": feature,
            "detector_id": identifier,
            "category_scores": {
                category: float(result["scores"][category]) for category in categories
            },
            "reported_latency_ms": float(result["latency_ms"]),
        }

    async def score_frames(self, frames: list[bytes]) -> dict:
        if not self.config["enabled"]:
            return self._hold("SCORING_DISABLED")
        if self._pipeline_slot.locked():
            return self._hold("SCORING_BUSY")
        limits = self.config["limits"]
        if (
            not isinstance(frames, list)
            or not 1 <= len(frames) <= limits["max_frames"]
            or any(
                not isinstance(frame, bytes) or not 0 < len(frame) <= limits["max_frame_bytes"]
                for frame in frames
            )
            or sum(len(frame) for frame in frames) > limits["max_total_bytes"]
        ):
            return self._hold("SCORING_INPUT_BOUND")
        started = time.monotonic()
        deadline = started + limits["total_seconds"]
        try:
            async with self._pipeline_slot:
                observations = []
                per_feature = {feature: [] for feature in self.config["features"]}
                for index, frame in enumerate(frames):
                    for feature in self.config["features"]:
                        per_call_deadline = min(
                            deadline, time.monotonic() + limits["per_detector_seconds"]
                        )
                        result = await self._call(feature, frame, per_call_deadline)
                        value, metadata = self._feature(feature, result)
                        per_feature[feature].append(value)
                        observations.append({"frame_index": index, **metadata})
                features = {}
                for feature, values in per_feature.items():
                    method = self.config["aggregation"]["method"]
                    if method == "max":
                        value = max(values)
                    elif method == "mean":
                        value = math.fsum(values) / len(values)
                    else:
                        selected = sorted(values, reverse=True)[
                            : self.config["aggregation"]["top_k"]
                        ]
                        value = math.fsum(selected) / len(selected)
                    features[feature] = value
                if time.monotonic() >= deadline:
                    raise TimeoutError
                score = modeling.score_features(
                    self.artifact, features, system=self.config["system"]
                )
                if not number(score, 0, 1) or time.monotonic() >= deadline:
                    raise TimeoutError
                return self._hold(
                    "SCORES_UNVALIDATED",
                    content_score=score,
                    features=features,
                    provenance={
                        "model_sha256": self.artifact["sha256"],
                        "system": self.config["system"],
                        "frame_count": len(frames),
                        "aggregation": copy.deepcopy(self.config["aggregation"]),
                        "detector_observations": observations,
                        "scope": "feasibility, not evidence",
                        "calibrated": True,
                        "observed_seconds": time.monotonic() - started,
                    },
                )
        except (TimeoutError, asyncio.CancelledError):
            return self._hold("SCORING_TIMEOUT")
        except RuntimeError:
            return self._hold("DETECTOR_UNAVAILABLE_OR_BUSY")
        except Exception:
            return self._hold("SCORING_FAILED")
