"""Metadata-only MOCK policy replay. Never changes routing, labels or live stores."""

import re
from pathlib import Path

import yaml

from airlock.config import StrictLoader
from airlock.domain import mock_decision
from scripts.labeling_rehearsal import safe_path
from scripts.phase0 import clusters, held_out_sources_from_gate
from scripts.validation_prep import ROOT, configuration, digest, load_json, prepare

FEATURE = "mock_violation_signal"
KIND = "mock_fixture_replay"
FAILURES = {
    "DETECTOR_ERROR",
    "SCAN_TIMEOUT",
    "CONFIG_ERROR",
    "MEDIA_PREPROCESSING_ERROR",
    "WORKER_INTERRUPTED",
}
STATES = {"APPROVED": "APPROVE", "REJECTED": "REJECT", "HELD": "HOLD", "ESCALATED": "HOLD"}


def metadata(path: Path, limit: int):
    safe_path(path)
    if path.suffix != ".json" or not path.is_file():
        raise ValueError("Only regular JSON metadata files are allowed")
    return load_json(path, limit)


def policy(value: dict, *, original: bool = False) -> dict:
    if not isinstance(value, dict) or set(value) != {
        "policy_version",
        "approve_max",
        "reject_min",
        "required_features",
    }:
        raise ValueError("Invalid mock replay policy")
    if not isinstance(value["policy_version"], str) or not re.fullmatch(
        r"[a-zA-Z0-9._-]{1,80}", value["policy_version"]
    ):
        raise ValueError("Invalid policy version")
    a, r = value["approve_max"], value["reject_min"]
    if any(type(v) not in (int, float) or not 0 <= v <= 1 for v in (a, r)) or not a < r:
        raise ValueError("Invalid mock cutoffs")
    features = value["required_features"]
    if (
        not isinstance(features, list)
        or not features
        or len(features) > configuration()["max_rows"]
        or any(
            not isinstance(x, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", x) for x in features
        )
        or len(set(features)) != len(features)
    ):
        raise ValueError("Invalid feature requirements")
    if original and features != [FEATURE]:
        raise ValueError("Original replay requires the declared mock feature")
    return value


def inventories(rows, complete) -> None:
    config = configuration()
    prepare(
        rows, complete, held_out_sources_from_gate(ROOT / "configs/evidence_gates.yaml"), config
    )
    if any(row["split"] not in ("train", "validation") for row in rows):
        raise ValueError("Replay accepts development train/validation only")
    canonical = metadata(
        ROOT / "tests/fixtures/phase0_colors/inventory.json", config["max_metadata_bytes"]
    )
    by_id = {row["item_id"]: row for row in canonical}
    if {row["item_id"] for row in complete} != set(by_id):
        raise ValueError("Complete inventory must include every known canonical fixture member")
    selected = {row["item_id"] for row in rows}
    if any(
        selected.intersection(group) and not set(group).issubset(selected)
        for group in clusters(complete)
    ):
        raise ValueError("Replay cannot omit members of a selected dependence group")
    # Keep the current path fixture-only. A declared split does not admit real data.
    for row in complete:
        saved = by_id.get(row["item_id"])
        if saved is None or {k: v for k, v in row.items() if k != "split"} != {
            k: v for k, v in saved.items() if k != "split"
        }:
            raise ValueError("Only the exact admitted fixture metadata scope is supported")


def counts(values):
    return {key: sum(value == key for value in values) for key in ("APPROVE", "HOLD", "REJECT")}


def summary(records, verdicts):
    n = len(records)
    hold = verdicts.count("HOLD")
    known = [
        (row["synthetic_label"], verdict)
        for row, verdict in zip(records, verdicts)
        if row["synthetic_label"] is not None
    ]
    errors = None
    if known:
        allows = sum(label == "ALLOW" for label, _ in known)
        violations = len(known) - allows
        misses = sum(label == "VIOLATION" and verdict == "APPROVE" for label, verdict in known)
        rejects = sum(label == "ALLOW" and verdict == "REJECT" for label, verdict in known)
        errors = {
            "basis": "explicit synthetic arithmetic labels, not human truth",
            "known": len(known),
            "unresolved": n - len(known),
            "allow_denominator": allows,
            "violation_denominator": violations,
            "missed_synthetic_violations": misses,
            "wrongful_synthetic_rejections": rejects,
            "miss_fraction": misses / violations if violations else None,
            "wrongful_reject_fraction": rejects / allows if allows else None,
        }
    return {
        "verdict_counts": counts(verdicts),
        "review_count": hold,
        "record_denominator": n,
        "review_fraction": hold / n,
    }, errors


def replay(packet: dict, proposed: dict) -> dict:
    required = {
        "schema_version",
        "kind",
        "inventory",
        "complete_inventory",
        "original_policy",
        "original_policy_sha256",
        "inventory_sha256",
        "records",
        "model_version",
    }
    if (
        not isinstance(packet, dict)
        or set(packet) != required
        or type(packet["schema_version"]) is not int
        or packet["schema_version"] != 1
        or packet["kind"] != KIND
    ):
        raise ValueError("Only mock fixture replay packets are supported")
    # Validate isolation/admission metadata before examining any score records.
    inventories(packet["inventory"], packet["complete_inventory"])
    if not isinstance(packet["model_version"], str) or not re.fullmatch(
        r"mock-[a-zA-Z0-9._-]{1,75}", packet["model_version"]
    ):
        raise ValueError("A declared mock model identity is required")
    original = policy(packet["original_policy"], original=True)
    proposed = policy(proposed)
    if packet["original_policy_sha256"] != digest(original) or packet["inventory_sha256"] != digest(
        packet["inventory"]
    ):
        raise ValueError("Replay identity mismatch")
    rows = packet["records"]
    if not isinstance(rows, list) or len(rows) != len(packet["inventory"]):
        raise ValueError("Exactly one score record per inventory item required")
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "item_id",
            "simulated_score",
            "recorded_state",
            "failure_reason",
            "escalated",
            "synthetic_label",
        }:
            raise ValueError("Invalid mock score record")
        name = row["item_id"]
        if (
            not isinstance(name, str)
            or name in by_id
            or row["recorded_state"] not in STATES
            or type(row["escalated"]) is not bool
            or row["synthetic_label"] not in (None, "ALLOW", "VIOLATION")
        ):
            raise ValueError("Invalid mock record identity/state")
        failure = row["failure_reason"]
        if failure is not None and (not isinstance(failure, str) or failure not in FAILURES):
            raise ValueError("Unknown operational failure")
        score = row["simulated_score"]
        if score is not None and (type(score) not in (int, float) or not 0 <= score <= 1):
            raise ValueError("Invalid simulated score")
        if failure is None and not row["escalated"] and score is None:
            raise ValueError("Missing mock score")
        by_id[name] = row
    ids = sorted(row["item_id"] for row in packet["inventory"])
    if set(by_id) != set(ids):
        raise ValueError("Score inventory membership mismatch")
    records = [by_id[name] for name in ids]

    def route(row, rules):
        if row["escalated"]:
            return "ESCALATED"
        if row["failure_reason"]:
            return "HELD"
        return mock_decision(
            row["simulated_score"], rules["approve_max"], rules["reject_min"]
        ).state.value

    old_states = [route(row, original) for row in records]
    mismatches = [
        {"item_id": row["item_id"], "recorded": row["recorded_state"], "replayed": actual}
        for row, actual in zip(records, old_states)
        if row["recorded_state"] != actual
    ]
    needs = proposed["required_features"] != [FEATURE]
    new_states = None if needs else [route(row, proposed) for row in records]
    old_volume, old_errors = summary(records, [STATES[state] for state in old_states])
    new_volume, new_errors = (
        (None, None) if needs else summary(records, [STATES[state] for state in new_states])
    )
    return {
        "schema_version": 1,
        "kind": "mock_policy_replay_report",
        "simulation": True,
        "original_reproduction": {"passed": not mismatches, "mismatches": mismatches},
        "rescoring_required": needs,
        "missing_features": sorted(set(proposed["required_features"]) - {FEATURE}),
        "changed_decisions": None
        if needs
        else [
            {"item_id": row["item_id"], "original": a, "proposed": b}
            for row, a, b in zip(records, old_states, new_states)
            if a != b
        ],
        "review_volume": {"original": old_volume, "proposed": new_volume},
        "errors": {"original": old_errors, "proposed": new_errors},
        "original_policy": original,
        "proposed_policy": proposed,
        "provenance": {
            "inventory_sha256": digest(packet["inventory"]),
            "complete_inventory_sha256": digest(packet["complete_inventory"]),
            "records_sha256": digest(rows),
            "original_policy_sha256": digest(original),
            "proposed_policy_sha256": digest(proposed),
            "preparation_config_sha256": configuration()["configuration_sha256"],
            "declared_model_version": packet["model_version"],
            "model_version_verified": False,
            "dataset_versions": ["airlock-harmless-colors:v1"],
        },
        "routing_changed": False,
        "authorization": {"inference": False, "publishing": False, "confirmation": False},
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
        "limits": "Mock fixture metadata/scores only. Synthetic labels are arithmetic inputs, not content labels. Review volume is this selected input inventory, not population workload. No media, real model, uncertainty interval, threshold selection or live update.",
    }


def fixture_packet() -> dict:
    config = configuration()
    rows = metadata(
        ROOT / "tests/fixtures/phase0_colors/inventory.json", config["max_metadata_bytes"]
    )
    source = yaml.load((ROOT / "configs/framework.yaml").read_bytes(), Loader=StrictLoader)
    original = {
        "policy_version": source["policy_version"],
        "approve_max": source["simulation"]["approve_max"],
        "reject_min": source["simulation"]["reject_min"],
        "required_features": [FEATURE],
    }
    samples = (("approve_score", "APPROVED"), ("hold_score", "HELD"), ("reject_score", "REJECTED"))
    records = [
        {
            "item_id": row["item_id"],
            "simulated_score": source["simulation"][name],
            "recorded_state": state,
            "failure_reason": None,
            "escalated": False,
            "synthetic_label": None,
        }
        for row, (name, state) in zip(sorted(rows, key=lambda row: row["item_id"]), samples)
    ]
    return {
        "schema_version": 1,
        "kind": KIND,
        "inventory": rows,
        "complete_inventory": rows,
        "original_policy": original,
        "original_policy_sha256": digest(original),
        "inventory_sha256": digest(rows),
        "records": records,
        "model_version": source["model_version"],
    }
