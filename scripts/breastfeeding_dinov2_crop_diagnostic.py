"""Evaluate manually marked infant-care crops with DINOv2 offline."""

import argparse
import io
import json
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from airlock.config import ROOT, load_images
from airlock.image_decode import normalize
from scripts.breastfeeding_onnx_diagnostic import verify_file
from scripts.breastfeeding_siglip_classifier import (
    PENALTY,
    STEPS,
    digest,
    fit_classifier,
    validation_threshold,
    write_record,
)

MODEL_REVISION = "08c606e3123472a388efa59181b677d428f69bbd"
MODEL_HASH = "6266c3cd72db6953cecdcbfeab9422a9f783d96f1a4e296ba70ffbac43b54a18"
SIDE = 280
GRID = SIDE // 14
DIMENSION = 384
MEAN = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)
LABELS = {"breastfeeding", "skin_to_skin", "other_nonfeeding", "unclear"}


def load_cases(path: Path) -> tuple[list[dict], str]:
    data = path.read_bytes()
    cases = json.loads(data)["cases"]
    groups, seen_names, seen_hashes = {}, set(), set()
    for case in cases:
        name, group, split = case["file"], case["group"], case["split"]
        left, top, right, bottom = case["crop_percent"]
        if (
            name != Path(name).name
            or not name.endswith(".image")
            or name in seen_names
            or case["sha256"] in seen_hashes
            or not group
            or groups.setdefault(group, split) != split
            or case["expected"] not in LABELS
            or not (0 <= left < right <= 100 and 0 <= top < bottom <= 100)
        ):
            raise ValueError("Invalid crop case or overlapping study partitions")
        seen_names.add(name)
        seen_hashes.add(case["sha256"])
    if set(groups.values()) != {"fit", "validation", "fresh"}:
        raise ValueError("The diagnostic requires all three partitions")
    return cases, digest(data)


class DinoCrops:
    def __init__(self, model: Path) -> None:
        verify_file(model, MODEL_HASH)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.limits = load_images({}).limits

    def encode(self, data: bytes, crop_percent: list[int]) -> np.ndarray:
        with Image.open(io.BytesIO(normalize(data, self.limits)), formats=["PNG"]) as image:
            dimensions = image.size * 2
            box = tuple(
                round(size * p / 100) for size, p in zip(dimensions, crop_percent, strict=True)
            )
            crop = ImageOps.pad(
                image.crop(box), (SIDE, SIDE), Image.Resampling.BICUBIC, (124, 116, 104)
            )
        pixels = np.asarray(crop, dtype=np.float32) / 255
        pixels = ((pixels - MEAN) / STD).transpose(2, 0, 1)
        views = np.stack([pixels, pixels[:, :, ::-1]])
        tokens = self.session.run(["last_hidden_state"], {"pixel_values": views})[0]
        if tokens.shape != (2, GRID * GRID + 1, DIMENSION) or not np.isfinite(tokens).all():
            raise ValueError("Invalid DINOv2 patch output")
        patches = tokens[:, 1:].reshape(2, GRID, GRID, DIMENSION)
        inner = patches[:, GRID // 4 : -GRID // 4, GRID // 4 : -GRID // 4]
        vector = np.concatenate([patches.mean(axis=(0, 1, 2)), inner.mean(axis=(0, 1, 2))])
        length = np.linalg.norm(vector)
        if length <= 0:
            raise ValueError("Empty DINOv2 feature vector")
        return vector.astype(np.float64) / length


def encode_cases(encoder: DinoCrops, folder: Path, cases: list[dict]) -> np.ndarray:
    vectors = []
    for case in cases:
        path = folder / case["file"]
        if path.stat().st_size > encoder.limits["max_upload_bytes"]:
            raise ValueError("Oversized source image")
        data = path.read_bytes()
        if digest(data) != case["sha256"]:
            raise ValueError("Source image does not match frozen reference")
        vectors.append(encoder.encode(data, case["crop_percent"]))
    return np.stack(vectors)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("model", "media", "references", "report"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        raise ValueError("Choose a new report path")
    manifest, manifest_hash = load_cases(args.references)
    partitions = {
        split: [case for case in manifest if case["split"] == split]
        for split in ("fit", "validation", "fresh")
    }
    encoder = DinoCrops(args.model)
    fit = partitions["fit"]
    weights, bias = fit_classifier(
        encode_cases(encoder, args.media, fit),
        np.asarray([case["expected"] == "breastfeeding" for case in fit]),
    )
    validation = partitions["validation"]
    validation_scores = encode_cases(encoder, args.media, validation) @ weights + bias
    threshold = validation_threshold(
        validation_scores, np.asarray([case["expected"] == "breastfeeding" for case in validation])
    )
    metrics = {}
    for split, cases in (("validation", validation), ("fresh", partitions["fresh"])):
        scores = (
            validation_scores
            if split == "validation"
            else (encode_cases(encoder, args.media, cases) @ weights + bias)
        )
        metrics[split] = [
            {
                "file": case["file"],
                "expected": case["expected"],
                "type": case["type"],
                "score": float(score),
                "route": "breastfeeding_candidate" if score > threshold else "review",
            }
            for case, score in zip(cases, scores, strict=True)
        ]
    config = {
        "side": SIDE,
        "penalty": PENALTY,
        "steps": STEPS,
        "seed": None,
        "threshold_rule": "strictly above max(0, highest validation control score)",
        "features": "mean full and central patch tokens, pooled across flip views",
    }
    write_record(
        args.report,
        {
            "scope": "Manual-crop development diagnostic. No runtime verdict or A3 confirmation.",
            "date": args.references.stem.rsplit("_", 1)[-1],
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "runner_sha256": digest(Path(__file__).read_bytes()),
            "policy_sha256": digest((ROOT / "docs/CONTENT_POLICY.md").read_bytes()),
            "upload_config_sha256": digest((ROOT / "configs/images.yaml").read_bytes()),
            "config": config,
            "config_sha256": digest(json.dumps(config, sort_keys=True).encode()),
            "dataset_version": json.loads(args.references.read_bytes())["dataset_version"],
            "references_sha256": manifest_hash,
            "model_revision": MODEL_REVISION,
            "model_sha256": MODEL_HASH,
            "onnxruntime": ort.__version__,
            "provider": "CPUExecutionProvider",
            "fit_counts": dict(Counter(case["expected"] for case in fit)),
            "threshold": threshold,
            "cases": metrics,
        },
    )


if __name__ == "__main__":
    main()
