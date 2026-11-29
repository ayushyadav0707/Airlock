"""Read-only metadata readiness inventory. Never authorizes annotation or inference."""

from __future__ import annotations

import argparse
import hashlib
import re
import stat
from pathlib import Path

import yaml

from airlock.config import StrictLoader
from scripts.labeling_rehearsal import safe_path
from scripts.phase0 import held_out_sources_from_gate
from scripts.stage_a_retention import plan_retention
from scripts.validation_prep import ROOT, configuration, encoded, parse_json, prepare

POLICY = "docs/CONTENT_POLICY.md"
GUIDE = "docs/LABELING_GUIDE.md"
GATES = "configs/evidence_gates.yaml"
DETECTOR = "configs/local_detector.yaml"
FREEZE = "results/policy_guide_freeze_candidate_2026-11-23_v3.json"
OWNER = "results/solo_free_validation_start_2026-11-22.json"
ACCEPTANCE = "results/phase2_scoped_acceptance_2026-11-23.json"
INVENTORY = "tests/fixtures/phase0_colors/inventory.json"
STAGE_A_WORKSHEET = "results/stage_a_admission_worksheet_2026-11-24.json"
CATALOG = (
    POLICY,
    GUIDE,
    GATES,
    DETECTOR,
    FREEZE,
    OWNER,
    ACCEPTANCE,
    INVENTORY,
    STAGE_A_WORKSHEET,
    "docs/SOLO_POLICY_CHECK.md",
    "docs/PHASE3_PLAN.md",
    "results/datasets.md",
)
WORDING = "No suitable confirmatory evaluation was run."


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class Metadata:
    def __init__(self, root: Path, limit: int):
        self.root, self.limit = root, limit
        self.artifacts: dict = {}
        self.values: dict = {}

    def read(self, name: str) -> None:
        if name not in CATALOG:
            raise ValueError("Artifact is outside the fixed metadata catalog")
        path = self.root / name
        try:
            safe_path(path)
            if path.absolute().resolve() != path.absolute():
                raise ValueError("Noncanonical metadata path")
            if not stat.S_ISREG(path.stat().st_mode):
                raise ValueError("Metadata must be a regular file")
            with path.open("rb") as stream:
                raw = stream.read(self.limit + 1)
            if len(raw) > self.limit:
                raise ValueError("Metadata exceeds the inherited preparation limit")
            if path.suffix == ".json":
                value = parse_json(raw)
            elif path.suffix == ".yaml":
                value = yaml.load(raw, Loader=StrictLoader)
                if not isinstance(value, dict):
                    raise ValueError("Expected YAML mapping")
            else:
                raw.decode("utf8")
                value = None  # Never infer approval/attestation from prose.
            self.artifacts[name] = {"status": "present", "bytes": len(raw), "sha256": sha(raw)}
            self.values[name] = value
        except FileNotFoundError:
            self.artifacts[name] = {"status": "missing"}
        except (OSError, ValueError, TypeError, RecursionError, yaml.YAMLError):
            # Do not echo metadata, exception strings, host paths or credentials.
            self.artifacts[name] = {"status": "invalid"}

    def mapping(self, name: str) -> dict:
        value = self.values.get(name)
        return value if isinstance(value, dict) else {}

    def bindings(self, values, expected: set[str]) -> str:
        if not isinstance(values, dict) or set(values) != expected:
            return "invalid_bindings"
        for name, digest in values.items():
            if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
                return "invalid_bindings"
            artifact = self.artifacts.get(name, {})
            if artifact.get("status") != "present":
                return "target_unavailable"
            if artifact["sha256"] != digest:
                return "stale_bindings"
        return "hashes_match_not_attestation"


def instruction_bindings(metadata: Metadata) -> str:
    instructions = metadata.mapping(FREEZE).get("instructions")
    if not isinstance(instructions, list) or len(instructions) != 2:
        return "invalid_bindings"
    values = {}
    for row in instructions:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("path"), str)
            or row["path"] not in {POLICY, GUIDE}
        ):
            return "invalid_bindings"
        name = row["path"]
        if name in values or type(row.get("bytes")) is not int:
            return "invalid_bindings"
        values[name] = row.get("sha256")
    for row in instructions:
        name = row["path"]
        if metadata.artifacts.get(name, {}).get("bytes") != row["bytes"]:
            return "stale_or_unavailable_bindings"
    return metadata.bindings(values, {POLICY, GUIDE})


def gate_states(gate: dict, maximum: int) -> list[dict]:
    declared = gate.get("gates")
    if not isinstance(declared, dict) or not isinstance(declared.get("ablation_gates"), dict):
        raise ValueError("Gate declarations unavailable")
    rows = {k: v for k, v in declared.items() if k != "ablation_gates"}
    for name, value in declared["ablation_gates"].items():
        if name == "template":
            if not isinstance(value, str):
                raise ValueError("Invalid ablation template description")
            continue
        if name in rows:
            raise ValueError("Duplicate gate identity")
        rows[name] = value
    if not rows or len(rows) > maximum:
        raise ValueError("Gate declaration limit")
    result = []
    for name, value in rows.items():
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name)
            or not isinstance(value, dict)
            or type(value.get("enabled")) is not bool
        ):
            raise ValueError("Invalid gate declaration")
        result.append(
            {
                "gate": name,
                "declared_enabled": value["enabled"],
                "state": "Untested",
                "reason": WORDING,
            }
        )
    return result


def stage_a_worksheet_status(value: dict, maximum: int) -> tuple[str, int | None]:
    rows = value.get("items")
    authorization = value.get("authorization")
    counts = [value.get(key) for key in ("approved_items", "acquired_items", "enrolled_items")]
    if (
        value.get("kind") != "admission_preparation_worksheet_not_inventory"
        or value.get("stage") != "A"
        or type(value.get("schema_version")) is not int
        or value["schema_version"] != 1
        or not isinstance(authorization, dict)
        or set(authorization)
        != {"acquisition", "annotation", "automatic_routing", "confirmation", "inference"}
        or any(flag is not False for flag in authorization.values())
        or any(type(count) is not int or count != 0 for count in counts)
        or not isinstance(rows, list)
        or not 1 <= len(rows) <= maximum
    ):
        return "unavailable_or_invalid", None
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            return "unavailable_or_invalid", None
        candidate = row.get("candidate_id")
        if (
            not isinstance(candidate, str)
            or not re.fullmatch(r"met-[0-9]{1,12}", candidate)
            or candidate in ids
            or row.get("status") != "UNAPPROVED_METADATA_LEAD"
        ):
            return "unavailable_or_invalid", None
        for key, pending in (
            ("admission", "pending"),
            ("acquisition", "not_acquired"),
            ("enrollment", "not_enrolled"),
        ):
            section = row.get(key)
            if not isinstance(section, dict) or section.get("status") != pending:
                return "unavailable_or_invalid", None
        ids.add(candidate)
    return "unapproved_metadata_leads", len(ids)


def build_report(root: Path = ROOT) -> dict:
    config = configuration()  # Existing validated engineering caps, not study sizes.
    root = root.absolute()
    safe_path(root)
    if len(CATALOG) > config["max_rows"]:
        raise ValueError("Artifact catalog exceeds preparation row limit")
    metadata = Metadata(root, config["max_metadata_bytes"])
    for name in CATALOG:
        metadata.read(name)
    gate, detector = metadata.mapping(GATES), metadata.mapping(DETECTOR)
    acceptance, owner = metadata.mapping(ACCEPTANCE), metadata.mapping(OWNER)
    accepted_policy = owner.get("accepted_policy")
    accepted_policy = accepted_policy if isinstance(accepted_policy, dict) else {}
    owner_digest = accepted_policy.get("current_metadata_updated_sha256")
    policy_binding = metadata.bindings({POLICY: owner_digest}, {POLICY})
    inventory_status = "unavailable_or_invalid"
    try:
        if metadata.artifacts.get(GATES, {}).get("status") != "present":
            raise ValueError("Gate source declarations unavailable")
        rows = metadata.values[INVENTORY]
        held = held_out_sources_from_gate(root / GATES)
        prepare(rows, rows, held, config)
        inventory_status = "fixture_metadata_checks_passed_not_study_admission"
    except (KeyError, OSError, ValueError, TypeError, RecursionError):
        pass
    try:
        states = gate_states(gate, config["max_rows"])
        gate_declarations = "parsed_not_validated_for_confirmation"
    except (ValueError, TypeError, RecursionError):
        states, gate_declarations = [], "unavailable_or_invalid"
    protected = metadata.bindings(acceptance.get("protected_sha256"), {POLICY, GATES, DETECTOR})
    version = accepted_policy.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){1,2}", version):
        version = "unavailable"
    revision = acceptance.get("base_commit")
    if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        revision = None
    runtime_safe = (
        metadata.artifacts.get(DETECTOR, {}).get("status") == "present"
        and detector.get("routing") == "hold_all"
        and "approve_threshold" in detector
        and "reject_threshold" in detector
        and detector["approve_threshold"] is None
        and detector["reject_threshold"] is None
    )
    worksheet_status, lead_count = stage_a_worksheet_status(
        metadata.mapping(STAGE_A_WORKSHEET), config["max_rows"]
    )
    return {
        "schema_version": 1,
        "mode": "readiness_only",
        "status": "BLOCKED_FOR_REAL_STUDY",
        "stage_a": {
            "status": "PREPARATION_ONLY",
            "worksheet_status": worksheet_status,
            "metadata_leads": lead_count,
            "entry_checks_unverified": [
                "actual_access_controls_and_item_admission",
                "committed_instructions_and_owner_understanding",
                "blind_custody_controls_and_instruction_freeze",
            ],
        },
        "observations": {
            "phase2_exit_record": "recorded_local_acceptance"
            if acceptance.get("phase2_local_exit") == "ACCEPTED"
            else "unavailable_or_not_accepted",
            "phase2_current_protected_bindings": protected,
            "policy_content_acceptance": "recorded"
            if accepted_policy.get("content_rules_accepted") is True
            else "not_established",
            "policy_acceptance_current_binding": policy_binding,
            "instruction_candidate_bindings": instruction_bindings(metadata),
            "instruction_freeze": "not_verified_candidate_is_not_freeze",
            "dataset_register": "prose_not_machine_verified_admission",
            "development_fixture_inventory": inventory_status,
            "real_detector_config": "hold_only_null_thresholds"
            if runtime_safe
            else "unsafe_or_unverified_configuration",
            "gate_declarations": gate_declarations,
            "gate_freeze": "declared_draft"
            if gate.get("status") == "draft"
            else "not_verified_even_if_declared_frozen",
        },
        "blockers": [
            {"id": key, "reason": reason}
            for key, reason in (
                (
                    "human_process",
                    "Owner understanding/process completion is not established by this tool.",
                ),
                ("instruction_freeze", "Canonical policy/guide freeze provenance is not verified."),
                (
                    "admission",
                    "No machine-verified admitted study inventory; fixture checks and prose are insufficient.",
                ),
                (
                    "blind_labels",
                    "Real-study custody, exposure validity, blind seals and labels are not verified.",
                ),
                (
                    "design",
                    "Required population, risk, weight, evidence and inference decisions are not verified.",
                ),
                (
                    "operating_validation",
                    "Operating-gate design and enforcing confirmatory validator remain prerequisites.",
                ),
            )
        ],
        "artifacts": metadata.artifacts,
        "gates": states,
        "limits": {
            "max_metadata_bytes": config["max_metadata_bytes"],
            "max_rows": config["max_rows"],
        },
        "config_sha256": config["configuration_sha256"],
        "policy_version": version,
        "policy_version_basis": "owner_record_declaration_not_independent_content_validation",
        "declared_base_commit": revision,
        "git_revision_independently_verified": False,
        "model_version": "not_used",
        "dataset_versions": ["fixture_metadata_only_no_study_admission"],
        "seed": "not_applicable_no_sampling",
        "authorization": {
            "annotation": False,
            "inference": False,
            "confirmation": False,
            "automatic_routing": False,
        },
        "git_freeze_provenance_verified": False,
        "ml_result_state": "Untested",
        "ml_wording": WORDING,
        "source_sha256": {
            name: sha((ROOT / name).read_bytes())
            for name in (
                "scripts/phase3_readiness.py",
                "scripts/stage_a_retention.py",
                "scripts/validation_prep.py",
                "scripts/phase0.py",
                "scripts/labeling_rehearsal.py",
                "airlock/config.py",
            )
        },
        "limitations": "Fixed-catalog metadata observations only. Hash agreement is not authenticity, human completion, admission, freeze or statistical validation. BLOCKED is deliberate; this tool has no authorization path.",
    }


def write_report(report: dict, destination: Path, root: Path = ROOT) -> None:
    destination = destination.absolute()
    results = (root / "results").absolute()
    safe_path(destination)
    if destination.parent != results or destination.suffix != ".json":
        raise ValueError("Report must be a new JSON file directly in results")
    if destination.resolve() != destination or not results.is_dir():
        raise ValueError("Report needs an existing canonical results directory")
    with destination.open("xb") as stream:
        stream.write(encoded(report))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("readiness", "study", "confirmation"), default="readiness"
    )
    parser.add_argument("--report", type=Path)
    parser.add_argument("--last-activity-utc", help="Calculate Stage A deadlines from this record")
    parser.add_argument("--closure-utc", help="Optional recorded Stage A closure time")
    args = parser.parse_args()
    if args.mode != "readiness":
        parser.error("Study and confirmation are unsupported; this is readiness reporting only")
    if args.closure_utc is not None and args.last_activity_utc is None:
        parser.error("A recorded closure requires --last-activity-utc")
    try:
        report = build_report()
        if args.last_activity_utc is not None:
            report["stage_a"]["retention_from_supplied_times"] = plan_retention(
                last_activity_at=args.last_activity_utc,
                closure_at=args.closure_utc,
                idle_days=30,
                retention_days=90,
            )
        if args.report:
            write_report(report, args.report)
    except (OSError, ValueError, TypeError, RecursionError, yaml.YAMLError):
        parser.exit(
            2, "Readiness report refused: invalid configuration or unsafe/unavailable output.\n"
        )
    print(encoded(report).decode("utf8"), end="")


if __name__ == "__main__":
    main()
