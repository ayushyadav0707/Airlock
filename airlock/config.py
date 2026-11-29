"""Strict local-demo settings. Credentials are supplied only through the environment."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXPOSURE_POLICY_VERSION = "local-exposure-demo-v4"
IMAGE_PILOT_POLICY_VERSION = "image-pilot-review-first-v1"
IMAGE_PILOT_AUTO_POLICY_VERSION = "image-pilot-exposure-triage-v1"


@dataclass(frozen=True)
class Actor:
    id: str
    role: str


@dataclass(frozen=True)
class ReviewSettings:
    enabled: bool
    path: Path
    policy_sha256: str
    policy_version: str
    limits: Mapping[str, int]
    people: Mapping[str, str]
    eligible_reason: str = "MOCK_UNCERTAIN"

    def verify_policy(self) -> None:
        try:
            matches = hashlib.sha256(self.path.read_bytes()).hexdigest() == self.policy_sha256
        except OSError:
            matches = False
        if not matches:
            from airlock.domain import WorkflowError

            raise WorkflowError("REVIEW_POLICY_CHANGED", 409)


@dataclass(frozen=True)
class VideoSettings:
    enabled: bool
    config_sha256: str
    limits: Mapping[str, float]
    tools: Mapping[str, str]
    fixtures: Mapping[str, dict]


@dataclass(frozen=True)
class ImageSettings:
    enabled: bool
    config_sha256: str
    limits: Mapping[str, int]


@dataclass(frozen=True)
class LocalDetectorSettings:
    enabled: bool
    config_sha256: str
    model_path: Path
    model_sha256: str
    model_bytes: int
    revision: str
    processor_sha256: str
    runtime_version: str
    numpy_version: str
    limits: Mapping[str, int]


@dataclass(frozen=True)
class ExposureSettings:
    config_sha256: str
    package_version: str
    opencv_version: str
    model_path: Path
    model_sha256: str
    model_bytes: int
    inference_resolution: int
    license_reviewed_on: str
    adapter_config_json: str = field(repr=False)


@dataclass(frozen=True)
class ImagePilotRouting:
    reject_min_score: float | None = None
    approve_below_score: float | None = None


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    config_sha256: str
    policy_version: str
    model_version: str
    max_file_bytes: int
    max_request_bytes: int
    detector_seconds: float
    layer1_seconds: float
    lease_seconds: float
    poll_seconds: float
    sqlite_seconds: float
    startup_seconds: float
    http_seconds: float
    shutdown_seconds: float
    simulation: Mapping[str, float]
    approved_fixtures: Mapping[str, bytes] = field(repr=False)
    credentials: tuple[tuple[str, Actor], ...] = field(repr=False)
    review: ReviewSettings
    video: VideoSettings
    images: ImageSettings
    detector: LocalDetectorSettings
    revocations_file: Path | None = field(default=None, repr=False)
    exposure: ExposureSettings | None = None
    breastfeeding_reference_sha256: str | None = None
    image_pilot: bool = False
    image_pilot_auto: bool = False
    image_pilot_review_sha256: str | None = None
    image_pilot_auto_profiles: Mapping[str, ImagePilotRouting] = field(
        default_factory=lambda: MappingProxyType({})
    )
    image_pilot_routing: ImagePilotRouting = ImagePilotRouting()

    @property
    def mode(self):
        return "experimental_local" if self.detector.enabled else "framework_mock"

    @property
    def mock_scenarios(self):
        return not self.detector.enabled

    def image_pilot_profile(self, config_sha256: str) -> Settings:
        automatic = config_sha256 in self.image_pilot_auto_profiles
        if not self.image_pilot or not (
            automatic or config_sha256 == self.image_pilot_review_sha256
        ):
            raise ValueError("Unknown image pilot configuration")
        return replace(
            self,
            config_sha256=config_sha256,
            image_pilot_auto=automatic,
            image_pilot_routing=self.image_pilot_auto_profiles.get(
                config_sha256, ImagePilotRouting()
            ),
            policy_version=IMAGE_PILOT_AUTO_POLICY_VERSION
            if automatic
            else IMAGE_PILOT_POLICY_VERSION,
        )

    def actor(self, token: str) -> Actor | None:
        if not token.isascii():
            return None
        for secret, actor in self.credentials:
            if hmac.compare_digest(token, secret):
                if self.revocations_file is not None:
                    from airlock.credentials import credential_allowed

                    if not credential_allowed(self.revocations_file, token):
                        return None
                return actor
        return None


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        self.flatten_mapping(node)
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                if key in keys:
                    raise ValueError("Duplicate configuration key")
                keys.add(key)
            except TypeError:
                raise ValueError("Configuration key must be hashable") from None
        return super().construct_mapping(node, deep=deep)


def _number(value: object, name: str, *, integer: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid {name}")
    try:
        finite = math.isfinite(value)
    except OverflowError as error:
        raise ValueError(f"Invalid {name}") from error
    if not finite or value <= 0 or (integer and not isinstance(value, int)):
        raise ValueError(f"Invalid {name}")
    return float(value)


def _image_pilot_triage_profile(base_hash: str, path: Path) -> tuple[str, ImagePilotRouting]:
    raw = path.read_bytes()
    triage = yaml.load(raw, Loader=StrictLoader)
    required = {"policy_version", "reject_min_score"}
    if (
        not isinstance(triage, dict)
        or not required <= triage.keys() <= required | {"approve_below_score"}
        or triage["policy_version"] != IMAGE_PILOT_AUTO_POLICY_VERSION
    ):
        raise ValueError("Invalid image pilot triage configuration")
    minimum = triage["reject_min_score"]
    if minimum is not None and (type(minimum) not in (int, float) or not 0 < minimum <= 1):
        raise ValueError("Invalid image pilot triage rejection cutoff")
    approval = triage.get("approve_below_score")
    if approval is not None and (
        type(approval) not in (int, float) or minimum is None or not 0 < approval < minimum
    ):
        raise ValueError("Invalid image pilot triage approval cutoff")
    return hashlib.sha256(base_hash.encode() + raw).hexdigest(), ImagePilotRouting(
        minimum, approval
    )


def load_settings(config: Path | None = None, env: Mapping[str, str] | None = None) -> Settings:
    environment = os.environ if env is None else env
    pilot_flag = environment.get("AIRLOCK_IMAGE_PILOT")
    image_pilot = pilot_flag == "1"
    auto_flag = environment.get("AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE")
    image_pilot_auto = auto_flag == "1"
    if auto_flag is not None and (not image_pilot or not image_pilot_auto):
        raise ValueError("Three-way exposure routing requires the private image pilot")
    if pilot_flag is not None and not image_pilot:
        raise ValueError("Invalid image pilot profile")
    if image_pilot and (
        any(not environment.get(name) for name in ("AIRLOCK_DATA_DIR", "AIRLOCK_REVOCATIONS_FILE"))
        or any(
            name in environment
            for name in (
                "AIRLOCK_UI_DEMO_PORT",
                "AIRLOCK_EXPOSURE_DETECTOR",
                "AIRLOCK_BREASTFEEDING_REFERENCE_SHA256",
                "AIRLOCK_REVIEW_CONFIG",
            )
        )
    ):
        raise ValueError("Image pilot requires explicit private storage and its own review policy")
    path = config or Path(environment.get("AIRLOCK_CONFIG") or ROOT / "configs/framework.yaml")
    raw = path.read_bytes()
    try:
        data = yaml.load(raw, Loader=StrictLoader)
        expected = {
            "mode",
            "mock_scenarios",
            "policy_version",
            "model_version",
            "limits",
            "timeouts",
            "simulation",
        }
        if not isinstance(data, dict) or set(data) != expected or data["mode"] != "framework_mock":
            raise ValueError("Only the fixture-only framework_mock mode is implemented")
        if data["mock_scenarios"] is not True:
            raise ValueError("This fixture-only implementation requires explicit mock_scenarios")
        limits, timeouts, simulation = data["limits"], data["timeouts"], data["simulation"]
        if not all(isinstance(section, dict) for section in (limits, timeouts, simulation)):
            raise ValueError("Configuration sections must be mappings")
        if set(limits) != {"max_file_bytes", "max_request_bytes"}:
            raise ValueError("Invalid upload limits")
        if set(timeouts) != {
            "detector_seconds",
            "layer1_seconds",
            "lease_seconds",
            "poll_seconds",
            "sqlite_seconds",
            "startup_seconds",
            "http_seconds",
            "shutdown_seconds",
        }:
            raise ValueError("Invalid timeout settings")
        if set(simulation) != {
            "approve_max",
            "reject_min",
            "approve_score",
            "hold_score",
            "reject_score",
        }:
            raise ValueError("Invalid simulated routing settings")
        for name, value in limits.items():
            _number(value, name, integer=True)
        # Keep multipart parsing in memory in this deliberately tiny fixture-only demo.
        if not limits["max_file_bytes"] < limits["max_request_bytes"] <= 65536:
            raise ValueError("Fixture request limit must exceed file limit and be at most 64 KiB")
        for name, value in timeouts.items():
            _number(value, name)
        if timeouts["lease_seconds"] <= timeouts["layer1_seconds"]:
            raise ValueError("Job lease must exceed the layer 1 budget")
        for name, value in simulation.items():
            _number(value, name)
        if not 0 < simulation["approve_max"] < simulation["reject_min"] < 1:
            raise ValueError("Invalid simulated cutoffs")
        if not (
            simulation["approve_score"]
            <= simulation["approve_max"]
            < simulation["hold_score"]
            < simulation["reject_min"]
            <= simulation["reject_score"]
            <= 1
        ):
            raise ValueError("Simulated scenarios do not cover all three decisions")
        if not all(
            isinstance(data[key], str) and data[key].startswith("mock-")
            for key in ("policy_version", "model_version")
        ):
            raise ValueError("Only explicitly mock policy/model versions are supported")
    except (KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError("Invalid framework configuration") from error

    review = load_review(environment, image_pilot=image_pilot)
    credentials = []
    for variable, actor in (
        ("AIRLOCK_AUTHOR_TOKEN", Actor("author", "author")),
        ("AIRLOCK_OPERATOR_TOKEN", Actor("operator", "operator")),
        ("AIRLOCK_SECOND_AUTHOR_TOKEN", Actor("second-author", "author")),
        ("AIRLOCK_REVIEWER_ONE_TOKEN", Actor("reviewer-one", "reviewer")),
        ("AIRLOCK_REVIEWER_TWO_TOKEN", Actor("reviewer-two", "reviewer")),
    ):
        if actor.role == "reviewer" and not review.enabled:
            continue
        secret = environment.get(variable, "")
        if not secret and variable in ("AIRLOCK_SECOND_AUTHOR_TOKEN", "AIRLOCK_REVIEWER_TWO_TOKEN"):
            continue
        if len(secret) < 32 or not secret.isascii() or any(char.isspace() for char in secret):
            raise ValueError(
                f"{variable} must be a distinct ASCII secret of at least 32 characters"
            )
        credentials.append((secret, actor))
    if len({secret for secret, _ in credentials}) != len(credentials):
        raise ValueError("Actor tokens must be distinct")

    fixtures: dict[str, bytes] = {}
    fixture_root = ROOT / "tests/fixtures/phase0_colors"
    for record in json.loads((fixture_root / "inventory.json").read_bytes()):
        name = record["fixture_path"]
        if Path(name).name != name or not name.endswith(".ppm"):
            raise ValueError("Invalid approved fixture path")
        content = (fixture_root / name).read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if digest != record["media_sha256"]:
            raise ValueError("Approved fixture bytes do not match the inventory")
        fixtures[digest] = content
    video = load_video(environment)
    if video.enabled:
        for digest, record in video.fixtures.items():
            fixtures[digest] = (
                ROOT / "tests/fixtures/phase2_video" / record["fixture_path"]
            ).read_bytes()
    if not fixtures:
        raise ValueError("No approved harmless fixtures available")
    images = load_images(environment)
    detector = load_local_detector(environment)
    if image_pilot:
        # Capacity controls admission without changing saved scan or upload identities.
        images = replace(
            images,
            enabled=True,
            limits=MappingProxyType({**images.limits, **load_image_pilot_storage(environment)}),
        )
        detector = replace(detector, enabled=True)
    if detector.enabled and (not images.enabled or video.enabled):
        raise ValueError("Local detector requires image-only experimental demo settings")
    if detector.enabled and review.eligible_reason != "LOCAL_SCORES_UNVALIDATED":
        raise ValueError("Local detector requires its experimental review policy")
    if not detector.enabled and review.eligible_reason != "MOCK_UNCERTAIN":
        raise ValueError("Experimental review requires the local detector")
    if detector.enabled and not image_pilot:
        directory = Path(environment.get("AIRLOCK_DATA_DIR", "")).absolute()
        try:
            marker = json.loads((directory.parent / "demo.json").read_bytes())
            permitted = (
                directory.name == "data"
                and directory.parent.name.startswith("airlock-browser-demo-")
                and marker.get("scope") == "ephemeral-fixtures"
                and type(marker.get("port")) is int
                and 1 <= marker["port"] <= 65535
            )
        except (OSError, ValueError, AttributeError):
            permitted = False
        if not permitted:
            raise ValueError("Local detector is restricted to the explicit temporary demo")
    exposure_mode = environment.get("AIRLOCK_EXPOSURE_DETECTOR")
    if exposure_mode is not None and (exposure_mode != "1" or not detector.enabled):
        raise ValueError("Exposure detector requires the explicit temporary demo")
    exposure = load_exposure_settings() if exposure_mode or image_pilot else None
    reference = environment.get("AIRLOCK_BREASTFEEDING_REFERENCE_SHA256")
    if reference is not None and (
        exposure is None
        or len(reference) != 64
        or any(character not in "0123456789abcdef" for character in reference)
    ):
        raise ValueError("Breastfeeding reference requires the temporary exposure demo")
    pilot_identity = b""
    if image_pilot:
        pilot_identity = json.dumps(
            {
                "policy": IMAGE_PILOT_POLICY_VERSION,
                "review_policy": review.policy_sha256,
                "review_limits": dict(review.limits),
                "review_people": dict(review.people),
            },
            sort_keys=True,
        ).encode()
    base_hash = hashlib.sha256(
        raw
        + (video.config_sha256.encode() if video.enabled else b"")
        + (images.config_sha256.encode() if images.enabled else b"")
        + (detector.config_sha256.encode() if detector.enabled else b"")
        + ((exposure.config_sha256 + EXPOSURE_POLICY_VERSION).encode() if exposure else b"")
        + pilot_identity
        + (f"breastfeeding-reference:{reference}".encode() if reference else b"")
    ).hexdigest()
    auto_hash = None
    profiles = {}
    if image_pilot:
        for filename in (
            "image_pilot_triage.yaml",
            "image_pilot_triage_v2.yaml",
            "image_pilot_triage_v3.yaml",
        ):
            prior_hash, prior_routing = _image_pilot_triage_profile(
                base_hash, ROOT / "configs" / filename
            )
            profiles[prior_hash] = prior_routing
        auto_hash, routing = _image_pilot_triage_profile(
            base_hash, ROOT / "configs/image_pilot_triage_v4.yaml"
        )
        profiles[auto_hash] = routing

    settings = Settings(
        data_dir=Path(environment.get("AIRLOCK_DATA_DIR") or ROOT / "storage/local").absolute(),
        config_sha256=base_hash,
        policy_version=IMAGE_PILOT_POLICY_VERSION
        if image_pilot
        else EXPOSURE_POLICY_VERSION
        if exposure
        else ("local-score-hold-v1" if detector.enabled else data["policy_version"]),
        model_version="local-nudenet-320n-" + exposure.model_sha256[:12]
        if exposure
        else (
            "local-falconsai-onnx-" + detector.model_sha256[:12]
            if detector.enabled
            else data["model_version"]
        ),
        max_file_bytes=limits["max_file_bytes"],
        max_request_bytes=limits["max_request_bytes"],
        **{name: float(value) for name, value in timeouts.items()},
        simulation=MappingProxyType(simulation),
        approved_fixtures=MappingProxyType(fixtures),
        credentials=tuple(credentials),
        review=review,
        video=video,
        images=images,
        detector=detector,
        exposure=exposure,
        breastfeeding_reference_sha256=reference,
        image_pilot=image_pilot,
        image_pilot_review_sha256=base_hash if image_pilot else None,
        image_pilot_auto_profiles=MappingProxyType(profiles),
        revocations_file=Path(environment["AIRLOCK_REVOCATIONS_FILE"]).absolute()
        if environment.get("AIRLOCK_REVOCATIONS_FILE")
        else None,
    )
    return settings.image_pilot_profile(auto_hash) if image_pilot_auto and auto_hash else settings


def load_exposure_settings() -> ExposureSettings:
    from airlock.detectors import load_detector_config, validate_config

    raw = (ROOT / "configs/exposure_detector.yaml").read_bytes()
    declared = yaml.load(raw, Loader=StrictLoader)
    fields = {
        "package_version",
        "opencv_version",
        "model_path",
        "model_sha256",
        "model_bytes",
        "inference_resolution",
        "license_reviewed_on",
    }
    if (
        not isinstance(declared, dict)
        or set(declared) != fields
        or declared["model_path"] != "storage/models/nudenet/320n.onnx"
        or declared["inference_resolution"] != 320
        or not isinstance(declared["opencv_version"], str)
    ):
        raise ValueError("Invalid exposure detector configuration")
    config = load_detector_config()
    if config["openai"]["enabled"]:
        raise ValueError("Exposure mode requires local inference")
    model_path = ROOT / declared["model_path"]
    config["nudenet"] = {
        "enabled": True,
        **{key: declared[key] for key in fields - {"opencv_version", "model_path"}},
        "model_path": str(model_path),
    }
    packed = json.dumps(validate_config(config), sort_keys=True, separators=(",", ":"))
    return ExposureSettings(
        config_sha256=hashlib.sha256(raw + b"\0" + packed.encode()).hexdigest(),
        adapter_config_json=packed,
        **{**declared, "model_path": model_path},
    )


def load_local_detector(environment: Mapping[str, str]) -> LocalDetectorSettings:
    path = Path(environment.get("AIRLOCK_DETECTOR_CONFIG") or ROOT / "configs/local_detector.yaml")
    raw = path.read_bytes()
    try:
        d = yaml.load(raw, Loader=StrictLoader)
        expected = {
            "enabled",
            "routing",
            "approve_threshold",
            "reject_threshold",
            "model_path",
            "model_sha256",
            "model_bytes",
            "repository",
            "revision",
            "processor_sha256",
            "runtime_version",
            "numpy_version",
            "limits",
        }
        if not isinstance(d, dict) or set(d) != expected or type(d["enabled"]) is not bool:
            raise ValueError("Invalid local detector configuration")
        if (
            d["routing"] != "hold_all"
            or d["approve_threshold"] is not None
            or d["reject_threshold"] is not None
        ):
            raise ValueError("Automatic detector verdicts are disabled until validation")
        pins = {
            "model_sha256": "d9afb1e057104e6cc8616d174f0f6a8b8b0389c839eea7d5efa4bdf1a77efd27",
            "model_bytes": 87333629,
            "repository": "onnx-community/nsfw_image_detection-ONNX",
            "revision": "1ceb3c7fe1e9f3f2507e6df577437f23a9149fd5",
            "processor_sha256": "ae9bb157b9629887cc74913a4e7c12c9308f374f0930e8072320e8f2e1583c5e",
            "runtime_version": "1.32.0",
            "numpy_version": "2.5.5",
        }
        if any(d[k] != v for k, v in pins.items()):
            raise ValueError("Local detector identity differs from reviewed configuration")
        bounds = {
            "inference_seconds": 15,
            "lease_seconds": 30,
            "threads": 2,
            "max_output_bytes": 16384,
            "max_input_bytes": 4194304,
            "max_input_pixels": 1048576,
        }
        if not isinstance(d["limits"], dict) or set(d["limits"]) != set(bounds):
            raise ValueError("Invalid detector limits")
        for key, value in d["limits"].items():
            if type(value) is not int or not 1 <= value <= bounds[key]:
                raise ValueError("Detector limit outside reviewed bounds")
        if d["limits"]["lease_seconds"] <= d["limits"]["inference_seconds"]:
            raise ValueError("Detector lease must exceed inference deadline")
        model = ROOT / d["model_path"]
        if not model.resolve().is_relative_to((ROOT / "storage/models").resolve()):
            raise ValueError("Detector model must remain in its dedicated cache")
        return LocalDetectorSettings(
            d["enabled"],
            hashlib.sha256(raw).hexdigest(),
            model,
            d["model_sha256"],
            d["model_bytes"],
            d["revision"],
            d["processor_sha256"],
            d["runtime_version"],
            d["numpy_version"],
            MappingProxyType(d["limits"]),
        )
    except (KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError("Invalid local detector configuration") from error


def load_images(environment: Mapping[str, str]) -> ImageSettings:
    raw = Path(environment.get("AIRLOCK_IMAGE_CONFIG") or ROOT / "configs/images.yaml").read_bytes()
    try:
        data = yaml.load(raw, Loader=StrictLoader)
        ceilings = {
            "max_upload_bytes": 8388608,
            "max_request_bytes": 8388608,
            "max_dimension": 8192,
            "max_pixels": 16777216,
            "normalized_edge": 1024,
            "max_normalized_bytes": 4194304,
            "decode_seconds": 5,
            "body_receive_seconds": 15,
            "max_text_bytes": 1048576,
            "max_session_images": 32,
            "max_session_bytes": 67108864,
        }
        if (
            not isinstance(data, dict)
            or set(data) != {"enabled", "limits"}
            or type(data["enabled"]) is not bool
            or set(data["limits"]) != set(ceilings)
        ):
            raise ValueError("Invalid image configuration")
        for name, value in data["limits"].items():
            if type(value) is not int or not 1 <= value <= ceilings[name]:
                raise ValueError("Image limit outside reviewed bounds")
        limits = data["limits"]
        if limits["max_request_bytes"] < limits["max_upload_bytes"]:
            raise ValueError("Image request limit is smaller than upload limit")
        return ImageSettings(
            data["enabled"], hashlib.sha256(raw).hexdigest(), MappingProxyType(limits)
        )
    except (KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError("Invalid image configuration") from error


def load_image_pilot_storage(environment: Mapping[str, str]) -> dict[str, int]:
    path = Path(
        environment.get("AIRLOCK_IMAGE_PILOT_STORAGE_CONFIG")
        or ROOT / "configs/image_pilot_storage.yaml"
    )
    try:
        limits = yaml.load(path.read_bytes(), Loader=StrictLoader)
    except yaml.YAMLError as error:
        raise ValueError("Invalid image pilot storage configuration") from error
    if (
        not isinstance(limits, dict)
        or limits.keys() != {"max_session_images", "max_session_bytes"}
        or any(type(value) is not int or not 0 < value < 2**63 for value in limits.values())
    ):
        raise ValueError("Invalid image pilot storage configuration")
    return limits


def load_review(environment: Mapping[str, str], *, image_pilot: bool = False) -> ReviewSettings:
    path = Path(environment.get("AIRLOCK_REVIEW_CONFIG") or ROOT / "configs/review.yaml")
    try:
        data = yaml.load(path.read_bytes(), Loader=StrictLoader)
        if not isinstance(data, dict) or set(data) != {
            "enabled",
            "policy_path",
            "policy_sha256",
            "limits",
            "people",
        }:
            raise ValueError("Invalid review configuration")
        if not isinstance(data["enabled"], bool):
            raise ValueError("Review enabled must be boolean")
        if image_pilot:
            data.update(
                enabled=True,
                policy_path="configs/local_review_policy.yaml",
                policy_sha256="0d613b55d86eff7525032d9a20b176043ecebe664fd49d000c02452d1808ffe7",
            )
        ceilings = {
            "max_request_bytes": 8192,
            "body_receive_seconds": 5,
            "max_note_utf8_bytes": 1024,
            "queue_default_page": 20,
            "queue_max_page": 50,
            "max_active_claims_per_reviewer": 1,
            "claim_seconds": 300,
            "capability_random_bytes": 32,
            "max_idempotency_key_characters": 128,
            "preview_max_edge": 256,
            "max_decoded_pixels": 65536,
            "preview_blur_radius": 8,
            "max_rendition_bytes": 65536,
            "rendition_seconds": 5,
            "concurrent_renders": 1,
        }
        limits = data["limits"]
        if not isinstance(limits, dict) or set(limits) != set(ceilings):
            raise ValueError("Invalid review limits")
        for key, value in limits.items():
            _number(value, key, integer=True)
            if value > ceilings[key] or (key == "capability_random_bytes" and value != 32):
                raise ValueError("Review limit exceeds selected design")
        if limits["queue_default_page"] > limits["queue_max_page"]:
            raise ValueError("Default review page exceeds maximum")
        people = data["people"]
        if (
            not isinstance(people, dict)
            or set(people)
            != {"author", "second-author", "operator", "reviewer-one", "reviewer-two"}
            or any(
                not isinstance(v, str) or not v.isascii() or not 1 <= len(v) <= 128
                for v in people.values()
            )
        ):
            raise ValueError("Invalid synthetic person mapping")
        policy_path = ROOT / data["policy_path"]
        raw = policy_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != data["policy_sha256"]:
            raise ValueError("Review policy does not match declared hash")
        policy = yaml.load(raw, Loader=StrictLoader)
        expected = {
            "mode": "framework_mock",
            "eligible_reason": "MOCK_UNCERTAIN",
            "allowed_verdicts": ["APPROVE", "REJECT"],
            "allow_failure_override": False,
            "allow_escalation_review": False,
        }
        local = policy.get("mode") == "experimental_local" if isinstance(policy, dict) else False
        if local:
            expected.update(mode="experimental_local", eligible_reason="LOCAL_SCORES_UNVALIDATED")
        if (
            not isinstance(policy, dict)
            or set(policy) != set(expected) | {"policy_version"}
            or any(
                policy[k] != v or (isinstance(v, bool) and type(policy[k]) is not bool)
                for k, v in expected.items()
            )
            or not isinstance(policy["policy_version"], str)
            or not policy["policy_version"].startswith("local-review-" if local else "mock-review-")
        ):
            raise ValueError("Only uncertainty mock review is supported")
        return ReviewSettings(
            data["enabled"],
            policy_path,
            data["policy_sha256"],
            policy["policy_version"],
            MappingProxyType(limits),
            MappingProxyType(people),
            expected["eligible_reason"],
        )
    except (KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError("Invalid review configuration") from error


def load_video(environment: Mapping[str, str]) -> VideoSettings:
    import shutil

    raw = Path(environment.get("AIRLOCK_VIDEO_CONFIG") or ROOT / "configs/video.yaml").read_bytes()
    try:
        data = yaml.load(raw, Loader=StrictLoader)
        if (
            not isinstance(data, dict)
            or set(data) != {"enabled", "tools", "limits"}
            or type(data["enabled"]) is not bool
        ):
            raise ValueError("Invalid video configuration")
        limits = data["limits"]
        ceilings = {
            "max_file_bytes": 49152,
            "max_request_bytes": 65536,
            "max_duration_seconds": 180,
            "normal_path_seconds": 60,
            "normal_fps": 1.0,
            "extended_fps": 0.5,
            "max_frames": 200,
            "source_max_frames": 360,
            "source_edge": 32,
            "proxy_edge": 16,
            "tool_seconds": 10,
            "layer1_seconds": 30,
            "lease_seconds": 45,
            "top_k": 3,
            "feature_cutoff": 0.5,
        }
        if not isinstance(limits, dict) or set(limits) != set(ceilings):
            raise ValueError("Invalid video limits")
        for key, value in limits.items():
            _number(value, key, integer=key not in ("normal_fps", "extended_fps", "feature_cutoff"))
            if value > ceilings[key]:
                raise ValueError("Video limit exceeds reviewed design")
        if (
            limits["lease_seconds"] <= limits["layer1_seconds"]
            or limits["normal_path_seconds"] > limits["max_duration_seconds"]
            or limits["max_frames"] < 2
        ):
            raise ValueError("Invalid video budget")
        if not isinstance(data["tools"], dict) or set(data["tools"]) != {"ffmpeg", "ffprobe"}:
            raise ValueError("Invalid video tools")
        for value in data["tools"].values():
            if (
                not isinstance(value, dict)
                or set(value) != {"command", "sha256"}
                or not isinstance(value["command"], str)
                or not isinstance(value["sha256"], str)
                or len(value["sha256"]) != 64
                or any(c not in "0123456789abcdef" for c in value["sha256"])
            ):
                raise ValueError("Invalid pinned video tool identity")
        tools = {}
        if data["enabled"]:
            for name, value in data["tools"].items():
                path = shutil.which(value["command"])
                if (
                    not path
                    or hashlib.sha256(Path(path).read_bytes()).hexdigest() != value["sha256"]
                ):
                    raise ValueError("Video tool unavailable or differs from reviewed hash")
                tools[name] = path
        fixtures = {}
        if data["enabled"]:
            for row in json.loads(
                (ROOT / "tests/fixtures/phase2_video/inventory.json").read_bytes()
            ):
                name = row["fixture_path"]
                if Path(name).name != name or not name.endswith(".mkv"):
                    raise ValueError("Invalid video fixture path")
                content = (ROOT / "tests/fixtures/phase2_video" / name).read_bytes()
                if (
                    hashlib.sha256(content).hexdigest() != row["media_sha256"]
                    or len(content) > limits["max_file_bytes"]
                ):
                    raise ValueError("Video fixture identity/size differs")
                fixtures[row["media_sha256"]] = row
        return VideoSettings(
            data["enabled"],
            hashlib.sha256(raw).hexdigest(),
            MappingProxyType(limits),
            MappingProxyType(tools),
            MappingProxyType(fixtures),
        )
    except (KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError("Invalid video configuration") from error
