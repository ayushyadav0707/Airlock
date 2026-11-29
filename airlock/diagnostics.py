"""Offline warning diagnostics and hash-admitted harmless color transforms.

B0/S are explicitly non-operational controls. Source identity never becomes an
operating stack feature here. The transform helper cannot consume arbitrary
images: both prior hash admission and a decoded uniform-color check are required.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import warnings
from typing import Iterable, Mapping

from PIL import Image, ImageDraw, ImageFilter, ImageOps

DEVELOPMENT_SPLITS = frozenset({"train", "validation", "calibration"})
GROUP_FIELDS = ("origin_group", "near_duplicate_group", "video_id", "media_sha256")


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", value):
        raise ValueError("INVALID_DIAGNOSTIC_IDENTIFIER")
    if value in {"unknown", "none", "null", "tbd"}:
        raise ValueError("INVALID_DIAGNOSTIC_IDENTIFIER")
    return value


def _digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _sha(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _rows(
    rows: list[dict], held_out_sources: Iterable[str], max_items: int, *, oof: bool
) -> list[dict]:
    if (
        type(max_items) is not int
        or max_items < 1
        or not isinstance(rows, list)
        or not 0 < len(rows) <= max_items
    ):
        raise ValueError("INVALID_DIAGNOSTIC_ROWS")
    held_out = {_identifier(value) for value in held_out_sources}
    output, ids, groups = [], set(), {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("INVALID_DIAGNOSTIC_ROW")
        item, source = _identifier(row.get("item_id")), _identifier(row.get("source_id"))
        if (
            item in ids
            or source in held_out
            or not isinstance(row.get("split"), str)
            or row.get("split") not in (DEVELOPMENT_SPLITS if oof else {"train"})
            or not isinstance(row.get("label"), str)
            or row.get("label") not in {"ALLOW", "VIOLATION"}
            or row.get("touched_for_selection", False) is not False
            or row.get("held_out_source", False) is not False
        ):
            raise ValueError("INELIGIBLE_DIAGNOSTIC_ROW")
        ids.add(item)
        record = {
            "item_id": item,
            "source_id": source,
            "label": row["label"],
            "split": row["split"],
        }
        if oof:
            fold = row.get("fold_id")
            if type(fold) is not int or fold < 0:
                raise ValueError("EXPLICIT_DIAGNOSTIC_FOLDS_REQUIRED")
            record["fold_id"] = fold
            for field in GROUP_FIELDS:
                group = row.get(field)
                if group is not None:
                    if field == "media_sha256":
                        if not _digest(group):
                            raise ValueError("INVALID_DIAGNOSTIC_MEDIA_IDENTITY")
                    else:
                        group = _identifier(group)
                    key = (field, group)
                    if key in groups and groups[key] != fold:
                        raise ValueError("DEPENDENCE_GROUP_CROSSES_DIAGNOSTIC_FOLDS")
                    groups[key] = fold
                record[field] = group
            if all(record[field] is None for field in GROUP_FIELDS):
                raise ValueError("DIAGNOSTIC_DEPENDENCE_IDENTITY_REQUIRED")
        output.append(record)
    if oof and len({row["fold_id"] for row in output}) < 2:
        raise ValueError("AT_LEAST_TWO_DIAGNOSTIC_FOLDS_REQUIRED")
    return sorted(output, key=lambda row: row["item_id"])


def _artifact(rows: list[dict], kind: str) -> dict:
    sources = {}
    for row in rows:
        counts = sources.setdefault(row["source_id"], {"allow_count": 0, "violation_count": 0})
        counts["violation_count" if row["label"] == "VIOLATION" else "allow_count"] += 1
    for counts in sources.values():
        counts["score"] = counts["violation_count"] / (
            counts["violation_count"] + counts["allow_count"]
        )
    value = {
        "schema_version": 1,
        "kind": "source_only_diagnostic",
        "operational": False,
        "fit_scope": kind,
        "training_count": len(rows),
        "training_item_ids": [row["item_id"] for row in rows],
        "training_sha256": _sha(rows),
        "global_prior": sum(row["label"] == "VIOLATION" for row in rows) / len(rows),
        "sources": sources,
    }
    return {**value, "artifact_sha256": _sha(value)}


def fit_source_only(
    rows: list[dict], *, max_items: int, held_out_sources: Iterable[str] = ()
) -> dict:
    """Fit source-specific empirical priors using train labels only.

    This records no evidence result. Admission/label provenance remains the
    caller's responsibility; none is inferred from valid metadata shape.
    """
    return _artifact(_rows(rows, held_out_sources, max_items, oof=False), "train_only")


def validate_source_artifact(artifact: object) -> dict:
    expected = {
        "schema_version",
        "kind",
        "operational",
        "fit_scope",
        "training_count",
        "training_item_ids",
        "training_sha256",
        "global_prior",
        "sources",
        "artifact_sha256",
    }
    if (
        not isinstance(artifact, dict)
        or set(artifact) != expected
        or type(artifact["schema_version"]) is not int
        or artifact["schema_version"] != 1
        or artifact["kind"] != "source_only_diagnostic"
        or artifact["operational"] is not False
        or not isinstance(artifact["fit_scope"], str)
        or artifact["fit_scope"] not in {"train_only", "oof_development_training"}
        or type(artifact["training_count"]) is not int
        or artifact["training_count"] < 1
        or not isinstance(artifact["training_item_ids"], list)
        or len(artifact["training_item_ids"]) != artifact["training_count"]
        or not all(isinstance(item, str) for item in artifact["training_item_ids"])
        or len(set(artifact["training_item_ids"])) != artifact["training_count"]
        or not _digest(artifact["training_sha256"])
        or not _digest(artifact["artifact_sha256"])
        or not isinstance(artifact["sources"], dict)
        or not artifact["sources"]
    ):
        raise ValueError("INVALID_SOURCE_DIAGNOSTIC_ARTIFACT")
    for item in artifact["training_item_ids"]:
        _identifier(item)
    totals, violations = 0, 0
    for source, counts in artifact["sources"].items():
        _identifier(source)
        if not isinstance(counts, dict) or set(counts) != {
            "allow_count",
            "violation_count",
            "score",
        }:
            raise ValueError("INVALID_SOURCE_DIAGNOSTIC_COUNTS")
        if any(
            type(counts[key]) is not int or counts[key] < 0
            for key in ("allow_count", "violation_count")
        ):
            raise ValueError("INVALID_SOURCE_DIAGNOSTIC_COUNTS")
        total = counts["allow_count"] + counts["violation_count"]
        if (
            total < 1
            or type(counts["score"]) not in (int, float)
            or counts["score"] != counts["violation_count"] / total
        ):
            raise ValueError("INVALID_SOURCE_DIAGNOSTIC_PRIOR")
        totals += total
        violations += counts["violation_count"]
    if (
        totals != artifact["training_count"]
        or type(artifact["global_prior"]) not in (int, float)
        or artifact["global_prior"] != violations / totals
        or _sha({key: value for key, value in artifact.items() if key != "artifact_sha256"})
        != artifact["artifact_sha256"]
    ):
        raise ValueError("SOURCE_DIAGNOSTIC_HASH_OR_COUNTS_MISMATCH")
    return artifact


def predict_source_only(artifact: dict, source_ids: list[str]) -> list[dict]:
    """Apply the fixed warning diagnostic after external sample-access guards.

    Majority-class classification (ties VIOLATION) is a diagnostic convention,
    not a validation-selected operational threshold or serving decision.
    """
    artifact = validate_source_artifact(artifact)
    if not isinstance(source_ids, list):
        raise ValueError("SOURCE_IDENTIFIERS_REQUIRED")
    output = []
    for source in source_ids:
        source = _identifier(source)
        score = artifact["sources"].get(source, {"score": artifact["global_prior"]})["score"]
        output.append(
            {
                "system_id": "S",
                "diagnostic_only": True,
                "score": score,
                "verdict": "REJECT" if score >= 0.5 else "APPROVE",
                "source_seen_in_training": source in artifact["sources"],
            }
        )
    return output


def source_oof_predictions(
    rows: list[dict], *, max_items: int, held_out_sources: Iterable[str] = ()
) -> list[dict]:
    """Fit each explicit development fold against the other folds only."""
    records = _rows(rows, held_out_sources, max_items, oof=True)
    predictions = {}
    for fold in sorted({row["fold_id"] for row in records}):
        training = [row for row in records if row["fold_id"] != fold]
        validation = [row for row in records if row["fold_id"] == fold]
        artifact = _artifact(training, "oof_development_training")
        for row, predicted in zip(
            validation, predict_source_only(artifact, [row["source_id"] for row in validation])
        ):
            predictions[row["item_id"]] = {
                "item_id": row["item_id"],
                "fold_id": fold,
                "training_sha256": artifact["training_sha256"],
                **predicted,
            }
    return [predictions[row["item_id"]] for row in records]


def always_approve(item_ids: list[str]) -> list[dict]:
    """B0 warning control: no content evidence and no operational eligibility."""
    if not isinstance(item_ids, list):
        raise ValueError("ITEM_IDENTIFIERS_REQUIRED")
    identities = [_identifier(item) for item in item_ids]
    if len(set(identities)) != len(identities):
        raise ValueError("DUPLICATE_DIAGNOSTIC_ITEM")
    return [
        {
            "item_id": item,
            "system_id": "B0",
            "diagnostic_only": True,
            "score": 0.0,
            "verdict": "APPROVE",
        }
        for item in identities
    ]


def _box(value: object, width: int, height: int) -> tuple[int, int, int, int]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 4
        or any(type(v) is not int for v in value)
    ):
        raise ValueError("INVALID_TRANSFORM_BOX")
    left, top, right, bottom = value
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError("INVALID_TRANSFORM_BOX")
    return left, top, right, bottom


def safe_evasion_transform(
    image_bytes: bytes,
    transform: str,
    *,
    admitted_sha256: Iterable[str],
    limits: Mapping[str, int],
    parameters: dict,
) -> tuple[bytes, dict]:
    """Transform only hash-admitted uniform-color fixtures; report no accuracy.

    Caller-provided limits must contain max_input_bytes, max_output_bytes,
    max_edge and max_pixels. Output carries no original image metadata.
    """
    fields = {"max_input_bytes", "max_output_bytes", "max_edge", "max_pixels"}
    if (
        not isinstance(limits, Mapping)
        or set(limits) != fields
        or any(type(v) is not int or v <= 0 for v in limits.values())
    ):
        raise ValueError("INVALID_TRANSFORM_LIMITS")
    admitted = set(admitted_sha256)
    if not admitted or not all(_digest(value) for value in admitted):
        raise ValueError("EXPLICIT_FIXTURE_ADMISSION_REQUIRED")
    if not isinstance(image_bytes, bytes) or not 0 < len(image_bytes) <= limits["max_input_bytes"]:
        raise ValueError("TRANSFORM_INPUT_BOUND")
    original_digest = hashlib.sha256(image_bytes).hexdigest()
    if original_digest not in admitted:
        raise ValueError("UNADMITTED_TRANSFORM_INPUT")
    if not isinstance(parameters, dict):
        raise ValueError("EXPLICIT_TRANSFORM_PARAMETERS_REQUIRED")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(image_bytes), formats=["PNG", "JPEG"]) as check:
            if (
                max(check.size) > limits["max_edge"]
                or check.width * check.height > limits["max_pixels"]
                or getattr(check, "n_frames", 1) != 1
            ):
                raise ValueError("TRANSFORM_DIMENSION_OR_ANIMATION_BOUND")
            check.verify()
        with Image.open(io.BytesIO(image_bytes), formats=["PNG", "JPEG"]) as source:
            source.load()
            rgb = source.convert("RGB")
            if any(low != high for low, high in rgb.getextrema()):
                raise ValueError("UNIFORM_COLOR_FIXTURES_ONLY")
            image = Image.new("RGB", rgb.size)
            image.paste(rgb)
    width, height = image.size
    output_format = "PNG"
    if transform == "blur" and set(parameters) == {"radius"}:
        radius = parameters["radius"]
        if (
            type(radius) not in (int, float)
            or not math.isfinite(radius)
            or not 0 <= radius <= min(limits["max_edge"], 100)
        ):
            raise ValueError("INVALID_BLUR_RADIUS")
        image = image.filter(ImageFilter.GaussianBlur(radius))
    elif transform == "crop" and set(parameters) == {"box"}:
        image = image.crop(_box(parameters["box"], width, height))
    elif transform == "flip" and not parameters:
        image = ImageOps.mirror(image)
    elif transform == "overlay" and set(parameters) == {"box", "color", "opacity"}:
        box = _box(parameters["box"], width, height)
        color, opacity = parameters["color"], parameters["opacity"]
        if (
            not isinstance(color, (list, tuple))
            or len(color) != 3
            or any(type(v) is not int or not 0 <= v <= 255 for v in color)
            or type(opacity) not in (int, float)
            or not math.isfinite(opacity)
            or not 0 <= opacity <= 1
        ):
            raise ValueError("INVALID_OVERLAY")
        overlay = image.copy()
        ImageDraw.Draw(overlay).rectangle(
            (box[0], box[1], box[2] - 1, box[3] - 1), fill=tuple(color)
        )
        image = Image.blend(image, overlay, opacity)
    elif transform == "compression" and set(parameters) == {"quality"}:
        if type(parameters["quality"]) is not int or not 1 <= parameters["quality"] <= 95:
            raise ValueError("INVALID_COMPRESSION_QUALITY")
        output_format = "JPEG"
    else:
        raise ValueError("UNSUPPORTED_TRANSFORM_OR_PARAMETERS")
    output = io.BytesIO()
    if output_format == "JPEG":
        image.save(
            output, format="JPEG", quality=parameters["quality"], optimize=False, progressive=False
        )
    else:
        image.save(output, format="PNG")
    transformed = output.getvalue()
    if len(transformed) > limits["max_output_bytes"]:
        raise ValueError("TRANSFORM_OUTPUT_BOUND")
    return transformed, {
        "transform": transform,
        "parameters": json.loads(json.dumps(parameters, allow_nan=False)),
        "source_sha256": original_digest,
        "output_sha256": hashlib.sha256(transformed).hexdigest(),
        "output_format": output_format,
        "output_dimensions": list(image.size),
        "diagnostic_only": True,
        "accuracy_measurement": "NOT_PERFORMED",
    }
