"""Validate frozen declarations for score inputs, without acquiring or scoring media.

This checks canonical metadata identity and structural declarations, not whether
detectors actually computed the scores or whether permissions were truthfully
reviewed. The independent freeze/artifact guard and actual source admission are
still required. Synthetic declarations remain explicitly marked in the result.
"""

from __future__ import annotations

import copy
import hashlib
import math
import re
from datetime import date

from scripts.validation_prep import encoded

ADAPTERS = {
    "nudenet_explicit": "nudenet",
    "openai_sexual": "openai_moderation",
    "falconsai_nsfw": "falconsai_nsfw",
}
SHA = re.compile(r"[a-f0-9]{64}\Z")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}\Z")
PLACEHOLDER = re.compile(
    r"(?:^|[._+-])(?:latest|main|master|head|stable|default|unknown|tbd|todo|draft|missing)(?:$|[._+-])",
    re.I,
)
SYNTHETIC = re.compile(r"(?:^|[._+-])(?:mock|fixture|synthetic)(?:$|[._+-])", re.I)
PRIVATE_KEY = re.compile(
    r"(?:token|secret|password|credential|api.?key|private.?key|endpoint|url|uri|path)", re.I
)


def provenance_hash(value: dict) -> str:
    """References use the repository's canonical encoded JSON bytes."""
    return hashlib.sha256(encoded(value)).hexdigest()


def _token(value, name: str) -> str:
    if (
        not isinstance(value, str)
        or not TOKEN.fullmatch(value)
        or PLACEHOLDER.search(value)
        or value.lower().startswith(("sk-", "ghp_", "github_pat_", "bearer-"))
        or value.startswith("AKIA")
    ):
        raise ValueError("Invalid bounded provenance token: " + name)
    return value


def _sha(value) -> str:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise ValueError("Invalid provenance artifact digest")
    return value


def _artifact(pointer, artifacts: dict) -> dict:
    digest = _sha(pointer)
    if digest not in artifacts or not isinstance(artifacts[digest], dict):
        raise ValueError("Frozen provenance artifact is unbound")
    value = artifacts[digest]
    try:
        raw = encoded(value)
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise ValueError("Invalid provenance artifact encoding") from None
    if len(raw) > 16384 or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Frozen provenance artifact identity mismatch")
    return value


def _parameters(value, depth=0) -> None:
    if depth > 4:
        raise ValueError("Provenance parameter nesting exceeds bound")
    if value is None or type(value) is bool:
        return
    if type(value) in (int, float):
        try:
            valid = math.isfinite(value) and abs(value) <= 1e12
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError("Invalid finite provenance parameter")
        return
    if isinstance(value, str):
        _token(value, "parameter")
        return
    if isinstance(value, list):
        if len(value) > 64:
            raise ValueError("Provenance parameter list exceeds bound")
        for item in value:
            _parameters(item, depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > 64:
            raise ValueError("Provenance parameter mapping exceeds bound")
        for key, item in value.items():
            _token(key, "parameter name")
            if PRIVATE_KEY.search(key):
                raise ValueError("Paths, URLs and credential fields are forbidden in provenance")
            _parameters(item, depth + 1)
        return
    raise ValueError("Unsupported provenance parameter type")


def _descriptor(value: dict, *, synthetic: bool) -> None:
    if (
        set(value)
        not in (
            {"schema_version", "operation", "version"},
            {"schema_version", "operation", "version", "parameters"},
        )
        or type(value.get("schema_version")) is not int
        or value["schema_version"] != 1
    ):
        raise ValueError("Invalid preprocessing, sampling or detector config descriptor")
    operation, version = (
        _token(value["operation"], "operation"),
        _token(value["version"], "descriptor version"),
    )
    if not synthetic and (SYNTHETIC.search(operation) or SYNTHETIC.search(version)):
        raise ValueError("Synthetic descriptor cannot represent admitted detector scores")
    if "parameters" in value:
        if not isinstance(value["parameters"], dict):
            raise ValueError("Descriptor parameters must be a mapping")
        _parameters(value["parameters"])


def _permission(value: dict, *, synthetic: bool, hosted: bool) -> None:
    required = {
        "schema_version",
        "use_status",
        "scope",
        "license_reviewed",
        "content_use_reviewed",
        "provider_terms_reviewed",
        "reviewed_on",
    }
    if (
        set(value) != required
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or value["use_status"] != "approved"
        or value["scope"] != ("synthetic_fixture" if synthetic else "admitted_evaluation")
        or value["license_reviewed"] is not True
        or value["content_use_reviewed"] is not True
        or type(value["provider_terms_reviewed"]) is not bool
        or (hosted and value["provider_terms_reviewed"] is not True)
    ):
        raise ValueError("Complete scope-matched permission review declaration required")
    reviewed = value["reviewed_on"]
    try:
        valid = (
            isinstance(reviewed, str)
            and date.fromisoformat(reviewed).isoformat() == reviewed
            and date.fromisoformat(reviewed) <= date.today()
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Explicit dated permission review required")


def validate_feature_provenance(value: dict, *, features: list[str], artifacts: dict) -> dict:
    """Validate closed score provenance and return a private marked deep copy.

    The derived synthetic_fixture flag is output-only; it does not rewrite the
    frozen input object or authorize data collection, inference or serving.
    """
    required = {
        "schema_version",
        "data_kind",
        "policy_version",
        "preprocessing_sha256",
        "sampling_sha256",
        "detectors",
    }
    if (
        not isinstance(value, dict)
        or set(value) != required
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or not isinstance(value["data_kind"], str)
        or value["data_kind"] not in {"admitted_detector_scores", "synthetic_mock_scores"}
    ):
        raise ValueError("Invalid frozen feature provenance schema")
    if (
        not isinstance(features, list)
        or not features
        or any(not isinstance(feature, str) or feature not in ADAPTERS for feature in features)
        or len(features) != len(set(features))
        or not isinstance(artifacts, dict)
    ):
        raise ValueError("Exact configured detector feature declarations required")
    policy = _token(value["policy_version"], "policy version")
    synthetic = value["data_kind"] == "synthetic_mock_scores"
    if not synthetic and SYNTHETIC.search(policy):
        raise ValueError("Synthetic policy cannot represent admitted detector scores")
    for field in ("preprocessing_sha256", "sampling_sha256"):
        _descriptor(_artifact(value[field], artifacts), synthetic=synthetic)
    detectors = value["detectors"]
    if not isinstance(detectors, dict) or set(detectors) != set(features):
        raise ValueError("Detector provenance must exactly match configured features")
    detector_fields = {
        "adapter_id",
        "model_revision",
        "configuration_sha256",
        "permission_record_sha256",
        "weights_sha256",
    }
    for feature in features:
        record = detectors[feature]
        if (
            not isinstance(record, dict)
            or set(record) != detector_fields
            or record["adapter_id"] != ADAPTERS[feature]
        ):
            raise ValueError("Feature and adapter provenance mismatch")
        revision = _token(record["model_revision"], "model revision")
        hosted = record["adapter_id"] == "openai_moderation"
        if hosted:
            matched = re.fullmatch(r"omni-moderation-(\d{4}-\d{2}-\d{2})", revision)
            if matched is None or record["weights_sha256"] is not None:
                raise ValueError("Hosted dated model snapshot and null weights required")
            try:
                valid_snapshot = date.fromisoformat(matched[1]) <= date.today()
            except ValueError:
                valid_snapshot = False
            if not valid_snapshot:
                raise ValueError("Invalid hosted model snapshot date")
        else:
            _sha(record["weights_sha256"])
            if not synthetic and SYNTHETIC.search(revision):
                raise ValueError("Synthetic local model cannot represent admitted detector scores")
        _descriptor(_artifact(record["configuration_sha256"], artifacts), synthetic=synthetic)
        _permission(
            _artifact(record["permission_record_sha256"], artifacts),
            synthetic=synthetic,
            hosted=hosted,
        )
    result = copy.deepcopy(value)
    result["synthetic_fixture"] = synthetic
    return result
