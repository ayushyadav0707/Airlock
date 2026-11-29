"""Frozen-artifact score evaluation; no serving enablement or test-side selection."""

from __future__ import annotations

import copy
import hashlib
from datetime import datetime, timezone
from pathlib import Path

from airlock import diagnostics, evaluation, modeling
from airlock.confirmation import (
    RunLedger,
    ValidatedStudy,
    enabled_gates,
    locked_packet,
    require,
    validate_request,
)
from airlock.feature_provenance import validate_feature_provenance
from scripts.phase0 import clusters, identifier
from scripts.validation_prep import encoded

COMPARATOR_FEATURES = {
    "nudenet": "nudenet_explicit",
    "openai_moderation": "openai_sexual",
    "falconsai_local": "falconsai_nsfw",
}


def analysis_plan(study: ValidatedStudy) -> dict:
    digest = study.manifest.get("analysis_plan_sha256")
    require(isinstance(digest, str) and digest in study.artifacts, "FROZEN_ANALYSIS_PLAN_REQUIRED")
    value = study.artifacts[digest]
    require(
        isinstance(value, dict)
        and {"schema_version", "ece_bin_edges", "slice_names", "slice_assignments"} <= set(value)
        and not set(value)
        - {"schema_version", "ece_bin_edges", "slice_names", "slice_assignments", "diagnostics"}
        and type(value["schema_version"]) is int
        and value["schema_version"] == 1,
        "INVALID_ANALYSIS_PLAN",
    )
    evaluation.frozen_bins(value["ece_bin_edges"])
    names, assignments = value["slice_names"], value["slice_assignments"]
    require(
        isinstance(names, list)
        and len(set(names)) == len(names)
        and {"initial_disagreement", "unresolved"} <= set(names),
        "INVALID_FROZEN_SLICES",
    )
    for name in names:
        identifier(name, "frozen slice")
    locked = {row["item_id"] for row in study.inventory if row["split"] == "test_locked"}
    require(
        isinstance(assignments, dict) and set(assignments) == locked, "SLICE_ASSIGNMENTS_MISMATCH"
    )
    for tags in assignments.values():
        require(
            isinstance(tags, list)
            and len(tags) == len(set(tags))
            and set(tags) <= set(names)
            and not {"initial_disagreement", "unresolved"} & set(tags),
            "INVALID_SLICE_ASSIGNMENTS",
        )
    a2 = enabled_gates(study.gate)["A2_calibration"]
    if a2["enabled"]:
        require(value["ece_bin_edges"] == a2["ece_bin_edges"], "ECE_BINS_MISMATCH")
    declarations = value.get("diagnostics", {})
    require(
        isinstance(declarations, dict) and not set(declarations) - {"B0", "S"},
        "INVALID_DIAGNOSTICS",
    )
    for name, declaration in declarations.items():
        require(
            isinstance(declaration, dict) and type(declaration.get("enabled")) is bool,
            "INVALID_DIAGNOSTICS",
        )
        if name == "S" and declaration["enabled"]:
            digest = declaration.get("artifact_sha256")
            require(digest in study.artifacts, "UNBOUND_SOURCE_DIAGNOSTIC")
            artifact = diagnostics.validate_source_artifact(study.artifacts[digest])
            inventory = {r["item_id"]: r for r in study.inventory}
            require(
                artifact["fit_scope"] == "train_only"
                and all(
                    item in inventory
                    and inventory[item]["split"] == "train"
                    and inventory[item]["source_id"]
                    not in study.gate["data"]["held_out_source"]["source_ids"]
                    for item in artifact["training_item_ids"]
                ),
                "SOURCE_DIAGNOSTIC_FIT_MEMBERSHIP_MISMATCH",
            )
    return copy.deepcopy(value)


def frozen_models(study: ValidatedStudy) -> dict:
    """Validate models, thresholds and development membership before test access."""
    result = {}
    inventory = {row["item_id"]: row for row in study.inventory}
    held = set(study.gate["data"]["held_out_source"]["source_ids"])
    operating = study.gate["operating_point"]
    bundle_hashes = {
        candidate["model_manifest_sha256"]
        for candidate in study.gate["gate_candidate_configs"].values()
        if candidate["enabled"]
    }
    require(len(bundle_hashes) == 1, "INCOMPARABLE_MODEL_DEVELOPMENT_BUNDLES")
    provenance_hashes = set()
    for name, declaration in study.gate["gate_candidate_configs"].items():
        if not declaration["enabled"]:
            continue
        config = study.artifacts[declaration["config_sha256"]]
        require(
            isinstance(config, dict)
            and set(config) == {"schema_version", "system_id", "feature_provenance_sha256"}
            and type(config["schema_version"]) is int
            and config["schema_version"] == 1
            and isinstance(config["system_id"], str),
            "INVALID_CANDIDATE_CONFIG",
        )
        artifact = modeling.load_artifact(study.artifacts[declaration["model_manifest_sha256"]])
        payload = artifact["payload"]
        feature_hash = config["feature_provenance_sha256"]
        require(
            isinstance(feature_hash, str) and feature_hash in study.artifacts,
            "FEATURE_PROVENANCE_REQUIRED",
        )
        provenance_hashes.add(feature_hash)
        feature_manifest = validate_feature_provenance(
            study.artifacts[feature_hash],
            features=payload["config"]["features"],
            artifacts=study.artifacts,
        )
        require(
            payload["systems"]["airlock_core"]["weights"]
            == payload["systems"]["airlock_uncalibrated"]["weights"],
            "CALIBRATION_ABLATION_CHANGED_MODEL",
        )
        eligible = {
            name
            for name, feature in COMPARATOR_FEATURES.items()
            if feature in payload["config"]["features"]
        }
        require(
            set(study.gate["comparator"]["eligible_candidates"]) == eligible,
            "COMPARATOR_POOL_MISMATCH",
        )
        system = config["system_id"]
        require(system in payload["systems"], "UNKNOWN_FROZEN_MODEL")
        require(
            payload["targets"]["target_flagging_recall"] == operating["target_flagging_recall"]
            and payload["targets"]["target_precision_auto_reject"]
            == operating["target_precision_auto_reject"],
            "UNEQUAL_THRESHOLD_SELECTION_TARGETS",
        )
        thresholds = study.artifacts[declaration["thresholds_sha256"]]
        require(
            thresholds == payload["systems"][system]["thresholds"], "THRESHOLD_ARTIFACT_MISMATCH"
        )
        provenance = payload["provenance"]
        require(
            set(provenance["held_out_source_ids"]) == held, "MODEL_HELD_SOURCE_DECLARATION_MISMATCH"
        )
        for split, members in provenance["split_item_ids"].items():
            require(
                all(
                    item in inventory
                    and inventory[item]["split"] == split
                    and inventory[item]["source_id"] not in held
                    for item in members
                ),
                "MODEL_FIT_MEMBERSHIP_MISMATCH",
            )
            require(
                sorted({inventory[item]["source_id"] for item in members})
                == provenance["split_source_ids"][split],
                "MODEL_SOURCE_MEMBERSHIP_MISMATCH",
            )
            for group in ("origin_group", "near_duplicate_group", "video_id", "media_sha256"):
                expected = sorted(
                    {
                        inventory[item][group]
                        for item in members
                        if inventory[item].get(group) is not None
                    }
                )
                require(
                    expected == provenance["split_dependence_groups"][split][group],
                    "MODEL_DEPENDENCE_MEMBERSHIP_MISMATCH",
                )
        require(
            all(
                item in inventory
                and inventory[item]["split"] == "train"
                and inventory[item]["source_id"] not in held
                for item in provenance["comparator_oof_item_ids"]
            ),
            "COMPARATOR_FIT_MEMBERSHIP_MISMATCH",
        )
        oof_ids = provenance["comparator_oof_item_ids"]
        for group in ("origin_group", "near_duplicate_group", "video_id", "media_sha256"):
            expected = sorted(
                {
                    inventory[item][group]
                    for item in oof_ids
                    if inventory[item].get(group) is not None
                }
            )
            require(
                expected == provenance["comparator_oof_dependence_groups"][group],
                "COMPARATOR_DEPENDENCE_MEMBERSHIP_MISMATCH",
            )
        expected_comparator = COMPARATOR_FEATURES.get(study.gate["comparator"]["selected"])
        require(
            expected_comparator is not None
            and payload["selected_comparator"] == "single_" + expected_comparator
            and provenance["comparator_oof_sha256"] is not None,
            "COMPARATOR_MODEL_MISMATCH",
        )
        if name in ("airlock_core", "airlock_uncalibrated", "single_detector"):
            require(system == name, "CANDIDATE_ROLE_MISMATCH")
        # Context/account routing require their own implemented frozen scorers.
        # A mislabeled core model must never stand in for an unimplemented candidate.
        require(
            name not in ("airlock_context", "airlock_account_routing"), "UNIMPLEMENTED_CANDIDATE"
        )
        result[name] = {
            "artifact": artifact,
            "system_id": system,
            "thresholds": copy.deepcopy(thresholds),
            "feature_provenance": feature_manifest,
        }
    require(len(provenance_hashes) == 1, "INCOMPARABLE_FEATURE_PROVENANCE")
    return result


def bootstrap_options(study: ValidatedStudy, bins: list) -> dict:
    stats = study.gate["statistics"]
    source = stats["clustering"]["source_resampling"]
    return {
        "prevalence": study.gate["operating_point"]["assumed_prevalence"],
        "bin_edges": bins,
        "replicates": stats["replicates"],
        "confidence": 0.95,
        "min_clusters": stats["clustering"]["min_dependence_clusters"],
        "seed": stats["seed"],
        "resampling_unit": "source" if source["enabled"] else "dependence_cluster",
        "min_sources": source["min_sources"] if source["enabled"] else None,
    }


def evaluate_systems(
    study: ValidatedStudy, plan: dict, systems: dict[str, list[dict]], *, valid_run: bool = True
) -> dict:
    """No fit/threshold-selection functions are reachable from this analysis path."""
    gate = study.gate
    options = bootstrap_options(study, plan["ece_bin_edges"])
    criteria = gate["gates"]["G-PRIMARY"]["criteria"]
    cap = gate["gates"]["G-PRIMARY"]["optional_criterion"]["wrongful_rejection_cap"]
    reports = {}
    for name, declaration in enabled_gates(gate).items():
        if not declaration["enabled"]:
            reports[name] = {"state": "Untested", "wording": evaluation.WORDING["Untested"]}
            continue
        m = declaration.get("m", criteria["C3_flagging_fpr_benefit"]["m"])
        benefit = "fpr_benefit"
        if name == "A2_calibration":
            m, benefit = declaration["m_calibration"], "ece_benefit"
        gate_options = {
            "recall_floor": criteria["C1_recall_floor"]["recall_floor"],
            "delta": criteria["C2_recall_noninferiority"]["delta"],
            "m": m,
            "review_cap": criteria["C4_review_cap"]["review_cap"],
            "enabled": True,
            "valid_run": valid_run,
            "benefit": benefit,
            "wrongful_rejection_cap": cap["max_upper_bound"] if cap["enabled"] else None,
        }
        a, b = systems[declaration["system"]], systems[declaration["comparator"]]
        report = evaluation.evaluate_with_label_sensitivity(
            a, b, bootstrap_options=options, gate_options=gate_options
        )
        strict_a, strict_b = (
            evaluation.resolve_labels(a, strict=True),
            evaluation.resolve_labels(b, strict=True),
        )
        report["strict_slice_intervals"] = evaluation.paired_slice_reports(
            strict_a, strict_b, slice_names=plan["slice_names"], bootstrap_options=options
        )
        lenient_a, lenient_b = (
            evaluation.resolve_labels(a, strict=False),
            evaluation.resolve_labels(b, strict=False),
        )
        report["lenient_slice_intervals"] = evaluation.paired_slice_reports(
            lenient_a, lenient_b, slice_names=plan["slice_names"], bootstrap_options=options
        )
        report["slice_readiness"] = {
            slice_name: {
                "sample_size": sum(slice_name in row.get("slices", []) for row in strict_a),
                "exploratory": sum(slice_name in row.get("slices", []) for row in strict_a)
                < gate["data"]["slice_min_items_for_claims"],
            }
            for slice_name in plan["slice_names"]
        }
        report.update(
            dataset_version=sorted(
                {r["dataset_version"] for r in study.inventory if r["split"] == "test_locked"}
            ),
            claim_level=gate["gate0"]["max_testable_claim_level"],
            claim_wording=gate["gate0"]["claim_levels"][gate["gate0"]["max_testable_claim_level"]][
                "wording"
            ],
            sample_size=len(a),
            interval=gate["statistics"]["interval"],
            gate_file_tag=gate["freeze"]["git_tag"],
            configuration_id=declaration["system"],
            result_state=report["state"],
        )
        reports[name] = report
    tables, frontiers = {}, []
    prevalences = [
        gate["operating_point"]["assumed_prevalence"],
        *gate["operating_point"]["sensitivity_prevalences"],
    ]
    for name, rows in systems.items():
        resolved = evaluation.resolve_labels(rows, strict=True)
        strict_table = evaluation.report_by_slice(
            resolved,
            slice_names=plan["slice_names"],
            bin_edges=plan["ece_bin_edges"],
            prevalence=prevalences[0],
        )
        tables[name] = {
            "strict": strict_table,
            "lenient": evaluation.report_by_slice(
                evaluation.resolve_labels(rows, strict=False),
                slice_names=plan["slice_names"],
                bin_edges=plan["ece_bin_edges"],
                prevalence=prevalences[0],
            ),
            "dataset_version": sorted(
                {r["dataset_version"] for r in study.inventory if r["split"] == "test_locked"}
            ),
            "claim_level": gate["gate0"]["max_testable_claim_level"],
            "sample_size": len(rows),
            "interval": gate["statistics"]["interval"],
            "gate_file_tag": gate["freeze"]["git_tag"],
            "configuration_id": name,
            "result_state": {
                g: r["state"]
                for g, r in reports.items()
                if enabled_gates(gate)[g].get("system") == name
            },
        }
        for prevalence in dict.fromkeys(prevalences):
            measured = evaluation.metrics(
                resolved, bin_edges=plan["ece_bin_edges"], prevalence=prevalence
            )
            frontiers.append(
                {
                    "configuration_id": name,
                    "assumed_prevalence": prevalence,
                    "thresholds_sha256": gate["gate_candidate_configs"][name]["thresholds_sha256"],
                    "selection_split": "validation",
                    "frozen": True,
                    "review_items_per_1000": None
                    if measured["hold_rate_at_prevalence"] is None
                    else 1000 * measured["hold_rate_at_prevalence"],
                    "missed_violations_per_1000": None
                    if measured["missed_violation_rate"] is None
                    else 1000 * prevalence * measured["missed_violation_rate"],
                    "wrongful_auto_rejections_per_1000": None
                    if measured["wrongful_auto_rejection_rate"] is None
                    else 1000 * (1 - prevalence) * measured["wrongful_auto_rejection_rate"],
                    "scope": "scenario estimate at predeclared frozen operating point; no test-side threshold sweep",
                }
            )
    return {"gates": reports, "system_tables": tables, "frozen_operating_points": frontiers}


def _run_reserved(
    study: ValidatedStudy, plan: dict, models: dict, ledger_path: Path, ledger: RunLedger
) -> dict:
    packet = locked_packet(study, ledger_path, ledger=ledger)
    require(
        set(packet) == {"schema_version", "test_sample_id", "rows"}, "INVALID_LOCKED_PACKET_FIELDS"
    )
    rows = packet["rows"]
    require(
        isinstance(rows, list) and 0 < len(rows) <= study.runtime["max_rows"],
        "INVALID_LOCKED_ROW_COUNT",
    )
    inventory = {row["item_id"]: row for row in study.inventory if row["split"] == "test_locked"}
    members, prepared = set(), []
    fields = {
        "item_id",
        "features",
        "initial_labels",
        "initial_disagreement",
        "adjudicated_label",
        "adjudication_status",
    }
    for row in rows:
        require(isinstance(row, dict) and set(row) == fields, "INVALID_LOCKED_ROW_FIELDS")
        item = row["item_id"]
        require(
            isinstance(item, str) and item in inventory and item not in members,
            "LOCKED_MEMBERSHIP_MISMATCH",
        )
        members.add(item)
        prepared.append({**inventory[item], **row, "slices": plan["slice_assignments"][item]})
    require(members == set(inventory), "LOCKED_ITEMS_MISSING")
    systems = {}
    for name, model in models.items():
        scores = modeling.score_rows(model["artifact"], prepared, system=model["system_id"])
        require(len(scores) == len(prepared), "INCOMPLETE_FIXED_MODEL_PREDICTIONS")
        systems[name] = [
            {**row, "score": score, "verdict": modeling.verdict(score, model["thresholds"])}
            for row, score in zip(prepared, scores)
        ]
    synthetic = any(model["feature_provenance"]["synthetic_fixture"] for model in models.values())
    result = evaluate_systems(study, plan, systems, valid_run=not synthetic)
    controls = {}
    declarations = plan.get("diagnostics", {})
    for name, declaration in declarations.items():
        if not declaration["enabled"]:
            continue
        if name == "S":
            predictions = diagnostics.predict_source_only(
                study.artifacts[declaration["artifact_sha256"]],
                [row["source_id"] for row in prepared],
            )
        else:
            predictions = [{"score": 0.0, "verdict": "APPROVE"} for _ in prepared]
        rows = evaluation.resolve_labels(
            [
                {**row, "score": prediction["score"], "verdict": prediction["verdict"]}
                for row, prediction in zip(prepared, predictions)
            ],
            strict=True,
        )
        controls[name] = {
            "diagnostic_only": True,
            "adoption_result_state": "Untested",
            "metrics": evaluation.report_by_slice(
                rows,
                slice_names=plan["slice_names"],
                bin_edges=plan["ece_bin_edges"],
                prevalence=study.gate["operating_point"]["assumed_prevalence"],
            ),
        }
    result["diagnostic_controls"] = controls
    result.update(
        schema_version=1,
        date=datetime.now(timezone.utc).isoformat(),
        kind="guarded_frozen_score_evaluation",
        repository_identity=study.manifest["repository_identity"],
        commit_sha=study.commit_sha,
        gate_file_sha256=study.gate_sha256,
        artifact_hashes=sorted(study.artifacts),
        test_sample_id=study.gate["data"]["test_locked"]["sample_id"],
        seeds={"bootstrap": study.gate["statistics"]["seed"]},
        policy_version=next(iter(models.values()))["feature_provenance"]["policy_version"],
        model_version=next(iter(models.values()))["artifact"]["sha256"],
        gate_file_tag=study.gate["freeze"]["git_tag"],
        claim_level=study.gate["gate0"]["max_testable_claim_level"],
        serving_authorized=False,
        synthetic_fixture=synthetic,
        valid_confirmatory_run=not synthetic,
        feature_provenance={name: model["feature_provenance"] for name, model in models.items()},
        selection_performed=False,
        custody_limitation="Local OS-owner custody; hashes/ledger do not independently attest provenance.",
    )
    return result


def run_confirmatory(
    gate_path: Path, manifest_path: Path, ledger_path: Path, *, repository: Path
) -> dict:
    study = validate_request(gate_path, manifest_path, repository=repository)
    plan = analysis_plan(study)
    models = frozen_models(study)
    # Bound worst-case repeated-cluster rows, not just the observed item count.
    locked_inventory = [row for row in study.inventory if row["split"] == "test_locked"]
    components = clusters(locked_inventory)
    row_bound = len(components) * max(map(len, components), default=0)
    source = study.gate["statistics"]["clustering"]["source_resampling"]
    if source["enabled"]:
        row_bound *= len({row["source_id"] for row in locked_inventory})
    comparison_count = sum(
        declaration["enabled"] for declaration in enabled_gates(study.gate).values()
    )
    work = (
        row_bound
        * study.gate["statistics"]["replicates"]
        * comparison_count
        * 2
        * (len(plan["slice_names"]) + 1)
    )
    require(work <= study.runtime["max_analysis_work_units"], "ANALYSIS_WORK_LIMIT")
    ledger = RunLedger(ledger_path, study)
    try:
        report = _run_reserved(study, plan, models, ledger_path, ledger)
    except (ValueError, TypeError, OSError, KeyError, OverflowError, RecursionError):
        if ledger.reserved_here:
            ledger.record_outcome(
                {
                    "result_state": "Untested",
                    "reason": "RESERVED_ATTEMPT_FAILED",
                    "gate_file_sha256": study.gate_sha256,
                    "commit_sha": study.commit_sha,
                    "artifact_hashes": sorted(study.artifacts),
                    "seed": study.gate["statistics"]["seed"],
                    "serving_authorized": False,
                },
                kind="failed",
            )
        raise
    ledger.record_outcome(report)
    return report


def save_report(path: Path, value: dict) -> None:
    raw = encoded(value)
    with path.open("xb") as stream:
        stream.write(raw)


def report_hash(value: dict) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()
