"""Synthetic metadata seal rehearsal. No media, human annotation or study mode."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import stat
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from airlock.config import StrictLoader
from scripts.phase0 import held_out_sources_from_gate
from scripts.validation_prep import ROOT, encoded, load_json, prepare, write_packet
from scripts.validation_prep import configuration as preparation_configuration

LABEL = "synthetic metadata custody rehearsal only; not human labels or ML evidence"
ACTOR = "synthetic-rehearsal-agent"
PASSES = ("pass1", "pass2", "adjudication")
RULES = {"1", "2", "3", "4", "5", "E1", "E2", "E3", "E4"}


def configuration() -> dict:
    raw = (ROOT / "configs/labeling_rehearsal.yaml").read_bytes()
    config = yaml.load(raw, Loader=StrictLoader)
    expected = {
        "schema_version",
        "mode",
        "minimum_gap_days",
        "max_artifact_bytes",
        "max_items",
        "max_events",
    }
    if not isinstance(config, dict) or set(config) != expected:
        raise ValueError("Invalid rehearsal configuration")
    if type(config["schema_version"]) is not int or config["schema_version"] != 1:
        raise ValueError("Invalid rehearsal schema")
    if config["mode"] != "synthetic_metadata_rehearsal_only":
        raise ValueError("Real annotation is not supported")
    for name, low, high in (
        ("minimum_gap_days", 14, 14),
        ("max_artifact_bytes", 1024, 65536),
        ("max_items", 1, 256),
        ("max_events", 7, 32),
    ):
        if type(config[name]) is not int or not low <= config[name] <= high:
            raise ValueError("Invalid rehearsal limit")
    return {**config, "configuration_sha256": hashlib.sha256(raw).hexdigest()}


def digest(value: object) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("UTC timestamp required")
    try:
        instant = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise ValueError("UTC timestamp required") from None
    if instant.strftime("%Y-%m-%dT%H:%M:%SZ") != value:
        raise ValueError("Canonical timestamp required")
    return instant


def safe_path(path: Path) -> None:
    for candidate in (path.absolute(), *path.absolute().parents):
        if candidate.exists() or candidate.is_symlink():
            info = candidate.lstat()
            if candidate.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
            ):
                raise ValueError("Reparse paths are not supported")


def fixture_context(config: dict) -> tuple[dict, list[str]]:
    source = ROOT / "tests/fixtures/phase0_colors/inventory.json"
    prep = preparation_configuration()
    rows = load_json(source, prep["max_metadata_bytes"])
    # Existing complete-inventory/whole-dependence-group/locked-source refusal.
    prepare(rows, rows, held_out_sources_from_gate(ROOT / "configs/evidence_gates.yaml"), prep)
    identifiers = sorted(row["item_id"] for row in rows)
    if len(identifiers) > config["max_items"]:
        raise ValueError("Rehearsal inventory limit")
    context = {
        "label": LABEL,
        "mode": config["mode"],
        "actor": ACTOR,
        "clock": "simulated_only_not_actual_events",
        "seed": prep["seed"],
        "configuration_sha256": config["configuration_sha256"],
        "preparation_configuration_sha256": prep["configuration_sha256"],
        "fixture_inventory_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "instructions": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ("docs/CONTENT_POLICY.md", "docs/LABELING_GUIDE.md")
        },
        "canonical_instruction_commits": None,
        "policy_guide_frozen": False,
        "human_labels": False,
        "annotation_authorized": False,
        "real_study_can_run": False,
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }
    return context, identifiers


def validate_records(records: list, order: list[str]) -> None:
    if not isinstance(records, list) or len(records) != len(order):
        raise ValueError("Every inventory item needs a record")
    if not order or len(set(order)) != len(order):
        raise ValueError("Invalid inventory/order")
    if [row.get("item_id") if isinstance(row, dict) else None for row in records] != order:
        raise ValueError("Record identity, membership or order mismatch")
    fields = {"item_id", "label", "ambiguous", "skipped", "viewing_complete", "policy_rule"}
    for row in records:
        if set(row) != fields:
            raise ValueError("Only score-free rehearsal fields are allowed")
        if any(
            type(row[name]) is not bool for name in ("ambiguous", "skipped", "viewing_complete")
        ):
            raise ValueError("Boolean record flags required")
        rules = row["policy_rule"]
        if not isinstance(rules, list) or any(
            not isinstance(x, str) or x not in RULES for x in rules
        ):
            raise ValueError("Invalid content-rule references")
        if len(set(rules)) != len(rules):
            raise ValueError("Duplicate content-rule references")
        if row["label"] in ("ALLOW", "VIOLATION"):
            if row["ambiguous"] or row["skipped"] or not row["viewing_complete"] or not rules:
                raise ValueError("Invalid completed content decision")
        elif row["label"] is None:
            if rules:
                raise ValueError("Null decision cannot assert content rules")
            if row["ambiguous"]:
                if row["skipped"] or not row["viewing_complete"]:
                    raise ValueError("Ambiguity requires completed viewing without skip")
            elif not row["skipped"]:
                raise ValueError("Synthetic completed pass needs decision, ambiguity or skip")
        else:
            raise ValueError("Unknown content label")


def effective_label(
    labels: tuple[str | None, str | None],
    final_sealed_at: str,
    exposure_at: str | None = None,
    status: str = "valid",
) -> dict:
    """Synthetic effective status only. Never edits a sealed original record."""
    statuses = {
        "valid",
        "pending_unexposed_remediation",
        "development_only_exposed",
        "exposure_history_unknown",
        "safety_suspended",
    }
    if (
        status not in statuses
        or len(labels) != 2
        or any(x not in (None, "ALLOW", "VIOLATION") for x in labels)
    ):
        raise ValueError("Invalid effective-label input")
    final = timestamp(final_sealed_at)
    if exposure_at is not None and timestamp(exposure_at) <= final and status == "valid":
        status = "pending_unexposed_remediation"
    label = (
        labels[0]
        if status == "valid" and labels[0] is not None and labels[0] == labels[1]
        else None
    )
    return {
        "validity_status": status,
        "adjudicated_label": label,
        "adjudication_status": "agreed" if label is not None else "unresolved",
        "initial_disagreement": labels[0] != labels[1] if None not in labels else None,
        "policy_rule": (["4"] if label == "ALLOW" else ["2"]) if label else [],
        "evidence": "synthetic repeat-pass example, not independent-person evidence",
    }


def chain_event(events: list, kind: str, at: str, seal_sha256: str | None = None) -> None:
    event = {
        "sequence": len(events),
        "kind": kind,
        "at": at,
        "actor": ACTOR,
        "previous_event_sha256": digest(events[-1]) if events else None,
        "seal_sha256": seal_sha256,
    }
    events.append(event)


def validate_ledger(events: list, seal_hashes: dict, config: dict) -> None:
    if not isinstance(events, list) or not 7 <= len(events) <= config["max_events"]:
        raise ValueError("Incomplete or oversized custody ledger")
    stages = (
        "pass1_started",
        "pass1_sealed",
        "pass2_started",
        "pass2_sealed",
        "adjudication_started",
        "final_sealed",
        "score_access",
    )
    fields = {"sequence", "kind", "at", "actor", "previous_event_sha256", "seal_sha256"}
    next_stage = 0
    last = None
    pass1_seal = None
    pass2_start = None
    for index, event in enumerate(events):
        if not isinstance(event, dict) or set(event) != fields:
            raise ValueError("Invalid custody event schema")
        if (
            type(event["sequence"]) is not int
            or event["sequence"] != index
            or event["actor"] != ACTOR
        ):
            raise ValueError("Invalid custody sequence or actor")
        if event["previous_event_sha256"] != (digest(events[index - 1]) if index else None):
            raise ValueError("Broken custody hash chain")
        at = timestamp(event["at"])
        if last is not None and at < last:
            raise ValueError("Custody clock moved backwards")
        last = at
        kind = event["kind"]
        if kind == "pass1_superseded":
            # This bounded rehearsal refuses supersession entirely; a future live
            # writer needs immutable old seals and a validated supersession design.
            if pass2_start is not None:
                raise ValueError("Pass 1 cannot change after pass 2 starts")
            raise ValueError("Supersession is not supported by this rehearsal")
        if next_stage >= len(stages) or kind != stages[next_stage]:
            raise ValueError("Invalid custody event order")
        next_stage += 1
        linked = {
            "pass1_sealed": "pass1",
            "pass2_sealed": "pass2",
            "final_sealed": "adjudication",
        }.get(kind)
        if event["seal_sha256"] != (seal_hashes[linked] if linked else None):
            raise ValueError("Seal not bound to custody event")
        if kind == "pass1_sealed":
            pass1_seal = at
        if kind == "pass2_started":
            pass2_start = at
            if at - pass1_seal < timedelta(days=config["minimum_gap_days"]):
                raise ValueError("Second pass started before the minimum gap")
        if kind == "score_access" and at <= timestamp(events[index - 1]["at"]):
            raise ValueError("Score access must follow the final blind seal")
    if next_stage != len(stages):
        raise ValueError("Incomplete custody sequence")


def build(config: dict) -> dict:
    context, identifiers = fixture_context(config)
    packets = {"context.json": context, "inventory.json": identifiers}
    orders = {}
    records = {}
    # Fixed clocks exercise arithmetic; they never attest actual human events.
    start = datetime(2000, 1, 1, tzinfo=timezone.utc)
    instants = [start, start + timedelta(minutes=1)]
    instants += [instants[1] + timedelta(days=config["minimum_gap_days"])]
    instants += [instants[2] + timedelta(minutes=i) for i in (1, 2, 3, 4)]
    times = [instant.strftime("%Y-%m-%dT%H:%M:%SZ") for instant in instants]
    for number, pass_id in enumerate(("pass1", "pass2"), 1):
        order = identifiers.copy()
        random.Random(context["seed"] + number).shuffle(order)
        orders[pass_id] = order
        records[pass_id] = []
        for identifier in order:
            index = identifiers.index(identifier)
            ambiguous = index % 3 == 1
            skipped = index % 3 == 2
            records[pass_id].append(
                {
                    "item_id": identifier,
                    "label": None if ambiguous or skipped else "ALLOW",
                    "ambiguous": ambiguous,
                    "skipped": skipped,
                    "viewing_complete": not skipped,
                    "policy_rule": [] if ambiguous or skipped else ["4"],
                }
            )
        validate_records(records[pass_id], order)
        packets[f"{pass_id}.order.json"] = order
        packets[f"{pass_id}.records.json"] = records[pass_id]
    # Pass-2 export is deliberately blank and carries no first-pass answers/order.
    packets["pass2.blank.json"] = [
        {
            "item_id": identifier,
            "label": None,
            "ambiguous": False,
            "skipped": False,
            "viewing_complete": False,
            "policy_rule": [],
        }
        for identifier in orders["pass2"]
    ]
    packets["adjudication.records.json"] = [
        {
            "item_id": identifier,
            **effective_label(
                tuple(
                    next(r["label"] for r in records[p] if r["item_id"] == identifier)
                    for p in ("pass1", "pass2")
                ),
                times[5],
            ),
        }
        for identifier in identifiers
    ]
    seals = {}
    for pass_id, at in zip(PASSES, (times[1], times[3], times[5])):
        names = [f"{pass_id}.records.json"]
        if pass_id != "adjudication":
            names.append(f"{pass_id}.order.json")
        names += ["context.json", "inventory.json"]
        manifest = {
            "seal_id": f"synthetic-{pass_id}",
            "pass_id": pass_id,
            "actor": ACTOR,
            "sealed_at": at,
            "clock": context["clock"],
            "payloads": {
                name: {"sha256": digest(packets[name]), "bytes": len(encoded(packets[name]))}
                for name in names
            },
        }
        packets[f"{pass_id}.seal.json"] = manifest
        seals[pass_id] = digest(manifest)
    events = []
    for kind, at, seal in zip(
        (
            "pass1_started",
            "pass1_sealed",
            "pass2_started",
            "pass2_sealed",
            "adjudication_started",
            "final_sealed",
            "score_access",
        ),
        times,
        (None, seals["pass1"], None, seals["pass2"], None, seals["adjudication"], None),
    ):
        chain_event(events, kind, at, seal)
    validate_ledger(events, seals, config)
    packets["custody.events.json"] = events
    packets["rehearsal.report.json"] = {
        "label": LABEL,
        "item_count": len(identifiers),
        "fixed_denominator": len(identifiers),
        "actor": ACTOR,
        "human_labels_created": 0,
        "media_opened": 0,
        "model_calls": 0,
        "clock": context["clock"],
        "real_elapsed_gap_verified": False,
        "live_append_only_service": False,
        "external_timestamp_anchor": None,
        "real_blind_access_enforced": False,
        "annotation_authorized": False,
        "real_study_can_run": False,
        "runtime_modified": False,
        "limitations": "Combined rehearsal directory is not a human blind workspace; local files/hash chain are rewritable by owner.",
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }
    return packets


def validate_packets(packets: dict, config: dict) -> None:
    expected = build(config)
    if not isinstance(packets, dict) or set(packets) != set(expected):
        raise ValueError("Unexpected or missing rehearsal artifacts")
    # Deterministic pinned fixtures/context reject self-consistent rewrites too.
    for name in ("context.json", "inventory.json", "pass2.blank.json"):
        if packets[name] != expected[name]:
            raise ValueError("Rehearsal context or blind packet mismatch")
    identifiers = packets["inventory.json"]
    seals = {}
    for pass_id in PASSES:
        seal = packets[f"{pass_id}.seal.json"]
        if seal != expected[f"{pass_id}.seal.json"]:
            raise ValueError("Unrecognized synthetic seal")
        for name, details in seal["payloads"].items():
            if (
                digest(packets[name]) != details["sha256"]
                or len(encoded(packets[name])) != details["bytes"]
            ):
                raise ValueError("Sealed payload changed")
        seals[pass_id] = digest(seal)
        if pass_id != "adjudication":
            order = packets[f"{pass_id}.order.json"]
            if sorted(order) != identifiers:
                raise ValueError("Inventory membership mismatch")
            validate_records(packets[f"{pass_id}.records.json"], order)
    validate_ledger(packets["custody.events.json"], seals, config)
    if packets != expected:
        raise ValueError("Only the deterministic synthetic rehearsal is supported")


def verify(destination: Path, config: dict) -> dict:
    safe_path(destination)
    expected = build(config)
    names = set(expected) | {"packet-manifest.json"}
    if {p.name for p in destination.iterdir()} != names:
        raise ValueError("Incomplete packet or unexpected files")
    payloads = {}
    raw_hashes = {}
    for name in names:
        path = destination / name
        safe_path(path)
        if not path.is_file():
            raise ValueError("Expected regular artifact file")
        value = load_json(path, config["max_artifact_bytes"])
        with path.open("rb") as stream:
            raw = stream.read(config["max_artifact_bytes"] + 1)
        if len(raw) > config["max_artifact_bytes"]:
            raise ValueError("Artifact grew beyond the metadata limit")
        if raw != encoded(value):
            raise ValueError("Artifact bytes are not canonical JSON")
        if path.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
            raise ValueError("Sealed rehearsal artifact is writable")
        if name == "packet-manifest.json":
            completion = value
        else:
            payloads[name] = value
            raw_hashes[name] = hashlib.sha256(raw).hexdigest()
    if completion != {"label": "preparation only; verify listed file hashes", "files": raw_hashes}:
        raise ValueError("Completion manifest mismatch")
    validate_packets(payloads, config)
    return payloads["rehearsal.report.json"]


def rehearse(destination: Path, config: dict) -> dict:
    packets = build(config)
    validate_packets(packets, config)
    if any(len(encoded(value)) > config["max_artifact_bytes"] for value in packets.values()):
        raise ValueError("Rehearsal artifact limit")
    output = write_packet(destination, packets)
    # Files are sealed after exclusive creation; failure leaves a refused partial
    # directory, never a repaired/deleted owner directory.
    for path in output.iterdir():
        path.chmod(stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
    return verify(output, config)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("rehearse")
    run.add_argument("--output", type=Path)
    check = sub.add_parser("verify")
    check.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        config = configuration()
        destination = (
            (args.output or ROOT / "storage" / ("labeling-rehearsal-" + uuid.uuid4().hex))
            if args.command == "rehearse"
            else args.directory
        )
        report = (
            rehearse(destination, config)
            if args.command == "rehearse"
            else verify(destination, config)
        )
        print(
            json.dumps(
                {"output": str(destination.absolute()), "verified": True, **report}, indent=2
            )
        )
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError):
        parser.exit(
            2, "Rehearsal refused: invalid, incomplete or unavailable metadata/artifacts.\n"
        )


if __name__ == "__main__":
    main()
