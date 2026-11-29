"""Fit an offline eight-class scene head on Airlock's admitted development images."""

import argparse
import io
import json
import random
import re
import subprocess
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
import onnxruntime as ort
import yaml
from PIL import Image, ImageOps
from PIL import __version__ as pillow_version

from airlock.config import ROOT
from airlock.image_decode import normalize
from airlock.modeling import assert_split_isolation, dependence_clusters
from scripts import breastfeeding_siglip_classifier as siglip
from scripts.breastfeeding_onnx_diagnostic import (
    MODEL_HASH,
    MODEL_REVISION,
    TOKENIZER_HASH,
    verify_file,
)


def development_rows(manifest: dict, labels: list[str], reserved: dict) -> list[dict]:
    rows = [row for row in manifest["items"] if row["review_status"] == "development"]
    counts = Counter(row["scene_label"] for row in rows)
    if set(counts) != set(labels) or dict(counts) != {
        label: count for label, count in manifest["development_count_by_scene"].items() if count
    }:
        raise ValueError("Development labels or counts differ from the manifest")
    reserved_rows = reserved["rows"]
    reserved_ids = {row["id"] for row in reserved_rows}
    if len(reserved_rows) != 24 or len(reserved_ids) != 24:
        raise ValueError("Expected the fixed 24-image second-pass packet")
    reserved_hashes = {
        row[key] for row in reserved_rows for key in ("sha256", "source_image_sha256") if key in row
    }
    if (
        len({row["id"] for row in rows}) != len(rows)
        or len({row["file"] for row in rows}) != len(rows)
        or len({row["source_sha256"] for row in rows}) != len(rows)
    ):
        raise ValueError("Repeated development IDs, paths, or image hashes")
    for row in rows:
        if row["id"] in reserved_ids or reserved_hashes.intersection(
            (row["source_sha256"], row.get("normalized_pilot_sha256"))
        ):
            raise ValueError("A development image overlaps the reserved second-pass packet")
    return rows


def load_embeddings(
    encoder: siglip.FrozenSiglip,
    image_dir: Path,
    rows: list[dict],
    limits: dict,
    reserved: dict,
    *,
    mirror_views: bool = False,
    center_trim_divisor: int | None = None,
) -> tuple[np.ndarray, np.ndarray | None]:
    if center_trim_divisor is not None and (
        not valid_trim_divisor(center_trim_divisor) or mirror_views
    ):
        raise ValueError("Use a valid center crop or a mirror view")
    reserved_digests = {
        row[key]
        for row in reserved["rows"]
        for key in ("sha256", "source_image_sha256")
        if key in row
    }
    digests = set(reserved_digests)
    features = []
    secondary = []
    with tempfile.TemporaryDirectory(prefix="scene-encoder-", dir=ROOT / "tmp") as stage:
        directory = Path(stage)
        canonical_path = directory / "image.png"

        def embed(view: bytes, view_digest: str) -> np.ndarray:
            canonical_path.write_bytes(view)
            return encoder.embed(
                directory, {"fixture": canonical_path.name, "fixture_sha256": view_digest}
            )

        for index, row in enumerate(rows, start=1):
            source = (image_dir.parent / row["file"]).resolve(strict=True)
            if source.parent != image_dir or source.stat().st_size > limits["max_upload_bytes"]:
                raise ValueError(
                    "Development image is outside the admitted directory or size limit"
                )
            content = source.read_bytes()
            if siglip.digest(content) != row["source_sha256"]:
                raise ValueError("Development image bytes differ from the manifest")
            canonical = normalize(content, limits)
            canonical_digest = siglip.digest(canonical)
            if canonical_digest in digests:
                raise ValueError(
                    "Canonical image overlaps the reserve or another development image"
                )
            digests.add(canonical_digest)
            features.append(embed(canonical, canonical_digest))
            if mirror_views or center_trim_divisor is not None:
                with Image.open(io.BytesIO(canonical), formats=["PNG"]) as image:
                    if center_trim_divisor is not None:
                        view = center_crop_image(image, center_trim_divisor)
                    else:
                        view = ImageOps.mirror(image)
                    output = io.BytesIO()
                    view.save(output, format="PNG")
                view_bytes = output.getvalue()
                view_digest = siglip.digest(view_bytes)
                if view_digest != canonical_digest and view_digest in digests:
                    raise ValueError(
                        "Secondary image view overlaps the reserve or another development image"
                    )
                digests.add(view_digest)
                secondary.append(
                    features[-1]
                    if view_digest == canonical_digest
                    else embed(view_bytes, view_digest)
                )
            if index % 12 == 0 or index == len(rows):
                print(f"Encoded {index}/{len(rows)} development images.", flush=True)
    return np.stack(features), np.stack(secondary) if secondary else None


def valid_trim_divisor(value: object) -> bool:
    return type(value) is int and value >= 3


def center_crop_image(image: Image.Image, trim_divisor: int) -> Image.Image:
    x, y = (edge // trim_divisor for edge in image.size)
    return image.crop((x, y, image.width - x, image.height - y))


def scene_identities(rows: list[dict]) -> list[dict]:
    identities = []
    for row in rows:
        keys = [key.split(":", 1) for key in row["group_keys"]]
        groups = dict(keys)
        if (
            not groups
            or len(groups) != len(keys)
            or not groups.keys() <= {"creator", "source"}
            or not all(groups.values())
        ):
            raise ValueError("Invalid creator or source grouping keys")
        identities.append(
            {
                "item_id": row["id"],
                "origin_group": groups.get("creator"),
                "cluster_id": groups.get("source"),
                "media_sha256": row["source_sha256"],
            }
        )
    return identities


def grouped_folds(
    rows: list[dict], target: np.ndarray, class_count: int, fold_count: int, seed: int
) -> tuple[list[list[int]], int]:
    identities = scene_identities(rows)
    clusters = dependence_clusters(identities)
    random.Random(seed).shuffle(clusters)
    clusters.sort(key=len, reverse=True)
    folds: list[list[int]] = [[] for _ in range(fold_count)]
    fold_totals = np.zeros((fold_count, class_count), dtype=np.int64)
    totals = np.bincount(target, minlength=class_count)
    for cluster in clusters:
        composition = np.bincount(target[cluster], minlength=class_count)
        class_cost = ((2 * fold_totals + composition) * composition / totals**2).sum(axis=1)
        fold = min(range(fold_count), key=lambda i: (class_cost[i], len(folds[i]), i))
        folds[fold].extend(cluster)
        fold_totals[fold] += composition
    if not all(folds) or np.any(totals - fold_totals == 0):
        raise ValueError("Unable to form grouped folds with every class available for fitting")
    assert_split_isolation([[identities[i] for i in fold] for fold in folds])
    return folds, len(clusters)


def comparison_indices(
    rows: list[dict], comparison_rows: list[dict], *, match_labels: bool = True
) -> np.ndarray:
    by_id = {row["id"]: index for index, row in enumerate(rows)}
    fields = (
        ("source_sha256", "group_keys", "scene_label")
        if match_labels
        else ("source_sha256", "group_keys")
    )
    indices = []
    for item in comparison_rows:
        index = by_id.get(item["id"])
        if index is None or any(item[key] != rows[index][key] for key in fields):
            raise ValueError("Comparison items differ from the required image, grouping or label")
        indices.append(index)
    return np.asarray(indices, dtype=np.int64)


def fold_reference_positions(
    reference_rows: list[dict], scoring_rows: list[dict], comparison_items: list[dict]
) -> np.ndarray:
    """Map historical fold members to scoring rows, retaining review-only exclusions."""
    matched = comparison_indices(reference_rows, scoring_rows, match_labels=False)
    retained_ids = {row["id"] for row in scoring_rows}
    excluded = [row for row in reference_rows if row["id"] not in retained_ids]
    unclear = [
        row
        for row in comparison_items
        if row["review_status"] == "review_only" and row["scene_label"] == "unclear"
    ]
    comparison_indices(unclear, excluded, match_labels=False)
    positions = np.full(len(reference_rows), -1, dtype=np.int64)
    positions[matched] = np.arange(len(scoring_rows))
    return positions


def fitting_row_weights(
    targets: np.ndarray, class_count: int, source_groups: np.ndarray | None = None
) -> np.ndarray:
    counts = np.bincount(targets, minlength=class_count)
    if np.any(counts == 0):
        raise ValueError("Every class must have a fitting example")
    if source_groups is None:
        return 1 / (class_count * counts[targets])
    class_source, assignment, source_counts = np.unique(
        np.column_stack((targets, source_groups)), axis=0, return_inverse=True, return_counts=True
    )
    groups_per_class = np.bincount(class_source[:, 0], minlength=class_count)
    return 1 / (class_count * groups_per_class[targets] * source_counts[assignment])


def fit_head(
    features: np.ndarray,
    targets: np.ndarray,
    class_count: int,
    config: dict,
    *,
    source_groups: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    weights = np.zeros((features.shape[1], class_count), dtype=np.float64)
    bias = np.zeros(class_count, dtype=np.float64)
    row_weight = fitting_row_weights(targets, class_count, source_groups)[:, None]
    rows = np.arange(len(targets))
    rate = config["learning_rate"]
    for _ in range(config["iterations"]):
        logits = features @ weights + bias
        error = np.exp(logits - logits.max(axis=1, keepdims=True))
        error /= error.sum(axis=1, keepdims=True)
        error[rows, targets] -= 1
        error *= row_weight
        weights -= rate * (features.T @ error + config["l2"] * weights)
        bias -= rate * error.sum(axis=0)
    if not np.isfinite(weights).all() or not np.isfinite(bias).all():
        raise ValueError("Nonfinite fitted parameters")
    return weights, bias


def describe_scene(
    labels: list[str], crop_scores: np.ndarray, full_scores: np.ndarray, minimum_gap: float
) -> dict:
    if (
        len(labels) < 2
        or len(set(labels)) != len(labels)
        or crop_scores.shape != (len(labels),)
        or full_scores.shape != crop_scores.shape
        or not np.isfinite(crop_scores).all()
        or not np.isfinite(full_scores).all()
        or not np.isfinite(minimum_gap)
        or minimum_gap < 0
    ):
        raise ValueError("Invalid scene prediction inputs")
    top, second = np.argsort(-crop_scores, kind="stable")[:2]
    full_top = int(full_scores.argmax())
    first_label = labels[top]
    if full_top != top:
        alternative = labels[full_top]
        reason = "views_disagree"
    elif crop_scores[top] - crop_scores[second] <= minimum_gap:
        alternative = labels[second]
        reason = "close_labels"
    else:
        return {
            "scene": first_label,
            "needs_review": False,
            "message": f"The classifier suggests {scene_name(first_label)}.",
        }
    return {
        "scene": None,
        "needs_review": True,
        "reason": reason,
        "alternatives": [first_label, alternative],
        "message": (
            f"Scene unclear. Review for {scene_name(first_label)} or {scene_name(alternative)}."
        ),
    }


FEEDING_PAIR = ("holding_baby", "breastfeeding")
INFANT_CARE_SCENES = (*FEEDING_PAIR, "skin_to_skin")
ILLUSTRATED_SCENES = ("breastfeeding", "holding_baby", "skin_to_skin", "bottle_feeding")
ARTWORK_SCENES = (*ILLUSTRATED_SCENES, "statue_or_sculpture", "other")


def resolve_breastfeeding_artwork(
    response: dict, original: np.ndarray, center: np.ndarray, head: dict
) -> dict:
    context_gap = head.get("minimum_context_gap")
    context_only = False
    if response["needs_review"]:
        alternatives = set(response["alternatives"])
        context_only = (
            context_gap is not None
            and alternatives <= set(ILLUSTRATED_SCENES)
            and bool(alternatives & {"skin_to_skin", "bottle_feeding"})
        )
        eligible = "statue_or_sculpture" in alternatives and alternatives <= set(ARTWORK_SCENES)
    else:
        eligible = response["scene"] == "statue_or_sculpture"
    if not eligible and not context_only:
        return response
    views = np.stack((original, center))
    style = views @ np.asarray(head["style"]).T
    style_gaps = style[:, 0] - style[:, 1:].max(axis=1)
    if np.any(style_gaps < head["minimum_style_gap"]):
        material = head.get("material")
        # A frame is compatible with either a painting or a relief. Require both
        # views to favor flat artwork before consulting the painted surface cues.
        if material is None or np.any(style_gaps <= 0):
            return response
        surface = views @ np.asarray(material["style"]).T
        if np.any(surface[:, 0] - surface[:, 1:].max(axis=1) < material["minimum_painting_gap"]):
            return response
    scene = views @ np.asarray(head["scene"]).T
    if head.get("schema_version", 1) in (2, 3, 4, 5, 6):
        # Style has already ruled out a photographed sculpture. Use the remaining
        # scene scores to decide whether there is enough evidence for infant care.
        scores = scene[:, [0, 1, 2, 3, 5]]
        mean = scores.mean(axis=0)
        best, runner_up = np.argsort(-mean, kind="stable")[:2]
        if context_gap is not None and best >= len(FEEDING_PAIR):
            alternatives = np.delete(scores, best, axis=1)
            margins = scores[:, best] - alternatives.max(axis=1)
            label = (*ILLUSTRATED_SCENES, "other")[best]
            supported = np.all(margins >= context_gap)
            if context_only:
                supported = (
                    label in response["alternatives"]
                    and margins.max() >= context_gap
                    and margins.min() >= -head["maximum_view_disagreement"]
                )
            if supported:
                return {
                    "scene": label,
                    "needs_review": False,
                    "message": f"The classifier suggests {scene_name(label)} in an illustration.",
                }
        if context_only:
            return response
        if (
            best < len(FEEDING_PAIR)
            and mean[best] - mean[runner_up] >= head["minimum_mean_scene_gap"]
            and np.all(scores[:, best] - scores[:, -1] >= head["minimum_subject_gap"])
            and np.all(scores.max(axis=1) - scores[:, best] <= head["maximum_view_disagreement"])
        ):
            label = ILLUSTRATED_SCENES[best]
            return {
                "scene": label,
                "needs_review": False,
                "message": f"The classifier suggests {scene_name(label)} in an illustration.",
            }
        return {
            "scene": None,
            "needs_review": True,
            "reason": "artwork_scene_unclear",
            "message": "The image appears to be an illustration. Review the scene.",
        }
    full, mean = scene[0], scene.mean(axis=0)
    if (
        full[0] - full[1:].max() < head["minimum_full_scene_gap"]
        and mean[0] - mean[1:].max() < head["minimum_mean_scene_gap"]
    ):
        return response
    return {
        "scene": "breastfeeding",
        "needs_review": False,
        "message": "The classifier suggests breastfeeding in an illustration.",
    }


def resolve_breastfeeding_illustration(
    response: dict, original: np.ndarray, center: np.ndarray, head: dict
) -> dict:
    if not response["needs_review"]:
        return response
    alternatives = set(response["alternatives"])
    if "breastfeeding" not in alternatives or not alternatives <= set(ILLUSTRATED_SCENES):
        return response
    views = np.stack((original, center))
    style = views @ np.asarray(head["style"]).T
    scene = views @ np.asarray(head["scene"]).T
    mean = scene.mean(axis=0)
    if (
        np.any(style[:, 0] - style[:, 1] < head["minimum_style_gap"])
        or np.any(scene.argmax(axis=1) != 0)
        or mean[0] - mean[1:].max() < head["minimum_scene_gap"]
    ):
        return response
    return {
        "scene": "breastfeeding",
        "needs_review": False,
        "message": "The classifier suggests breastfeeding in an illustration.",
    }


def resolve_feeding_pair(response: dict, scores: np.ndarray, minimum_gap: float) -> dict:
    return resolve_scene_context(response, scores, minimum_gap, FEEDING_PAIR)


def resolve_scene_context(
    response: dict, scores: np.ndarray, minimum_gap: float, candidates: tuple[str, ...]
) -> dict:
    if not response["needs_review"] or not set(response["alternatives"]) <= set(candidates):
        return response
    if scores.shape != (len(candidates),) or not np.isfinite(scores).all():
        raise ValueError("Invalid scene context scores")
    best, second = np.argsort(-scores, kind="stable")[:2]
    if scores[best] - scores[second] <= minimum_gap:
        return response
    label = candidates[best]
    return {
        "scene": label,
        "needs_review": False,
        "message": f"The classifier suggests {scene_name(label)}.",
    }


def infant_care_features(original: np.ndarray, center: np.ndarray) -> np.ndarray:
    return np.concatenate((original, center), axis=-1) / np.sqrt(2)


def scene_name(label: str) -> str:
    names = {
        "skin_to_skin": "skin-to-skin contact",
        "holding_baby": "holding a baby",
        "statue_or_sculpture": "a statue or sculpture",
        "other": "a scene outside the listed categories",
    }
    return names.get(label, label.replace("_", " "))


def scene_description_vectors(
    encoder: siglip.FrozenSiglip, tokenizer_path: Path, prompts: dict, labels: list[str]
) -> np.ndarray:
    from tokenizers import Tokenizer

    if set(prompts) != set(labels) or any(
        not isinstance(group, list)
        or not group
        or any(not isinstance(text, str) or not text.strip() for text in group)
        for group in prompts.values()
    ):
        raise ValueError("Provide nonempty descriptions for every scene label")
    verify_file(tokenizer_path, TOKENIZER_HASH)
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.enable_padding(length=64, pad_id=1, pad_token="</s>")
    tokenizer.enable_truncation(max_length=64)
    descriptions = [text for label in labels for text in prompts[label]]
    ids = np.asarray([entry.ids for entry in tokenizer.encode_batch(descriptions)], dtype=np.int64)
    text = encoder.session.run(
        ["text_embeds"], {"input_ids": ids, "pixel_values": np.zeros((1, 3, 224, 224), np.float32)}
    )[0].astype(np.float64)
    if text.shape != (len(descriptions), siglip.DIMENSION) or not np.isfinite(text).all():
        raise ValueError("Invalid scene description embeddings")
    norm = np.linalg.norm(text, axis=1, keepdims=True)
    if np.any(norm == 0):
        raise ValueError("Empty scene description embedding")
    boundaries = np.cumsum([len(prompts[label]) for label in labels])[:-1]
    return np.stack([group.mean(axis=0) for group in np.split(text / norm, boundaries)])


def fit_scene_description_head(
    fit_images: np.ndarray, descriptions: np.ndarray, weight: float
) -> tuple[np.ndarray, np.ndarray]:
    similarities = fit_images @ descriptions.T
    scale = similarities.std(axis=0)
    if not np.isfinite(scale).all() or np.any(scale == 0):
        raise ValueError("Scene description comparisons must vary within the fitting data")
    multiplier = weight / scale
    weights = np.ascontiguousarray(descriptions.T * multiplier)
    return weights, -similarities.mean(axis=0) * multiplier


def fit_print_contact(
    encoder: siglip.FrozenSiglip,
    reference_path: Path,
    image_dir: Path,
    limits: dict,
    reserved: dict,
    trim_divisor: int,
    config: dict,
) -> tuple[dict, dict]:
    raw = reference_path.read_bytes()
    items = json.loads(raw)["items"]
    reserved_hashes = {
        row[key]
        for row in reserved["rows"]
        for key in ("sha256", "source_image_sha256")
        if key in row
    }
    if (
        set(item["scene_label"] for item in items) != set(FEEDING_PAIR)
        or any(not re.fullmatch(r"[a-zA-Z0-9.-]+", item["id"]) for item in items)
        or len({item["id"] for item in items}) != len(items)
        or len({item["source_sha256"] for item in items}) != len(items)
        or any(item["source_sha256"] in reserved_hashes for item in items)
    ):
        raise ValueError("Invalid or overlapping artwork print references")
    image_dir = image_dir.resolve(strict=True)
    rows = [{**item, "file": f"{image_dir.name}/{item['id']}.img"} for item in items]
    original, center = load_embeddings(
        encoder, image_dir, rows, limits, reserved, center_trim_divisor=trim_divisor
    )
    if center is None:
        raise ValueError("Print references require full and center views")
    features = (original + center) / 2
    labels = np.asarray([1.0 if item["scene_label"] == "breastfeeding" else -1.0 for item in items])

    def ridge(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
        mean = x.mean(axis=0)
        centered = x - mean
        penalty = config["regularization"] * np.eye(len(x))
        weights = centered.T @ np.linalg.solve(centered @ centered.T + penalty, y)
        return weights, float(y.mean() - mean @ weights)

    weights, bias = ridge(features, labels)
    correct = 0
    for index, label in enumerate(labels):
        mask = np.arange(len(labels)) != index
        held_weights, held_bias = ridge(features[mask], labels[mask])
        correct += int(label * (features[index] @ held_weights + held_bias) > 0)
    return (
        {
            "weights": weights.tolist(),
            "bias": bias,
            "minimum_style_gap": config["minimum_style_gap"],
            "minimum_feeding_margin": config["minimum_feeding_margin"],
        },
        {
            "reference_manifest_sha256": siglip.digest(raw),
            "reference_count": len(items),
            "reference_only_leave_one_out_correct": correct,
        },
    )


def train_scene(
    manifest_path: Path,
    reserved_path: Path,
    encoder_path: Path,
    artifact: Path,
    report: Path,
    *,
    mirror_views: bool = False,
    comparison_path: Path | None = None,
    fold_reference_path: Path | None = None,
    balance_sources: bool = False,
    center_crop: bool = False,
    center_trim_divisor: int | None = None,
    scene_descriptions: bool = False,
    feeding_pair: bool = False,
    infant_care_context: bool = False,
    illustrations: bool = False,
    artwork_illustrations: bool = False,
    artwork_print_reference: Path | None = None,
    artwork_print_images: Path | None = None,
    run_date: date | None = None,
) -> None:
    if artifact.resolve() == report.resolve() or any(path.exists() for path in (artifact, report)):
        raise ValueError("Choose distinct new artifact and report paths")
    config_path = ROOT / "configs/image_scene_development.yaml"
    image_config = ROOT / "configs/images.yaml"
    config_raw = config_path.read_bytes()
    image_config_raw = image_config.read_bytes()
    config = yaml.safe_load(config_raw)
    center_view = dict(config["center_view"]) if center_crop else None
    if center_view is not None and mirror_views:
        raise ValueError("The center crop and mirrored views are separate training options")
    if center_trim_divisor is not None:
        if center_view is None or not valid_trim_divisor(center_trim_divisor):
            raise ValueError("A trim divisor of at least 3 requires a center crop")
        center_view["trim_divisor"] = center_trim_divisor
    if scene_descriptions and center_view is None:
        raise ValueError("Scene descriptions require a center-crop classifier")
    if (feeding_pair or infant_care_context or illustrations) and center_view is None:
        raise ValueError("Scene context classifiers require the center-crop classifier")
    if artwork_illustrations and not illustrations:
        raise ValueError("Artwork context requires the illustration check")
    if (artwork_print_reference is None) != (artwork_print_images is None) or (
        artwork_print_reference is not None and not artwork_illustrations
    ):
        raise ValueError("Artwork print references require an image directory and artwork context")
    limits = yaml.safe_load(image_config_raw)["limits"]
    labels = config["labels"]
    manifest_raw = manifest_path.read_bytes()
    reserved_raw = reserved_path.read_bytes()
    manifest = json.loads(manifest_raw)
    reserved = json.loads(reserved_raw)
    rows = development_rows(manifest, labels, reserved)
    label_indices = {label: index for index, label in enumerate(labels)}
    target = np.asarray([label_indices[row["scene_label"]] for row in rows])
    comparison_raw = comparison_path.read_bytes() if comparison_path else None
    comparison_sha = siglip.digest(comparison_raw) if comparison_raw is not None else None
    comparison_manifest = json.loads(comparison_raw) if comparison_raw is not None else manifest
    evaluation_rows = development_rows(comparison_manifest, labels, reserved)
    evaluated = comparison_indices(rows, evaluation_rows)
    fold_rows = evaluation_rows
    fold_positions = np.arange(len(evaluation_rows))
    fold_reference_sha = None
    if fold_reference_path is not None:
        fold_reference_raw = fold_reference_path.read_bytes()
        fold_reference_sha = siglip.digest(fold_reference_raw)
        fold_rows = development_rows(json.loads(fold_reference_raw), labels, reserved)
        fold_positions = fold_reference_positions(
            fold_rows, evaluation_rows, comparison_manifest["items"]
        )
    fold_targets = np.asarray([label_indices[row["scene_label"]] for row in fold_rows])
    evaluation_folds, _ = grouped_folds(
        fold_rows, fold_targets, len(labels), config["development_folds"], config["seed"]
    )
    fold_indices = [fold_positions[fold] for fold in evaluation_folds]
    folds = [evaluated[indices[indices >= 0]] for indices in fold_indices]
    if any(not len(fold) for fold in folds):
        raise ValueError("A reviewed exclusion would leave an empty scoring fold")
    group_count = len(dependence_clusters(scene_identities(evaluation_rows)))
    clusters = dependence_clusters(scene_identities(rows))
    linked = {index: cluster for cluster in clusters for index in cluster}
    source_groups = np.asarray([linked[i][0] for i in range(len(rows))])
    print(
        f"Validated {len(rows)} development images and {len(clusters)} source groups.", flush=True
    )
    encoder = siglip.FrozenSiglip(encoder_path)
    illustration_head = None
    artwork_head = None
    print_fit = None
    if illustrations:
        illustration_raw = (ROOT / "configs/image_scene_illustrations.yaml").read_bytes()
        illustration_config = yaml.safe_load(illustration_raw)
        tokenizer = encoder_path.parent / "tokenizer.json"
        illustration_head = {
            key: illustration_config[key] for key in ("minimum_style_gap", "minimum_scene_gap")
        }
        illustration_head["style"] = scene_description_vectors(
            encoder, tokenizer, illustration_config["style"], ["illustration", "photo"]
        ).tolist()
        illustration_head["scene"] = scene_description_vectors(
            encoder, tokenizer, illustration_config["scene"], list(ILLUSTRATED_SCENES)
        ).tolist()
    if artwork_illustrations:
        artwork_raw = (ROOT / "configs/image_scene_artwork.yaml").read_bytes()
        artwork = yaml.safe_load(artwork_raw)
        artwork_head = {
            key: artwork[key]
            for key in (
                "schema_version",
                "minimum_style_gap",
                "minimum_mean_scene_gap",
                "minimum_subject_gap",
                "maximum_view_disagreement",
            )
        }
        artwork_head["style"] = scene_description_vectors(
            encoder, tokenizer, artwork["style"], ["artwork", "photo", "sculpture"]
        ).tolist()
        artwork_head["scene"] = scene_description_vectors(
            encoder, tokenizer, artwork["scene"], list(ARTWORK_SCENES)
        ).tolist()
        if "detail" in artwork:
            artwork_head["detail"] = artwork["detail"]
        if "material" in artwork:
            material = artwork["material"]
            artwork_head["material"] = {
                "minimum_painting_gap": material["minimum_painting_gap"],
                "style": scene_description_vectors(
                    encoder, tokenizer, material["style"], ["painting", "relief", "photo"]
                ).tolist(),
            }
        if artwork_print_reference is not None and artwork_print_images is not None:
            print_config = artwork["print_contact"]
            print_head, print_fit = fit_print_contact(
                encoder,
                artwork_print_reference,
                artwork_print_images,
                limits,
                reserved,
                center_view["trim_divisor"],
                print_config,
            )
            print_head["style"] = scene_description_vectors(
                encoder,
                tokenizer,
                print_config["style"],
                ["print", "painting", "sculpture", "photo"],
            ).tolist()
            artwork_head["print_contact"] = print_head
        if "contact" in artwork:
            contact = artwork["contact"]
            descriptions = {
                f"{label}_{index}": [prompt]
                for label, prompts in contact["scene"].items()
                for index, prompt in enumerate(prompts)
            }
            vectors = scene_description_vectors(
                encoder, tokenizer, descriptions, list(descriptions)
            )
            artwork_head["contact"] = {
                key: value for key, value in contact.items() if key != "scene"
            }
            for label in contact["scene"]:
                artwork_head["contact"][label] = [
                    vector.tolist()
                    for name, vector in zip(descriptions, vectors, strict=True)
                    if name.startswith(f"{label}_")
                ]
    descriptions = None
    description_config_raw = None
    if scene_descriptions:
        description_config_raw = (ROOT / "configs/image_scene_descriptions.yaml").read_bytes()
        description_config = yaml.safe_load(description_config_raw)
        description_weight = description_config["weight"]
        if not np.isfinite(description_weight) or description_weight <= 0:
            raise ValueError("Scene description weight must be positive and finite")
        descriptions = scene_description_vectors(
            encoder, encoder_path.parent / "tokenizer.json", description_config["prompts"], labels
        )
    image_dir = manifest_path.resolve().parent / "images"
    original, secondary = load_embeddings(
        encoder,
        image_dir,
        rows,
        limits,
        reserved,
        mirror_views=mirror_views,
        center_trim_divisor=center_view["trim_divisor"] if center_view else None,
    )
    features = original
    if center_crop:
        if secondary is None:
            raise ValueError("The center crop did not produce embeddings")
        features = secondary
    mirrored = secondary if mirror_views else None
    score_features = features if mirrored is None else (features + mirrored) / 2

    def fit(indices: np.ndarray, embeddings: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        selected = embeddings[indices]
        selected_targets = target[indices]
        selected_groups = source_groups[indices] if balance_sources else None
        if mirrored is not None:
            selected = np.concatenate((selected, mirrored[indices]))
            selected_targets = np.tile(selected_targets, 2)
            if selected_groups is not None:
                selected_groups = np.tile(selected_groups, 2)
        return fit_head(
            selected,
            selected_targets,
            len(labels),
            config["optimizer"],
            source_groups=selected_groups,
        )

    predicted = np.full(len(rows), -1)
    baseline = np.full(len(rows), -1)
    crop_baseline = np.full(len(rows), -1)
    needs_review = np.zeros(len(rows), dtype=bool)
    response_correct = np.zeros(len(rows), dtype=bool)
    review_reasons: Counter[str] = Counter()
    feeding_resolution: Counter[str] = Counter()
    infant_resolution: Counter[str] = Counter()
    illustration_resolution: Counter[str] = Counter()
    artwork_resolution: Counter[str] = Counter()
    related_exclusions = []
    infant_features = infant_care_features(original, features) if infant_care_context else None

    def fit_context(
        indices: np.ndarray, embeddings: np.ndarray, candidates: tuple[str, ...]
    ) -> tuple[np.ndarray, np.ndarray]:
        classes = [label_indices[name] for name in candidates]
        selected = indices[np.isin(target[indices], classes)]
        targets = np.asarray([classes.index(label) for label in target[selected]], dtype=int)
        return fit_head(embeddings[selected], targets, len(classes), config["optimizer"])

    for held_out in folds:
        train = np.ones(len(rows), dtype=bool)
        excluded = {index for held in held_out for index in linked[held]}
        train[list(excluded)] = False
        related_exclusions.append(len(excluded) - len(held_out))
        weights, bias = fit(train, features)
        scores = score_features[held_out] @ weights + bias
        if descriptions is not None:
            crop_baseline[held_out] = scores.argmax(axis=1)
            prompt_weights, prompt_bias = fit_scene_description_head(
                original[train], descriptions, description_weight
            )
            scores += original[held_out] @ prompt_weights + prompt_bias
        predicted[held_out] = scores.argmax(axis=1)
        if center_view is not None:
            full_weights, full_bias = fit(train, original)
            full_scores = original[held_out] @ full_weights + full_bias
            baseline[held_out] = full_scores.argmax(axis=1)
            if feeding_pair:
                feeding_weights, feeding_bias = fit_context(
                    np.flatnonzero(train), original, FEEDING_PAIR
                )
                feeding_scores = original[held_out] @ feeding_weights + feeding_bias
            if infant_features is not None:
                infant_weights, infant_bias = fit_context(
                    np.flatnonzero(train), infant_features, INFANT_CARE_SCENES
                )
                infant_scores = infant_features[held_out] @ infant_weights + infant_bias
            for offset, (index, crop_score, full_score) in enumerate(
                zip(held_out, scores, full_scores, strict=True)
            ):
                response = describe_scene(
                    labels, crop_score, full_score, center_view["minimum_logit_gap"]
                )
                if feeding_pair:
                    initial = response
                    response = resolve_feeding_pair(
                        initial, feeding_scores[offset], center_view["minimum_logit_gap"]
                    )
                    if initial["needs_review"] and not response["needs_review"]:
                        disposition = (
                            "correct" if response["scene"] == labels[target[index]] else "wrong"
                        )
                        feeding_resolution[disposition] += 1
                if infant_features is not None:
                    initial = response
                    response = resolve_scene_context(
                        initial,
                        infant_scores[offset],
                        center_view["minimum_logit_gap"],
                        INFANT_CARE_SCENES,
                    )
                    if initial["needs_review"] and not response["needs_review"]:
                        disposition = (
                            "correct" if response["scene"] == labels[target[index]] else "wrong"
                        )
                        infant_resolution[disposition] += 1
                if illustration_head is not None:
                    initial = response
                    response = resolve_breastfeeding_illustration(
                        initial, original[index], features[index], illustration_head
                    )
                    if initial["needs_review"] and not response["needs_review"]:
                        disposition = (
                            "correct" if response["scene"] == labels[target[index]] else "wrong"
                        )
                        illustration_resolution[disposition] += 1
                if artwork_head is not None:
                    initial = response
                    response = resolve_breastfeeding_artwork(
                        initial, original[index], features[index], artwork_head
                    )
                    if initial["scene"] != response["scene"]:
                        disposition = (
                            "correct" if response["scene"] == labels[target[index]] else "wrong"
                        )
                        artwork_resolution[disposition] += 1
                if response["needs_review"]:
                    needs_review[index] = True
                    review_reasons[response["reason"]] += 1
                else:
                    response_correct[index] = response["scene"] == labels[target[index]]
    if np.any(predicted[evaluated] < 0):
        raise ValueError("Incomplete development fold predictions")
    matrix = np.zeros((len(labels), len(labels)), dtype=np.int64)
    np.add.at(matrix, (target[evaluated], predicted[evaluated]), 1)
    all_indices = np.arange(len(rows))
    weights, bias = fit(all_indices, features)

    common = {
        "date": run_date.isoformat() if run_date is not None else manifest["date"],
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "policy_version": "airlock-content-policy-v0.3",
        "policy_sha256": siglip.digest((ROOT / "docs/CONTENT_POLICY.md").read_bytes()),
        "dataset_version": manifest["dataset_version"],
        "manifest_sha256": siglip.digest(manifest_raw),
        "reserved_manifest_sha256": siglip.digest(reserved_raw),
        "reserved_image_count": len(reserved["rows"]),
        "reserved_images_read_or_scored": 0,
        "model_version": config["model_version"],
        "encoder_model": "Xenova/siglip-base-patch16-224",
        "encoder_revision": MODEL_REVISION,
        "encoder_sha256": MODEL_HASH,
        "encoder_runner_sha256": siglip.digest(Path(siglip.__file__).read_bytes()),
        "runner_sha256": siglip.digest(Path(__file__).read_bytes()),
        "config_sha256": siglip.digest(config_raw),
        "image_config_sha256": siglip.digest(image_config_raw),
        "image_decoder_sha256": siglip.digest((ROOT / "airlock/image_decode.py").read_bytes()),
        "seed": config["seed"],
        "labels": labels,
        "fit_images": len(rows),
        "fit_views": len(rows) * (2 if mirror_views or center_crop else 1),
        "fit_weighting": "class_and_source" if balance_sources else "class",
        "image_views": {
            "fit": "original_and_horizontal_mirror" if mirror_views else "original",
            "score": "mean_original_and_horizontal_mirror" if mirror_views else "original",
        },
        "run_config_sha256": siglip.digest(
            json.dumps(
                {
                    "optimizer_config_sha256": siglip.digest(config_raw),
                    "mirror_views": mirror_views,
                    "comparison_manifest_sha256": comparison_sha,
                    "balance_sources": balance_sources,
                    **(
                        {"fold_reference_manifest_sha256": fold_reference_sha}
                        if fold_reference_sha
                        else {}
                    ),
                },
                sort_keys=True,
            ).encode()
        ),
        "fit_images_by_label": dict(Counter(row["scene_label"] for row in rows)),
        "runtime": {
            "provider": "CPUExecutionProvider",
            "onnxruntime": ort.__version__,
            "numpy": np.__version__,
            "pillow": pillow_version,
        },
    }
    if mirror_views:
        common["model_version"] += "-mirror-v1"
    if "feedback_snapshot" in manifest:
        feedback = manifest["feedback_snapshot"]
        common["model_version"] += "-feedback-" + feedback["sha256"][:12]
        common["feedback_snapshot"] = feedback
    if comparison_sha:
        common["model_version"] += "-expanded-v1"
    if balance_sources:
        common["model_version"] += "-source-balanced-v1"
    if "expansion" in manifest:
        common["expansion"] = manifest["expansion"]
    if "owner_scene_review" in manifest:
        owner_review = manifest["owner_scene_review"]
        common["owner_scene_review"] = owner_review
        common["model_version"] += "-review-" + owner_review["export_sha256"][:12]
    if "owner_scene_label_update" in manifest:
        label_update = manifest["owner_scene_label_update"]
        common["owner_scene_label_update"] = label_update
        common["model_version"] += "-label-update-" + label_update["receipt_sha256"][:12]
    context_head = {}
    response_metrics = {}
    if center_view is not None:
        common["model_version"] += "-center-v1"
        view_version = "center-v1"
        if center_view != config["center_view"]:
            view_version += f"-trim-{center_view['trim_divisor']}"
            common["model_version"] += f"-trim-{center_view['trim_divisor']}"
        common["center_view"] = center_view
        common["image_views"] = {
            "fit": "separate_center_crop_and_full_image_heads",
            "score": "center_crop_with_full_image_second_opinion",
        }
        common["run_config_sha256"] = siglip.digest(
            f"{common['run_config_sha256']}:{view_version}".encode()
        )
        full_weights, full_bias = fit(all_indices, original)
        context_head["full_image_head"] = {
            "weights": full_weights.tolist(),
            "bias": full_bias.tolist(),
        }
        correct = predicted[evaluated] == target[evaluated]
        original_correct = baseline[evaluated] == target[evaluated]
        answers = ~needs_review[evaluated]
        response_metrics = {
            "paired_full_image_correct": int(original_correct.sum()),
            "paired_gains": int((correct & ~original_correct).sum()),
            "paired_losses": int((~correct & original_correct).sum()),
            "scene_responses": int(answers.sum()),
            "correct_scene_responses": int(response_correct[evaluated].sum()),
            "review_responses": int((~answers).sum()),
            "review_response_reasons": dict(review_reasons),
        }
        if descriptions is not None:
            common["model_version"] += "-scene-descriptions-v1"
            description_sha = siglip.digest(description_config_raw)
            common["scene_descriptions"] = {
                "config_sha256": description_sha,
                "tokenizer_sha256": TOKENIZER_HASH,
                "weight": description_weight,
            }
            common["image_views"]["score"] = "center_crop_plus_full_image_description_similarity"
            common["run_config_sha256"] = siglip.digest(
                f"{common['run_config_sha256']}:{description_sha}".encode()
            )
            prompt_weights, prompt_bias = fit_scene_description_head(
                original, descriptions, description_weight
            )
            context_head["scene_description_head"] = {
                "weights": prompt_weights.tolist(),
                "bias": prompt_bias.tolist(),
            }
            crop_correct = crop_baseline[evaluated] == target[evaluated]
            response_metrics.update(
                paired_center_crop_correct=int(crop_correct.sum()),
                paired_center_crop_gains=int((correct & ~crop_correct).sum()),
                paired_center_crop_losses=int((~correct & crop_correct).sum()),
            )
        if feeding_pair:
            common["model_version"] += "-feeding-pair-v1"
            common["run_config_sha256"] = siglip.digest(
                f"{common['run_config_sha256']}:feeding-pair-v1".encode()
            )
            feeding_weights, feeding_bias = fit_context(all_indices, original, FEEDING_PAIR)
            context_head["feeding_pair_head"] = {
                "weights": feeding_weights.tolist(),
                "bias": feeding_bias.tolist(),
            }
            response_metrics["feeding_pair_resolved_correct"] = feeding_resolution["correct"]
            response_metrics["feeding_pair_resolved_wrong"] = feeding_resolution["wrong"]
        if infant_features is not None:
            common["model_version"] += "-infant-care-context-v1"
            common["run_config_sha256"] = siglip.digest(
                f"{common['run_config_sha256']}:infant-care-context-v1".encode()
            )
            infant_weights, infant_bias = fit_context(
                all_indices, infant_features, INFANT_CARE_SCENES
            )
            context_head["infant_care_head"] = {
                "weights": infant_weights.tolist(),
                "bias": infant_bias.tolist(),
            }
            response_metrics["infant_care_resolved_correct"] = infant_resolution["correct"]
            response_metrics["infant_care_resolved_wrong"] = infant_resolution["wrong"]
        if illustration_head is not None:
            common["model_version"] += "-illustrations-v1"
            common["illustration_config_sha256"] = siglip.digest(illustration_raw)
            common["run_config_sha256"] = siglip.digest(
                f"{common['run_config_sha256']}:{common['illustration_config_sha256']}".encode()
            )
            context_head["illustration_head"] = illustration_head
            response_metrics["illustration_resolved_correct"] = illustration_resolution["correct"]
            response_metrics["illustration_resolved_wrong"] = illustration_resolution["wrong"]
        if artwork_head is not None:
            common["model_version"] += f"-artwork-v{artwork_head['schema_version']}"
            common["artwork_config_sha256"] = siglip.digest(artwork_raw)
            common["run_config_sha256"] = siglip.digest(
                f"{common['run_config_sha256']}:{common['artwork_config_sha256']}".encode()
            )
            context_head["artwork_head"] = artwork_head
            if print_fit is not None:
                reference_hash = print_fit["reference_manifest_sha256"]
                common["model_version"] += "-print-contact-v1"
                common["run_config_sha256"] = siglip.digest(
                    f"{common['run_config_sha256']}:{reference_hash}".encode()
                )
                common["artwork_print_fit"] = print_fit
            response_metrics["artwork_resolved_correct"] = artwork_resolution["correct"]
            response_metrics["artwork_resolved_wrong"] = artwork_resolution["wrong"]
            if "detail" in artwork_head:
                common["artwork_detail_evaluation"] = (
                    "Paired preview diagnostic outside fold metrics"
                )
    artifact.parent.mkdir(parents=True, exist_ok=True)
    siglip.write_record(
        artifact,
        {
            **common,
            "scope": "Offline scene classifier with no moderation routing",
            "method": "L2-regularized linear softmax on normalized SigLIP embeddings",
            "optimizer": config["optimizer"],
            "weights": weights.tolist(),
            "bias": bias.tolist(),
            **context_head,
        },
    )
    saved_raw = artifact.read_bytes()
    saved = json.loads(saved_raw)
    assert saved["labels"] == labels
    np.testing.assert_array_equal(
        score_features @ np.asarray(saved["weights"]) + saved["bias"],
        score_features @ weights + bias,
    )
    if center_view is not None:
        restored = saved["full_image_head"]
        np.testing.assert_array_equal(
            original @ np.asarray(restored["weights"]) + restored["bias"],
            original @ full_weights + full_bias,
        )
    if descriptions is not None:
        restored = saved["scene_description_head"]
        np.testing.assert_array_equal(
            original @ np.asarray(restored["weights"]) + restored["bias"],
            original @ prompt_weights + prompt_bias,
        )
    siglip.write_record(
        report,
        {
            **common,
            "scope": "Exploratory development cross-validation and final fit",
            "artifact_sha256": siglip.digest(saved_raw),
            "development": {
                "fold_sizes": [len(fold) for fold in folds],
                "evaluated_images": len(evaluated),
                "dependence_groups": group_count,
                "fitting_dependence_groups": len(clusters),
                "related_images_excluded_by_fold": related_exclusions,
                "comparison_manifest_sha256": comparison_sha,
                **(
                    {
                        "fold_reference_manifest_sha256": fold_reference_sha,
                        "fold_reference_review_only_images": int((fold_positions < 0).sum()),
                    }
                    if fold_reference_sha
                    else {}
                ),
                "confusion_matrix_rows_actual_columns_predicted": matrix.tolist(),
                "correct": int(np.trace(matrix)),
                "accuracy": float(np.trace(matrix) / matrix.sum()),
                "macro_recall": float((matrix.diagonal() / matrix.sum(axis=1)).mean()),
                **response_metrics,
            },
            "operating_thresholds": None,
            "serving_enabled": False,
            "ml_result_state": "Untested",
            "ml_wording": "No suitable confirmatory evaluation was run.",
            "claim": "No ML benefit claim. Pipeline and measurement framework only.",
        },
    )
    print(f"Fitted and verified the final head on all {len(rows)} development images.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "reserved-manifest", "encoder", "artifact", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    views = parser.add_mutually_exclusive_group()
    views.add_argument(
        "--mirror-views", action="store_true", help="Fit and score mirror views locally"
    )
    views.add_argument(
        "--center-crop", action="store_true", help="Fit a center-crop head and a full-image head"
    )
    parser.add_argument(
        "--center-trim-divisor",
        type=int,
        help="With --center-crop, remove 1/divisor from each side before fitting and scoring",
    )
    parser.add_argument(
        "--scene-descriptions", action="store_true", help="Test local scene description similarity"
    )
    parser.add_argument("--feeding-pair", action="store_true", help="Fit a feeding-pair classifier")
    parser.add_argument(
        "--infant-care-context", action="store_true", help="Fit a three-class infant-care head"
    )
    parser.add_argument(
        "--illustrations",
        action="store_true",
        help="Check unclear illustrated breastfeeding scenes",
    )
    parser.add_argument(
        "--artwork-illustrations", action="store_true", help="Check artwork confused with sculpture"
    )
    parser.add_argument("--artwork-print-reference", type=Path)
    parser.add_argument("--artwork-print-images", type=Path)
    parser.add_argument("--run-date", type=date.fromisoformat, help="Date of this training run")
    parser.add_argument("--comparison-manifest", type=Path, help="Score a fixed development subset")
    parser.add_argument(
        "--fold-reference-manifest",
        type=Path,
        help="Keep the original comparison folds after verified scene-label edits",
    )
    parser.add_argument(
        "--balance-sources",
        action="store_true",
        help="Weight source groups equally within each class",
    )
    args = parser.parse_args()
    train_scene(
        args.manifest,
        args.reserved_manifest,
        args.encoder,
        args.artifact,
        args.report,
        mirror_views=args.mirror_views,
        comparison_path=args.comparison_manifest,
        fold_reference_path=args.fold_reference_manifest,
        balance_sources=args.balance_sources,
        center_crop=args.center_crop,
        center_trim_divisor=args.center_trim_divisor,
        scene_descriptions=args.scene_descriptions,
        feeding_pair=args.feeding_pair,
        infant_care_context=args.infant_care_context,
        illustrations=args.illustrations,
        artwork_illustrations=args.artwork_illustrations,
        artwork_print_reference=args.artwork_print_reference,
        artwork_print_images=args.artwork_print_images,
        run_date=args.run_date,
    )


if __name__ == "__main__":
    main()
