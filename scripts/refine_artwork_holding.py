"""Build a preview artifact with refined artwork scene checks."""

import argparse
import json
import subprocess
from datetime import date
from pathlib import Path

import yaml

from airlock.config import ROOT
from scripts.breastfeeding_siglip_classifier import FrozenSiglip, digest, write_record
from scripts.preview_image_scene import CONTACT_CENTERS, check_scene_artifact
from scripts.train_image_scene import scene_description_vectors


def refine_artwork_holding(
    base_artifact: Path,
    base_report: Path,
    artifact: Path,
    report: Path,
    run_date: date,
    *,
    drawing_encoder: Path | None = None,
) -> None:
    if artifact.resolve() == report.resolve() or any(path.exists() for path in (artifact, report)):
        raise ValueError("Choose distinct new artifact and report paths")
    base_raw = base_artifact.read_bytes()
    base = json.loads(base_raw)
    trained = json.loads(base_report.read_bytes())
    check_scene_artifact(base)
    if trained["artifact_sha256"] != digest(base_raw) or any(
        base[key] != trained[key] for key in ("model_version", "reserved_manifest_sha256")
    ):
        raise ValueError("Base artifact and report must describe the same model")
    artwork = base["artwork_head"]
    if not {"contact", "print_contact", "material"} <= artwork.keys():
        raise ValueError("Choose an artwork artifact with the contact and print classifiers")

    if drawing_encoder is None:
        name = "holding_consensus"
        if name in artwork:
            raise ValueError("Choose a base artifact without the holding consensus check")
        config_raw = (ROOT / "configs/image_scene_artwork_holding.yaml").read_bytes()
        config = yaml.safe_load(config_raw)
        if config["schema_version"] != 1 or any(
            not 1 <= config[key]["minimum_regions"] <= len(CONTACT_CENTERS)
            for key in ("review", "breastfeeding")
        ):
            raise ValueError("Invalid holding consensus configuration")
        artwork[name] = config
    else:
        name = "drawing_feeding"
        if "holding_consensus" not in artwork or name in artwork:
            raise ValueError("Choose a holding consensus artifact without the drawing check")
        config_raw = (ROOT / "configs/image_scene_artwork_drawing.yaml").read_bytes()
        config = yaml.safe_load(config_raw)
        if config["schema_version"] != 1:
            raise ValueError("Invalid drawing configuration")
        encoder = FrozenSiglip(drawing_encoder)
        style = scene_description_vectors(
            encoder,
            drawing_encoder.parent / "tokenizer.json",
            config["style"],
            ["drawing", "sculpture", "photo"],
        )
        artwork[name] = {
            "style": style.tolist(),
            **{
                key: config[key]
                for key in (
                    "minimum_style_gap",
                    "minimum_full_scene_gap",
                    "minimum_detail_scene_gap",
                )
            },
        }
        artwork["holding_consensus"]["review"]["minimum_wide_gap"] = config[
            "holding_review_minimum_wide_gap"
        ]
    config_sha = digest(config_raw)
    metadata = {
        "date": run_date.isoformat(),
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "model_version": f"{base['model_version']}-{name.replace('_', '-')}-v1",
        "run_config_sha256": digest(f"{base['run_config_sha256']}:{config_sha}".encode()),
        f"{name}_config_sha256": config_sha,
        f"{name}_base_artifact_sha256": digest(base_raw),
    }
    artifact.parent.mkdir(parents=True, exist_ok=True)
    write_record(artifact, {**base, **metadata})
    write_record(
        report,
        {
            **trained,
            **metadata,
            "artifact_sha256": digest(artifact.read_bytes()),
            f"{name}_evaluation": "Paired preview diagnostic outside base fold metrics",
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base-artifact", "base-report", "artifact", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--run-date", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--drawing-encoder", type=Path, help="Add the drawing check to a holding artifact"
    )
    args = parser.parse_args()
    refine_artwork_holding(
        args.base_artifact,
        args.base_report,
        args.artifact,
        args.report,
        args.run_date,
        drawing_encoder=args.drawing_encoder,
    )


if __name__ == "__main__":
    main()
