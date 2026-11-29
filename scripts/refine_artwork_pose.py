"""Fit a preview pose classifier from verified development copies."""

import argparse
import io
import json
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from airlock.config import ROOT
from airlock.image_decode import normalize
from scripts.breastfeeding_siglip_classifier import FrozenSiglip, digest, write_record
from scripts.preview_image_scene import (
    PHOTO_POSE_LABELS,
    artwork_detail_views,
    artwork_pose_features,
    check_scene_artifact,
    photo_pose_features,
)
from scripts.scene_preview_site import ENCODER, RESERVE
from scripts.train_image_scene import center_crop_image, fit_head


def fit_artwork_pose(
    base_artifact: Path,
    base_report: Path,
    manifest: Path,
    copies: Path,
    artifact: Path,
    report: Path,
    *,
    use_details: bool = False,
    photo_pose: bool = False,
    holding_photos: bool = False,
    group_holding_photos: bool = False,
    holding_context_photos: bool = False,
    holding_crop_photos: bool = False,
    crop_config: Path | None = None,
    contact_crop_photos: bool = False,
) -> None:
    if artifact.resolve() == report.resolve() or any(path.exists() for path in (artifact, report)):
        raise ValueError("Choose distinct new output paths")
    raw = base_artifact.read_bytes()
    base = json.loads(raw)
    previous = json.loads(base_report.read_bytes())
    limits = check_scene_artifact(base)
    reserve_raw = RESERVE.read_bytes()
    artwork = base["artwork_head"]
    if contact_crop_photos:
        supported = "holding_crop_photo" in base and "contact_crop_photo" not in base
    elif holding_crop_photos:
        supported = "holding_context_photo" in base and "holding_crop_photo" not in base
    elif holding_context_photos:
        supported = "group_holding_photo" in base and "holding_context_photo" not in base
    elif group_holding_photos:
        supported = "holding_photo" in base and "group_holding_photo" not in base
    elif holding_photos:
        supported = "photo_pose" in base and "holding_photo" not in base
    elif photo_pose:
        supported = "bottle_contact" in base and "photo_pose" not in base
    else:
        supported = bool(artwork.get("pose")) == use_details and not artwork.get("pose", {}).get(
            "use_details"
        )
    photo_mode = any(
        (
            photo_pose,
            holding_photos,
            group_holding_photos,
            holding_context_photos,
            holding_crop_photos,
            contact_crop_photos,
        )
    )
    if (
        previous["artifact_sha256"] != digest(raw)
        or previous["model_version"] != base["model_version"]
        or digest(reserve_raw) != base["reserved_manifest_sha256"]
        or not supported
    ):
        raise ValueError("Base artifact, report or reserve differs from the verified version")
    reserve = json.loads(reserve_raw)["rows"]
    excluded = {
        row[key] for row in reserve for key in ("sha256", "source_image_sha256") if key in row
    }
    training_raw = manifest.read_bytes()
    rows = json.loads(training_raw)
    name = (
        "image_scene_artwork_pose_detail.yaml" if use_details else "image_scene_artwork_pose.yaml"
    )
    if contact_crop_photos:
        name = "image_scene_contact_crop_photo.yaml"
    elif holding_crop_photos:
        name = "image_scene_holding_crop_photo.yaml"
    elif holding_context_photos:
        name = "image_scene_holding_context_photo.yaml"
    elif group_holding_photos:
        name = "image_scene_group_holding_photo.yaml"
    elif holding_photos:
        name = "image_scene_holding_photo.yaml"
    elif photo_pose:
        name = "image_scene_photo_pose.yaml"
    if crop_config is not None and not holding_crop_photos:
        raise ValueError("A crop configuration requires --holding-crop-photos")
    config_raw = (crop_config or ROOT / "configs" / name).read_bytes()
    config = yaml.safe_load(config_raw)
    encoder = FrozenSiglip(ENCODER)
    labels = PHOTO_POSE_LABELS if photo_mode else ("holding_baby", "breastfeeding")
    features = []
    targets = []
    seen = set()
    scene_descriptions = np.asarray(
        base["bottle_contact"]["descriptions"] if photo_mode else artwork["scene"]
    )
    for row in rows:
        sha = row["sha256"]
        if len(sha) != 64 or not set(sha) <= set("0123456789abcdef") or sha in excluded | seen:
            raise ValueError("Invalid, duplicate or reserved development image")
        content = (copies / f"{sha}.dev").read_bytes()
        if digest(content) != sha:
            raise ValueError("Development image differs from its verified hash")
        canonical = normalize(content, limits)
        buffer = io.BytesIO()
        with Image.open(io.BytesIO(canonical), formats=["PNG"]) as image:
            center_crop_image(image, base["center_view"]["trim_divisor"]).save(buffer, format="PNG")
        views = (canonical, buffer.getvalue())
        details = artwork_detail_views(canonical) if use_details or photo_mode else ()
        if excluded.intersection(map(digest, views + details)):
            raise ValueError("A development view matches the reserve")
        if photo_mode and not details:
            raise ValueError("A development photo has no detail crops")
        wide = np.stack([encoder.embed_png(view) for view in views])
        if details:
            close = np.stack([encoder.embed_png(detail) for detail in details])
            if photo_mode:
                wide = photo_pose_features(
                    wide,
                    close,
                    scene_descriptions,
                    config["detail_weight"],
                    config.get("crop_relevance_scale"),
                    config.get("contact_weight"),
                )
            else:
                wide = artwork_pose_features(
                    wide, close, scene_descriptions, config["detail_weight"]
                )
        targets.extend([labels.index(row["label"])] * len(views))
        features.extend(wide)
        seen.add(sha)

    weights, bias = fit_head(np.stack(features), np.asarray(targets), len(labels), config["fit"])
    head_key = "pose"
    if contact_crop_photos:
        head_key = "contact_crop_photo"
    elif holding_crop_photos:
        head_key = "holding_crop_photo"
    elif holding_context_photos:
        head_key = "holding_context_photo"
    elif group_holding_photos:
        head_key = "group_holding_photo"
    elif holding_photos:
        head_key = "holding_photo"
    elif photo_pose:
        head_key = "photo_pose"
    container = base if photo_mode else artwork
    container[head_key] = {
        "weights": weights.tolist() if photo_mode else (weights[:, 1] - weights[:, 0]).tolist(),
        "bias": bias.tolist() if photo_mode else float(bias[1] - bias[0]),
        **{key: value for key, value in config.items() if key.startswith("minimum_")},
    }
    if use_details:
        container[head_key]["use_details"] = True
    if use_details or photo_mode:
        container[head_key]["detail_weight"] = config["detail_weight"]
    if holding_crop_photos or contact_crop_photos:
        container[head_key]["crop_relevance_scale"] = config["crop_relevance_scale"]
    if contact_crop_photos:
        container[head_key]["contact_weight"] = config["contact_weight"]
    family = {
        "contact_crop_photo": "contact-crop-photo",
        "holding_crop_photo": "holding-crop-photo",
        "holding_context_photo": "holding-context-photo",
        "group_holding_photo": "group-holding-photo",
        "holding_photo": "holding-photo",
        "photo_pose": "photo",
        "pose": "detail" if use_details else "artwork",
    }[head_key]
    if "minimum_disputed_context_photo_gap" in config:
        family += "-guarded"
    metadata = {
        "model_version": f"{base['model_version']}-{family}-pose-v1",
        "run_config_sha256": digest(f"{base['run_config_sha256']}:{digest(config_raw)}".encode()),
        f"{head_key}_config_sha256": digest(config_raw),
        f"{head_key}_manifest_sha256": digest(training_raw),
        f"{head_key}_base_artifact_sha256": digest(raw),
    }
    artifact.parent.mkdir(parents=True, exist_ok=True)
    write_record(artifact, {**base, **metadata})
    write_record(
        report,
        {
            **previous,
            **metadata,
            "artifact_sha256": digest(artifact.read_bytes()),
            f"{head_key}_development_counts": {
                label: targets.count(i) // 2 for i, label in enumerate(labels)
            },
            f"{head_key}_evaluation": "Separate paired scene-preview diagnostic",
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base-artifact", "base-report", "manifest", "copies", "artifact", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--use-details", action="store_true")
    mode.add_argument("--photo-pose", action="store_true")
    mode.add_argument("--holding-photos", action="store_true")
    mode.add_argument("--group-holding-photos", action="store_true")
    mode.add_argument("--holding-context-photos", action="store_true")
    mode.add_argument("--holding-crop-photos", action="store_true")
    mode.add_argument("--contact-crop-photos", action="store_true")
    parser.add_argument("--crop-config", type=Path)
    fit_artwork_pose(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
