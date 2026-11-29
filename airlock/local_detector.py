"""Cancellable, credential-free local inference boundary."""

import asyncio
import hashlib
import importlib.metadata
import io
import json
import math
import os
import subprocess
import sys
from dataclasses import fields

from airlock.config import ROOT
from airlock.domain import Outcome, State


def validated_evidence(value, settings, media_sha256):
    if settings.exposure is not None:
        return validated_exposure_evidence(value, settings, media_sha256)
    c = settings.detector
    if not isinstance(value, dict):
        raise ValueError("Invalid detector output")
    fixed = {
        "kind": "local_detector",
        "simulation": False,
        "calibrated": False,
        "routing": "hold_all",
        "media_sha256": media_sha256,
        "model_sha256": c.model_sha256,
        "processor_sha256": c.processor_sha256,
        "model_revision": c.revision,
        "runtime_version": c.runtime_version,
        "numpy_version": c.numpy_version,
        "provider": "CPUExecutionProvider",
        "preprocessing": "RGB;224x224 bilinear;/255;mean/std .5",
    }
    if set(value) != set(fixed) | {"scores"} or any(
        type(value[k]) is not type(v) or value[k] != v for k, v in fixed.items()
    ):
        raise ValueError("Invalid inference provenance")
    scores = value["scores"]
    if not isinstance(scores, dict) or set(scores) != {"normal", "nsfw"}:
        raise ValueError("Invalid score labels")
    if any(
        type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1
        for v in scores.values()
    ):
        raise ValueError("Invalid score values")
    if not math.isclose(sum(scores.values()), 1, abs_tol=1e-6):
        raise ValueError("Invalid score normalization")
    return value


def exposure_identity(settings, media_sha256):
    config = settings.exposure
    return {
        "kind": "local_exposure",
        "simulation": False,
        "calibrated": False,
        "routing": "exposure_triage"
        if settings.image_pilot_auto
        else "hold_all"
        if settings.image_pilot
        else "exposure_only",
        "media_sha256": media_sha256,
        "model_sha256": config.model_sha256,
        "config_sha256": settings.config_sha256,
        "package_version": config.package_version,
        "opencv_version": config.opencv_version,
        "runtime_version": settings.detector.runtime_version,
        "numpy_version": settings.detector.numpy_version,
        "resolution": config.inference_resolution,
    }


def validated_exposure_evidence(value, settings, media_sha256):
    from airlock.exposure import interpret_exposure

    fixed = exposure_identity(settings, media_sha256)
    if (
        not isinstance(value, dict)
        or set(value) != set(fixed) | {"width", "height", "detections", "prediction"}
        or any(
            type(value[key]) is not type(expected) or value[key] != expected
            for key, expected in fixed.items()
        )
        or not isinstance(value["detections"], list)
        or len(value["detections"]) > 1024
        or any(
            type(value[key]) is not int
            or not 1 <= value[key] <= settings.images.limits["normalized_edge"]
            for key in ("width", "height")
        )
    ):
        raise ValueError("Invalid exposure evidence")
    prediction = interpret_exposure(
        value["detections"], width=value["width"], height=value["height"]
    )
    recorded = value["prediction"]
    if (
        not isinstance(recorded, dict)
        or recorded != prediction
        or type(recorded["score"]) is not type(prediction["score"])
    ):
        raise ValueError("Exposure prediction does not match detections")
    return value


def independent_exposure(evidence: dict):
    from airlock.exposure import interpret_exposure

    other = [d for d in evidence["detections"] if d["class"] != "FEMALE_BREAST_EXPOSED"]
    return interpret_exposure(other, width=evidence["width"], height=evidence["height"])


def exposure_decision(evidence: dict) -> tuple[State, str]:
    label = evidence["prediction"]["label"]
    if (
        label == "possible_exposure"
        and independent_exposure(evidence)["label"] != "possible_exposure"
    ):
        return State.HELD, "LOCAL_SCORES_UNVALIDATED"
    return {
        "no_exposure_detected": (State.APPROVED, "EXPOSURE_NOT_DETECTED"),
        "possible_exposure": (State.REJECTED, "EXPOSURE_DETECTED"),
        "uncertain": (State.HELD, "LOCAL_SCORES_UNVALIDATED"),
    }[label]


def pilot_exposure_decision(evidence: dict, settings) -> tuple[State, str]:
    from airlock.exposure import EXPOSURE_CLASSES

    label = evidence["prediction"]["label"]
    if label == "no_exposure_detected":
        return State.APPROVED, "EXPOSURE_NOT_DETECTED"
    finding = independent_exposure(evidence)
    score = finding["score"]
    routing = settings.image_pilot_routing
    minimum = routing.reject_min_score
    if score is not None and (minimum is None or score >= minimum):
        return State.REJECTED, "EXPOSURE_DETECTED"
    if (
        score is not None
        and routing.approve_below_score is not None
        and score < routing.approve_below_score
        and sum(item["class"] in EXPOSURE_CLASSES for item in evidence["detections"]) == 1
    ):
        return State.APPROVED, "EXPOSURE_BELOW_REVIEW_THRESHOLD"
    if label == "possible_exposure" and finding["label"] == "no_exposure_detected":
        return State.HELD, "EXPOSURE_BREAST_ONLY_REVIEW"
    return State.HELD, "EXPOSURE_UNCERTAIN"


def exposure_workflow_decision(evidence: dict, settings) -> tuple[State, str]:
    if settings.image_pilot_auto:
        state, reason = pilot_exposure_decision(evidence, settings)
        if state != State.HELD:
            return state, reason
    if settings.image_pilot:
        return State.HELD, "LOCAL_SCORES_UNVALIDATED"
    return exposure_decision(evidence)


class ExposureDetector:
    """Local exposure detections for the demo and private image pilot."""

    def __init__(self, settings):
        from airlock.detectors import NudeNetAdapter

        self.settings = settings
        config = json.loads(settings.exposure.adapter_config_json)
        config["limits"]["timeout_seconds"] = min(
            config["limits"]["timeout_seconds"], settings.detector.limits["inference_seconds"]
        )
        self.adapter = NudeNetAdapter(config)

    def _frame(self, media: bytes) -> bytes:
        # The built-in color fixtures are the only admitted PPM inputs; all
        # user files already passed the isolated JPG/PNG normalizer.
        if media not in self.settings.approved_fixtures.values():
            return media
        from PIL import Image

        output = io.BytesIO()
        with Image.open(io.BytesIO(media), formats=["PPM"]) as fixture:
            fixture.convert("RGB").save(output, format="PNG")
        return output.getvalue()

    async def analyze_frame(self, frame: bytes) -> dict:
        from airlock.exposure import interpret_exposure
        from airlock.image_decode import canonical_shape

        pins = self.settings.exposure
        versions = {
            "opencv-python-headless": pins.opencv_version,
            "onnxruntime": self.settings.detector.runtime_version,
            "numpy": self.settings.detector.numpy_version,
        }
        if any(importlib.metadata.version(name) != version for name, version in versions.items()):
            raise ValueError("Exposure runtime identity mismatch")
        width, height = canonical_shape(frame, self.settings.images.limits)
        detections = await self.adapter.detect(frame)
        return {
            "width": width,
            "height": height,
            "detections": detections,
            "prediction": interpret_exposure(detections, width=width, height=height),
        }

    async def scan(self, claim):
        try:
            analysis = await self.analyze_frame(self._frame(claim.media))
            evidence = {
                **exposure_identity(self.settings, hashlib.sha256(claim.media).hexdigest()),
                **analysis,
            }
            validated_exposure_evidence(evidence, self.settings, claim.media_sha256)
            state, reason = exposure_workflow_decision(evidence, self.settings)
            return Outcome(state, reason, evidence=evidence)
        except TimeoutError:
            return Outcome(State.HELD, "LOCAL_DETECTOR_TIMEOUT")
        except Exception:
            return Outcome(State.HELD, "LOCAL_DETECTOR_ERROR")


class LocalDetector:
    def __init__(self, settings):
        self.settings = settings
        self.slot = asyncio.Lock()

    async def scan(self, claim):
        if self.slot.locked():
            return Outcome(State.HELD, "LOCAL_DETECTOR_BUSY")
        async with self.slot:
            process = None
            try:
                config = {
                    field.name: getattr(self.settings.detector, field.name)
                    for field in fields(self.settings.detector)
                }
                config["limits"] = dict(self.settings.detector.limits)
                config["model_path"] = str(self.settings.detector.model_path)
                if len(claim.media) > config["limits"]["max_input_bytes"]:
                    raise ValueError("Input bound")
                async with asyncio.timeout(config["limits"]["inference_seconds"]):
                    process = await asyncio.create_subprocess_exec(
                        sys.executable,
                        "-m",
                        "airlock.local_inference",
                        json.dumps(config),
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
                            }
                        },
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                    output, _ = await process.communicate(claim.media)
                if process.returncode or len(output) > config["limits"]["max_output_bytes"]:
                    raise ValueError("Inference failed")

                def unique(pairs):
                    result = {}
                    for k, v in pairs:
                        if k in result:
                            raise ValueError("Duplicate output key")
                        result[k] = v
                    return result

                evidence = validated_evidence(
                    json.loads(output, object_pairs_hook=unique),
                    self.settings,
                    hashlib.sha256(claim.media).hexdigest(),
                )
                return Outcome(State.HELD, "LOCAL_SCORES_UNVALIDATED", evidence=evidence)
            except TimeoutError:
                return Outcome(State.HELD, "LOCAL_DETECTOR_TIMEOUT")
            except Exception:
                return Outcome(State.HELD, "LOCAL_DETECTOR_ERROR")
            finally:
                if process is not None and process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    await process.wait()
