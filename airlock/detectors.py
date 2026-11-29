"""Disabled-by-default score adapters; never a serving-policy enablement path.

Local inference is a killable subprocess and hosted requests use a fixed endpoint.
Both accept bounded metadata-free canonical PNG frames, emit common result fields,
and convert failures to fixed error codes without response/media/credential text.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import importlib.metadata
import json
import math
import os
import re
import stat
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Awaitable, Callable, Mapping

import httpx
import yaml

from airlock.config import ROOT, StrictLoader
from airlock.image_decode import canonical_shape

if TYPE_CHECKING:
    from airlock.worker import DetectorResult

ENDPOINT = "https://api.openai.com/v1/moderations"
IMAGE_CATEGORIES = frozenset(
    {
        "sexual",
        "self-harm",
        "self-harm/intent",
        "self-harm/instructions",
        "violence",
        "violence/graphic",
    }
)
NUDENET_CATEGORIES = (
    "FEMALE_GENITALIA_COVERED",
    "FACE_FEMALE",
    "BUTTOCKS_EXPOSED",
    "FEMALE_BREAST_EXPOSED",
    "FEMALE_GENITALIA_EXPOSED",
    "MALE_BREAST_EXPOSED",
    "ANUS_EXPOSED",
    "FEET_EXPOSED",
    "BELLY_COVERED",
    "FEET_COVERED",
    "ARMPITS_COVERED",
    "ARMPITS_EXPOSED",
    "FACE_MALE",
    "BELLY_EXPOSED",
    "MALE_GENITALIA_EXPOSED",
    "ANUS_COVERED",
    "FEMALE_BREAST_COVERED",
    "BUTTOCKS_COVERED",
)


def unique(pairs: list) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("INVALID_JSON")
        value[key] = item
    return value


def finite(value: object, minimum: float, maximum: float) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum
    except OverflowError:
        return False


def digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def reviewed(value: object) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value) <= date.today()
    except ValueError:
        return False


def validate_config(value: object) -> dict:
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "limits", "nudenet", "openai"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
    ):
        raise ValueError("INVALID_DETECTOR_CONFIG")
    limits = value["limits"]
    ranges = {
        "timeout_seconds": (0.01, 120),
        "max_input_bytes": (64, 8388608),
        "max_response_bytes": (256, 1048576),
        "max_detections": (1, 4096),
        "normalized_edge": (1, 2048),
    }
    if not isinstance(limits, dict) or set(limits) != set(ranges):
        raise ValueError("INVALID_DETECTOR_LIMITS")
    for key, bounds in ranges.items():
        if not finite(limits[key], *bounds) or (
            key != "timeout_seconds" and type(limits[key]) is not int
        ):
            raise ValueError("INVALID_DETECTOR_LIMITS")
    local, hosted = value["nudenet"], value["openai"]
    if (
        not isinstance(local, dict)
        or set(local)
        != {
            "enabled",
            "package_version",
            "model_path",
            "model_sha256",
            "model_bytes",
            "inference_resolution",
            "license_reviewed_on",
        }
        or type(local["enabled"]) is not bool
        or local["inference_resolution"] not in (320, 640)
        or type(local["inference_resolution"]) is not int
    ):
        raise ValueError("INVALID_LOCAL_CONFIG")
    if local["enabled"] and (
        not isinstance(local["package_version"], str)
        or not re.fullmatch(r"\d+(?:\.\d+){1,3}", local["package_version"])
        or not isinstance(local["model_path"], str)
        or not Path(local["model_path"]).is_absolute()
        or not digest(local["model_sha256"])
        or type(local["model_bytes"]) is not int
        or not 1 <= local["model_bytes"] <= 1073741824
        or not reviewed(local["license_reviewed_on"])
    ):
        raise ValueError("LOCAL_REVIEW_AND_PIN_REQUIRED")
    if (
        not isinstance(hosted, dict)
        or set(hosted)
        != {
            "enabled",
            "allow_hosted",
            "model",
            "terms_reviewed_on",
            "content_permission_reviewed_on",
            "allowed_media_sha256",
            "required_categories",
        }
        or type(hosted["enabled"]) is not bool
        or type(hosted["allow_hosted"]) is not bool
        or not isinstance(hosted["allowed_media_sha256"], list)
        or len(hosted["allowed_media_sha256"]) > 4096
        or not all(digest(item) for item in hosted["allowed_media_sha256"])
        or len(set(hosted["allowed_media_sha256"])) != len(hosted["allowed_media_sha256"])
        or not isinstance(hosted["required_categories"], list)
        or not hosted["required_categories"]
        or not all(
            isinstance(item, str) and item in IMAGE_CATEGORIES
            for item in hosted["required_categories"]
        )
        or len(set(hosted["required_categories"])) != len(hosted["required_categories"])
    ):
        raise ValueError("INVALID_HOSTED_CONFIG")
    if hosted["enabled"] and (
        not hosted["allow_hosted"]
        or not isinstance(hosted["model"], str)
        or not re.fullmatch(r"omni-moderation-\d{4}-\d{2}-\d{2}", hosted["model"])
        or not reviewed(hosted["terms_reviewed_on"])
        or not reviewed(hosted["content_permission_reviewed_on"])
        or not hosted["allowed_media_sha256"]
    ):
        raise ValueError("HOSTED_REVIEW_AND_PIN_REQUIRED")
    # Snapshot the caller's config so mutation cannot silently change a running adapter.
    return json.loads(json.dumps(value, allow_nan=False))


def load_detector_config(path: Path = ROOT / "configs/detectors.yaml") -> dict:
    with path.open("rb") as stream:
        raw = stream.read(262145)
    if len(raw) > 262144:
        raise ValueError("DETECTOR_CONFIG_TOO_LARGE")
    return validate_config(yaml.load(raw, Loader=StrictLoader))


def valid_frame(frame: bytes, limits: dict) -> None:
    if not isinstance(frame, bytes):
        raise ValueError("INVALID_FRAME")
    canonical_shape(
        frame,
        {
            "max_normalized_bytes": limits["max_input_bytes"],
            "normalized_edge": limits["normalized_edge"],
        },
    )


def result(
    identifier: str, started: float, scores: dict | None = None, error: str | None = None
) -> DetectorResult:
    return {
        "detector_id": identifier,
        "scores": scores or {},
        "latency_ms": max(0, (time.perf_counter() - started) * 1000),
        "error": error,
    }


def local_scores(value: object, maximum: int) -> dict[str, float]:
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError("INVALID_LOCAL_RESPONSE")
    scores = {name: 0.0 for name in NUDENET_CATEGORIES}
    for row in value:
        if (
            not isinstance(row, dict)
            or set(row) != {"class", "score", "box"}
            or not isinstance(row["class"], str)
            or row["class"] not in scores
            or not finite(row["score"], 0, 1)
            or not isinstance(row["box"], list)
            or len(row["box"]) != 4
            or not all(finite(x, 0, 100000) for x in row["box"])
        ):
            raise ValueError("INVALID_LOCAL_RESPONSE")
        scores[row["class"]] = max(scores[row["class"]], float(row["score"]))
    return scores


class NudeNetAdapter:
    id = "nudenet"

    def __init__(
        self, config: dict, *, inference: Callable[[bytes], Awaitable[list]] | None = None
    ):
        self.config = validate_config(config)
        self.inference = inference  # Explicit async injection for mocked adapter tests.
        self.slot = asyncio.Lock()

    async def score(self, frame: bytes) -> DetectorResult:
        started = time.perf_counter()
        if not self.config["nudenet"]["enabled"]:
            return result(self.id, started, error="DETECTOR_DISABLED")
        if self.slot.locked():
            return result(self.id, started, error="DETECTOR_BUSY")
        try:
            detections = await self.detect(frame)
            return result(
                self.id, started, local_scores(detections, self.config["limits"]["max_detections"])
            )
        except (TimeoutError, asyncio.CancelledError):
            return result(self.id, started, error="DETECTOR_TIMEOUT")
        except Exception:
            return result(self.id, started, error="DETECTOR_ERROR")

    async def detect(self, frame: bytes) -> list:
        """Preserve validated detection boxes for an exposure-only interpretation."""
        if not self.config["nudenet"]["enabled"] or self.slot.locked():
            raise ValueError("DETECTOR_UNAVAILABLE")
        valid_frame(frame, self.config["limits"])
        async with self.slot, asyncio.timeout(self.config["limits"]["timeout_seconds"]):
            if self.inference is None:
                value = await self._process(frame)
            else:
                if not asyncio.iscoroutinefunction(self.inference):
                    raise ValueError("ASYNC_TEST_INFERENCE_REQUIRED")
                value = await self.inference(frame)
            local_scores(value, self.config["limits"]["max_detections"])
        return value

    async def _process(self, frame: bytes) -> list:
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "airlock.detectors",
                "_nudenet",
                json.dumps(self.config),
                cwd=ROOT,
                env={
                    key: value
                    for key, value in os.environ.items()
                    if key.upper()
                    in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT", "PYTHONUTF8"}
                },
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            process.stdin.write(frame)
            await process.stdin.drain()
            process.stdin.close()
            try:
                await process.stdout.readexactly(self.config["limits"]["max_response_bytes"] + 1)
            except asyncio.IncompleteReadError as eof:
                output = eof.partial
            else:
                raise ValueError("LOCAL_OUTPUT_BOUND")
            await process.wait()
            if process.returncode:
                raise ValueError("LOCAL_INFERENCE_FAILED")
            return json.loads(output, object_pairs_hook=unique)
        finally:
            if process is not None and process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()


class OpenAIModerationAdapter:
    id = "openai_moderation"

    def __init__(self, config: dict, *, env: Mapping[str, str] | None = None, transport=None):
        self.config = validate_config(config)
        self.environment = os.environ if env is None else env
        self.transport = transport  # httpx.MockTransport in tests; never a URL override.

    async def score(self, frame: bytes) -> DetectorResult:
        started = time.perf_counter()
        config, limits = self.config["openai"], self.config["limits"]
        if not config["enabled"]:
            return result(self.id, started, error="DETECTOR_DISABLED")
        try:
            valid_frame(frame, limits)
            if hashlib.sha256(frame).hexdigest() not in config["allowed_media_sha256"]:
                return result(self.id, started, error="MEDIA_NOT_AUTHORIZED_FOR_HOSTED")
            token = self.environment.get("OPENAI_API_KEY", "")
            if (
                not isinstance(token, str)
                or not token.isascii()
                or len(token) < 16
                or any(c.isspace() for c in token)
            ):
                return result(self.id, started, error="HOSTED_CREDENTIAL_REQUIRED")
            payload = {
                "model": config["model"],
                "input": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "data:image/png;base64,"
                            + base64.b64encode(frame).decode("ascii")
                        },
                    }
                ],
            }
            async with asyncio.timeout(limits["timeout_seconds"]):
                async with httpx.AsyncClient(
                    timeout=limits["timeout_seconds"],
                    trust_env=False,
                    follow_redirects=False,
                    transport=self.transport,
                ) as client:
                    async with client.stream(
                        "POST", ENDPOINT, headers={"Authorization": "Bearer " + token}, json=payload
                    ) as response:
                        if response.status_code != 200:
                            raise ValueError("HOSTED_HTTP_FAILURE")
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(body) + len(chunk) > limits["max_response_bytes"]:
                                raise ValueError("HOSTED_OUTPUT_BOUND")
                            body.extend(chunk)
            value = json.loads(body, object_pairs_hook=unique)
            if (
                not isinstance(value, dict)
                or value.get("model") != config["model"]
                or not isinstance(value.get("results"), list)
                or len(value["results"]) != 1
            ):
                raise ValueError("INVALID_HOSTED_RESPONSE")
            row = value["results"][0]
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("category_scores"), dict)
                or not isinstance(row.get("category_applied_input_types"), dict)
            ):
                raise ValueError("INVALID_HOSTED_RESPONSE")
            scores = {}
            for category in config["required_categories"]:
                score = row["category_scores"].get(category)
                applied = row["category_applied_input_types"].get(category)
                if (
                    not finite(score, 0, 1)
                    or not isinstance(applied, list)
                    or "image" not in applied
                ):
                    raise ValueError("UNSUPPORTED_OR_INVALID_CATEGORY")
                scores[category] = float(score)
            return result(self.id, started, scores)
        except (TimeoutError, asyncio.CancelledError, httpx.TimeoutException):
            return result(self.id, started, error="DETECTOR_TIMEOUT")
        except Exception:
            return result(self.id, started, error="DETECTOR_ERROR")


def _nudenet_worker(config: dict) -> None:
    """Private subprocess entry: no downloads/default weights/credential inheritance."""
    config = validate_config(config)
    local = config["nudenet"]
    if not local["enabled"] or importlib.metadata.version("nudenet") != local["package_version"]:
        raise ValueError("LOCAL_PACKAGE_PIN_MISMATCH")
    path = Path(local["model_path"])
    for candidate in (path, *path.parents):
        info = candidate.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
        ):
            raise ValueError("UNSAFE_MODEL_PATH")
    if not path.is_file() or path.stat().st_size != local["model_bytes"]:
        raise ValueError("MODEL_SIZE_MISMATCH")
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1048576):
            checksum.update(chunk)
    if checksum.hexdigest() != local["model_sha256"]:
        raise ValueError("MODEL_HASH_MISMATCH")
    frame = sys.stdin.buffer.read(config["limits"]["max_input_bytes"] + 1)
    valid_frame(frame, config["limits"])
    # Prevent optional library Python logging from becoming adapter output.
    with (
        open(os.devnull, "w") as quiet,
        contextlib.redirect_stdout(quiet),
        contextlib.redirect_stderr(quiet),
    ):
        from nudenet import NudeDetector

        detected = NudeDetector(
            model_path=str(path), inference_resolution=local["inference_resolution"]
        ).detect(frame)
    local_scores(detected, config["limits"]["max_detections"])
    raw = json.dumps(detected, allow_nan=False).encode()
    if len(raw) > config["limits"]["max_response_bytes"]:
        raise ValueError("LOCAL_OUTPUT_BOUND")
    sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    try:
        if len(sys.argv) != 3 or sys.argv[1] != "_nudenet" or len(sys.argv[2]) > 262144:
            raise ValueError("PRIVATE_ENTRY_ONLY")
        _nudenet_worker(json.loads(sys.argv[2], object_pairs_hook=unique))
    except Exception:
        sys.exit(2)  # No decoder/model/provider exception details leave this boundary.
