"""Deterministic offline score development, never serving authorization.

Only detector score vectors are admitted as features. Fit/calibration/selection
refuse locked or held-out material. Pure fixed-artifact inference has no label or
split access and may be called by an independently guarded evaluation runner.
Development bounds are exploratory cluster-bootstrap bounds, not confirmation.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import re
from collections import defaultdict
from typing import Any

FEATURES = frozenset({"nudenet_explicit", "openai_sexual", "falconsai_nsfw"})
GROUPS = ("cluster_id", "origin_group", "near_duplicate_group", "video_id", "media_sha256")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._:-]{0,127}\Z")
KIND = "offline_model_development"
BOUND_METHOD = "exploratory stratified dependence-cluster bootstrap percentile lower bound"
BOUND_LIMITATIONS = (
    "Adaptive development selection; no simultaneous-coverage or confirmation claim."
)


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def number(value: Any, low: float, high: float) -> float:
    if type(value) not in (int, float):
        raise ValueError("INVALID_MODEL_NUMBER")
    try:
        valid = math.isfinite(value) and low <= value <= high
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError("INVALID_MODEL_NUMBER")
    return float(value)


def validate_config(config: dict) -> dict:
    expected = {
        "schema_version",
        "features",
        "optimizer",
        "calibration",
        "thresholds",
        "seed",
        "max_rows_per_split",
    }
    if (
        not isinstance(config, dict)
        or set(config) != expected
        or type(config["schema_version"]) is not int
        or config["schema_version"] != 1
    ):
        raise ValueError("INVALID_MODEL_CONFIG")
    features = config["features"]
    if (
        not isinstance(features, list)
        or not features
        or any(not isinstance(x, str) or x not in FEATURES for x in features)
        or len(features) != len(set(features))
    ):
        raise ValueError("DETECTOR_ONLY_FEATURES_REQUIRED")
    optimizer = config["optimizer"]
    if not isinstance(optimizer, dict) or set(optimizer) != {"iterations", "learning_rate", "l2"}:
        raise ValueError("INVALID_OPTIMIZER")
    if type(optimizer["iterations"]) is not int or not 1 <= optimizer["iterations"] <= 10000:
        raise ValueError("INVALID_OPTIMIZER")
    number(optimizer["learning_rate"], 1e-6, 1)
    number(optimizer["l2"], 0, 10)
    thresholds = config["thresholds"]
    if not isinstance(thresholds, dict) or set(thresholds) != {
        "grid_intervals",
        "bootstrap_replicates",
        "min_dependence_clusters",
    }:
        raise ValueError("INVALID_THRESHOLD_CONFIG")
    for key, low, high in (
        ("grid_intervals", 2, 100),
        ("bootstrap_replicates", 20, 10000),
        ("min_dependence_clusters", 2, 10000),
    ):
        if type(thresholds[key]) is not int or not low <= thresholds[key] <= high:
            raise ValueError("INVALID_THRESHOLD_CONFIG")
    if (
        config["calibration"] != "isotonic_pava"
        or type(config["seed"]) is not int
        or not 0 <= config["seed"] <= 2**32 - 1
    ):
        raise ValueError("INVALID_MODEL_CONFIG")
    if (
        type(config["max_rows_per_split"]) is not int
        or not 2 <= config["max_rows_per_split"] <= 10000
    ):
        raise ValueError("INVALID_MODEL_CONFIG")
    return copy.deepcopy(config)


def validate_targets(targets: dict) -> dict:
    fields = {
        "target_flagging_recall",
        "target_precision_auto_reject",
        "confidence",
        "min_reject_items",
    }
    if not isinstance(targets, dict) or set(targets) != fields:
        raise ValueError("EXPLICIT_OPERATING_TARGETS_REQUIRED")
    for field in fields - {"min_reject_items"}:
        number(targets[field], 1e-6, 1 - 1e-6)
    if (
        type(targets["min_reject_items"]) is not int
        or not 1 <= targets["min_reject_items"] <= 10000
    ):
        raise ValueError("INVALID_REJECTION_SUPPORT")
    return copy.deepcopy(targets)


def vector(features: dict, names: list[str]) -> list[float]:
    if not isinstance(features, dict) or set(features) != set(names):
        raise ValueError("EXACT_DETECTOR_FEATURE_VECTOR_REQUIRED")
    return [number(features[name], 0, 1) for name in names]


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("INVALID_DEVELOPMENT_IDENTITY")
    return value


def prepare_rows(rows: list[dict], split: str, config: dict, held_out_sources=()) -> list[dict]:
    if not isinstance(rows, list) or not 2 <= len(rows) <= config["max_rows_per_split"]:
        raise ValueError("DEVELOPMENT_ROWS_REQUIRED")
    prepared = []
    seen = set()
    for row in rows:
        if (
            not isinstance(row, dict)
            or row.get("split") != split
            or row.get("held_out", False) is not False
            or row.get("touched_for_selection", False) is not False
        ):
            raise ValueError("DEVELOPMENT_SPLIT_REFUSED")
        item = _identifier(row.get("item_id"))
        source = _identifier(row.get("source_id"))
        cluster = _identifier(row.get("cluster_id"))
        if item in seen or source in held_out_sources:
            raise ValueError("DUPLICATE_OR_HELD_OUT_ROW")
        seen.add(item)
        label = row.get("label")
        if label not in ("ALLOW", "VIOLATION"):
            raise ValueError("RESOLVED_BINARY_LABEL_REQUIRED")
        groups = {"cluster_id": cluster}
        for key in GROUPS[1:]:
            value = row.get(key)
            if (
                key == "media_sha256"
                and value is not None
                and (not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value))
            ):
                raise ValueError("INVALID_MEDIA_IDENTITY")
            groups[key] = _identifier(value) if value is not None else None
        prepared.append(
            {
                "item_id": item,
                "source_id": source,
                "split": split,
                "label": label,
                "features": dict(
                    zip(config["features"], vector(row.get("features"), config["features"]))
                ),
                **groups,
            }
        )
    if {row["label"] for row in prepared} != {"ALLOW", "VIOLATION"}:
        raise ValueError("BOTH_DEVELOPMENT_CLASSES_REQUIRED")
    return sorted(prepared, key=lambda row: row["item_id"])


def assert_split_isolation(splits: list[list[dict]]) -> None:
    identities: dict[tuple[str, str], int] = {}
    for split_index, rows in enumerate(splits):
        for row in rows:
            for key in ("item_id", *GROUPS):
                value = row.get(key)
                if value is not None:
                    identity = (key, value)
                    previous = identities.setdefault(identity, split_index)
                    if previous != split_index:
                        raise ValueError("DEVELOPMENT_DEPENDENCE_LEAKAGE")


def group_inventory(rows: list[dict]) -> dict:
    return {key: sorted({row[key] for row in rows if row.get(key) is not None}) for key in GROUPS}


def dependence_clusters(rows: list[dict]) -> list[list[int]]:
    parents = list(range(len(rows)))

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    previous = {}
    for index, row in enumerate(rows):
        for key in GROUPS:
            value = row.get(key)
            if value is not None:
                identity = (key, value)
                if identity in previous:
                    parents[find(index)] = find(previous[identity])
                previous[identity] = index
    groups = defaultdict(list)
    for index in range(len(rows)):
        groups[find(index)].append(index)
    return sorted(groups.values(), key=lambda members: members[0])


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1 / (1 + math.exp(-value))
    exponent = math.exp(value)
    return exponent / (1 + exponent)


def _fit_logistic(rows: list[dict], names: list[str], optimizer: dict) -> list[float]:
    vectors = [[1.0, *vector(row["features"], names)] for row in rows]
    labels = [int(row["label"] == "VIOLATION") for row in rows]
    weights = [0.0] * (len(names) + 1)
    for _ in range(optimizer["iterations"]):
        gradient = [0.0] * len(weights)
        for values, label in zip(vectors, labels):
            error = _sigmoid(sum(w * x for w, x in zip(weights, values))) - label
            for index, value in enumerate(values):
                gradient[index] += error * value
        weights = [
            weight
            - optimizer["learning_rate"]
            * (gradient[index] / len(rows) + (optimizer["l2"] * weight if index else 0))
            for index, weight in enumerate(weights)
        ]
    return weights


def isotonic_fit(scores: list[float], labels: list[int]) -> dict:
    """PAVA with equal-score groups combined before adjacent pooling."""
    grouped = defaultdict(list)
    for score, label in zip(scores, labels):
        grouped[score].append(label)
    blocks = []
    for score in sorted(grouped):
        labels_at_score = grouped[score]
        blocks.append([score, sum(labels_at_score), len(labels_at_score)])
        while len(blocks) >= 2 and blocks[-2][1] / blocks[-2][2] > blocks[-1][1] / blocks[-1][2]:
            right, left = blocks.pop(), blocks.pop()
            blocks.append([right[0], left[1] + right[1], left[2] + right[2]])
    return {
        "method": "isotonic_pava",
        "upper_bounds": [b[0] for b in blocks],
        "values": [b[1] / b[2] for b in blocks],
    }


def _raw(system: dict, features: dict, names: list[str]) -> float:
    values = vector(features, names)
    kind = system["kind"]
    if kind == "single":
        return values[names.index(system["feature"])]
    if kind == "max":
        return max(values)
    if kind == "mean":
        return sum(values) / len(values)
    if kind == "logistic":
        return _sigmoid(
            system["weights"][0] + sum(w * x for w, x in zip(system["weights"][1:], values))
        )
    raise ValueError("UNKNOWN_MODEL_SYSTEM")


def _calibrated(system: dict, score: float) -> float:
    calibration = system["calibration"]
    if calibration["method"] == "identity":
        return score
    for upper, value in zip(calibration["upper_bounds"], calibration["values"]):
        if score <= upper:
            return value
    return calibration["values"][-1]


def _resamples(rows: list[dict], config: dict) -> tuple[list[list[int]], int]:
    clusters = dependence_clusters(rows)
    strata = defaultdict(list)
    for cluster in clusters:
        composition = tuple(sorted({rows[index]["label"] for index in cluster}))
        strata[composition].append(cluster)
    # Each stratum can draw its largest component for every slot.
    max_sample_rows = sum(len(members) * max(map(len, members)) for members in strata.values())
    limits = config["thresholds"]
    sample_work = max_sample_rows * limits["bootstrap_replicates"]
    if sample_work > 1_000_000:
        raise ValueError("BOOTSTRAP_WORK_BOUND_EXCEEDED")
    if sample_work * (limits["grid_intervals"] + 1) > 20_000_000:
        raise ValueError("THRESHOLD_WORK_BOUND_EXCEEDED")
    rng = random.Random(config["seed"])
    samples = []
    for _ in range(limits["bootstrap_replicates"]):
        sample = []
        for composition in sorted(strata):
            members = strata[composition]
            for _ in members:
                sample.extend(rng.choice(members))
        samples.append(sample)
    return samples, len(clusters)


def _lower(values: list[float | None], confidence: float) -> float | None:
    if not values or any(value is None for value in values):
        return None
    ordered = sorted(values)
    if ordered[0] == ordered[-1]:
        return None  # A zero-event/zero-width percentile distribution proves no certainty.
    return ordered[max(0, math.ceil((1 - confidence) * len(ordered)) - 1)]


def select_thresholds(rows: list[dict], scores: list[float], config: dict, targets: dict) -> dict:
    """Same selection for every system; cluster bounds remain exploratory."""
    config, targets = validate_config(config), validate_targets(targets)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError("DEVELOPMENT_ROWS_REQUIRED")
    split = rows[0].get("split")
    if split not in {"validation", "train"} or (
        split == "train" and any(row.get("out_of_fold") is not True for row in rows)
    ):
        raise ValueError("THRESHOLD_SELECTION_SPLIT_REFUSED")
    prepared = prepare_rows(rows, split, config)
    if not isinstance(scores, list) or len(scores) != len(rows):
        raise ValueError("THRESHOLD_SCORE_ALIGNMENT_INVALID")
    by_item = {row["item_id"]: number(score, 0, 1) for row, score in zip(rows, scores)}
    rows, scores = prepared, [by_item[row["item_id"]] for row in prepared]
    samples, cluster_count = _resamples(rows, config)
    enough = cluster_count >= config["thresholds"]["min_dependence_clusters"]
    grid = [
        index / config["thresholds"]["grid_intervals"]
        for index in range(config["thresholds"]["grid_intervals"] + 1)
    ]
    labels = [row["label"] == "VIOLATION" for row in rows]
    positives = sum(labels)
    approve_suggestion = None
    approve = None
    recall_lower = None
    for threshold in grid:
        recall = (
            sum(label and score > threshold for label, score in zip(labels, scores)) / positives
        )
        if recall >= targets["target_flagging_recall"]:
            approve_suggestion = threshold
            values = [
                sum(labels[i] and scores[i] > threshold for i in sample)
                / sum(labels[i] for i in sample)
                for sample in samples
            ]
            lower = _lower(values, targets["confidence"]) if enough else None
            if lower is not None and lower >= targets["target_flagging_recall"]:
                approve, recall_lower = threshold, lower
    reject_suggestion = None
    reject = None
    precision_lower = None
    minimum = approve if approve is not None else -1
    for threshold in grid:
        if threshold <= minimum:
            continue
        indices = [i for i, score in enumerate(scores) if score >= threshold]
        if len(indices) < targets["min_reject_items"]:
            continue
        precision = sum(labels[i] for i in indices) / len(indices)
        if precision < targets["target_precision_auto_reject"]:
            continue
        if reject_suggestion is None:
            reject_suggestion = threshold
        values = []
        for sample in samples:
            selected = [i for i in sample if scores[i] >= threshold]
            values.append(sum(labels[i] for i in selected) / len(selected) if selected else None)
        lower = _lower(values, targets["confidence"]) if enough else None
        if lower is not None and lower >= targets["target_precision_auto_reject"]:
            reject, precision_lower = threshold, lower
            break
    return {
        "t_approve": approve,
        "t_reject": reject,
        "approve_enabled": approve is not None,
        "auto_reject_enabled": reject is not None,
        "suggested_t_approve": approve_suggestion,
        "suggested_t_reject": reject_suggestion,
        "recall_lower_bound": recall_lower,
        "precision_lower_bound": precision_lower,
        "dependence_clusters": cluster_count,
        "bound_method": BOUND_METHOD,
        "bound_limitations": BOUND_LIMITATIONS,
        "serving_authorized": False,
    }


def verdict(score: float, thresholds: dict) -> str:
    score = number(score, 0, 1)
    if thresholds["auto_reject_enabled"] and score >= thresholds["t_reject"]:
        return "REJECT"
    if thresholds["approve_enabled"] and score <= thresholds["t_approve"]:
        return "APPROVE"
    return "HOLD"


def develop(
    train_rows: list[dict],
    calibration_rows: list[dict],
    validation_rows: list[dict],
    *,
    config: dict,
    targets: dict,
    held_out_sources=(),
    comparator_rows: list[dict] | None = None,
    provenance: dict | None = None,
) -> dict:
    config, targets = validate_config(config), validate_targets(targets)
    if provenance is not None and not isinstance(provenance, dict):
        raise ValueError("DECLARED_PROVENANCE_MUST_BE_MAPPING")
    if not isinstance(held_out_sources, (list, tuple, set, frozenset)):
        raise ValueError("HELD_OUT_SOURCE_DECLARATION_REQUIRED")
    held_out_sources = sorted({_identifier(source) for source in held_out_sources})
    train = prepare_rows(train_rows, "train", config, held_out_sources)
    calibration = prepare_rows(calibration_rows, "calibration", config, held_out_sources)
    validation = prepare_rows(validation_rows, "validation", config, held_out_sources)
    assert_split_isolation([train, calibration, validation])
    names = config["features"]
    weights = _fit_logistic(train, names, config["optimizer"])
    systems = {"single_" + feature: {"kind": "single", "feature": feature} for feature in names}
    systems.update(
        {
            "baseline_max": {"kind": "max"},
            "baseline_mean": {"kind": "mean"},
            "airlock_core": {"kind": "logistic", "weights": weights},
            "airlock_uncalibrated": {"kind": "logistic", "weights": weights},
        }
    )
    for name, system in systems.items():
        raw = [_raw(system, row["features"], names) for row in calibration]
        system["calibration"] = (
            {"method": "identity"}
            if name == "airlock_uncalibrated"
            else isotonic_fit(raw, [int(row["label"] == "VIOLATION") for row in calibration])
        )
        scores = [_calibrated(system, _raw(system, row["features"], names)) for row in validation]
        system["thresholds"] = select_thresholds(validation, scores, config, targets)
    comparator = None
    comparator_identity = None
    oof = []
    if comparator_rows is not None:
        if not isinstance(comparator_rows, list) or any(
            not isinstance(row, dict) or row.get("out_of_fold") is not True
            for row in comparator_rows
        ):
            raise ValueError("OUT_OF_FOLD_COMPARATOR_PREDICTIONS_REQUIRED")
        oof = prepare_rows(comparator_rows, "train", config, held_out_sources)
        assert_split_isolation([oof, calibration, validation])
        ranks = []
        for name, system in systems.items():
            if not name.startswith("single_"):
                continue
            scores = [_calibrated(system, _raw(system, row["features"], names)) for row in oof]
            # OOF development selection uses the identical threshold procedure.
            thresholds = select_thresholds(
                [{**row, "out_of_fold": True} for row in oof], scores, config, targets
            )
            actions = [verdict(score, thresholds) for score in scores]
            negatives = [i for i, row in enumerate(oof) if row["label"] == "ALLOW"]
            fpr = sum(actions[i] != "APPROVE" for i in negatives) / len(negatives)
            hold = actions.count("HOLD") / len(actions)
            ranks.append((fpr, hold, name))
        comparator = min(ranks)[2]
        systems["single_detector"] = copy.deepcopy(systems[comparator])
        comparator_identity = digest(oof)
    payload = {
        "config": config,
        "targets": targets,
        "systems": systems,
        "selected_comparator": comparator,
        "provenance": {
            "split_sha256": {
                "train": digest(train),
                "calibration": digest(calibration),
                "validation": digest(validation),
            },
            "split_item_count": {
                "train": len(train),
                "calibration": len(calibration),
                "validation": len(validation),
            },
            "split_item_ids": {
                name: [row["item_id"] for row in part]
                for name, part in (
                    ("train", train),
                    ("calibration", calibration),
                    ("validation", validation),
                )
            },
            "split_dependence_groups": {
                name: group_inventory(part)
                for name, part in (
                    ("train", train),
                    ("calibration", calibration),
                    ("validation", validation),
                )
            },
            "split_source_ids": {
                name: sorted({row["source_id"] for row in part})
                for name, part in (
                    ("train", train),
                    ("calibration", calibration),
                    ("validation", validation),
                )
            },
            "held_out_source_ids": sorted(held_out_sources),
            "comparator_oof_sha256": comparator_identity,
            "comparator_oof_item_ids": [row["item_id"] for row in oof],
            "comparator_oof_dependence_groups": group_inventory(oof),
            "declared": copy.deepcopy(provenance or {}),
            "calibration_split": "calibration",
            "threshold_split": "validation",
            "account_source_identity_features": False,
        },
    }
    artifact = {
        "schema_version": 1,
        "kind": KIND,
        "scope": "feasibility, not evidence",
        "serving_authorized": False,
        "payload": payload,
    }
    artifact["sha256"] = digest(artifact)
    return load_artifact(artifact)


def load_artifact(value: dict) -> dict:
    if not isinstance(value, dict) or set(value) != {
        "schema_version",
        "kind",
        "scope",
        "serving_authorized",
        "payload",
        "sha256",
    }:
        raise ValueError("INVALID_MODEL_ARTIFACT")
    unsigned = {key: entry for key, entry in value.items() if key != "sha256"}
    if (
        value["sha256"] != digest(unsigned)
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or value["kind"] != KIND
        or value["scope"] != "feasibility, not evidence"
        or value["serving_authorized"] is not False
    ):
        raise ValueError("MODEL_ARTIFACT_IDENTITY_MISMATCH")
    payload = value["payload"]
    if not isinstance(payload, dict) or set(payload) != {
        "config",
        "targets",
        "systems",
        "selected_comparator",
        "provenance",
    }:
        raise ValueError("INVALID_MODEL_PAYLOAD")
    config = validate_config(payload["config"])
    targets = validate_targets(payload["targets"])
    names = config["features"]
    systems = payload["systems"]
    expected = {"single_" + feature for feature in names} | {
        "baseline_max",
        "baseline_mean",
        "airlock_core",
        "airlock_uncalibrated",
    }
    comparator = payload["selected_comparator"]
    if comparator is not None:
        if not isinstance(comparator, str) or comparator not in {
            "single_" + feature for feature in names
        }:
            raise ValueError("INVALID_COMPARATOR")
        expected.add("single_detector")
    if not isinstance(systems, dict) or set(systems) != expected:
        raise ValueError("INVALID_SYSTEM_INVENTORY")
    provenance = payload["provenance"]
    provenance_fields = {
        "split_sha256",
        "split_item_count",
        "split_item_ids",
        "split_dependence_groups",
        "split_source_ids",
        "held_out_source_ids",
        "comparator_oof_sha256",
        "comparator_oof_item_ids",
        "comparator_oof_dependence_groups",
        "declared",
        "calibration_split",
        "threshold_split",
        "account_source_identity_features",
    }
    if (
        not isinstance(provenance, dict)
        or set(provenance) != provenance_fields
        or not isinstance(provenance["declared"], dict)
        or provenance["calibration_split"] != "calibration"
        or provenance["threshold_split"] != "validation"
        or provenance["account_source_identity_features"] is not False
    ):
        raise ValueError("INVALID_FIT_PROVENANCE")
    if not isinstance(provenance["split_sha256"], dict) or set(provenance["split_sha256"]) != {
        "train",
        "calibration",
        "validation",
    }:
        raise ValueError("INVALID_SPLIT_PROVENANCE")
    if not isinstance(provenance["split_item_count"], dict) or set(
        provenance["split_item_count"]
    ) != {"train", "calibration", "validation"}:
        raise ValueError("INVALID_SPLIT_PROVENANCE")
    for split in ("train", "calibration", "validation"):
        value_hash = provenance["split_sha256"][split]
        count = provenance["split_item_count"][split]
        if (
            not isinstance(value_hash, str)
            or not re.fullmatch(r"[a-f0-9]{64}", value_hash)
            or type(count) is not int
            or not 2 <= count <= config["max_rows_per_split"]
        ):
            raise ValueError("INVALID_SPLIT_PROVENANCE")
    held = provenance["held_out_source_ids"]
    if (
        not isinstance(held, list)
        or any(not isinstance(source, str) for source in held)
        or held != sorted(set(held))
    ):
        raise ValueError("INVALID_HELD_OUT_PROVENANCE")
    for source in held:
        _identifier(source)
    split_names = ("train", "calibration", "validation")
    for field in ("split_item_ids", "split_dependence_groups", "split_source_ids"):
        if not isinstance(provenance[field], dict) or set(provenance[field]) != set(split_names):
            raise ValueError("INVALID_SPLIT_MEMBERSHIP_PROVENANCE")

    def identifiers(values, *, media=False):
        if (
            not isinstance(values, list)
            or any(not isinstance(value, str) for value in values)
            or values != sorted(set(values))
        ):
            raise ValueError("INVALID_MEMBERSHIP_IDENTITIES")
        for item in values:
            _identifier(item)
            if media and not re.fullmatch(r"[a-f0-9]{64}", item):
                raise ValueError("INVALID_MEDIA_IDENTITY")

    def groups(group_values):
        if not isinstance(group_values, dict) or set(group_values) != set(GROUPS):
            raise ValueError("INVALID_GROUP_MEMBERSHIP_PROVENANCE")
        for group, values in group_values.items():
            identifiers(values, media=group == "media_sha256")

    seen_items, seen_groups = set(), {group: set() for group in GROUPS}
    for split in split_names:
        items = provenance["split_item_ids"][split]
        sources = provenance["split_source_ids"][split]
        members = provenance["split_dependence_groups"][split]
        identifiers(items)
        identifiers(sources)
        groups(members)
        if (
            len(items) != provenance["split_item_count"][split]
            or not sources
            or set(sources) & set(held)
            or seen_items & set(items)
        ):
            raise ValueError("INVALID_SPLIT_MEMBERSHIP_PROVENANCE")
        seen_items.update(items)
        for group, values in members.items():
            if seen_groups[group] & set(values) or len(values) > len(items):
                raise ValueError("PROVENANCE_DEPENDENCE_LEAKAGE")
            seen_groups[group].update(values)
    oof_ids = provenance["comparator_oof_item_ids"]
    oof_groups = provenance["comparator_oof_dependence_groups"]
    identifiers(oof_ids)
    groups(oof_groups)
    if comparator is None and (oof_ids or any(oof_groups.values())):
        raise ValueError("UNEXPECTED_OOF_MEMBERSHIP")
    if comparator is not None and not 2 <= len(oof_ids) <= config["max_rows_per_split"]:
        raise ValueError("INVALID_OOF_MEMBERSHIP")
    for split in ("calibration", "validation"):
        if set(oof_ids) & set(provenance["split_item_ids"][split]) or any(
            set(oof_groups[group]) & set(provenance["split_dependence_groups"][split][group])
            for group in GROUPS
        ):
            raise ValueError("OOF_PROVENANCE_DEPENDENCE_LEAKAGE")
    oof_hash = provenance["comparator_oof_sha256"]
    if (comparator is None and oof_hash is not None) or (
        comparator is not None
        and (not isinstance(oof_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", oof_hash))
    ):
        raise ValueError("INVALID_COMPARATOR_PROVENANCE")
    for name, system in systems.items():
        if (
            not isinstance(system, dict)
            or not isinstance(system.get("kind"), str)
            or system.get("kind")
            not in {
                "single",
                "max",
                "mean",
                "logistic",
            }
        ):
            raise ValueError("INVALID_MODEL_SYSTEM")
        kind = system["kind"]
        own_name = comparator if name == "single_detector" else name
        expected_kind = (
            "single"
            if own_name.startswith("single_")
            else {
                "baseline_max": "max",
                "baseline_mean": "mean",
                "airlock_core": "logistic",
                "airlock_uncalibrated": "logistic",
            }[own_name]
        )
        fields = {"kind", "calibration", "thresholds"} | (
            {"feature"} if kind == "single" else {"weights"} if kind == "logistic" else set()
        )
        if (
            kind != expected_kind
            or set(system) != fields
            or (kind == "single" and system["feature"] != own_name[len("single_") :])
        ):
            raise ValueError("MODEL_SYSTEM_SCHEMA_MISMATCH")
        if kind == "single" and system.get("feature") not in names:
            raise ValueError("INVALID_SINGLE_FEATURE")
        if kind == "logistic":
            weights = system.get("weights")
            if not isinstance(weights, list) or len(weights) != len(names) + 1:
                raise ValueError("INVALID_MODEL_WEIGHTS")
            for weight in weights:
                number(weight, -1e6, 1e6)
        calibration = system.get("calibration")
        if not isinstance(calibration, dict):
            raise ValueError("INVALID_CALIBRATION")
        if calibration.get("method") == "isotonic_pava":
            if (
                set(calibration) != {"method", "upper_bounds", "values"}
                or name == "airlock_uncalibrated"
            ):
                raise ValueError("INVALID_CALIBRATION")
            upper, values = calibration.get("upper_bounds"), calibration.get("values")
            if (
                not isinstance(upper, list)
                or not isinstance(values, list)
                or not upper
                or len(upper) != len(values)
            ):
                raise ValueError("INVALID_CALIBRATION")
            for item in [*upper, *values]:
                number(item, 0, 1)
            if any(a >= b for a, b in zip(upper, upper[1:])) or any(
                a > b for a, b in zip(values, values[1:])
            ):
                raise ValueError("NONMONOTONIC_CALIBRATION")
        elif calibration != {"method": "identity"} or name != "airlock_uncalibrated":
            raise ValueError("INVALID_CALIBRATION")
        thresholds = system.get("thresholds")
        threshold_fields = {
            "t_approve",
            "t_reject",
            "approve_enabled",
            "auto_reject_enabled",
            "suggested_t_approve",
            "suggested_t_reject",
            "recall_lower_bound",
            "precision_lower_bound",
            "dependence_clusters",
            "bound_method",
            "bound_limitations",
            "serving_authorized",
        }
        if (
            not isinstance(thresholds, dict)
            or set(thresholds) != threshold_fields
            or thresholds.get("serving_authorized") is not False
        ):
            raise ValueError("INVALID_MODEL_THRESHOLDS")
        if (
            type(thresholds["dependence_clusters"]) is not int
            or not 1 <= thresholds["dependence_clusters"] <= config["max_rows_per_split"]
            or thresholds["bound_method"] != BOUND_METHOD
            or thresholds["bound_limitations"] != BOUND_LIMITATIONS
        ):
            raise ValueError("INVALID_THRESHOLD_PROVENANCE")
        for field in (
            "suggested_t_approve",
            "suggested_t_reject",
            "recall_lower_bound",
            "precision_lower_bound",
        ):
            if thresholds[field] is not None:
                number(thresholds[field], 0, 1)
        for enabled, threshold in (
            ("approve_enabled", "t_approve"),
            ("auto_reject_enabled", "t_reject"),
        ):
            if type(thresholds.get(enabled)) is not bool:
                raise ValueError("INVALID_MODEL_THRESHOLDS")
            if thresholds[enabled]:
                number(thresholds.get(threshold), 0, 1)
                bound, target = (
                    ("recall_lower_bound", "target_flagging_recall")
                    if enabled == "approve_enabled"
                    else ("precision_lower_bound", "target_precision_auto_reject")
                )
                if (
                    thresholds[bound] is None
                    or thresholds[bound] < targets[target]
                    or thresholds["dependence_clusters"]
                    < config["thresholds"]["min_dependence_clusters"]
                ):
                    raise ValueError("THRESHOLD_EVIDENCE_UNESTABLISHED")
            elif thresholds.get(threshold) is not None:
                raise ValueError("DISABLED_THRESHOLD_MUST_BE_NULL")
        if (
            thresholds["approve_enabled"]
            and thresholds["auto_reject_enabled"]
            and thresholds["t_approve"] >= thresholds["t_reject"]
        ):
            raise ValueError("INVALID_THRESHOLD_ORDER")
    if comparator is not None and systems["single_detector"] != systems[comparator]:
        raise ValueError("COMPARATOR_ALIAS_MISMATCH")
    return copy.deepcopy(value)


def score_features(
    artifact: dict, features: dict, *, system: str = "airlock_core", calibrated: bool = True
) -> float:
    payload = load_artifact(artifact)["payload"]
    if system not in payload["systems"] or type(calibrated) is not bool:
        raise ValueError("INVALID_SCORING_SELECTION")
    model = payload["systems"][system]
    score = _raw(model, features, payload["config"]["features"])
    return _calibrated(model, score) if calibrated else score


def score_rows(
    artifact: dict, rows: list[dict], *, system: str = "airlock_core", calibrated: bool = True
) -> list[float]:
    # This is pure inference, intentionally ignorant of labels/splits. The caller
    # must perform confirmatory admission before opening a locked-score packet.
    payload = load_artifact(artifact)["payload"]
    if system not in payload["systems"] or type(calibrated) is not bool:
        raise ValueError("INVALID_SCORING_SELECTION")
    model = payload["systems"][system]
    scores = [_raw(model, row["features"], payload["config"]["features"]) for row in rows]
    return [_calibrated(model, score) for score in scores] if calibrated else scores
