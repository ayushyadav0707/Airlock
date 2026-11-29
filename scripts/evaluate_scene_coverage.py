"""Compare two local scene-preview classifiers against fixed web references."""

import argparse
import io
import json
from collections import Counter
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image

from airlock.image_decode import normalize
from scripts.breastfeeding_siglip_classifier import FrozenSiglip, digest, write_record
from scripts.preview_image_scene import (
    artwork_contact_views,
    artwork_detail_views,
    check_scene_artifact,
    describe_embeddings,
)
from scripts.scene_preview_site import ENCODER, RESERVE
from scripts.train_image_scene import center_crop_image


def evaluate_scene_coverage(
    baseline: Path, candidate: Path, model_report: Path, manifest: Path, copies: Path, report: Path
) -> None:
    base_raw = baseline.read_bytes()
    candidate_raw = candidate.read_bytes()
    previous = json.loads(base_raw)
    revised = json.loads(candidate_raw)
    metadata = json.loads(model_report.read_bytes())
    reserve_raw = RESERVE.read_bytes()
    manifest_raw = manifest.read_bytes()
    references = json.loads(manifest_raw)
    if (
        digest(candidate_raw) != metadata["artifact_sha256"]
        or metadata["model_version"] != revised["model_version"]
        or previous["center_view"] != revised["center_view"]
        or any(
            model["reserved_manifest_sha256"] != digest(reserve_raw)
            for model in (previous, revised)
        )
    ):
        raise ValueError("Model, evaluation views or reserve do not match")
    limits = check_scene_artifact(previous)
    check_scene_artifact(revised)
    reserve = json.loads(reserve_raw)["rows"]
    blocked = {
        row[key] for row in reserve for key in ("sha256", "source_image_sha256") if key in row
    }
    if report.exists():
        raise ValueError("Choose a new results path")

    encoder = FrozenSiglip(ENCODER)
    results = []
    for row in references["cases"]:
        sha = row["sha256"]
        label = row["label"]
        if (
            len(sha) != 64
            or set(sha) - set("0123456789abcdef")
            or sha in blocked
            or label not in previous["labels"]
        ):
            raise ValueError("Invalid, duplicate or reserved reference")
        raw = (copies / f"{sha}.img").read_bytes()
        if digest(raw) != sha:
            raise ValueError("Reference copy differs from its verified hash")
        canonical = normalize(raw, limits)
        with Image.open(io.BytesIO(canonical), formats=["PNG"]) as image:
            buffer = io.BytesIO()
            center_crop_image(image, previous["center_view"]["trim_divisor"]).save(
                buffer, format="PNG"
            )
        center = buffer.getvalue()
        details = artwork_detail_views(canonical)
        contacts = artwork_contact_views(canonical)
        hashes = tuple(map(digest, (canonical, center, *details, *contacts)))
        if blocked.intersection(hashes) or tuple(row["view_sha256"]) != hashes:
            raise ValueError("Reference views are reserved, duplicated or differ from the manifest")
        blocked.update((sha, *hashes))

        embed = cache(encoder.embed_png)
        full_features, center_features = embed(canonical), embed(center)
        judgments = {}
        for version, model in (("baseline", previous), ("candidate", revised)):
            judgments[version] = describe_embeddings(
                model,
                full_features,
                center_features,
                detail_embeddings=lambda: np.stack([embed(view) for view in details]),
                contact_embeddings=lambda: np.stack([embed(view) for view in contacts]),
            )
        results.append({**row, **judgments})
        print(f"Scored {row['id']}", flush=True)

    summaries = {}
    for cohort in sorted({row["cohort"] for row in results}):
        cases = [row for row in results if row["cohort"] == cohort]
        summaries[cohort] = {}
        for version in ("baseline", "candidate"):
            total = Counter(row["label"] for row in cases)
            matches = Counter(
                row["label"] for row in cases if row[version]["scene"] == row["label"]
            )
            reviews = Counter(row["label"] for row in cases if row[version]["needs_review"])
            summaries[cohort][version] = {
                label: {"total": count, "correct": matches[label], "needs_review": reviews[label]}
                for label, count in sorted(total.items())
            }
    write_record(
        report,
        {
            "date": references["date"],
            "base_commit": metadata["base_commit"],
            "evaluation_dataset_version": references["dataset_version"],
            "dataset_version": metadata["dataset_version"],
            "seed": metadata["seed"],
            "policy_version": metadata["policy_version"],
            "model_version": revised["model_version"],
            "baseline_model_version": previous["model_version"],
            "manifest_sha256": digest(manifest_raw),
            "artifact_sha256": digest(candidate_raw),
            "baseline_artifact_sha256": digest(base_raw),
            "config_sha256": metadata["run_config_sha256"],
            "reserved_manifest_sha256": digest(reserve_raw),
            "reserved_image_count": len(reserve),
            "reserved_images_read_or_scored": 0,
            "scope": "Local scene-label diagnostic. Exposure is a separate check.",
            "summary": summaries,
            "cases": results,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "model-report", "manifest", "copies", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    evaluate_scene_coverage(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
