"""Score-free metadata preparation and synthetic rehearsal; never a real study runner."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import stat
import uuid
from fractions import Fraction
from pathlib import Path

import yaml

from airlock.config import StrictLoader
from scripts.phase0 import development_only, held_out_sources_from_gate

ROOT = Path(__file__).resolve().parents[1]
LABEL = "preparation rehearsal only; synthetic outcomes, not ML evidence"


def configuration() -> dict:
    raw = (ROOT / "configs/validation_prep.yaml").read_bytes()
    data = yaml.load(raw, Loader=StrictLoader)
    if not isinstance(data, dict) or set(data) != {
        "schema_version",
        "mode",
        "seed",
        "max_metadata_bytes",
        "max_rows",
    }:
        raise ValueError("Invalid preparation configuration")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("Invalid preparation schema")
    if data["mode"] != "synthetic_preparation_only":
        raise ValueError("Only synthetic preparation is available")
    for key, lower, upper in (
        ("seed", 0, 2**32 - 1),
        ("max_metadata_bytes", 1, 65536),
        ("max_rows", 1, 256),
    ):
        if type(data[key]) is not int or not lower <= data[key] <= upper:
            raise ValueError("Preparation limit outside declared bounds")
    return {**data, "configuration_sha256": hashlib.sha256(raw).hexdigest()}


def parse_json(raw: bytes):
    """Decode already-bounded metadata with the shared strict JSON rules."""

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate metadata key")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("Nonfinite metadata value")

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("Nonfinite metadata value")
        return parsed

    try:
        return json.loads(
            raw, object_pairs_hook=unique, parse_constant=invalid_constant, parse_float=finite_float
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Invalid metadata JSON") from None


def load_json(path: Path, limit: int):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Metadata size limit exceeded")
    return parse_json(raw)


def digest(value) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def encoded(value) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf8")


def prepare(rows: list, complete: list, held_out: set[str], config: dict) -> dict:
    """Templates only. Does not establish data admission, semantic opacity or freeze."""
    if not isinstance(rows, list) or not isinstance(complete, list):
        raise ValueError("Expected metadata inventories")
    if not rows or len(rows) > config["max_rows"] or len(complete) > config["max_rows"]:
        raise ValueError("Metadata row limit or empty input")
    # Complete metadata may describe locked membership for isolation checks;
    # the exported subset must exclude it entirely. No media is opened here.
    development_only(rows, held_out_sources=held_out, complete_inventory=complete)
    packets = {}
    for number in (1, 2):
        identifiers = sorted(row["item_id"] for row in rows)
        random.Random(config["seed"] + number).shuffle(identifiers)
        packets[f"blank-pass-{number}.json"] = [
            {"item_id": identifier, "label": None, "skipped": False, "viewing_complete": False}
            for identifier in identifiers
        ]
    packets["preparation.json"] = {
        "label": "blank metadata templates only; no annotation authorization",
        "seed": config["seed"],
        "configuration_sha256": config["configuration_sha256"],
        "development_metadata_sha256": digest(rows),
        "complete_metadata_sha256": digest(complete),
        "rows": len(rows),
        "held_out_sources_used_for_metadata_checks": sorted(held_out),
        "source_opacity_and_inventory_completeness": "custodian assurance still required",
        "policy_and_guide_frozen": False,
        "data_admission_verified": False,
        "human_pass_independence_verified": False,
        "real_labeling_or_confirmation_authorized": False,
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }
    return packets


def synthetic_summary(
    rows: list, complete: list, held_out: set[str], outcomes: list, config: dict
) -> dict:
    """Exercise census arithmetic with explicit mock labels; not a real-data evaluator."""
    prepare(rows, complete, held_out, config)  # refuse invalid/locked metadata before joining
    if not isinstance(outcomes, list):
        raise ValueError("Synthetic outcomes must be a list")
    by_id = {}
    for row in outcomes:
        if not isinstance(row, dict) or set(row) != {"item_id", "synthetic_label", "verdict"}:
            raise ValueError("Invalid synthetic outcome fields")
        identifier = row["item_id"]
        if not isinstance(identifier, str) or identifier in by_id:
            raise ValueError("Invalid or duplicate synthetic item")
        if row["synthetic_label"] not in (None, "ALLOW", "VIOLATION"):
            raise ValueError("Unknown synthetic label")
        if row["verdict"] not in ("APPROVE", "HOLD"):
            raise ValueError("Automatic rejection is disabled")
        by_id[identifier] = row
    if set(by_id) != {row["item_id"] for row in rows}:
        raise ValueError("Every development item needs exactly one synthetic outcome")
    counts = {
        label: {v: 0 for v in ("APPROVE", "HOLD")} for label in ("ALLOW", "VIOLATION", "UNRESOLVED")
    }
    for row in by_id.values():
        label = row["synthetic_label"] if row["synthetic_label"] is not None else "UNRESOLVED"
        counts[label][row["verdict"]] += 1
    va, ua = counts["VIOLATION"]["APPROVE"], counts["UNRESOLVED"]["APPROVE"]
    aa = counts["ALLOW"]["APPROVE"]
    v, a, u = (sum(counts[k].values()) for k in ("VIOLATION", "ALLOW", "UNRESOLVED"))

    def ratio(numerator, denominator):
        return (
            {
                "value": float(Fraction(numerator, denominator)),
                "numerator": numerator,
                "denominator": denominator,
            }
            if denominator
            else {"value": None, "reason": "undefined denominator; cannot pass a gate"}
        )

    return {
        "label": LABEL,
        "synthetic_labels_are_not_human_ground_truth": True,
        "row_count": len(rows),
        "counts": counts,
        "unresolved_retained": u,
        "census_identification_bounds_only": {
            "approved_contamination_upper": ratio(va + ua, va + aa + ua),
            "misses_per_million_total_items_upper": ratio(1000000 * (va + ua), len(rows)),
            "missed_violation_rate_upper": ratio(va + ua, v + ua),
            "allowed_approval_coverage_lower": ratio(aa, a + counts["UNRESOLVED"]["HOLD"]),
        },
        "missing_resolved_class": v == 0 or a == 0,
        "confidence_intervals": None,
        "population_transport_or_weighting_validated": False,
        "thresholds_selected": False,
        "real_study_can_run": False,
        "automatic_rejection_enabled": False,
        "runtime_modified": False,
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }


def write_packet(destination: Path, packets: dict) -> Path:
    # Validate the complete output in memory before creating its directory.
    if not isinstance(packets, dict) or not packets:
        raise ValueError("Empty preparation packet")
    serialized = {}
    for name, value in packets.items():
        if (
            not isinstance(name, str)
            or Path(name).name != name
            or not name.endswith(".json")
            or name == "packet-manifest.json"
        ):
            raise ValueError("Invalid internal packet filename")
        serialized[name] = encoded(value)
    # Refuse pre-existing/reparse targets before writing. Never remove any files.
    absolute = destination.absolute()
    for path in (absolute, *absolute.parents):
        if path.exists() or path.is_symlink():
            info = path.lstat()
            if path.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
            ):
                raise ValueError("Refused reparse output path")
    absolute.parent.mkdir(parents=True, exist_ok=True)
    absolute.mkdir(exist_ok=False)
    hashes = {}
    for name, data in serialized.items():
        with (absolute / name).open("xb") as stream:
            stream.write(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    # A failed write can leave a new partial directory; it is never an accepted
    # packet without this final manifest. No deletion/recovery of owner files.
    with (absolute / "packet-manifest.json").open("xb") as stream:
        stream.write(
            encoded({"label": "preparation only; verify listed file hashes", "files": hashes})
        )
    return absolute


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    rehearsal = sub.add_parser("rehearse", help="only bundled harmless metadata and mock outcomes")
    rehearsal.add_argument("--output", type=Path)
    blank = sub.add_parser(
        "blank-packet", help="empty development metadata templates, no media/labels"
    )
    blank.add_argument("inventory", type=Path)
    blank.add_argument("--complete-inventory", type=Path, required=True)
    blank.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        config = configuration()
        held_out = held_out_sources_from_gate(ROOT / "configs/evidence_gates.yaml")
        if args.command == "rehearse":
            rows = load_json(
                ROOT / "tests/fixtures/phase0_colors/inventory.json", config["max_metadata_bytes"]
            )
            packets = prepare(rows, rows, held_out, config)
            labels = ("ALLOW", "VIOLATION", None)
            outcomes = [
                {
                    "item_id": row["item_id"],
                    "synthetic_label": labels[i % 3],
                    "verdict": "APPROVE" if i % 2 == 0 else "HOLD",
                }
                for i, row in enumerate(rows)
            ]
            packets["synthetic-report.json"] = synthetic_summary(
                rows, rows, held_out, outcomes, config
            )
            destination = args.output or ROOT / "storage" / ("validation-prep-" + uuid.uuid4().hex)
        else:
            rows = load_json(args.inventory, config["max_metadata_bytes"])
            complete = load_json(args.complete_inventory, config["max_metadata_bytes"])
            packets = prepare(rows, complete, held_out, config)
            destination = args.output
        result = write_packet(destination, packets)
        print(
            json.dumps(
                {
                    "output": str(result),
                    "preparation_only": True,
                    "real_labeling_authorized": False,
                    "real_study_can_run": False,
                    "runtime_unchanged": True,
                }
            )
        )
    except (ValueError, TypeError, KeyError, OSError, yaml.YAMLError):
        # No user JSON, notes, path contents or raw parser messages in stdout/stderr.
        parser.exit(
            2,
            "Preparation refused: invalid metadata/configuration or unavailable output. No study was run.\n",
        )


if __name__ == "__main__":
    main()
