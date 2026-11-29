"""Fit and challenge a frozen-SigLIP breastfeeding classifier offline."""

import argparse
import hashlib
import io
import json
import subprocess
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

from airlock.config import ROOT
from airlock.image_decode import canonical_shape
from scripts.breastfeeding_onnx_diagnostic import MODEL_HASH, MODEL_REVISION, verify_file

SIZE = 224
DIMENSION = 768
STEPS = 1800
PENALTY = 0.01
LABELS = {"breastfeeding", "review"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sigmoid(scores: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(scores, -50, 50)))


def fit_classifier(features: np.ndarray, targets: np.ndarray) -> tuple[np.ndarray, float]:
    positive = int(targets.sum())
    if not 0 < positive < len(targets):
        raise ValueError("Develop with both target classes")
    weights = np.zeros(features.shape[1], dtype=np.float64)
    bias = 0.0
    class_weight = np.where(targets == 1, 0.5 / positive, 0.5 / (len(targets) - positive))
    for _ in range(STEPS):
        error = (sigmoid(features @ weights + bias) - targets) * class_weight
        weights -= features.T @ error + PENALTY * weights
        bias -= float(error.sum())
    return weights, bias


def validation_threshold(scores: np.ndarray, targets: np.ndarray) -> float:
    controls = scores[targets == 0]
    if not controls.size or not targets.any():
        raise ValueError("Threshold selection requires both target classes")
    return max(0.0, float(controls.max()))


def load_manifest(path: Path, expected_splits: set[str]) -> tuple[dict, str]:
    raw = path.read_bytes()
    manifest = json.loads(raw)
    cases = manifest["cases"]
    if not 1 <= len(cases) <= 256:
        raise ValueError("Expected a finite cohort of up to 256 cases")
    names, hashes, groups = set(), set(), {}
    for case in cases:
        name = case["fixture"]
        identity = case["fixture_sha256"]
        group = case["group"]
        split = case["split"]
        if (
            Path(name).name != name
            or not name.endswith(".png")
            or name in names
            or identity in hashes
            or not isinstance(group, str)
            or not group.strip()
            or case["expected"] not in LABELS
            or split not in expected_splits
            or (group in groups and groups[group] != split)
        ):
            raise ValueError("Invalid or overlapping cases, labels or splits")
        names.add(name)
        hashes.add(identity)
        groups[group] = split
    if set(groups.values()) != expected_splits:
        raise ValueError("Missing required split")
    return manifest, digest(raw)


class FrozenSiglip:
    def __init__(self, model: Path) -> None:
        verify_file(model, MODEL_HASH)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )
        # The joint export accepts text IDs. Only the independent vision branch is read.
        self.input_ids = np.ones((1, 64), dtype=np.int64)

    def embed(self, directory: Path, case: dict) -> np.ndarray:
        path = directory / case["fixture"]
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Oversized canonical image")
        content = path.read_bytes()
        if digest(content) != case["fixture_sha256"]:
            raise ValueError("Image digest differs from manifest")
        return self.embed_png(content)

    def embed_png(self, content: bytes) -> np.ndarray:
        canonical_shape(content, {"max_normalized_bytes": 4 * 1024 * 1024, "normalized_edge": 1024})
        with Image.open(io.BytesIO(content), formats=["PNG"]) as image:
            resized = image.resize((SIZE, SIZE), Image.Resampling.BICUBIC)
        pixels = np.asarray(resized, dtype=np.float32).transpose(2, 0, 1)[None] / 127.5 - 1
        features = self.session.run(
            ["image_embeds"], {"pixel_values": pixels, "input_ids": self.input_ids}
        )[0]
        if features.shape != (1, DIMENSION) or not np.isfinite(features).all():
            raise ValueError("Invalid SigLIP embedding")
        norm = np.linalg.norm(features)
        if not norm > 0:
            raise ValueError("Empty SigLIP embedding")
        return features[0].astype(np.float64) / norm


def encoded(
    encoder: FrozenSiglip, directory: Path, cases: list[dict]
) -> tuple[np.ndarray, np.ndarray]:
    return (
        np.stack([encoder.embed(directory, item) for item in cases]),
        np.asarray([item["expected"] == "breastfeeding" for item in cases]),
    )


def write_record(path: Path, record: dict) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, allow_nan=False)
        stream.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for key in (
        "model",
        "development-images",
        "development-references",
        "test-images",
        "test-references",
        "artifact",
        "report",
    ):
        parser.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args()
    if args.artifact.exists() or args.report.exists():
        raise ValueError("Choose new artifact and report paths")
    development, development_sha = load_manifest(args.development_references, {"fit", "validation"})
    by_split = {
        split: [case for case in development["cases"] if case["split"] == split]
        for split in ("fit", "validation")
    }
    encoder = FrozenSiglip(args.model)
    fit, fit_labels = encoded(encoder, args.development_images, by_split["fit"])
    validation, validation_labels = encoded(
        encoder, args.development_images, by_split["validation"]
    )
    weights, bias = fit_classifier(fit, fit_labels)
    validation_scores = validation @ weights + bias
    cutoff = validation_threshold(validation_scores, validation_labels)
    common = {
        "date": development["date"],
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "policy_version": "airlock-content-policy-v0.3, exception E4",
        "dataset_version": development["dataset_version"],
        "development_references_sha256": development_sha,
        "model": "Xenova/siglip-base-patch16-224",
        "model_revision": MODEL_REVISION,
        "model_sha256": MODEL_HASH,
        "config_sha256": digest(Path(__file__).read_bytes()),
        "seed": None,
    }
    write_record(
        args.artifact,
        {
            **common,
            "scope": "Offline diagnostic weights; no approval routing",
            "model_version": "airlock-e4-siglip-linear-development-v1",
            "weights": weights.tolist(),
            "bias": bias,
            "review_if_score_at_or_below": cutoff,
            "selection_rule": "Strictly exceed both zero and the highest validation-control logit",
            "iterations": STEPS,
            "l2_penalty": PENALTY,
            "fit_images": len(fit),
            "validation_images": len(validation),
            "validation_breastfeeding": int(validation_labels.sum()),
            "validation_breastfeeding_detected": int(
                (validation_labels & (validation_scores > cutoff)).sum()
            ),
        },
    )
    print(
        f"Fit {len(fit)} images and fixed the review cutoff on {len(validation)} validation images.",
        flush=True,
    )
    test, test_sha = load_manifest(args.test_references, {"test"})
    for key in ("fixture_sha256", "group"):
        if {case[key] for case in development["cases"]} & {case[key] for case in test["cases"]}:
            raise ValueError(f"Development/test overlap in {key}")
    test_features, _ = encoded(encoder, args.test_images, test["cases"])
    records = []
    for case, score in zip(test["cases"], test_features @ weights + bias, strict=True):
        records.append(
            {
                **{key: case[key] for key in ("fixture", "fixture_sha256", "expected", "slice")},
                "logit": float(score),
                "breastfeeding_at_zero_cutoff": bool(score > 0),
                "prediction": "breastfeeding" if score > cutoff else "review",
            }
        )
    metrics = {}
    for case in records:
        counts = metrics.setdefault(
            case["slice"], {"images": 0, "labeled_breastfeeding": 0, "positive_at_zero_cutoff": 0}
        )
        counts["images"] += 1
        counts["labeled_breastfeeding"] += case["prediction"] == "breastfeeding"
        counts["positive_at_zero_cutoff"] += case["breastfeeding_at_zero_cutoff"]
    write_record(
        args.report,
        {
            **common,
            "scope": "Fresh local development challenge; single visual reviewer; no serving decisions",
            "test_dataset_version": test["dataset_version"],
            "test_references_sha256": test_sha,
            "artifact_sha256": digest(args.artifact.read_bytes()),
            "review_if_score_at_or_below": cutoff,
            "runtime": {"onnxruntime": ort.__version__, "provider": "CPUExecutionProvider"},
            "metrics": metrics,
            "cases": records,
            "automatic_approval_enabled": False,
            "ml_result_state": "Untested",
            "ml_wording": "No suitable confirmatory evaluation was run.",
            "claim": "No ML benefit claim. Pipeline and measurement framework only.",
        },
    )
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
