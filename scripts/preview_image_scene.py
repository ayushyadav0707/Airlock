"""Inspect a scene response offline for an admitted development image."""

import argparse
import io
import json
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from functools import cache
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from airlock.config import ROOT
from airlock.image_decode import normalize
from scripts.breastfeeding_siglip_classifier import FrozenSiglip, digest
from scripts.train_image_scene import (
    INFANT_CARE_SCENES,
    MODEL_HASH,
    describe_scene,
    development_rows,
    infant_care_features,
    load_embeddings,
    resolve_breastfeeding_artwork,
    resolve_breastfeeding_illustration,
    resolve_feeding_pair,
    resolve_scene_context,
    scene_name,
    valid_trim_divisor,
)


def check_scene_artifact(artifact: dict) -> dict:
    config_raw = (ROOT / "configs/image_scene_development.yaml").read_bytes()
    image_config_raw = (ROOT / "configs/images.yaml").read_bytes()
    config = yaml.safe_load(config_raw)
    labels = config["labels"]
    center_view = artifact.get("center_view")
    if (
        not isinstance(center_view, dict)
        or center_view.keys() != config["center_view"].keys()
        or not valid_trim_divisor(center_view["trim_divisor"])
        or center_view["minimum_logit_gap"] != config["center_view"]["minimum_logit_gap"]
    ):
        raise ValueError("The model has unsupported center-crop settings")
    expected = {
        "config_sha256": digest(config_raw),
        "image_config_sha256": digest(image_config_raw),
        "image_decoder_sha256": digest((ROOT / "airlock/image_decode.py").read_bytes()),
        "encoder_sha256": MODEL_HASH,
        "labels": labels,
    }
    if any(artifact.get(key) != value for key, value in expected.items()):
        raise ValueError("The center-crop model does not match the selected inputs")
    return yaml.safe_load(image_config_raw)["limits"]


CONTACT_CENTERS = (
    (0.50, 0.27),
    (0.50, 0.39),
    (0.50, 0.52),
    (0.50, 0.65),
    (0.38, 0.40),
    (0.62, 0.40),
    (0.38, 0.56),
    (0.62, 0.56),
)


def artwork_region_views(
    canonical: bytes, centers: tuple[tuple[float, float], ...], half_extent: float
) -> tuple[bytes, ...]:
    views: dict[str, bytes] = {}
    with Image.open(io.BytesIO(canonical), formats=["PNG"]) as image:
        width, height = image.size
        for x, y in centers:
            box = (
                round((x - half_extent) * width),
                round((y - half_extent) * height),
                round((x + half_extent) * width),
                round((y + half_extent) * height),
            )
            if box[0] >= box[2] or box[1] >= box[3]:
                continue
            output = io.BytesIO()
            image.crop(box).save(output, format="PNG")
            crop = output.getvalue()
            views[digest(crop)] = crop
    return tuple(views.values())


def artwork_detail_views(canonical: bytes) -> tuple[bytes, ...]:
    centers = ((0.5, 0.5), (0.29, 0.29), (0.71, 0.29), (0.29, 0.71), (0.71, 0.71))
    return artwork_region_views(canonical, centers, 0.28)


def artwork_contact_views(canonical: bytes) -> tuple[bytes, ...]:
    return artwork_region_views(canonical, CONTACT_CENTERS, 0.22)


def artwork_feeding_detail(
    original: np.ndarray, artwork: dict, detail_embeddings: Callable[[], np.ndarray]
) -> bool:
    detail = artwork["detail"]
    # The two-dimensional style and the unresolved scene have already been established.
    # Compare breastfeeding with holding, skin-to-skin, bottle feeding and unrelated art.
    descriptions = np.asarray(artwork["scene"])[[0, 1, 2, 3, 5]]
    full = original @ descriptions.T
    if full[1] - full[0] > detail["maximum_full_holding_gap"]:
        return False
    crops = detail_embeddings()
    if len(crops) < detail["minimum_supporting_regions"]:
        return False
    scores = crops @ descriptions.T
    supported = scores[:, 0] - scores[:, 1:].max(axis=1) >= detail["minimum_region_gap"]
    return bool(supported.sum() >= detail["minimum_supporting_regions"])


def resolve_painted_feeding_pair(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    artwork: dict,
    contact_embeddings: Callable[[], np.ndarray],
) -> dict:
    scene = response["scene"]
    contact = artwork["contact"]
    holding_review = (
        contact.get("holding_review") if response.get("reason") == "artwork_scene_unclear" else None
    )
    if holding_review is None and (
        response["needs_review"] or scene not in {"breastfeeding", "holding_baby"}
    ):
        return response
    views = np.stack((original, center))
    material = artwork["material"]
    style = views @ np.asarray(material["style"]).T
    if np.any(style[:, 0] - style[:, 1:].max(axis=1) < material["minimum_painting_gap"]):
        return response
    feeding = np.asarray(contact["breastfeeding"])
    holding = np.asarray(contact["holding_baby"])
    mean_gap = feeding.mean(axis=0) - holding.mean(axis=0)
    if holding_review is not None:
        subject = original @ np.asarray(artwork["scene"]).T
        if (
            np.any(views @ mean_gap > -holding_review["minimum_whole_view_gap"])
            or subject[1] - subject[[0, 2, 3, 5]].max() < holding_review["minimum_subject_gap"]
        ):
            return response
    if scene == "breastfeeding" and np.any(
        views @ mean_gap > contact["maximum_global_feeding_gap"]
    ):
        return response
    crops = contact_embeddings()
    if len(crops) != len(CONTACT_CENTERS):
        return response
    gap = (crops @ feeding.T).max(axis=1) - (crops @ holding.T).max(axis=1)
    feeding_views = gap >= contact["minimum_feeding_gap"]
    holding_views = (crops @ mean_gap) <= -contact["minimum_holding_gap"]
    if scene == "holding_baby" and np.all(feeding_views[:2]):
        label = "breastfeeding"
    elif (
        (scene == "breastfeeding" or holding_review is not None)
        and feeding_views.sum() < 2
        and holding_views.sum() >= contact["minimum_holding_views"]
    ):
        label = "holding_baby"
    else:
        return response
    description = "holding a baby" if label == "holding_baby" else "breastfeeding"
    return {
        "scene": label,
        "needs_review": False,
        "message": f"The classifier suggests {description} in an illustration.",
    }


def resolve_print_feeding(
    response: dict, original: np.ndarray, center: np.ndarray, head: dict
) -> dict:
    if response["needs_review"] or response["scene"] != "holding_baby":
        return response
    views = np.stack((original, center))
    style = views @ np.asarray(head["style"]).T
    if np.any(style[:, 0] - style[:, 1:].max(axis=1) < head["minimum_style_gap"]):
        return response
    scores = views @ np.asarray(head["weights"]) + head["bias"]
    if np.any(scores < head["minimum_feeding_margin"]):
        return response
    return {
        "scene": "breastfeeding",
        "needs_review": False,
        "message": "The classifier suggests breastfeeding in an illustration.",
    }


def resolve_holding_consensus(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    artwork: dict,
    contact_embeddings: Callable[[], np.ndarray],
) -> dict:
    if response.get("reason") == "artwork_scene_unclear":
        route = "review"
    elif response["scene"] == "breastfeeding" and not response["needs_review"]:
        route = "breastfeeding"
    else:
        return response

    consensus = artwork["holding_consensus"]
    rule = consensus[route]
    views = np.stack((original, center))
    material = artwork["material"]
    style = views @ np.asarray(material["style"]).T
    if np.any(style[:, 0] - style[:, 1:].max(axis=1) < material["minimum_painting_gap"]):
        return response

    scenes = views @ np.asarray(artwork["scene"]).T
    holding_gap = scenes[:, 1] - scenes[:, [0, 2, 3, 5]].max(axis=1)
    contact = artwork["contact"]
    hold_description = np.asarray(contact["holding_baby"]).mean(axis=0)
    feeding_description = np.asarray(contact["breastfeeding"]).mean(axis=0)
    difference = hold_description - feeding_description
    if holding_gap.max() < consensus["minimum_subject_gap"] or np.any(
        views @ difference < rule["minimum_wide_gap"]
    ):
        return response

    crops = contact_embeddings()
    if len(crops) != len(CONTACT_CENTERS):
        return response
    support = (crops @ difference) >= consensus["minimum_region_gap"]
    if support.sum() < rule["minimum_regions"]:
        return response
    return {
        "scene": "holding_baby",
        "needs_review": False,
        "message": "The classifier suggests holding a baby in an illustration.",
    }


def resolve_drawing_feeding(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    artwork: dict,
    detail_embeddings: Callable[[], np.ndarray],
) -> dict:
    if response["needs_review"] or response["scene"] != "statue_or_sculpture":
        return response
    views = np.stack((original, center))
    style = views @ np.asarray(artwork["style"]).T
    drawing = artwork["drawing_feeding"]
    surface = views @ np.asarray(drawing["style"]).T
    if np.any(style[:, 0] <= style[:, 1:].max(axis=1)) or np.any(
        surface[:, 0] - surface[:, 1:].max(axis=1) < drawing["minimum_style_gap"]
    ):
        return response

    descriptions = np.asarray(artwork["scene"])[[0, 1, 2, 3, 5]]
    full = original @ descriptions.T
    if full[0] - full[1:].max() < drawing["minimum_full_scene_gap"]:
        return response

    crops = detail_embeddings()
    if not len(crops):
        return response
    detail = crops @ descriptions.T
    if np.all(detail[:, 0] - detail[:, 1:].max(axis=1) < drawing["minimum_detail_scene_gap"]):
        return response
    return {
        "scene": "breastfeeding",
        "needs_review": False,
        "message": "The classifier suggests breastfeeding in an illustration.",
    }


def artwork_pose_features(
    views: np.ndarray, details: np.ndarray, scene_descriptions: np.ndarray, detail_weight: float
) -> np.ndarray:
    # Prefer detail crops that retain the infant-care subject over empty margins.
    scores = details @ scene_descriptions[[0, 1, 5]].T
    relevance = scores[:, :2].max(axis=1) - scores[:, 2]
    selected = np.argsort(-relevance, kind="stable")[:2]
    local_features = detail_weight * details[selected].mean(axis=0)
    return np.column_stack((views, np.broadcast_to(local_features, views.shape)))


def resolve_artwork_pose(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    artwork: dict,
    detail_embeddings: Callable[[], np.ndarray] | None = None,
) -> dict:
    if response.get("reason") != "artwork_scene_unclear" and (
        response["needs_review"] or response["scene"] not in {"breastfeeding", "holding_baby"}
    ):
        return response

    head = artwork["pose"]
    views = np.stack((original, center))
    style = views @ np.asarray(artwork["style"]).T
    if np.any(style[:, 0] - style[:, 1:].max(axis=1) < head["minimum_artwork_gap"]):
        return response
    descriptions = np.asarray(artwork["scene"])
    subjects = views @ descriptions.T
    if np.any(
        subjects[:, :2].max(axis=1) - subjects[:, [2, 3, 5]].max(axis=1)
        < head["minimum_subject_gap"]
    ):
        return response

    features = views
    if head.get("use_details"):
        if detail_embeddings is None:
            return response
        details = detail_embeddings()
        if not len(details):
            return response
        features = artwork_pose_features(views, details, descriptions, head["detail_weight"])

    margin = features @ np.asarray(head["weights"]) + head["bias"]
    if np.all(margin >= head["minimum_logit_gap"]):
        label, description = "breastfeeding", "breastfeeding"
    elif np.all(margin <= -head["minimum_logit_gap"]):
        label, description = "holding_baby", "holding a baby"
    else:
        return response
    return {
        "scene": label,
        "needs_review": False,
        "message": f"The classifier suggests {description} in an illustration.",
    }


def resolve_scene_contact(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    artwork: dict,
    contact: dict,
    region_embeddings: Callable[[], np.ndarray],
    detail_embeddings: Callable[[], np.ndarray] | None = None,
) -> dict:
    scene = response["scene"]
    feeding_review = response["needs_review"] and set(response.get("alternatives", ())) == {
        "holding_baby",
        "bottle_feeding",
    }
    if not feeding_review and scene not in {"bottle_feeding", "other"}:
        return response

    views = np.stack((original, center))
    style = views @ np.asarray(artwork["style"]).T
    if scene == "other":
        if np.any(style[:, 0] - style[:, 1:].max(axis=1) < contact["minimum_artwork_gap"]):
            return response
        crops = region_embeddings()
        if not len(crops):
            return response
        subject = crops @ np.asarray(artwork["scene"]).T
        holding_margin = subject[:, 1] - subject[:, [0, 2, 3, 4, 5]].max(axis=1)
        if holding_margin.max() >= contact["minimum_artwork_holding_crop_gap"]:
            return {
                "scene": None,
                "needs_review": True,
                "reason": "artwork_subject_disagreement",
                "alternatives": ["other", "holding_baby"],
                "message": "A detail may show infant care. Review the scene.",
            }
        return response

    if np.any(style[:, 1] - style[:, [0, 2]].max(axis=1) < contact["minimum_photo_gap"]):
        return response
    descriptions = np.asarray(contact["descriptions"])
    scores = views @ descriptions.T

    def visible_bottle_contact() -> bool | None:
        groups = [region_embeddings()]
        if detail_embeddings is not None:
            groups.append(detail_embeddings())
        groups = [crops for crops in groups if len(crops)]
        if not groups:
            return None
        local = np.concatenate(groups) @ descriptions.T
        return bool(
            np.any(local[:, 0] - local[:, 1:].max(axis=1) >= contact["minimum_bottle_crop_gap"])
        )

    if scene == "bottle_feeding":
        object_margin = scores[:, 2] - scores[:, [0, 1, 3]].max(axis=1)
        if (
            np.all(object_margin >= contact["minimum_object_gap"])
            and visible_bottle_contact() is False
        ):
            return {
                "scene": "other",
                "needs_review": False,
                "message": "The classifier suggests a feeding bottle shown by itself.",
            }
        return response

    holding_margin = scores[:, 1] - scores[:, [0, 2, 3]].max(axis=1)
    if np.all(holding_margin >= contact["minimum_holding_gap"]):
        return {
            "scene": "holding_baby",
            "needs_review": False,
            "message": "The classifier suggests holding a baby.",
        }
    bottle_margin = scores[:, 0] - scores[:, 1:].max(axis=1)
    if np.any(bottle_margin < -contact["maximum_bottle_wide_disagreement"]):
        return response
    if visible_bottle_contact():
        return {
            "scene": "bottle_feeding",
            "needs_review": False,
            "message": "The classifier suggests bottle feeding.",
        }
    return response


def resolve_museum_vessel(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    head: dict,
    forms: dict | None = None,
) -> dict:
    sculpture = not response["needs_review"] and response["scene"] == "statue_or_sculpture"
    contextual = forms is not None and (
        response.get("reason") == "artwork_scene_unclear"
        or (not response["needs_review"] and response["scene"] == "bottle_feeding")
    )
    if not sculpture and not contextual:
        return response
    views = np.stack((original, center))
    scores = views @ np.asarray(head["descriptions"]).T
    general_margin = scores[:, 0] - scores[:, 1:].max(axis=1)
    if not (sculpture and np.all(general_margin >= head["minimum_vessel_gap"])):
        if forms is None:
            return response
        minimum_general = (
            -forms["maximum_general_disagreement"] if sculpture else head["minimum_vessel_gap"]
        )
        if np.any(general_margin < minimum_general):
            return response
        form_scores = views @ np.asarray(forms["descriptions"]).T
        if np.any(form_scores[:, 0] - form_scores[:, 1:].max(axis=1) < forms["minimum_vessel_gap"]):
            return response
    return {
        "scene": "other",
        "needs_review": False,
        "message": "The classifier suggests a vessel shown by itself.",
    }


def resolve_feeding_objects(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    head: dict,
    vessel_head: dict,
    detail_embeddings: Callable[[], np.ndarray] | None,
) -> dict:
    alternatives = set(response.get("alternatives", ()))
    review = response["needs_review"]
    vessel_candidate = (
        response.get("reason") == "artwork_scene_unclear"
        or (review and "statue_or_sculpture" in alternatives)
        or response["scene"] in {"breastfeeding", "bottle_feeding"}
    )
    feeding_candidate = review and alternatives == {"skin_to_skin", "bottle_feeding"}
    if not vessel_candidate and not feeding_candidate:
        return response

    views = np.stack((original, center))
    descriptions = np.asarray(head["descriptions"])
    scores = views @ descriptions.T
    if vessel_candidate:
        object_margin = scores[:, :2].max(axis=1) - scores[:, 2:].max(axis=1)
        if np.all(object_margin >= head["minimum_object_gap"]):
            broad = views @ np.asarray(vessel_head["descriptions"]).T
            if np.all(broad[:, 0] - broad[:, 1:].max(axis=1) >= vessel_head["minimum_vessel_gap"]):
                return {
                    "scene": "other",
                    "needs_review": False,
                    "message": "The classifier suggests a vessel shown by itself.",
                }

    if feeding_candidate and detail_embeddings is not None:
        competing = [0, 1, 3, 4, 5, 6, 7, 8, 9]
        wide = scores[:, 2] - scores[:, competing].max(axis=1)
        if np.all(wide >= head["minimum_feeding_wide_gap"]):
            crops = detail_embeddings()
            if len(crops):
                local = crops @ descriptions.T
                gaps = local[:, 2] - local[:, competing].max(axis=1)
                if np.any(gaps >= head["minimum_feeding_crop_gap"]):
                    return {
                        "scene": "bottle_feeding",
                        "needs_review": False,
                        "message": "The classifier suggests bottle feeding.",
                    }
    return response


def resolve_bottle_contact(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    head: dict,
    vessel_head: dict,
    detail_embeddings: Callable[[], np.ndarray] | None,
) -> dict:
    scene = response["scene"]
    feeding_review = response["needs_review"] and set(response.get("alternatives", ())) == {
        "bottle_feeding",
        "skin_to_skin",
    }
    if not feeding_review and scene not in {"bottle_feeding", "statue_or_sculpture"}:
        return response

    views = np.stack((original, center))
    descriptions = np.asarray(head["descriptions"])
    if scene == "statue_or_sculpture":
        scores = views @ descriptions.T
        metal = scores[:, 4] - scores[:, [0, 1, 2, 3, 5, 6]].max(axis=1)
        if np.any(metal < head["minimum_metal_vessel_gap"]):
            return response
        broad = views @ np.asarray(vessel_head["descriptions"]).T
        if np.all(broad[:, 0] - broad[:, 1:].max(axis=1) >= head["minimum_general_vessel_gap"]):
            return {
                "scene": "other",
                "needs_review": False,
                "message": "The classifier suggests a vessel shown by itself.",
            }
        return response

    if detail_embeddings is None:
        return response
    if feeding_review:
        scores = views @ descriptions.T
        feeding = scores[:, 0] - scores[:, 1:].max(axis=1)
        if (
            feeding.mean() < head["minimum_review_feeding_mean_gap"]
            or feeding.min() < -head["maximum_review_feeding_view_disagreement"]
        ):
            return response

    crops = detail_embeddings()
    if not len(crops):
        return response
    local = crops @ descriptions.T
    strongest_feeding = (local[:, 0] - local[:, 1:].max(axis=1)).max()
    if feeding_review:
        if strongest_feeding >= head["minimum_review_feeding_detail_gap"]:
            return {
                "scene": "bottle_feeding",
                "needs_review": False,
                "message": "The classifier suggests bottle feeding.",
            }
    elif strongest_feeding < head["minimum_confirmed_feeding_detail_gap"]:
        holding = local[:, 1] - local[:, [0, 2, 3, 4, 5, 6]].max(axis=1)
        if np.any(holding >= head["minimum_holding_detail_gap"]):
            return {
                "scene": "holding_baby",
                "needs_review": False,
                "message": "The classifier suggests holding a baby.",
            }
    return response


PHOTO_POSE_LABELS = ("bottle_feeding", "holding_baby", "skin_to_skin")


def photo_pose_features(
    views: np.ndarray,
    details: np.ndarray,
    descriptions: np.ndarray,
    detail_weight: float,
    crop_relevance_scale: float | None = None,
    contact_weight: float | None = None,
) -> np.ndarray:
    scores = details @ descriptions.T
    relevance = scores[:, :3].max(axis=1) - scores[:, 4:].max(axis=1)
    if crop_relevance_scale is None:
        selected = np.argsort(-relevance, kind="stable")[:2]
        local = details[selected].mean(axis=0)
    else:
        weights = np.exp((relevance - relevance.max()) * crop_relevance_scale)
        local = np.average(details, weights=weights, axis=0)
    local *= detail_weight
    pose = np.column_stack((views, np.broadcast_to(local, views.shape)))
    if contact_weight is None:
        return pose
    close_contact = scores[:, :4] - scores[:, 4:].max(axis=1, keepdims=True)
    wide_scores = views @ descriptions.T
    wide_contact = wide_scores[:, :4] - wide_scores[:, 4:].max(axis=1, keepdims=True)
    return np.column_stack(
        (
            pose,
            contact_weight * wide_contact,
            contact_weight * np.broadcast_to(close_contact.max(axis=0), wide_contact.shape),
        )
    )


def resolve_photo_pose(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    artwork: dict,
    contact: dict,
    head: dict,
    detail_embeddings: Callable[[], np.ndarray],
) -> dict:
    labels = set(PHOTO_POSE_LABELS)
    alternatives = set(response.get("alternatives", ()))
    holding_only = "minimum_skin_logit_gap" in head
    automatic_labels = {"skin_to_skin"} if holding_only else set(PHOTO_POSE_LABELS[:2])
    garment_context = {"holding_baby"}
    if "minimum_bottle_logit_gap" in head:
        automatic_labels.add("bottle_feeding")
        garment_context.add("bottle_feeding")
    garment_review = (
        "minimum_garment_logit_gap" in head
        and response["needs_review"]
        and bool(alternatives & garment_context)
        and bool(alternatives & {"swimwear", "underwear"})
        and alternatives <= labels | {"swimwear", "underwear"}
    )
    sculpture_review = (
        "minimum_sculpture_review_logit_gap" in head
        and response["needs_review"]
        and alternatives == {"holding_baby", "statue_or_sculpture"}
    )
    eligible = (
        garment_review or sculpture_review or (len(alternatives) >= 2 and alternatives <= labels)
        if response["needs_review"]
        else response["scene"] in automatic_labels
    )
    if not eligible:
        return response

    views = np.stack((original, center))
    style = views @ np.asarray(artwork["style"]).T
    photo_gaps = style[:, 1] - style[:, [0, 2]].max(axis=1)
    minimum_photo_gap = head["minimum_photo_gap"]
    if (
        "minimum_disputed_context_photo_gap" in head
        and response.get("reason") == "views_disagree"
        and "bottle_feeding" in alternatives
        and "holding_baby" not in alternatives
        and photo_gaps.min() < head["minimum_disputed_context_photo_gap"]
    ):
        return response
    marginal_photo = photo_gaps.max() < minimum_photo_gap or photo_gaps.min() < head.get(
        "minimum_secondary_photo_gap", minimum_photo_gap
    )
    if marginal_photo and (
        sculpture_review
        or "minimum_marginal_photo_logit_gap" not in head
        or photo_gaps.max() < head["minimum_marginal_primary_photo_gap"]
        or photo_gaps.min() < head["minimum_marginal_secondary_photo_gap"]
    ):
        return response
    details = detail_embeddings()
    if not len(details):
        return response
    if marginal_photo and head.get("minimum_marginal_photo_supporting_crops"):
        detail_style = details @ np.asarray(artwork["style"]).T
        detail_photo_gap = detail_style[:, 1] - detail_style[:, [0, 2]].max(axis=1)
        if (
            np.count_nonzero(detail_photo_gap >= minimum_photo_gap)
            < head["minimum_marginal_photo_supporting_crops"]
        ):
            return response
    features = photo_pose_features(
        views,
        details,
        np.asarray(contact["descriptions"]),
        head["detail_weight"],
        head.get("crop_relevance_scale"),
    )
    scores = features @ np.asarray(head["weights"]) + np.asarray(head["bias"])
    ranked = np.argsort(-scores, axis=1, kind="stable")
    first, second = ranked[:, 0], ranked[:, 1]
    minimum_gap = head["minimum_logit_gap"]
    if garment_review:
        minimum_gap = head["minimum_garment_logit_gap"]
    elif sculpture_review:
        minimum_gap = head["minimum_sculpture_review_logit_gap"]
    elif holding_only and response["scene"] == "skin_to_skin":
        minimum_gap = head["minimum_skin_logit_gap"]
    elif "minimum_bottle_logit_gap" in head and response["scene"] == "bottle_feeding":
        minimum_gap = head["minimum_bottle_logit_gap"]
    if marginal_photo:
        minimum_gap = max(minimum_gap, head["minimum_marginal_photo_logit_gap"])
    if first[0] != first[1] or np.any(
        scores[np.arange(2), first] - scores[np.arange(2), second] < minimum_gap
    ):
        return response
    label = PHOTO_POSE_LABELS[first[0]]
    output_labels = ("holding_baby",) if holding_only else PHOTO_POSE_LABELS[:2]
    if label == response["scene"] or label not in output_labels:
        return response
    return {
        "scene": label,
        "needs_review": False,
        "message": f"The classifier suggests {scene_name(label)}.",
    }


def resolve_contact_photo(
    response: dict,
    original: np.ndarray,
    center: np.ndarray,
    artwork: dict,
    contact: dict,
    head: dict,
    detail_embeddings: Callable[[], np.ndarray],
) -> dict:
    alternatives = set(response.get("alternatives", ()))
    if response["needs_review"]:
        if len(alternatives) < 2 or not alternatives <= set(PHOTO_POSE_LABELS):
            return response
    elif response["scene"] not in {"bottle_feeding", "skin_to_skin"}:
        return response

    wide = np.stack((original, center))
    style_descriptions = np.asarray(artwork["style"])
    style = wide @ style_descriptions.T
    photo_gaps = style[:, 1] - style[:, [0, 2]].max(axis=1)
    marginal = np.any(photo_gaps < head["minimum_photo_gap"])
    if marginal and (
        photo_gaps.min() < head["minimum_marginal_secondary_photo_gap"]
        or photo_gaps.max() < head["minimum_marginal_primary_photo_gap"]
    ):
        return response
    details = detail_embeddings()
    if not len(details):
        return response
    features = photo_pose_features(
        wide,
        details,
        np.asarray(contact["descriptions"]),
        head["detail_weight"],
        head["crop_relevance_scale"],
        head["contact_weight"],
    )
    scores = features @ np.asarray(head["weights"]) + np.asarray(head["bias"])
    ranked = np.argsort(-scores, axis=1, kind="stable")
    first, second = ranked[:, 0], ranked[:, 1]
    if first[0] != first[1]:
        return response
    winner = PHOTO_POSE_LABELS[first[0]]
    if winner == "bottle_feeding" and "bottle_feeding" in alternatives:
        minimum_gap = head["minimum_feeding_review_logit_gap"]
    elif winner == "holding_baby":
        if marginal and "holding_baby" not in alternatives:
            return response
        minimum_gap = head["minimum_holding_logit_gap"]
        if response["scene"] == "skin_to_skin":
            minimum_gap = head["minimum_skin_logit_gap"]
    else:
        return response
    if marginal:
        close_style = details @ style_descriptions.T
        close_photo_gaps = close_style[:, 1] - close_style[:, [0, 2]].max(axis=1)
        if close_photo_gaps.max() < head["minimum_close_photo_gap"]:
            return response
        minimum_gap = max(minimum_gap, head["minimum_marginal_photo_logit_gap"])
    if np.any(scores[np.arange(2), first] - scores[np.arange(2), second] < minimum_gap):
        return response
    return {
        "scene": winner,
        "needs_review": False,
        "message": f"The classifier suggests {scene_name(winner)}.",
    }


def describe_embeddings(
    artifact: dict,
    original: np.ndarray,
    center: np.ndarray,
    *,
    detail_embeddings: Callable[[], np.ndarray] | None = None,
    contact_embeddings: Callable[[], np.ndarray] | None = None,
) -> dict:
    labels = artifact["labels"]

    def scores(embedding: np.ndarray, head: dict, classes: int = len(labels)) -> np.ndarray:
        weights = np.asarray(head["weights"], dtype=float)
        bias = np.asarray(head["bias"], dtype=float)
        if weights.shape != (embedding.size, classes) or bias.shape != (classes,):
            raise ValueError("Invalid scene head dimensions")
        return embedding @ weights + bias

    scene_scores = scores(center, artifact)
    if "scene_description_head" in artifact:
        scene_scores += scores(original, artifact["scene_description_head"])
    minimum_gap = artifact["center_view"]["minimum_logit_gap"]
    response = describe_scene(
        labels,
        scene_scores,
        scores(original, artifact["full_image_head"]),
        minimum_gap,
    )
    if "feeding_pair_head" in artifact:
        response = resolve_feeding_pair(
            response, scores(original, artifact["feeding_pair_head"], 2), minimum_gap
        )
    if "infant_care_head" in artifact and response["needs_review"]:
        features = infant_care_features(original, center)
        response = resolve_scene_context(
            response,
            scores(features, artifact["infant_care_head"], len(INFANT_CARE_SCENES)),
            minimum_gap,
            INFANT_CARE_SCENES,
        )
    if "illustration_head" in artifact:
        response = resolve_breastfeeding_illustration(
            response, original, center, artifact["illustration_head"]
        )
    if "artwork_head" in artifact:
        artwork = artifact["artwork_head"]
        if detail_embeddings is not None:
            detail_embeddings = cache(detail_embeddings)
        response = resolve_breastfeeding_artwork(response, original, center, artwork)
        if (
            response.get("reason") == "artwork_scene_unclear"
            and "detail" in artwork
            and detail_embeddings is not None
            and artwork_feeding_detail(original, artwork, detail_embeddings)
        ):
            response = {
                "scene": "breastfeeding",
                "needs_review": False,
                "message": "The classifier suggests breastfeeding in an illustration.",
            }
        if contact_embeddings is not None:
            close_views = cache(contact_embeddings)
            if "contact" in artwork:
                response = resolve_painted_feeding_pair(
                    response, original, center, artwork, close_views
                )
            if "holding_consensus" in artwork:
                response = resolve_holding_consensus(
                    response, original, center, artwork, close_views
                )
        if "print_contact" in artwork:
            response = resolve_print_feeding(response, original, center, artwork["print_contact"])
        if "drawing_feeding" in artwork and detail_embeddings is not None:
            response = resolve_drawing_feeding(
                response, original, center, artwork, detail_embeddings
            )
        if "pose" in artwork:
            response = resolve_artwork_pose(response, original, center, artwork, detail_embeddings)
        if "scene_contact" in artifact and contact_embeddings is not None:
            response = resolve_scene_contact(
                response,
                original,
                center,
                artwork,
                artifact["scene_contact"],
                close_views,
                detail_embeddings,
            )
    if "museum_vessel" in artifact:
        response = resolve_museum_vessel(
            response,
            original,
            center,
            artifact["museum_vessel"],
            artifact.get("museum_vessel_forms"),
        )
    if "feeding_objects" in artifact:
        response = resolve_feeding_objects(
            response,
            original,
            center,
            artifact["feeding_objects"],
            artifact["museum_vessel"],
            detail_embeddings,
        )
    if "bottle_contact" in artifact:
        response = resolve_bottle_contact(
            response,
            original,
            center,
            artifact["bottle_contact"],
            artifact["museum_vessel"],
            detail_embeddings,
        )
    if detail_embeddings is not None:
        for key in (
            "photo_pose",
            "holding_photo",
            "group_holding_photo",
            "holding_context_photo",
            "holding_crop_photo",
        ):
            if key not in artifact:
                continue
            response = resolve_photo_pose(
                response,
                original,
                center,
                artifact["artwork_head"],
                artifact["bottle_contact"],
                artifact[key],
                detail_embeddings,
            )
        if "contact_crop_photo" in artifact:
            response = resolve_contact_photo(
                response,
                original,
                center,
                artifact["artwork_head"],
                artifact["bottle_contact"],
                artifact["contact_crop_photo"],
                detail_embeddings,
            )
    return response


def preview_scene(
    manifest_path: Path, reserved_path: Path, encoder_path: Path, artifact_path: Path, image_id: str
) -> dict:
    artifact = json.loads(artifact_path.read_bytes())
    manifest_raw = manifest_path.read_bytes()
    reserved_raw = reserved_path.read_bytes()
    limits = check_scene_artifact(artifact)
    if artifact.get("manifest_sha256") != digest(manifest_raw) or artifact.get(
        "reserved_manifest_sha256"
    ) != digest(reserved_raw):
        raise ValueError("The center-crop model does not match the selected manifests")
    reserve = json.loads(reserved_raw)
    rows = development_rows(json.loads(manifest_raw), artifact["labels"], reserve)
    selected = [row for row in rows if row["id"] == image_id]
    if not selected:
        raise ValueError("Choose an admitted development image ID")
    encoder = FrozenSiglip(encoder_path)
    original, center = load_embeddings(
        encoder,
        manifest_path.resolve().parent / "images",
        selected,
        limits,
        reserve,
        center_trim_divisor=artifact["center_view"]["trim_divisor"],
    )
    if center is None:
        raise ValueError("The center crop did not produce embeddings")

    def guarded_region_embeddings(
        get_views: Callable[[bytes], tuple[bytes, ...]],
    ) -> np.ndarray:
        source = manifest_path.resolve().parent / selected[0]["file"]
        content = source.read_bytes()
        if digest(content) != selected[0]["source_sha256"]:
            raise ValueError("Development image bytes differ from the manifest")
        crops = get_views(normalize(content, limits))
        reserved_hashes = {
            row[key]
            for row in reserve["rows"]
            for key in ("sha256", "source_image_sha256")
            if key in row
        }
        if reserved_hashes.intersection(map(digest, crops)):
            raise ValueError("Artwork region overlaps the reserved second-pass packet")
        return np.asarray([encoder.embed_png(crop) for crop in crops])

    return {
        "scope": "Offline development scene inspection",
        "image_id": image_id,
        "model_version": artifact["model_version"],
        **describe_embeddings(
            artifact,
            original[0],
            center[0],
            detail_embeddings=lambda: guarded_region_embeddings(artwork_detail_views),
            contact_embeddings=lambda: guarded_region_embeddings(artwork_contact_views),
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "reserved-manifest", "encoder", "artifact"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--image-id", required=True)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        response = preview_scene(
            args.manifest, args.reserved_manifest, args.encoder, args.artifact, args.image_id
        )
    print(json.dumps(response, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
