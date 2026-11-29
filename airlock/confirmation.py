"""Enforce frozen provenance before opening locked score/label material.

Custody is the local OS owner's responsibility. Hashes and append-only reservation
prevent accidental reruns; they are not independent attestation against that owner.
No function freezes gates, signs owner confirmations or enables serving.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import subprocess
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from airlock.config import ROOT, StrictLoader
from airlock.evaluation import WORDING
from scripts.phase0 import validate as validate_inventory
from scripts.validation_prep import parse_json

SHA = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
REQUIRED = (
    "freeze.git_tag",
    "freeze.frozen_on",
    "labels.guide_commit",
    "labels.adjudication_rule",
    "data.policy_commit",
    "data.split_design",
    "data.split_manifest_sha256",
    "data.cluster_manifest_sha256",
    "power.target_power",
    "power.report_sha256",
    "operating_point.assumed_prevalence",
    "comparator.eligible_candidates",
    "comparator.selected",
    "statistics.seed",
    "gates.G-PRIMARY.criteria.C1_recall_floor.recall_floor",
    "gates.G-PRIMARY.criteria.C2_recall_noninferiority.delta",
    "gates.G-PRIMARY.criteria.C3_flagging_fpr_benefit.m",
    "gates.G-PRIMARY.criteria.C4_review_cap.review_cap",
)
GATE0_REQUIRED = {
    "policy_frozen_with_commit_hash",
    "labeling_guide_frozen",
    "blind_labeling_complete",
    "disputed_labels_preserved",
    "canonical_repository_without_duplicate_specifications",
    "claim_level_split_design_and_dependence_groups_recorded",
    "held_out_source_status_recorded",
    "discordance_and_power_estimated_from_development_data_only",
    "delta_m_recall_floor_review_cap_prevalence_set",
    "comparator_selected_on_development_data_and_frozen",
    "enabled_candidate_configurations_declared_and_hashed",
}
LEDGER_APPLICATION_ID = 0x414C524E
LEDGER_VERSION = 2
LEDGER_TABLES = {"runs", "ledger_context", "outcomes", "sample_media"}
LEDGER_SQL = {
    "runs": "CREATE TABLE runs (sample TEXT NOT NULL PRIMARY KEY, gate_sha256 TEXT NOT NULL, commit_sha TEXT NOT NULL, status TEXT NOT NULL CHECK(status='reserved')) WITHOUT ROWID",
    "ledger_context": "CREATE TABLE ledger_context (id INTEGER NOT NULL PRIMARY KEY CHECK(id=1), repository_identity TEXT NOT NULL, ledger_path_sha256 TEXT NOT NULL)",
    "outcomes": "CREATE TABLE outcomes (sample TEXT NOT NULL PRIMARY KEY REFERENCES runs(sample), kind TEXT NOT NULL CHECK(kind IN ('completed','failed')), result_sha256 TEXT NOT NULL, report_json TEXT NOT NULL, created_at TEXT NOT NULL) WITHOUT ROWID",
    "sample_media": "CREATE TABLE sample_media (media_sha256 BLOB NOT NULL PRIMARY KEY CHECK(typeof(media_sha256)='blob' AND length(media_sha256)=32), sample TEXT NOT NULL REFERENCES runs(sample)) WITHOUT ROWID",
    "runs_no_update": "CREATE TRIGGER runs_no_update BEFORE UPDATE ON runs BEGIN SELECT RAISE(ABORT,'append only'); END",
    "runs_no_delete": "CREATE TRIGGER runs_no_delete BEFORE DELETE ON runs BEGIN SELECT RAISE(ABORT,'append only'); END",
    "runs_no_replace": "CREATE TRIGGER runs_no_replace BEFORE INSERT ON runs WHEN EXISTS(SELECT 1 FROM runs WHERE sample=NEW.sample) BEGIN SELECT RAISE(ABORT,'already reserved'); END",
    "context_no_update": "CREATE TRIGGER context_no_update BEFORE UPDATE ON ledger_context BEGIN SELECT RAISE(ABORT,'append only'); END",
    "context_no_delete": "CREATE TRIGGER context_no_delete BEFORE DELETE ON ledger_context BEGIN SELECT RAISE(ABORT,'append only'); END",
    "context_no_replace": "CREATE TRIGGER context_no_replace BEFORE INSERT ON ledger_context WHEN EXISTS(SELECT 1 FROM ledger_context) BEGIN SELECT RAISE(ABORT,'append only'); END",
    "outcomes_no_update": "CREATE TRIGGER outcomes_no_update BEFORE UPDATE ON outcomes BEGIN SELECT RAISE(ABORT,'append only'); END",
    "outcomes_no_delete": "CREATE TRIGGER outcomes_no_delete BEFORE DELETE ON outcomes BEGIN SELECT RAISE(ABORT,'append only'); END",
    "outcomes_no_replace": "CREATE TRIGGER outcomes_no_replace BEFORE INSERT ON outcomes WHEN EXISTS(SELECT 1 FROM outcomes WHERE sample=NEW.sample) BEGIN SELECT RAISE(ABORT,'outcome already recorded'); END",
    "sample_media_no_update": "CREATE TRIGGER sample_media_no_update BEFORE UPDATE ON sample_media BEGIN SELECT RAISE(ABORT,'append only'); END",
    "sample_media_no_delete": "CREATE TRIGGER sample_media_no_delete BEFORE DELETE ON sample_media BEGIN SELECT RAISE(ABORT,'append only'); END",
    "sample_media_no_replace": "CREATE TRIGGER sample_media_no_replace BEFORE INSERT ON sample_media WHEN EXISTS(SELECT 1 FROM sample_media WHERE media_sha256=NEW.media_sha256) BEGIN SELECT RAISE(ABORT,'media already reserved'); END",
}


def _fixed_semantics(gate: dict) -> None:
    """Schema 2 implements these exact rules, never arbitrary prose instructions."""
    fixed = {
        "definitions.unit_of_analysis": "submission",
        "definitions.positive_label": "VIOLATION",
        "definitions.negative_label": "ALLOW",
        "definitions.flag": ["REJECT", "HOLD"],
        "definitions.flagging_recall": "P(flag | VIOLATION)",
        "definitions.flagging_fpr": "P(flag | ALLOW)",
        "definitions.wrongful_auto_rejection_rate": "P(REJECT | ALLOW)",
        "definitions.missed_violation_rate": "P(APPROVE | VIOLATION)",
        "definitions.auto_reject_precision": "P(VIOLATION | REJECT)",
        "definitions.hold_rate_at_prevalence": "pi * P(HOLD | VIOLATION) + (1 - pi) * P(HOLD | ALLOW)",
        "definitions.human_review": "not_modeled",
        "definitions.diagnostic_exceptions": ["B0", "S"],
        "labels.stored_fields": [
            "initial_labels",
            "initial_disagreement",
            "adjudicated_label",
            "adjudication_status",
        ],
        "labels.adjudication_statuses": ["agreed", "resolved_by_adjudication", "unresolved"],
        "labels.primary_label_when_resolved": "adjudicated_label",
        "labels.initial_disagreement_slice_retained": True,
        "labels.unresolved_items.own_slice": True,
        "labels.unresolved_items.flip_rule": "If result states differ between primary and sensitivity analyses, the final state is INCONCLUSIVE.",
        "data.splits": ["train", "validation", "calibration", "test_locked"],
        "data.leakage_groups": ["origin_group", "near_duplicate_group", "video_id"],
        "power.method": "cluster_bootstrap_simulation",
        "comparator.config_id": "single_detector",
        "comparator.selection_rule": "Lowest development flagging_fpr at the target flagging recall; ties broken by lower hold rate.",
        "operating_point.threshold_selection": "Validation split only. Same procedure and three-way structure for operational systems; controls B0 and S are exempt.",
        "operating_point.threshold_constraints": "0 <= t_approve < t_reject <= 1; if rejection precision cannot be established, disable auto-rejection and HOLD flagged items.",
        "statistics.strata.values": ["ALLOW_only", "VIOLATION_only", "mixed"],
        "statistics.clustering.insufficient_clusters": "INCONCLUSIVE",
        "statistics.clustering.source_resampling.insufficient_sources": "INCONCLUSIVE",
        "gates.G-PRIMARY.system_under_test": "airlock_core",
        "gates.G-PRIMARY.comparator": "single_detector",
        "gates.G-PRIMARY.criteria.C1_recall_floor.statistic": "flagging_recall(system)",
        "gates.G-PRIMARY.criteria.C1_recall_floor.supported_if": "lower bound of the 95% CI >= recall_floor",
        "gates.G-PRIMARY.criteria.C1_recall_floor.negative_if": "upper bound of the 95% CI < recall_floor",
        "gates.G-PRIMARY.criteria.C2_recall_noninferiority.statistic": "flagging_recall(system) - flagging_recall(comparator)",
        "gates.G-PRIMARY.criteria.C2_recall_noninferiority.supported_if": "lower bound >= -delta",
        "gates.G-PRIMARY.criteria.C2_recall_noninferiority.negative_if": "upper bound < -delta",
        "gates.G-PRIMARY.criteria.C3_flagging_fpr_benefit.statistic": "flagging_fpr(comparator) - flagging_fpr(system)",
        "gates.G-PRIMARY.criteria.C3_flagging_fpr_benefit.supported_if": "lower bound >= m",
        "gates.G-PRIMARY.criteria.C3_flagging_fpr_benefit.negative_if": "upper bound < m",
        "gates.G-PRIMARY.criteria.C4_review_cap.statistic": "hold_rate_at_prevalence(system) at operating_point.assumed_prevalence",
        "gates.G-PRIMARY.criteria.C4_review_cap.applies_to": "upper_confidence_bound",
        "gates.G-PRIMARY.criteria.C4_review_cap.supported_if": "upper bound <= review_cap",
        "gates.G-PRIMARY.criteria.C4_review_cap.negative_if": "lower bound > review_cap",
        "gates.G-PRIMARY.optional_criterion.wrongful_rejection_cap.supported_if": "upper bound <= max_upper_bound",
        "gates.G-PRIMARY.optional_criterion.wrongful_rejection_cap.negative_if": "lower bound > max_upper_bound",
        "gates.ablation_gates.A2_calibration.replaces_criterion": "C3_flagging_fpr_benefit",
        "gates.ablation_gates.A2_calibration.statistic_override": "expected calibration error reduction",
        "gates.ablation_gates.A2_calibration.supported_if": "lower bound of ECE(comparator) - ECE(system) >= m_calibration",
        "gates.ablation_gates.A2_calibration.negative_if": "upper bound of ECE(comparator) - ECE(system) < m_calibration",
        "gates.ablation_gates.A2_calibration.still_requires": [
            "C1_recall_floor",
            "C2_recall_noninferiority",
            "C4_review_cap",
        ],
        "result_states.precedence": [
            "UNTESTED_if_no_valid_run",
            "INCONCLUSIVE_if_reliability_or_label_flip",
            "criterion_rules",
        ],
    }
    for key, expected in fixed.items():
        actual = field(gate, key)
        require(type(actual) is type(expected) and actual == expected, "UNSUPPORTED_GATE_SEMANTICS")
    for code, title in (
        ("UNTESTED", "Untested"),
        ("SUPPORTED", "Supported"),
        ("NEGATIVE_FOR_ADOPTION", "Negative for adoption"),
        ("INCONCLUSIVE", "Inconclusive"),
    ):
        require(
            field(gate, "result_states.wording." + code) == WORDING[title], "RESULT_WORDING_CHANGED"
        )
    bindings = {
        "A1_combine": ("airlock_uncalibrated", "single_detector"),
        "A2_calibration": ("airlock_core", "airlock_uncalibrated"),
        "A3_context_check": ("airlock_context", "airlock_core"),
        "A4_account_signals": ("airlock_account_routing", "airlock_core"),
    }
    for name, (system, comparator) in bindings.items():
        require(
            field(gate, f"gates.ablation_gates.{name}.system") == system
            and field(gate, f"gates.ablation_gates.{name}.comparator") == comparator,
            "UNSUPPORTED_GATE_BINDING",
        )
    require(
        set(field(gate, "gates.G-PRIMARY.criteria"))
        == {
            "C1_recall_floor",
            "C2_recall_noninferiority",
            "C3_flagging_fpr_benefit",
            "C4_review_cap",
        },
        "UNSUPPORTED_CRITERIA",
    )
    require(
        set(field(gate, "gates.G-PRIMARY.optional_criterion")) == {"wrongful_rejection_cap"},
        "UNSUPPORTED_CRITERIA",
    )


class ConfirmationRefused(ValueError):
    """A fixed refusal code without paths, scores, labels or credentials."""


def require(condition: bool, code: str) -> None:
    if not condition:
        raise ConfirmationRefused(code)


def field(value: dict, dotted: str):
    try:
        for name in dotted.split("."):
            value = value[name]
        return value
    except (TypeError, KeyError):
        raise ConfirmationRefused("MISSING_REQUIRED_FIELD") from None


def number(value, *, low=0, high=1, strict=False) -> bool:
    try:
        return (
            type(value) in (int, float)
            and math.isfinite(value)
            and (low < value < high if strict else low <= value <= high)
        )
    except OverflowError:
        return False


def _validate_power_report(
    power: dict, gate: dict, runtime: dict, available_clusters: int, inventory: list
) -> None:
    """Bind adequacy to the selected scenario/count and its Monte Carlo lower bound."""
    from airlock.power import monte_carlo_interval

    target = gate["power"]["target_power"]
    require(
        isinstance(power, dict)
        and type(power.get("schema_version")) is int
        and power["schema_version"] == 1
        and power.get("method") == "cluster_bootstrap_simulation"
        and power.get("data") == "development_only"
        and power.get("adequate") is True
        and power.get("target_power") == target,
        "POWER_NOT_ESTABLISHED",
    )
    name, planned = power.get("readiness_scenario_id"), power.get("planned_cluster_count")
    require(
        isinstance(name, str)
        and bool(re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", name))
        and type(planned) is int
        and gate["statistics"]["clustering"]["min_dependence_clusters"]
        <= planned
        <= available_clusters,
        "INVALID_POWER_READINESS_DESIGN",
    )
    results = power.get("scenario_results")
    require(isinstance(results, list) and bool(results), "INCOMPLETE_POWER_REPORT")
    design = power.get("design")
    primary = gate["gates"]["G-PRIMARY"]["criteria"]
    criteria = {
        "recall_floor": primary["C1_recall_floor"]["recall_floor"],
        "delta": primary["C2_recall_noninferiority"]["delta"],
        "m": primary["C3_flagging_fpr_benefit"]["m"],
        "review_cap": primary["C4_review_cap"]["review_cap"],
        "benefit": "fpr_benefit",
    }
    optional_cap = gate["gates"]["G-PRIMARY"]["optional_criterion"]["wrongful_rejection_cap"]
    if optional_cap["enabled"]:
        criteria["wrongful_rejection_cap"] = optional_cap["max_upper_bound"]
    require(
        isinstance(design, dict)
        and isinstance(design.get("criteria"), dict)
        and design.get("criteria") == criteria
        and all(number(design["criteria"][key]) for key in criteria if key != "benefit")
        and design.get("prevalence") == gate["operating_point"]["assumed_prevalence"]
        and design.get("confidence") == 0.95
        and type(design.get("min_clusters")) is int
        and design["min_clusters"] == gate["statistics"]["clustering"]["min_dependence_clusters"]
        and type(design.get("bootstrap_replicates")) is int
        and design["bootstrap_replicates"] == gate["statistics"]["replicates"],
        "POWER_DESIGN_MISMATCH",
    )
    selected, pairs, scenario_ids = None, set(), set()
    for row in results:
        require(isinstance(row, dict), "INVALID_POWER_REPORT")
        scenario, count = row.get("scenario_id"), row.get("hypothetical_dependence_clusters")
        require(
            isinstance(scenario, str)
            and bool(re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", scenario))
            and type(count) is int
            and 2 <= count <= runtime["max_rows"]
            and (scenario, count) not in pairs,
            "INVALID_POWER_REPORT",
        )
        pairs.add((scenario, count))
        scenario_ids.add(scenario)
        simulations, counts = row.get("simulations"), row.get("state_counts")
        require(
            type(simulations) is int
            and 1 <= simulations <= 5000
            and isinstance(counts, dict)
            and set(counts) == {"Supported", "Negative for adoption", "Inconclusive", "Untested"}
            and all(type(value) is int and value >= 0 for value in counts.values())
            and sum(counts.values()) == simulations,
            "INVALID_POWER_SIMULATION_COUNTS",
        )
        interval = row.get("probability_all_acceptance_criteria_pass_under_assumed_effect")
        require(
            isinstance(interval, dict)
            and set(interval)
            == {"estimate", "lower", "upper", "confidence", "method", "successes", "trials"}
            and type(interval.get("successes")) is int
            and interval["successes"] == counts["Supported"]
            and type(interval.get("trials")) is int
            and interval["trials"] == simulations
            and interval.get("confidence") == 0.95,
            "INVALID_MONTE_CARLO_INTERVAL",
        )
        expected = monte_carlo_interval(counts["Supported"], simulations, 0.95)
        require(
            interval.get("method") == expected["method"]
            and all(
                number(interval.get(key))
                and math.isclose(interval[key], expected[key], rel_tol=1e-12, abs_tol=1e-12)
                for key in ("estimate", "lower", "upper", "confidence")
            ),
            "INVALID_MONTE_CARLO_INTERVAL",
        )
        require(
            type(row.get("adequate")) is bool
            and row["adequate"] == (interval["lower"] >= target)
            and number(row.get("assumed_benefit"), low=-1, high=1)
            and number(row.get("expected_discordant_items"), low=0, high=runtime["max_rows"]),
            "INVALID_POWER_REPORT",
        )
        if (scenario, count) == (name, planned):
            selected = row
    require(
        selected is not None
        and selected["adequate"]
        and isinstance(
            power.get("probability_all_acceptance_criteria_pass_under_assumed_effect"), dict
        )
        and all(
            number(power["probability_all_acceptance_criteria_pass_under_assumed_effect"].get(key))
            for key in ("estimate", "lower", "upper", "confidence")
        )
        and all(
            type(power["probability_all_acceptance_criteria_pass_under_assumed_effect"].get(key))
            is int
            for key in ("successes", "trials")
        )
        and selected["probability_all_acceptance_criteria_pass_under_assumed_effect"]
        == power.get("probability_all_acceptance_criteria_pass_under_assumed_effect")
        and number(power.get("expected_discordant_items"), low=0, high=runtime["max_rows"])
        and power.get("expected_discordant_items") == selected["expected_discordant_items"],
        "POWER_NOT_ESTABLISHED",
    )
    imbalance, effects = power.get("directional_imbalance"), power.get("clustering_design_effect")
    require(
        isinstance(imbalance, dict)
        and set(imbalance) == scenario_ids
        and all(number(value, low=-1, high=1) for value in imbalance.values())
        and isinstance(effects, dict)
        and set(effects) == scenario_ids,
        "INVALID_POWER_DIAGNOSTICS",
    )
    for effect in effects.values():
        require(
            isinstance(effect, dict)
            and effect.get("metric") == "paired binary-flag correctness difference mean",
            "INVALID_POWER_DIAGNOSTICS",
        )
        estimate, reason = effect.get("estimate"), effect.get("reason")
        require(
            (
                estimate is None
                and isinstance(reason, str)
                and reason in {"ZERO_ITEM_VARIANCE", "DEGENERATE_CLUSTER_VARIANCE"}
            )
            or (number(estimate, low=0, high=1e9, strict=True) and reason is None),
            "INVALID_POWER_DIAGNOSTICS",
        )
    diagnostics = power.get("scenario_diagnostics")
    require(
        isinstance(diagnostics, list) and len(diagnostics) == len(scenario_ids),
        "INVALID_POWER_DIAGNOSTICS",
    )
    by_id = {row["item_id"]: row for row in inventory}
    seen = set()
    held_sources = set(gate["data"]["held_out_source"]["source_ids"])
    for diagnostic in diagnostics:
        require(isinstance(diagnostic, dict), "INVALID_POWER_DIAGNOSTICS")
        scenario, ids, sources = (
            diagnostic.get("scenario_id"),
            diagnostic.get("item_ids"),
            diagnostic.get("source_ids"),
        )
        require(
            isinstance(scenario, str)
            and scenario in scenario_ids
            and scenario not in seen
            and isinstance(ids, list)
            and len(ids) >= 2
            and all(isinstance(item, str) and item in by_id for item in ids)
            and len(ids) == len(set(ids)),
            "INVALID_POWER_DIAGNOSTICS",
        )
        seen.add(scenario)
        require(
            all(
                by_id[item]["split"] == "train" and by_id[item]["source_id"] not in held_sources
                for item in ids
            ),
            "POWER_USES_TEST_OR_HELD_SOURCE",
        )
        require(
            isinstance(sources, list)
            and sources == sorted({by_id[item]["source_id"] for item in ids})
            and diagnostic.get("clustering_design_effect") == effects[scenario],
            "INVALID_POWER_DIAGNOSTICS",
        )
        hashes = diagnostic.get("source_rows_sha256")
        require(
            isinstance(hashes, dict)
            and set(hashes) == {"system", "comparator"}
            and all(
                isinstance(value, str) and bool(SHA.fullmatch(value)) for value in hashes.values()
            ),
            "INVALID_POWER_DIAGNOSTICS",
        )
    adequate_effects = [
        row["assumed_benefit"]
        for row in results
        if row["hypothetical_dependence_clusters"] == planned
        and row["adequate"]
        and row["assumed_benefit"] > 0
    ]
    require(
        bool(adequate_effects)
        and number(power.get("minimum_detectable_benefit"))
        and power["minimum_detectable_benefit"] > 0
        and power["minimum_detectable_benefit"] == min(adequate_effects),
        "INVALID_MINIMUM_DETECTABLE_BENEFIT",
    )


def ordinary(path: Path, *, missing_leaf=False) -> None:
    require(path.is_absolute() and path.resolve() == path, "UNSAFE_PATH")
    for candidate in (path, *path.parents):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            require(missing_leaf and candidate == path, "MISSING_METADATA")
            continue
        require(
            not stat.S_ISLNK(info.st_mode)
            and not getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024),
            "UNSAFE_PATH",
        )
        require(
            stat.S_ISREG(info.st_mode) if candidate == path else stat.S_ISDIR(info.st_mode),
            "UNSAFE_PATH",
        )


def read(path: Path, limit: int) -> bytes:
    ordinary(path)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "METADATA_TOO_LARGE")
    return raw


def limits() -> dict:
    value = yaml.load((ROOT / "configs/evaluation_runtime.yaml").read_bytes(), Loader=StrictLoader)
    require(
        isinstance(value, dict)
        and set(value)
        == {
            "schema_version",
            "max_metadata_bytes",
            "max_rows",
            "max_bootstrap_replicates",
            "max_ledger_bytes",
            "max_analysis_work_units",
        }
        and type(value["schema_version"]) is int
        and value["schema_version"] == 1,
        "INVALID_RUNTIME_LIMITS",
    )
    for key, ceiling in (
        ("max_metadata_bytes", 67108864),
        ("max_rows", 1000000),
        ("max_bootstrap_replicates", 100000),
        ("max_ledger_bytes", 16777216),
        ("max_analysis_work_units", 1000000000),
    ):
        require(type(value[key]) is int and 0 < value[key] <= ceiling, "INVALID_RUNTIME_LIMITS")
    return value


def git(root: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", *args], cwd=root, env=dict(os.environ), capture_output=True, timeout=15, check=False
    )
    require(result.returncode == 0, "GIT_PROVENANCE_UNAVAILABLE")
    return result.stdout


def enabled_gates(gate: dict) -> dict:
    primary = field(gate, "gates.G-PRIMARY")
    result = {"G-PRIMARY": {**primary, "system": primary.get("system_under_test")}}
    ablations = field(gate, "gates.ablation_gates")
    for key in ("A1_combine", "A2_calibration", "A3_context_check", "A4_account_signals"):
        require(isinstance(ablations.get(key), dict), "INVALID_ABLATION_DECLARATION")
        result[key] = ablations[key]
    for value in result.values():
        require(type(value.get("enabled")) is bool, "INVALID_GATE_ENABLEMENT")
    return result


def _validate_gate(gate: dict) -> None:
    require(
        isinstance(gate, dict)
        and type(gate.get("schema_version")) is int
        and gate["schema_version"] == 2,
        "INVALID_GATE_SCHEMA",
    )
    require(gate.get("status") == "frozen", "GATE_NOT_FROZEN")
    _fixed_semantics(gate)
    required = field(gate, "gate0.required")
    require(
        isinstance(required, list)
        and len(required) == len(GATE0_REQUIRED)
        and set(required) == GATE0_REQUIRED,
        "GATE0_CONTRACT_CHANGED",
    )
    frozen_on = field(gate, "freeze.frozen_on")
    require(isinstance(frozen_on, str) and len(frozen_on) == 10, "INVALID_FREEZE_DATE")
    require(
        date.fromisoformat(frozen_on).isoformat() == frozen_on
        and date.fromisoformat(frozen_on) <= date.today(),
        "INVALID_FREEZE_DATE",
    )
    for name in REQUIRED:
        value = field(gate, name)
        require(value is not None and value != "" and value != [], "NULL_REQUIRED_FIELD")
    require(
        isinstance(field(gate, "labels.guide_commit"), str)
        and COMMIT.fullmatch(field(gate, "labels.guide_commit")) is not None,
        "INVALID_INSTRUCTION_COMMIT",
    )
    require(
        isinstance(field(gate, "data.policy_commit"), str)
        and COMMIT.fullmatch(field(gate, "data.policy_commit")) is not None,
        "INVALID_INSTRUCTION_COMMIT",
    )
    rule = field(gate, "labels.adjudication_rule")
    require(
        isinstance(rule, str)
        and 0 < len(rule.strip()) <= 16384
        and not re.search(r"\b(?:TBD|TODO|draft)\b", rule, re.I),
        "ADJUDICATION_RULE_UNFINISHED",
    )
    require(
        type(field(gate, "labels.independent_passes")) is int
        and field(gate, "labels.independent_passes") >= 2,
        "INVALID_LABEL_PASSES",
    )
    require(
        type(field(gate, "data.slice_min_items_for_claims")) is int
        and field(gate, "data.slice_min_items_for_claims") > 0,
        "INVALID_SLICE_MINIMUM",
    )
    require(
        type(field(gate, "data.real_account_histories_available")) is bool,
        "INVALID_ACCOUNT_HISTORY_STATUS",
    )
    for dotted in (
        "data.split_manifest_sha256",
        "data.cluster_manifest_sha256",
        "power.report_sha256",
    ):
        value = field(gate, dotted)
        require(
            isinstance(value, str) and bool(SHA.fullmatch(value)), "INVALID_REQUIRED_ARTIFACT_HASH"
        )
    design = field(gate, "data.split_design")
    level = field(gate, "gate0.max_testable_claim_level")
    require(type(level) is int and level in (1, 2), "CLAIM_LEVEL_NOT_CONFIRMATORY")
    require(design in ("held_out_source", "within_source"), "INVALID_SPLIT_DESIGN")
    require(field(gate, "data.test_locked.touched_for_selection") is False, "TEST_TOUCHED")
    require(field(gate, "data.held_out_source.used_in_tuning") is False, "HELD_SOURCE_TOUCHED")
    require(
        isinstance(field(gate, "data.test_locked.sample_id"), str)
        and re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", field(gate, "data.test_locked.sample_id"))
        is not None,
        "INVALID_SAMPLE_ID",
    )
    sources = field(gate, "data.held_out_source.source_ids")
    available = field(gate, "data.held_out_source.available")
    require(
        type(available) is bool
        and isinstance(sources, list)
        and all(isinstance(s, str) for s in sources)
        and len(set(sources)) == len(sources),
        "INVALID_HELD_SOURCES",
    )
    require(
        all(isinstance(s, str) and re.fullmatch(r"[a-z0-9][a-z0-9._:-]*", s) for s in sources),
        "INVALID_HELD_SOURCES",
    )
    if design == "held_out_source":
        require(level == 1 and available and bool(sources), "HELD_SOURCE_REQUIRED")
    else:
        require(level == 2 and not available and not sources, "CLAIM_DESIGN_MISMATCH")
    require(
        field(gate, "labels.blind_to_model_scores") is True
        and field(gate, "labels.unresolved_items.retained") is True
        and field(gate, "labels.unresolved_items.primary_analysis_label") == "VIOLATION"
        and field(gate, "labels.unresolved_items.sensitivity_analysis_label") == "ALLOW",
        "LABEL_SAFEGUARD_CHANGED",
    )
    require(
        field(gate, "definitions.flag") == ["REJECT", "HOLD"]
        and field(gate, "definitions.three_way_structure_for_operational_systems") is True,
        "DECISION_DEFINITION_CHANGED",
    )
    require(
        field(gate, "account_signals.excluded_from_rejection_scorer") is True,
        "ACCOUNT_SCORER_FORBIDDEN",
    )
    require(field(gate, "power.data") == "development_only", "POWER_USES_TEST")
    require(
        field(gate, "comparator.selection_data") == "out_of_fold_development_predictions",
        "COMPARATOR_USES_TEST",
    )
    eligible, selected = (
        field(gate, "comparator.eligible_candidates"),
        field(gate, "comparator.selected"),
    )
    pool = field(gate, "comparator.candidate_pool")
    require(
        isinstance(eligible, list)
        and bool(eligible)
        and isinstance(pool, list)
        and bool(pool)
        and all(
            isinstance(item, str) and bool(re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", item))
            for item in [*pool, *eligible]
        )
        and len(set(pool)) == len(pool)
        and len(set(eligible)) == len(eligible)
        and isinstance(selected, str)
        and selected in eligible
        and set(eligible) <= set(pool),
        "INVALID_COMPARATOR",
    )
    for dotted in ("operating_point.assumed_prevalence", "power.target_power"):
        require(number(field(gate, dotted), strict=True), "INVALID_OPERATING_VALUE")
    for dotted in (
        "operating_point.target_precision_auto_reject",
        "operating_point.target_flagging_recall",
        "gates.G-PRIMARY.criteria.C1_recall_floor.recall_floor",
        "gates.G-PRIMARY.criteria.C2_recall_noninferiority.delta",
        "gates.G-PRIMARY.criteria.C4_review_cap.review_cap",
    ):
        require(number(field(gate, dotted)), "INVALID_OPERATING_VALUE")
    require(
        number(field(gate, "gates.G-PRIMARY.criteria.C3_flagging_fpr_benefit.m"), strict=True),
        "INVALID_BENEFIT_MARGIN",
    )
    require(
        isinstance(field(gate, "operating_point.sensitivity_prevalences"), list)
        and bool(field(gate, "operating_point.sensitivity_prevalences"))
        and all(
            number(p, strict=True) for p in field(gate, "operating_point.sensitivity_prevalences")
        ),
        "INVALID_PREVALENCES",
    )
    prevalence_values = field(gate, "operating_point.sensitivity_prevalences")
    require(
        len(set(prevalence_values)) == len(prevalence_values)
        and any(
            value != field(gate, "operating_point.assumed_prevalence")
            for value in prevalence_values
        ),
        "INVALID_PREVALENCES",
    )
    stats = field(gate, "statistics")
    require(
        stats.get("method") == "paired_cluster_bootstrap_percentile"
        and stats.get("interval") == "two_sided_95"
        and stats.get("paired") is True
        and stats.get("strata", {}).get("type") == "cluster_label_composition"
        and stats.get("clustering", {}).get("unit") == "dependence_cluster"
        and stats["clustering"].get("fallback_to_finer_unit") is False,
        "UNSUPPORTED_STATISTICS",
    )
    require(type(stats.get("seed")) is int and 0 <= stats["seed"] < 2**63, "INVALID_SEED")
    for value in (stats.get("replicates"), stats["clustering"].get("min_dependence_clusters")):
        require(type(value) is int and value >= 2, "INVALID_STATISTICAL_COUNT")
    source = stats["clustering"].get("source_resampling", {})
    require(
        type(source.get("enabled")) is bool
        and type(source.get("min_sources")) is int
        and source["min_sources"] >= 2,
        "INVALID_SOURCE_RESAMPLING",
    )
    gates, candidates = enabled_gates(gate), field(gate, "gate_candidate_configs")
    require(isinstance(candidates, dict), "INVALID_CANDIDATES")
    for key, candidate in candidates.items():
        require(
            isinstance(key, str) and bool(re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", key)),
            "INVALID_CANDIDATES",
        )
        require(
            isinstance(candidate, dict) and type(candidate.get("enabled")) is bool,
            "INVALID_CANDIDATES",
        )
        if candidate["enabled"]:
            for name in ("config_sha256", "model_manifest_sha256", "thresholds_sha256"):
                require(
                    isinstance(candidate.get(name), str) and bool(SHA.fullmatch(candidate[name])),
                    "INVALID_CANDIDATE_HASH",
                )
    for declaration in gates.values():
        if declaration["enabled"]:
            for key in (declaration.get("system"), declaration.get("comparator")):
                require(
                    key in candidates and candidates[key]["enabled"],
                    "DISABLED_OR_UNKNOWN_CANDIDATE",
                )
    a2 = gates["A2_calibration"]
    if a2["enabled"]:
        require(number(a2.get("m_calibration"), strict=True), "INVALID_CALIBRATION_MARGIN")
        edges = a2.get("ece_bin_edges")
        require(
            isinstance(edges, list)
            and len(edges) >= 2
            and edges[0] == 0
            and edges[-1] == 1
            and all(number(edge) for edge in edges)
            and all(a < b for a, b in zip(edges, edges[1:])),
            "INVALID_ECE_BINS",
        )
    cap = field(gate, "gates.G-PRIMARY.optional_criterion.wrongful_rejection_cap")
    require(type(cap.get("enabled")) is bool, "INVALID_OPTIONAL_CRITERION")
    if cap["enabled"]:
        require(number(cap.get("max_upper_bound")), "INVALID_REJECTION_CAP")
    if gates["A4_account_signals"]["enabled"]:
        require(
            field(gate, "data.real_account_histories_available") is True,
            "REAL_ACCOUNT_HISTORIES_REQUIRED",
        )
    require(
        type(field(gate, "confirmatory.runs_per_hypothesis_per_test_sample")) is int
        and field(gate, "confirmatory.runs_per_hypothesis_per_test_sample") == 1
        and field(gate, "confirmatory.configs_declared_before_access") is True
        and field(gate, "confirmatory.test_results_select_other_configs_on_same_sample") is False,
        "CONFIRMATORY_DISCIPLINE_CHANGED",
    )


def validate_gate(gate: dict) -> None:
    try:
        _validate_gate(gate)
    except ConfirmationRefused:
        raise
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError, AttributeError):
        raise ConfirmationRefused("MALFORMED_GATE") from None


@dataclass(frozen=True)
class ValidatedStudy:
    gate: dict
    manifest: dict
    repository: Path
    gate_sha256: str
    commit_sha: str
    artifacts: dict
    inventory: list
    runtime: dict


def _validate_request(
    gate_path: Path, manifest_path: Path, *, repository: Path = ROOT
) -> ValidatedStudy:
    runtime = limits()
    root = repository.resolve()
    raw = read(gate_path.absolute(), runtime["max_metadata_bytes"])
    gate = yaml.load(raw, Loader=StrictLoader)
    validate_gate(gate)  # Draft/current framework refuses before any external manifest/test read.
    require(
        gate["statistics"]["replicates"] <= runtime["max_bootstrap_replicates"], "REPLICATE_LIMIT"
    )
    manifest = parse_json(read(manifest_path.absolute(), runtime["max_metadata_bytes"]))
    require(
        isinstance(manifest, dict)
        and type(manifest.get("schema_version")) is int
        and manifest["schema_version"] == 1,
        "INVALID_FREEZE_MANIFEST",
    )
    require(
        set(manifest)
        <= {
            "schema_version",
            "repository_identity",
            "commit_sha",
            "gate_file_sha256",
            "git_tag",
            "artifact_paths",
            "gate0_checks",
            "test_packet_path",
            "test_packet_sha256",
            "run_ledger_path",
            "analysis_plan_sha256",
            "real_account_history_access_sha256",
            "frozen_on",
        },
        "UNSUPPORTED_MANIFEST_FIELDS",
    )
    if "frozen_on" in manifest:
        require(manifest["frozen_on"] == gate["freeze"]["frozen_on"], "FREEZE_DATE_MISMATCH")
    require(gate_path.resolve() == root / "configs/evidence_gates.yaml", "NONCANONICAL_GATE")
    require(
        Path(git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve() == root,
        "NONCANONICAL_REPOSITORY",
    )
    require(not git(root, "status", "--porcelain", "--untracked-files=all"), "DIRTY_REPOSITORY")
    declared_manifest = (root / field(gate, "freeze.provenance_record")).absolute()
    require(
        declared_manifest.resolve() == manifest_path.resolve()
        and not manifest_path.resolve().is_relative_to(root),
        "FREEZE_MANIFEST_CUSTODY_MISMATCH",
    )
    require(
        (root / field(gate, "freeze.repository_root")).resolve() == root, "NONCANONICAL_REPOSITORY"
    )
    tag = field(gate, "freeze.git_tag")
    require(
        isinstance(tag, str)
        and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", tag))
        and ".." not in tag,
        "INVALID_FREEZE_TAG",
    )
    commit = git(root, "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}").decode().strip()
    require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "FREEZE_REVISION_MISMATCH")
    digest = hashlib.sha256(raw).hexdigest()
    identity = git(root, "config", "--get", "remote.origin.url").decode().strip()
    require(
        manifest.get("repository_identity") == identity
        and manifest.get("commit_sha") == commit
        and manifest.get("gate_file_sha256") == digest
        and manifest.get("git_tag") == tag,
        "FREEZE_PROVENANCE_MISMATCH",
    )
    require(
        hashlib.sha256(
            git(root, "cat-file", "blob", commit + ":configs/evidence_gates.yaml")
        ).hexdigest()
        == digest,
        "TAGGED_GATE_MISMATCH",
    )
    for name, path in (
        ("labels.guide_commit", "docs/LABELING_GUIDE.md"),
        ("data.policy_commit", "docs/CONTENT_POLICY.md"),
    ):
        instruction = field(gate, name)
        git(root, "merge-base", "--is-ancestor", instruction, commit)
        require(
            git(root, "cat-file", "blob", instruction + ":" + path)
            == git(root, "cat-file", "blob", commit + ":" + path),
            "TAGGED_INSTRUCTION_MISMATCH",
        )
    mapping = manifest.get("artifact_paths")
    require(isinstance(mapping, dict) and mapping, "ARTIFACT_MAP_REQUIRED")
    artifacts = {}
    for expected, relative in mapping.items():
        require(
            isinstance(expected, str)
            and bool(SHA.fullmatch(expected))
            and isinstance(relative, str)
            and Path(relative).suffix == ".json",
            "INVALID_ARTIFACT_REFERENCE",
        )
        path = (root / relative).absolute()
        require(
            path.is_relative_to(root)
            and path.resolve() == path
            and not Path(relative).is_absolute(),
            "UNSAFE_ARTIFACT_REFERENCE",
        )
        value = read(path, runtime["max_metadata_bytes"])
        require(
            hashlib.sha256(value).hexdigest() == expected
            and hashlib.sha256(
                git(root, "cat-file", "blob", commit + ":" + path.relative_to(root).as_posix())
            ).hexdigest()
            == expected,
            "ARTIFACT_HASH_MISMATCH",
        )
        artifacts[expected] = parse_json(value)
    required_hashes = [
        field(gate, key)
        for key in (
            "data.split_manifest_sha256",
            "data.cluster_manifest_sha256",
            "power.report_sha256",
        )
    ]
    for candidate in gate["gate_candidate_configs"].values():
        if candidate["enabled"]:
            required_hashes.extend(
                candidate[name]
                for name in ("config_sha256", "model_manifest_sha256", "thresholds_sha256")
            )
    require(
        all(
            isinstance(d, str) and bool(SHA.fullmatch(d)) and d in artifacts
            for d in required_hashes
        ),
        "UNBOUND_REQUIRED_ARTIFACT",
    )
    attestations = manifest.get("gate0_checks")
    require(
        isinstance(attestations, dict) and set(attestations) == GATE0_REQUIRED,
        "GATE0_EVIDENCE_REQUIRED",
    )
    for name in gate["gate0"]["required"]:
        declaration = attestations.get(name, {})
        require(
            isinstance(declaration, dict)
            and set(declaration) == {"passed", "evidence_sha256"}
            and declaration.get("passed") is True
            and isinstance(declaration.get("evidence_sha256"), str)
            and declaration["evidence_sha256"] in artifacts,
            "GATE0_NOT_PASSED",
        )
    inventory = artifacts[gate["data"]["split_manifest_sha256"]]
    require(
        isinstance(inventory, list) and len(inventory) <= runtime["max_rows"], "INVALID_INVENTORY"
    )
    components = validate_inventory(
        inventory, held_out_sources=set(gate["data"]["held_out_source"]["source_ids"])
    )
    require(any(row["split"] == "test_locked" for row in inventory), "LOCKED_INVENTORY_EMPTY")
    require(
        artifacts[gate["data"]["cluster_manifest_sha256"]] == components,
        "CLUSTER_MANIFEST_MISMATCH",
    )
    power = artifacts[gate["power"]["report_sha256"]]
    locked_ids = {row["item_id"] for row in inventory if row["split"] == "test_locked"}
    locked_cluster_count = sum(bool(set(component) & locked_ids) for component in components)
    _validate_power_report(power, gate, runtime, locked_cluster_count, inventory)
    require(
        isinstance(manifest.get("test_packet_path"), str)
        and isinstance(manifest.get("test_packet_sha256"), str)
        and bool(SHA.fullmatch(manifest["test_packet_sha256"])),
        "LOCKED_PACKET_IDENTITY_REQUIRED",
    )
    packet_path = Path(manifest["test_packet_path"])
    ledger_declaration = manifest.get("run_ledger_path")
    require(
        isinstance(ledger_declaration, str) and bool(ledger_declaration), "LEDGER_CUSTODY_REQUIRED"
    )
    ledger_path = Path(ledger_declaration)
    for external in (packet_path, ledger_path):
        require(
            external.is_absolute()
            and external.resolve() == external
            and not external.is_relative_to(root),
            "EXTERNAL_CUSTODY_REQUIRED",
        )
    require(
        packet_path.suffix == ".json"
        and len({packet_path, ledger_path, manifest_path.resolve()}) == 3,
        "EXTERNAL_CUSTODY_PATH_OVERLAP",
    )
    if enabled_gates(gate)["A4_account_signals"]["enabled"]:
        require(
            manifest.get("real_account_history_access_sha256") in artifacts,
            "ACCOUNT_ACCESS_EVIDENCE_REQUIRED",
        )
    return ValidatedStudy(gate, manifest, root, digest, commit, artifacts, inventory, runtime)


def validate_request(
    gate_path: Path, manifest_path: Path, *, repository: Path = ROOT
) -> ValidatedStudy:
    try:
        return _validate_request(gate_path, manifest_path, repository=repository)
    except ConfirmationRefused:
        raise
    except subprocess.SubprocessError:
        raise ConfirmationRefused("GIT_PROVENANCE_UNAVAILABLE") from None
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RecursionError,
        RuntimeError,
        yaml.YAMLError,
    ):
        raise ConfirmationRefused("MALFORMED_OR_UNAVAILABLE_METADATA") from None


class RunLedger:
    """Reserve a sample and its exact media before opening scores or labels.

    Use an external dedicated private ledger shared by all runs of this study.
    A failed attempt still consumes the sample and its members.
    """

    def __init__(self, path: Path, study: ValidatedStudy):
        self.path, self.study = path.absolute(), study
        self.reserved_here = False
        self._reservation = None
        require(not self.path.is_relative_to(study.repository), "LEDGER_MUST_BE_EXTERNAL")
        ordinary(self.path, missing_leaf=True)
        if os.name == "posix":
            info = self.path.parent.stat()
            require(
                info.st_uid == os.getuid() and not info.st_mode & 0o077, "LEDGER_PARENT_NOT_PRIVATE"
            )
        require(str(self.path) == study.manifest.get("run_ledger_path"), "LEDGER_CUSTODY_MISMATCH")

    def _context(self) -> tuple[str, str]:
        return self.study.manifest["repository_identity"], hashlib.sha256(
            str(self.path).encode()
        ).hexdigest()

    def _schema(self, connection: sqlite3.Connection) -> None:
        require(
            connection.execute("PRAGMA application_id").fetchone()[0] == LEDGER_APPLICATION_ID
            and connection.execute("PRAGMA user_version").fetchone()[0] == LEDGER_VERSION,
            "INVALID_LEDGER_IDENTITY",
        )
        expected = {name: " ".join(sql.lower().split()) for name, sql in LEDGER_SQL.items()}
        actual = {}
        for kind, name, table, sql in connection.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master"
        ):
            if (
                kind == "index"
                and sql is None
                and table in {"runs", "outcomes", "sample_media"}
                and name == f"sqlite_autoindex_{table}_1"
            ):
                continue
            require(
                name in expected and kind == ("table" if name in LEDGER_TABLES else "trigger"),
                "INVALID_LEDGER_SCHEMA",
            )
            actual[name] = " ".join(sql.lower().split()) if isinstance(sql, str) else None
        require(actual == expected, "INVALID_LEDGER_SCHEMA")
        columns = {
            "runs": [
                (0, "sample", "TEXT", 1, None, 1, 0),
                (1, "gate_sha256", "TEXT", 1, None, 0, 0),
                (2, "commit_sha", "TEXT", 1, None, 0, 0),
                (3, "status", "TEXT", 1, None, 0, 0),
            ],
            "ledger_context": [
                (0, "id", "INTEGER", 1, None, 1, 0),
                (1, "repository_identity", "TEXT", 1, None, 0, 0),
                (2, "ledger_path_sha256", "TEXT", 1, None, 0, 0),
            ],
            "outcomes": [
                (0, "sample", "TEXT", 1, None, 1, 0),
                (1, "kind", "TEXT", 1, None, 0, 0),
                (2, "result_sha256", "TEXT", 1, None, 0, 0),
                (3, "report_json", "TEXT", 1, None, 0, 0),
                (4, "created_at", "TEXT", 1, None, 0, 0),
            ],
            "sample_media": [
                (0, "media_sha256", "BLOB", 1, None, 1, 0),
                (1, "sample", "TEXT", 1, None, 0, 0),
            ],
        }
        for table, expected_columns in columns.items():
            require(
                connection.execute("PRAGMA table_xinfo(" + table + ")").fetchall()
                == expected_columns,
                "INVALID_LEDGER_COLUMNS",
            )
        require(
            connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
            "INVALID_LEDGER_INTEGRITY",
        )
        require(
            not connection.execute("PRAGMA foreign_key_check").fetchall(),
            "INVALID_LEDGER_REFERENCE",
        )
        require(
            connection.execute(
                "SELECT sample FROM runs EXCEPT SELECT sample FROM sample_media"
            ).fetchone()
            is None,
            "MISSING_LEDGER_SAMPLE_MEDIA",
        )
        require(
            connection.execute(
                "SELECT id,repository_identity,ledger_path_sha256 FROM ledger_context"
            ).fetchall()
            == [(1, *self._context())],
            "LEDGER_CONTEXT_MISMATCH",
        )
        for sample, gate_hash, commit_hash, status in connection.execute(
            "SELECT sample,gate_sha256,commit_sha,status FROM runs"
        ):
            require(
                isinstance(sample, str)
                and bool(re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", sample))
                and isinstance(gate_hash, str)
                and bool(SHA.fullmatch(gate_hash))
                and isinstance(commit_hash, str)
                and bool(COMMIT.fullmatch(commit_hash))
                and status == "reserved",
                "INVALID_LEDGER_RECORD",
            )
        for sample, kind, digest, raw, created_at in connection.execute(
            "SELECT sample,kind,result_sha256,report_json,created_at FROM outcomes"
        ):
            require(
                kind in {"completed", "failed"}
                and isinstance(raw, str)
                and len(raw.encode()) <= self.study.runtime["max_metadata_bytes"]
                and isinstance(digest, str)
                and hashlib.sha256(raw.encode()).hexdigest() == digest,
                "INVALID_LEDGER_OUTCOME",
            )
            try:
                decoded = parse_json(raw.encode())
                timestamp = (
                    datetime.fromisoformat(created_at) if isinstance(created_at, str) else None
                )
            except (ValueError, TypeError, RecursionError):
                raise ConfirmationRefused("INVALID_LEDGER_OUTCOME") from None
            require(
                isinstance(decoded, dict)
                and timestamp is not None
                and timestamp.tzinfo is not None,
                "INVALID_LEDGER_OUTCOME",
            )

    def _check_size(self, connection: sqlite3.Connection) -> None:
        pages = connection.execute("PRAGMA page_count").fetchone()[0]
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        require(pages * page_size <= self.study.runtime["max_ledger_bytes"], "LEDGER_LIMIT")

    def reserve(self) -> None:
        require(not self.reserved_here, "SAMPLE_ALREADY_RESERVED")
        sample = self.study.gate["data"]["test_locked"]["sample_id"]
        media = sorted(
            {
                bytes.fromhex(row["media_sha256"])
                for row in self.study.inventory
                if row["split"] == "test_locked"
            }
        )
        require(bool(media), "LOCKED_INVENTORY_EMPTY")
        try:
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            descriptor = None
        created = descriptor is not None
        if descriptor is not None:
            os.close(descriptor)
        ordinary(self.path)
        if os.name == "posix":
            require(
                not self.path.stat().st_mode & 0o077 and self.path.stat().st_uid == os.getuid(),
                "LEDGER_NOT_PRIVATE",
            )
        require(self.path.stat().st_size <= self.study.runtime["max_ledger_bytes"], "LEDGER_LIMIT")
        for suffix in ("-wal", "-shm", "-journal"):
            journal = self.path.with_name(self.path.name + suffix)
            if journal.exists() or journal.is_symlink():
                ordinary(journal)
                if os.name == "posix":
                    info = journal.stat()
                    require(
                        info.st_uid == os.getuid() and not info.st_mode & 0o077,
                        "LEDGER_JOURNAL_NOT_PRIVATE",
                    )
        try:
            with closing(sqlite3.connect(self.path, timeout=5, isolation_level=None)) as connection:
                connection.execute("PRAGMA trusted_schema=OFF")
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("BEGIN IMMEDIATE")
                try:
                    if created:
                        require(
                            not connection.execute("SELECT name FROM sqlite_master").fetchall(),
                            "INVALID_LEDGER_SCHEMA",
                        )
                        for sql in LEDGER_SQL.values():
                            connection.execute(sql)
                        connection.execute("PRAGMA application_id=" + str(LEDGER_APPLICATION_ID))
                        connection.execute("PRAGMA user_version=" + str(LEDGER_VERSION))
                        connection.execute(
                            "INSERT INTO ledger_context VALUES(1,?,?)", self._context()
                        )
                    self._schema(connection)
                    connection.execute(
                        "INSERT INTO runs VALUES(?,?,?,'reserved')",
                        (sample, self.study.gate_sha256, self.study.commit_sha),
                    )
                    try:
                        connection.executemany(
                            "INSERT INTO sample_media VALUES(?,?)",
                            ((digest, sample) for digest in media),
                        )
                    except sqlite3.IntegrityError:
                        raise ConfirmationRefused("LOCKED_MEDIA_ALREADY_RESERVED") from None
                    self._check_size(connection)
                    connection.commit()
                    self._reservation = (sample, self.study.gate_sha256, self.study.commit_sha)
                    self.reserved_here = True
                except sqlite3.IntegrityError:
                    connection.rollback()
                    raise ConfirmationRefused("SAMPLE_ALREADY_RESERVED") from None
                except BaseException:
                    connection.rollback()
                    raise
        except sqlite3.Error:
            raise ConfirmationRefused("LEDGER_UNAVAILABLE_OR_INVALID") from None

    def record_outcome(self, report: dict, kind: str = "completed") -> dict:
        require(self.reserved_here and self._reservation is not None, "NO_LOCAL_RESERVATION")
        require(
            isinstance(kind, str) and kind in {"completed", "failed"} and isinstance(report, dict),
            "INVALID_OUTCOME",
        )
        try:
            raw = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (ValueError, TypeError, OverflowError, RecursionError):
            raise ConfirmationRefused("INVALID_OUTCOME") from None
        require(
            len(raw.encode())
            <= min(
                self.study.runtime["max_metadata_bytes"], self.study.runtime["max_ledger_bytes"]
            ),
            "OUTCOME_LIMIT",
        )
        ordinary(self.path)
        require(self.path.stat().st_size <= self.study.runtime["max_ledger_bytes"], "LEDGER_LIMIT")
        digest = hashlib.sha256(raw.encode()).hexdigest()
        try:
            with closing(sqlite3.connect(self.path, timeout=5, isolation_level=None)) as connection:
                connection.execute("PRAGMA trusted_schema=OFF")
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("BEGIN IMMEDIATE")
                try:
                    self._schema(connection)
                    sample, gate_hash, commit_hash = self._reservation
                    require(
                        connection.execute(
                            "SELECT gate_sha256,commit_sha,status FROM runs WHERE sample=?",
                            (sample,),
                        ).fetchone()
                        == (gate_hash, commit_hash, "reserved"),
                        "RESERVATION_BINDING_MISMATCH",
                    )
                    connection.execute(
                        "INSERT INTO outcomes VALUES(?,?,?,?,?)",
                        (sample, kind, digest, raw, datetime.now(timezone.utc).isoformat()),
                    )
                    self._check_size(connection)
                    connection.commit()
                except sqlite3.IntegrityError:
                    connection.rollback()
                    raise ConfirmationRefused("OUTCOME_ALREADY_RECORDED") from None
                except BaseException:
                    connection.rollback()
                    raise
        except sqlite3.Error:
            raise ConfirmationRefused("LEDGER_UNAVAILABLE_OR_INVALID") from None
        return {"sample": self._reservation[0], "kind": kind, "result_sha256": digest}


def _locked_packet(
    study: ValidatedStudy, ledger_path: Path, *, ledger: RunLedger | None = None
) -> dict:
    if ledger is None:
        ledger = RunLedger(ledger_path, study)
    require(
        ledger.path == ledger_path.absolute() and ledger.study is study, "LEDGER_INSTANCE_MISMATCH"
    )
    ledger.reserve()  # Must precede even opening/decoding the score/label packet.
    path = Path(study.manifest["test_packet_path"])
    require(
        path.is_absolute() and not path.is_relative_to(study.repository),
        "LOCKED_PACKET_MUST_BE_EXTERNAL",
    )
    raw = read(path, study.runtime["max_metadata_bytes"])
    require(
        hashlib.sha256(raw).hexdigest() == study.manifest["test_packet_sha256"],
        "LOCKED_PACKET_HASH_MISMATCH",
    )
    value = parse_json(raw)
    require(
        isinstance(value, dict)
        and type(value.get("schema_version")) is int
        and value["schema_version"] == 1
        and value.get("test_sample_id") == study.gate["data"]["test_locked"]["sample_id"],
        "INVALID_LOCKED_PACKET",
    )
    return value


def locked_packet(
    study: ValidatedStudy, ledger_path: Path, *, ledger: RunLedger | None = None
) -> dict:
    try:
        return _locked_packet(study, ledger_path, ledger=ledger)
    except ConfirmationRefused:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, RuntimeError):
        raise ConfirmationRefused("MALFORMED_OR_UNAVAILABLE_LOCKED_PACKET") from None
