"""Enable the additional context labels in a verified artwork preview model."""

import argparse
import json
import math
from pathlib import Path

import yaml

from airlock.config import ROOT
from scripts.breastfeeding_siglip_classifier import FrozenSiglip, digest, write_record
from scripts.preview_image_scene import check_scene_artifact
from scripts.scene_preview_site import RESERVE
from scripts.train_image_scene import scene_description_vectors


def refine_artwork_context(
    base_artifact: Path,
    base_report: Path,
    artifact: Path,
    report: Path,
    *,
    contact_encoder: Path | None = None,
    vessel_encoder: Path | None = None,
    vessel_forms_encoder: Path | None = None,
    feeding_objects_encoder: Path | None = None,
    bottle_contact_encoder: Path | None = None,
) -> None:
    if artifact.resolve() == report.resolve() or artifact.exists() or report.exists():
        raise ValueError("Choose distinct new artifact and report paths")
    raw = base_artifact.read_bytes()
    model = json.loads(raw)
    previous = json.loads(base_report.read_bytes())
    check_scene_artifact(model)
    artwork = model["artwork_head"]
    stages = (
        ("artwork_context", "image_scene_artwork_context.yaml", None),
        ("scene_contact", "image_scene_contact.yaml", contact_encoder),
        ("museum_vessel", "image_scene_museum_vessel.yaml", vessel_encoder),
        ("museum_vessel_forms", "image_scene_vessel_forms.yaml", vessel_forms_encoder),
        ("feeding_objects", "image_scene_feeding_objects.yaml", feeding_objects_encoder),
        ("bottle_contact", "image_scene_bottle_contact.yaml", bottle_contact_encoder),
    )
    selected = [index for index, (_, _, path) in enumerate(stages) if path is not None]
    if len(selected) > 1:
        raise ValueError("Choose one refinement at a time")
    position = selected[0] if selected else 0
    name, config_name, encoder_path = stages[position]
    if (
        previous["artifact_sha256"] != digest(raw)
        or previous["model_version"] != model["model_version"]
        or digest(RESERVE.read_bytes()) != model["reserved_manifest_sha256"]
        or artwork["schema_version"] != 6
        or ("minimum_context_gap" in artwork) != (encoder_path is not None)
        or any(
            (feature in model) != (index < position)
            for index, (feature, _, _) in enumerate(stages)
            if index
        )
    ):
        raise ValueError("Choose a verified artwork model compatible with this refinement")

    config_raw = (ROOT / "configs" / config_name).read_bytes()
    config = yaml.safe_load(config_raw)
    margins = {k: v for k, v in config.items() if k.startswith(("minimum_", "maximum_"))}
    if config["schema_version"] != 1 or any(
        not math.isfinite(v) or not 0 < v < 1 for v in margins.values()
    ):
        raise ValueError("Invalid artwork context configuration")
    if encoder_path is None:
        artwork["minimum_context_gap"] = margins["minimum_context_gap"]
    else:
        encoder = FrozenSiglip(encoder_path)
        labels = {
            "scene_contact": ["bottle_feeding", "holding_baby", "bottle_only", "breastfeeding"],
            "museum_vessel": ["vessel", "sculpture", "artwork", "unrelated"],
            "museum_vessel_forms": ["vessel", "sculpture", "artwork", "feeding", "unrelated"],
            "feeding_objects": [
                "glass_vessel",
                "ceramic_vessel",
                "feeding",
                "skin_to_skin",
                "holding",
                "breastfeeding",
                "sculpture",
                "clothing",
                "artwork",
                "unrelated",
            ],
            "bottle_contact": [
                "feeding",
                "holding",
                "skin_to_skin",
                "breastfeeding",
                "metal_vessel",
                "sculpture",
                "unrelated",
            ],
        }[name]
        descriptions = scene_description_vectors(
            encoder,
            encoder_path.parent / "tokenizer.json",
            config["descriptions"],
            labels,
        )
        model[name] = {**margins, "descriptions": descriptions.tolist()}
    config_sha = digest(config_raw)
    metadata = {
        "model_version": f"{model['model_version']}-{name.replace('_', '-')}-v1",
        f"{name}_config_sha256": config_sha,
        f"{name}_base_artifact_sha256": digest(raw),
        "run_config_sha256": digest(f"{model['run_config_sha256']}:{config_sha}".encode()),
    }
    artifact.parent.mkdir(parents=True, exist_ok=True)
    write_record(artifact, {**model, **metadata})
    write_record(report, {**previous, **metadata, "artifact_sha256": digest(artifact.read_bytes())})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base-artifact", "base-report", "artifact", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--contact-encoder", type=Path)
    mode.add_argument("--vessel-encoder", type=Path)
    mode.add_argument("--vessel-forms-encoder", type=Path)
    mode.add_argument("--feeding-objects-encoder", type=Path)
    mode.add_argument("--bottle-contact-encoder", type=Path)
    refine_artwork_context(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
