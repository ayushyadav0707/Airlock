"""One-command mock-score development rehearsal; never a real study or ML claim."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from airlock import evaluation, modeling
from airlock.config import ROOT, StrictLoader
from scripts.validation_prep import encoded


def mock_rows(split: str, count: int) -> list[dict]:
    """Generate score metadata only. Labels are fictional workflow outcomes."""
    rows = []
    for i in range(count):
        positive = i % 2
        label = "VIOLATION" if positive else "ALLOW"
        rows.append(
            {
                "item_id": f"{split}-{i}",
                "cluster_id": f"{split}-cluster-{i}",
                "origin_group": f"{split}-origin-{i}",
                "near_duplicate_group": None,
                "video_id": None,
                "media_sha256": hashlib.sha256(f"mock-metadata-{split}-{i}".encode()).hexdigest(),
                "source_id": "synthetic-mock-scores",
                "split": split,
                "label": label,
                "initial_labels": [label, label],
                "initial_disagreement": False,
                "adjudicated_label": label,
                "adjudication_status": "agreed",
                "slices": [],
                "features": {
                    "nudenet_explicit": 0.2 + 0.6 * (1 - positive if i % 7 == 0 else positive),
                    "openai_sexual": 0.1 + 0.8 * positive if i % 5 else 0.5,
                    "falconsai_nsfw": 0.3 + 0.4 * positive,
                },
            }
        )
    return rows


def rehearse() -> dict:
    raw = (ROOT / "configs/model_rehearsal.yaml").read_bytes()
    options = yaml.load(raw, Loader=StrictLoader)
    if (
        not isinstance(options, dict)
        or set(options)
        != {
            "schema_version",
            "rows_per_split",
            "targets",
            "bin_edges",
            "prevalence",
            "bootstrap_replicates",
            "min_clusters",
            "thresholds",
        }
        or type(options["schema_version"]) is not int
        or options["schema_version"] != 1
        or type(options["rows_per_split"]) is not int
        or not 8 <= options["rows_per_split"] <= 100
        or type(options["bootstrap_replicates"]) is not int
        or not 2 <= options["bootstrap_replicates"] <= 200
    ):
        raise ValueError("Invalid mock rehearsal configuration")
    config = yaml.load((ROOT / "configs/model_development.yaml").read_bytes(), Loader=StrictLoader)
    # The rehearsal retains actual versioned optimization/feature settings while
    # limiting threshold bootstrap work for synthetic workflow acceptance.
    config["thresholds"] = options["thresholds"]
    train, calibration, validation = [
        mock_rows(split, options["rows_per_split"])
        for split in ("train", "calibration", "validation")
    ]
    artifact = modeling.develop(
        train,
        calibration,
        validation,
        config=config,
        targets=options["targets"],
        comparator_rows=[{**row, "out_of_fold": True} for row in train],
        provenance={"dataset_version": "synthetic-mock-score-metadata-v1", "synthetic_only": True},
    )
    models = artifact["payload"]["systems"]
    systems = {}
    for name, system in models.items():
        scores = modeling.score_rows(artifact, validation, system=name)
        systems[name] = [
            {**row, "score": score, "verdict": modeling.verdict(score, system["thresholds"])}
            for row, score in zip(validation, scores)
        ]
    options_ci = {
        "prevalence": options["prevalence"],
        "bin_edges": options["bin_edges"],
        "replicates": options["bootstrap_replicates"],
        "confidence": 0.95,
        "min_clusters": options["min_clusters"],
        "seed": config["seed"],
    }
    analyses = {
        name: evaluation.paired_bootstrap(rows, systems["single_detector"], **options_ci)
        for name, rows in systems.items()
    }
    return {
        "schema_version": 1,
        "date": datetime.now(timezone.utc).isoformat(),
        "status": "PASSED",
        "scope": "feasibility, not evidence; generated mock-score metadata, not real media labels or detector accuracy",
        "dataset_versions": ["synthetic-mock-score-metadata-v1"],
        "seed": config["seed"],
        "rehearsal_config_sha256": hashlib.sha256(raw).hexdigest(),
        "model_artifact": artifact,
        "validation_arithmetic": analyses,
        "serving_authorized": False,
        "canonical_study_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
        "limitations": [
            "Synthetic score relationships and toy targets are not owner risk decisions or empirical model evidence.",
            "Threshold bounds are adaptive exploratory development, not simultaneous or confirmatory coverage.",
            "No canonical instruction/gate freeze, study admission, real inference, media acquisition or automatic enablement.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rehearsal", action="store_true", required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report and args.report.exists():
        parser.error("Use a new report path")
    report = rehearse()
    if args.report:
        with args.report.open("xb") as stream:
            stream.write(encoded(report))
    print(
        json.dumps(
            {
                "status": report["status"],
                "scope": report["scope"],
                "canonical_study_result_state": "Untested",
            }
        )
    )


if __name__ == "__main__":
    main()
