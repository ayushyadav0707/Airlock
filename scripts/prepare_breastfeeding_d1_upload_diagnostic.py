"""Stage an approved diagnostic cohort through Airlock's upload normalizer."""

import argparse
import asyncio
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import PIL

from airlock.config import ROOT, load_images
from airlock.image_decode import canonical_shape
from airlock.images import ImageNormalizer


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def prepare(images: Path, source_manifest: Path, output: Path) -> None:
    source = source_manifest.read_bytes()
    references = json.loads(source)
    cases = references["cases"]
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected at least one approved diagnostic case")

    # The ephemeral demo enables the default image configuration at launch.
    config = replace(load_images({}), enabled=True)
    normalizer = ImageNormalizer(SimpleNamespace(images=config))
    images = images.resolve(strict=True)
    normalized_directory = images / "normalized"
    normalized_directory.mkdir()
    normalized_cases = []
    seen_sources = set()
    seen_normalized = set()
    for index, case in enumerate(cases, start=1):
        fixture = case["fixture"]
        original = (images / fixture).resolve(strict=True)
        if Path(fixture).name != fixture or original.parent != images:
            raise ValueError("Fixture must be a local file in the approved input directory")
        if original.stat().st_size > config.limits["max_upload_bytes"]:
            raise ValueError("Fixture exceeds the upload byte limit")
        original_bytes = original.read_bytes()
        original_sha256 = sha256(original_bytes)
        if original_sha256 != case["fixture_sha256"] or original_sha256 in seen_sources:
            raise ValueError(f"Unexpected or repeated source digest for case {index}")
        seen_sources.add(original_sha256)

        normalized = await normalizer.normalize(original_bytes)
        normalized_sha256 = sha256(normalized)
        if normalized_sha256 in seen_normalized:
            raise ValueError(f"Repeated canonical PNG digest for case {index}")
        seen_normalized.add(normalized_sha256)
        width, height = canonical_shape(normalized, config.limits)
        canonical_name = f"{index:03d}.png"
        with (normalized_directory / canonical_name).open("xb") as image:
            image.write(normalized)
        canonical_case = dict(case)
        canonical_case.update(
            fixture=canonical_name,
            fixture_sha256=normalized_sha256,
            source_fixture=fixture,
            source_fixture_sha256=original_sha256,
            normalized_width=width,
            normalized_height=height,
        )
        normalized_cases.append(canonical_case)
    report = {
        "date": references["date"],
        "scope": "Offline diagnostic inputs normalized by Airlock's upload decoder.",
        "dataset_version": references.get("dataset_version"),
        "source_references_sha256": sha256(source),
        "normalization": {
            "image_config_sha256": config.config_sha256,
            "config_enabled_for_demo": config.enabled,
            "limits": dict(config.limits),
            "image_normalizer_sha256": sha256((ROOT / "airlock/images.py").read_bytes()),
            "image_decode_sha256": sha256((ROOT / "airlock/image_decode.py").read_bytes()),
            "pillow_version": PIL.__version__,
            "preparation_script_sha256": sha256(Path(__file__).read_bytes()),
        },
        "cases": normalized_cases,
    }
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(f"Staged {len(normalized_cases)} canonical PNGs with the upload normalizer.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--normalized-manifest", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(prepare(args.images, args.references, args.normalized_manifest))


if __name__ == "__main__":
    main()
