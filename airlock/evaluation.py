"""Pure offline metrics and preregistered interval rules; never run authorization.

This module does not read files, fit models, choose thresholds, contact detectors,
or enable serving. Callers must establish frozen provenance before accessing a
confirmatory sample. All numerical options are supplied explicitly. Bootstrap
inference is conditional on the observed cluster-composition stratum counts.
Weighted population designs require their own validated inference implementation;
weights are refused here rather than silently analyzed as unweighted samples.
"""

from __future__ import annotations

import math
import random
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from scripts.phase0 import clusters, identifier

LABELS = {"ALLOW", "VIOLATION"}
VERDICTS = {"APPROVE", "HOLD", "REJECT"}
PAIR_FIELDS = (
    "label",
    "source_id",
    "origin_group",
    "near_duplicate_group",
    "video_id",
    "media_sha256",
    "initial_labels",
    "initial_disagreement",
    "adjudicated_label",
    "adjudication_status",
    "slices",
)
WORDING = {
    "Untested": "No suitable confirmatory evaluation was run.",
    "Supported": "All predefined criteria were met. The statement must include the dataset and the claim-level wording.",
    "Negative for adoption": "The evidence rules out the minimum useful benefit or establishes an unacceptable outcome. The feature stays OFF by default.",
    "Inconclusive": "The evidence does not resolve all adoption criteria, or a predefined reliability safeguard applies. The feature stays OFF by default.",
}
METRIC_NAMES = (
    "flagging_recall",
    "flagging_fpr",
    "wrongful_auto_rejection_rate",
    "missed_violation_rate",
    "auto_reject_precision",
    "hold_rate",
    "hold_rate_at_prevalence",
    "hold_precision",
    "precision",
    "f1",
    "pr_auc",
    "ece",
    "hold_given_violation",
    "hold_given_allow",
    "flagging_precision_at_prevalence",
)


def probability(value: Any, name: str, *, interior: bool = False) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"Invalid {name}")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite or not 0 <= value <= 1 or (interior and value in (0, 1)):
        raise ValueError(f"Invalid {name}")
    return float(value)


def frozen_bins(edges: Sequence[float]) -> tuple[float, ...]:
    if not isinstance(edges, (list, tuple)) or len(edges) < 2:
        raise ValueError("Explicit frozen ECE bin edges required")
    result = tuple(probability(value, "ECE bin edge") for value in edges)
    if result[0] != 0 or result[-1] != 1 or any(a >= b for a, b in zip(result, result[1:])):
        raise ValueError("ECE bins must strictly increase and cover [0, 1]")
    return result


def validated_rows(rows: Sequence[Mapping]) -> list[dict]:
    if not isinstance(rows, (list, tuple)):
        raise ValueError("Rows must be a finite sequence")
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("Invalid evaluation row")
        item = identifier(row.get("item_id"), "item_id")
        if item in seen:
            raise ValueError("Duplicate evaluation item")
        seen.add(item)
        if (
            not isinstance(row.get("label"), str)
            or row["label"] not in LABELS
            or not isinstance(row.get("verdict"), str)
            or row["verdict"] not in VERDICTS
        ):
            raise ValueError("Invalid evaluation label or verdict")
        probability(row.get("score"), "score")
        if any(key in row for key in ("weight", "sample_weight", "population_weight")):
            raise ValueError("Weighted inference requires a separately validated design")
        for field in (
            "origin_group",
            "near_duplicate_group",
            "video_id",
            "source_id",
            "media_sha256",
        ):
            if row.get(field) is not None:
                identifier(row[field], field)
        slices = row.get("slices", [])
        if not isinstance(slices, (list, tuple)) or any(
            not isinstance(name, str) for name in slices
        ):
            raise ValueError("Invalid slice membership")
        if len(set(slices)) != len(slices):
            raise ValueError("Duplicate slice membership")
        for name in slices:
            identifier(name, "slice")
        result.append(dict(row))
    return sorted(result, key=lambda row: row["item_id"])


def _metrics(rows: Sequence[dict], edges: tuple[float, ...], prevalence: float) -> dict:
    """Internal repeated-sample path permits bootstrap duplicates by design."""
    n = len(rows)
    positives = sum(row["label"] == "VIOLATION" for row in rows)
    negatives = n - positives
    flagged = [row for row in rows if row["verdict"] != "APPROVE"]
    rejected = [row for row in rows if row["verdict"] == "REJECT"]
    held = [row for row in rows if row["verdict"] == "HOLD"]
    true_flagged = sum(row["label"] == "VIOLATION" for row in flagged)
    false_flagged = len(flagged) - true_flagged
    missing = {}

    def ratio(numerator, denominator, name):
        if not denominator:
            missing[name] = "UNDEFINED_DENOMINATOR"
            return None
        return numerator / denominator

    values = {
        "flagging_recall": ratio(true_flagged, positives, "flagging_recall"),
        "flagging_fpr": ratio(false_flagged, negatives, "flagging_fpr"),
        "wrongful_auto_rejection_rate": ratio(
            sum(r["label"] == "ALLOW" for r in rejected), negatives, "wrongful_auto_rejection_rate"
        ),
        "missed_violation_rate": ratio(
            positives - true_flagged, positives, "missed_violation_rate"
        ),
        "auto_reject_precision": ratio(
            sum(r["label"] == "VIOLATION" for r in rejected), len(rejected), "auto_reject_precision"
        ),
        "hold_rate": ratio(len(held), n, "hold_rate"),
        "hold_precision": ratio(
            sum(r["label"] == "VIOLATION" for r in held), len(held), "hold_precision"
        ),
        "precision": ratio(true_flagged, len(flagged), "precision"),
        "f1": ratio(2 * true_flagged, len(flagged) + positives, "f1"),
        "hold_given_violation": ratio(
            sum(r["label"] == "VIOLATION" for r in held), positives, "hold_given_violation"
        ),
        "hold_given_allow": ratio(
            sum(r["label"] == "ALLOW" for r in held), negatives, "hold_given_allow"
        ),
    }
    if positives and negatives:
        values["hold_rate_at_prevalence"] = (
            prevalence * values["hold_given_violation"]
            + (1 - prevalence) * values["hold_given_allow"]
        )
        denominator = (
            prevalence * values["flagging_recall"] + (1 - prevalence) * values["flagging_fpr"]
        )
        values["flagging_precision_at_prevalence"] = ratio(
            prevalence * values["flagging_recall"], denominator, "flagging_precision_at_prevalence"
        )
    else:
        values["hold_rate_at_prevalence"] = None
        values["flagging_precision_at_prevalence"] = None
        missing["hold_rate_at_prevalence"] = missing["flagging_precision_at_prevalence"] = (
            "MISSING_CLASS"
        )

    # Step PR area (average precision), grouping tied scores before each step.
    if positives and negatives:
        groups = defaultdict(lambda: [0, 0])
        for row in rows:
            groups[row["score"]][0] += row["label"] == "VIOLATION"
            groups[row["score"]][1] += 1
        tp = total = 0
        area = 0.0
        for score in sorted(groups, reverse=True):
            added, count = groups[score]
            tp += added
            total += count
            area += (added / positives) * (tp / total)
        values["pr_auc"] = area
    else:
        values["pr_auc"] = None
        missing["pr_auc"] = "MISSING_CLASS"
    bins = [
        {"lower": a, "upper": b, "count": 0, "sum_score": 0.0, "sum_label": 0}
        for a, b in zip(edges, edges[1:])
    ]
    for row in rows:
        for index, bucket in enumerate(bins):
            if bucket["lower"] <= row["score"] < bucket["upper"] or (
                index == len(bins) - 1 and row["score"] == 1
            ):
                bucket["count"] += 1
                bucket["sum_score"] += row["score"]
                bucket["sum_label"] += row["label"] == "VIOLATION"
                break
    ece = 0.0
    for bucket in bins:
        count = bucket["count"]
        bucket["mean_score"] = bucket.pop("sum_score") / count if count else None
        bucket["observed_violation_rate"] = bucket.pop("sum_label") / count if count else None
        if count:
            ece += count / n * abs(bucket["mean_score"] - bucket["observed_violation_rate"])
    values["ece"] = ece if n else None
    if not n:
        missing["ece"] = "EMPTY_SAMPLE"
    return {
        **values,
        "sample_size": n,
        "class_counts": {"ALLOW": negatives, "VIOLATION": positives},
        "verdict_counts": {v: sum(row["verdict"] == v for row in rows) for v in sorted(VERDICTS)},
        "assumed_prevalence": prevalence,
        "unavailable": missing,
        "reliability_bins": bins,
        "pr_auc_method": "step PR area / average precision with tied scores grouped",
        "reweighting_limitation": "Scenario estimates assume class-conditional rates transfer; prevalence cannot repair sample composition.",
    }


def metrics(rows: Sequence[Mapping], *, bin_edges: Sequence[float], prevalence: float) -> dict:
    return _metrics(
        validated_rows(rows),
        frozen_bins(bin_edges),
        probability(prevalence, "prevalence", interior=True),
    )


def _paired(
    system_rows: Sequence[Mapping], comparator_rows: Sequence[Mapping]
) -> tuple[list[dict], list[dict]]:
    system, comparator = validated_rows(system_rows), validated_rows(comparator_rows)
    if [row["item_id"] for row in system] != [row["item_id"] for row in comparator]:
        raise ValueError("Paired item identities must match exactly")
    if any(
        any(a.get(field) != b.get(field) for field in PAIR_FIELDS)
        for a, b in zip(system, comparator)
    ):
        raise ValueError("Paired labels, dependence and slice metadata must match")
    return system, comparator


def _statistics(system: dict, comparator: dict) -> dict:
    def difference(a, b):
        return a - b if a is not None and b is not None else None

    return {
        "recall": system["flagging_recall"],
        "recall_difference": difference(system["flagging_recall"], comparator["flagging_recall"]),
        "fpr_benefit": difference(comparator["flagging_fpr"], system["flagging_fpr"]),
        "hold_rate": system["hold_rate_at_prevalence"],
        "ece_benefit": difference(comparator["ece"], system["ece"]),
        "wrongful_auto_rejection_rate": system["wrongful_auto_rejection_rate"],
        **{"system." + name: system[name] for name in METRIC_NAMES},
        **{"comparator." + name: comparator[name] for name in METRIC_NAMES},
    }


def _composition(ids: Sequence[str], by_id: Mapping[str, Mapping]) -> str:
    labels = {by_id[item]["label"] for item in ids}
    return next(iter(labels)) + "_only" if len(labels) == 1 else "mixed"


def _quantile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    position = fraction * (len(ordered) - 1)
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def paired_bootstrap(
    system_rows: Sequence[Mapping],
    comparator_rows: Sequence[Mapping],
    *,
    prevalence: float,
    bin_edges: Sequence[float],
    replicates: int,
    confidence: float,
    min_clusters: int,
    seed: int,
    resampling_unit: str = "dependence_cluster",
    min_sources: int | None = None,
) -> dict:
    """Paired whole-cluster percentile intervals; never a finer-unit fallback.

    Optional source bootstrap requires clusters nested within single sources.
    Sources are sampled within source-label-composition strata, then their whole
    dependence clusters within cluster-composition strata. Cross-source clusters
    refuse that procedure with unreliable intervals rather than being split.
    """
    system, comparator = _paired(system_rows, comparator_rows)
    return _cluster_bootstrap(
        system,
        comparator,
        clusters(system),
        prevalence=prevalence,
        bin_edges=bin_edges,
        replicates=replicates,
        confidence=confidence,
        min_clusters=min_clusters,
        seed=seed,
        resampling_unit=resampling_unit,
        min_sources=min_sources,
    )


def _cluster_bootstrap(
    system: list[dict],
    comparator: list[dict],
    components: list[list[str]],
    *,
    prevalence: float,
    bin_edges: Sequence[float],
    replicates: int,
    confidence: float,
    min_clusters: int,
    seed: int,
    resampling_unit: str = "dependence_cluster",
    min_sources: int | None = None,
) -> dict:
    edges = frozen_bins(bin_edges)
    pi, coverage = (
        probability(prevalence, "prevalence", interior=True),
        probability(confidence, "confidence", interior=True),
    )
    if (
        type(replicates) is not int
        or replicates < 2
        or type(min_clusters) is not int
        or min_clusters < 2
    ):
        raise ValueError("Explicit positive bootstrap counts required")
    if type(seed) is not int or seed < 0 or resampling_unit not in {"dependence_cluster", "source"}:
        raise ValueError("Invalid bootstrap seed or resampling unit")
    if resampling_unit == "source" and (type(min_sources) is not int or min_sources < 2):
        raise ValueError("Explicit source minimum required")
    by_id, other = {r["item_id"]: r for r in system}, {r["item_id"]: r for r in comparator}
    a, b = _metrics(system, edges, pi), _metrics(comparator, edges, pi)
    estimates = _statistics(a, b)
    flags = []
    if not system:
        flags.append("EMPTY_SAMPLE")
    if not a["class_counts"]["ALLOW"] or not a["class_counts"]["VIOLATION"]:
        flags.append("MISSING_CLASS")
    if len(components) < min_clusters:
        flags.append("INSUFFICIENT_DEPENDENCE_CLUSTERS")
    strata = defaultdict(list)
    for component in components:
        strata[_composition(component, by_id)].append(component)
    source_strata, nested = defaultdict(list), {}
    if resampling_unit == "source":
        if any(not row.get("source_id") for row in system):
            flags.append("MISSING_SOURCE_ID")
        elif any(
            len({by_id[item]["source_id"] for item in component}) != 1 for component in components
        ):
            flags.append("CROSS_SOURCE_CLUSTERS_REQUIRE_SEPARATE_PREFROZEN_DESIGN")
        else:
            per_source = defaultdict(list)
            for component in components:
                per_source[by_id[component[0]]["source_id"]].append(component)
            if len(per_source) < min_sources:
                flags.append("INSUFFICIENT_SOURCES")
            for source in sorted(per_source):
                ids = [item for component in per_source[source] for item in component]
                source_strata[_composition(ids, by_id)].append(source)
                nested[source] = defaultdict(list)
                for component in per_source[source]:
                    nested[source][_composition(component, by_id)].append(component)
    samples = {name: [] for name in estimates}
    rng = random.Random(seed)

    def draw(groups):
        return [
            component
            for name in sorted(groups)
            for component in rng.choices(groups[name], k=len(groups[name]))
        ]

    if not flags:
        for _ in range(replicates):
            if resampling_unit == "dependence_cluster":
                selected = draw(strata)
            else:
                selected = [
                    component
                    for source in draw(source_strata)
                    for component in draw(nested[source])
                ]
            ids = [item for component in selected for item in component]
            point = _statistics(
                _metrics([by_id[item] for item in ids], edges, pi),
                _metrics([other[item] for item in ids], edges, pi),
            )
            for name, value in point.items():
                samples[name].append(value)
    intervals = {}
    tail = (1 - coverage) / 2
    for name, estimate in estimates.items():
        values = samples[name]
        reason = ";".join(flags) if flags else None
        if reason is None and (
            estimate is None or len(values) != replicates or any(value is None for value in values)
        ):
            reason = "UNDEFINED_METRIC_OR_REPLICATE"
        if reason is None and (
            not all(math.isfinite(value) for value in values) or min(values) == max(values)
        ):
            reason = "DEGENERATE_OR_INVALID_BOOTSTRAP_DISTRIBUTION"
        lower = None if reason else _quantile(values, tail)
        upper = None if reason else _quantile(values, 1 - tail)
        if reason is None and lower == upper:
            reason = "DEGENERATE_PERCENTILE_INTERVAL"
        intervals[name] = {
            "estimate": estimate,
            "lower": None if reason else lower,
            "upper": None if reason else upper,
            "valid": reason is None,
            "reason": reason,
            "replicates": len(values),
            "confidence": coverage,
        }
    return {
        "system": a,
        "comparator": b,
        "estimates": estimates,
        "intervals": intervals,
        "reliability_flags": flags,
        "dependence_cluster_count": len(components),
        "cluster_members": components,
        "stratum_cluster_counts": {name: len(strata[name]) for name in sorted(strata)},
        "resampling_unit": resampling_unit,
        "seed": seed,
        "source_count": len(nested) if resampling_unit == "source" else None,
        "interval_interpretation": "Conditional on observed composition strata; dependence-cluster intervals describe evaluated sources only. No individual fallback.",
    }


def evaluate_gate(
    intervals: Mapping[str, Mapping],
    *,
    recall_floor: float | None,
    delta: float | None,
    m: float | None,
    review_cap: float | None,
    enabled: bool,
    valid_run: bool,
    reliability_flags: Sequence[str] = (),
    benefit: str = "fpr_benefit",
    wrongful_rejection_cap: float | None = None,
) -> dict:
    """Evaluate the exact interval inequalities; this cannot authorize a run."""
    if type(enabled) is not bool or type(valid_run) is not bool:
        raise ValueError("Gate enablement and run validity must be explicit booleans")

    def result(state, criteria=None, safeguards=()):
        return {
            "state": state,
            "wording": WORDING[state],
            "criteria": criteria or {},
            "safeguards": list(safeguards),
        }

    if not enabled or not valid_run:
        return result("Untested")
    floor = probability(recall_floor, "recall floor")
    margin = probability(delta, "recall margin")
    useful = probability(m, "benefit margin", interior=True)
    cap = probability(review_cap, "review cap")
    if benefit not in {"fpr_benefit", "ece_benefit"}:
        raise ValueError("Unknown predefined benefit criterion")
    rules = [
        ("C1_recall_floor", "recall", floor, "at_least"),
        ("C2_recall_noninferiority", "recall_difference", -margin, "at_least"),
        ("C3_benefit", benefit, useful, "at_least"),
        ("C4_review_cap", "hold_rate", cap, "at_most"),
    ]
    if wrongful_rejection_cap is not None:
        rules.append(
            (
                "wrongful_rejection_cap",
                "wrongful_auto_rejection_rate",
                probability(wrongful_rejection_cap, "wrongful rejection cap"),
                "at_most",
            )
        )
    criteria, safeguards = {}, list(reliability_flags)
    for name, statistic, limit, direction in rules:
        interval = intervals.get(statistic)
        valid = isinstance(interval, Mapping) and interval.get("valid") is True
        lower, upper = (interval.get("lower"), interval.get("upper")) if valid else (None, None)
        try:
            valid = (
                valid
                and type(lower) in (int, float)
                and type(upper) in (int, float)
                and math.isfinite(lower)
                and math.isfinite(upper)
                and lower < upper
                and (-1 if statistic in {"recall_difference", "fpr_benefit", "ece_benefit"} else 0)
                <= lower
                and upper <= 1
            )
        except OverflowError:
            valid = False
        if not valid:
            safeguards.append("INVALID_REQUIRED_INTERVAL:" + statistic)
            criteria[name] = {
                "statistic": statistic,
                "supported": False,
                "negative": False,
                "valid": False,
            }
            continue
        supported = lower >= limit if direction == "at_least" else upper <= limit
        negative = upper < limit if direction == "at_least" else lower > limit
        criteria[name] = {
            "statistic": statistic,
            "supported": supported,
            "negative": negative,
            "valid": True,
            "limit": limit,
            "lower": lower,
            "upper": upper,
        }
    if safeguards:
        return result("Inconclusive", criteria, safeguards)
    if all(criterion["supported"] for criterion in criteria.values()):
        return result("Supported", criteria)
    if any(criterion["negative"] for criterion in criteria.values()):
        return result("Negative for adoption", criteria)
    return result("Inconclusive", criteria)


def resolve_labels(rows: Sequence[Mapping], *, strict: bool) -> list[dict]:
    """Apply frozen strict/lenient unresolved handling without dropping items."""
    if type(strict) is not bool:
        raise ValueError("Label sensitivity must be explicit")
    resolved = []
    for row in rows:
        required = {
            "initial_labels",
            "initial_disagreement",
            "adjudicated_label",
            "adjudication_status",
        }
        if not isinstance(row, Mapping) or not required <= set(row):
            raise ValueError("Complete blind-label metadata required")
        initial = row["initial_labels"]
        if (
            not isinstance(initial, (list, tuple))
            or len(initial) < 2
            or any(not isinstance(label, str) or label not in LABELS for label in initial)
        ):
            raise ValueError("Invalid initial blind labels")
        disagreement = len(set(initial)) > 1
        if (
            type(row["initial_disagreement"]) is not bool
            or row["initial_disagreement"] != disagreement
        ):
            raise ValueError("Initial disagreement flag inconsistent")
        status, adjudicated = row["adjudication_status"], row["adjudicated_label"]
        if status == "agreed":
            if disagreement or adjudicated != initial[0]:
                raise ValueError("Agreed labels inconsistent")
        elif status == "resolved_by_adjudication":
            if not disagreement or not isinstance(adjudicated, str) or adjudicated not in LABELS:
                raise ValueError("Resolved adjudication inconsistent")
        elif status == "unresolved":
            if not disagreement or adjudicated is not None:
                raise ValueError("Unresolved adjudication inconsistent")
        else:
            raise ValueError("Unknown adjudication status")
        label = ("VIOLATION" if strict else "ALLOW") if status == "unresolved" else adjudicated
        memberships = row.get("slices", [])
        if not isinstance(memberships, (list, tuple)):
            raise ValueError("Invalid slice membership")
        slices = list(memberships)
        for name, include in (
            ("initial_disagreement", disagreement),
            ("unresolved", status == "unresolved"),
        ):
            if include and name not in slices:
                slices.append(name)
        resolved.append({**row, "label": label, "slices": slices})
    return validated_rows(resolved)


def evaluate_with_label_sensitivity(
    system_rows: Sequence[Mapping],
    comparator_rows: Sequence[Mapping],
    *,
    bootstrap_options: Mapping,
    gate_options: Mapping,
) -> dict:
    if gate_options.get("enabled") is False or gate_options.get("valid_run") is False:
        return {
            "state": "Untested",
            "wording": WORDING["Untested"],
            "strict": None,
            "lenient": None,
        }
    reports = {}
    for name, strict in (("strict", True), ("lenient", False)):
        analysis = paired_bootstrap(
            resolve_labels(system_rows, strict=strict),
            resolve_labels(comparator_rows, strict=strict),
            **bootstrap_options,
        )
        gate = evaluate_gate(
            analysis["intervals"],
            **{
                **gate_options,
                "reliability_flags": [
                    *gate_options.get("reliability_flags", ()),
                    *analysis["reliability_flags"],
                ],
            },
        )
        reports[name] = {"analysis": analysis, "gate": gate}
    states = [reports[name]["gate"]["state"] for name in ("strict", "lenient")]
    state = states[0] if states[0] == states[1] else "Inconclusive"
    return {
        "state": state,
        "wording": WORDING[state],
        "label_sensitivity_flip": states[0] != states[1],
        **reports,
    }


def report_by_slice(
    rows: Sequence[Mapping],
    *,
    slice_names: Sequence[str],
    bin_edges: Sequence[float],
    prevalence: float,
) -> dict:
    validated = validated_rows(rows)
    names = list(slice_names)
    for name in names:
        identifier(name, "frozen slice")
    if len(set(names)) != len(names):
        raise ValueError("Duplicate frozen slice")
    return {
        "overall": metrics(validated, bin_edges=bin_edges, prevalence=prevalence),
        "slices": {
            name: metrics(
                [row for row in validated if name in row.get("slices", [])],
                bin_edges=bin_edges,
                prevalence=prevalence,
            )
            for name in names
        },
    }


def paired_slice_reports(
    system_rows: Sequence[Mapping],
    comparator_rows: Sequence[Mapping],
    *,
    slice_names: Sequence[str],
    bootstrap_options: Mapping,
) -> dict:
    system, comparator = _paired(system_rows, comparator_rows)
    names = list(slice_names)
    for name in names:
        identifier(name, "frozen slice")
    if len(names) != len(set(names)):
        raise ValueError("Duplicate frozen slice")
    components = clusters(system)
    reports = {}
    for name in names:
        members = {row["item_id"] for row in system if name in row.get("slices", [])}
        # Preserve the dependence created by linking items outside the slice.
        slice_components = [
            [item for item in component if item in members] for component in components
        ]
        reports[name] = _cluster_bootstrap(
            [row for row in system if row["item_id"] in members],
            [row for row in comparator if row["item_id"] in members],
            [component for component in slice_components if component],
            **bootstrap_options,
        )
    return reports


def workload_frontier(
    rows: Sequence[Mapping],
    *,
    operating_points: Sequence[Mapping],
    prevalences: Sequence[float],
    bin_edges: Sequence[float],
) -> list[dict]:
    """Apply already frozen validation-selected points; never select from these rows.

    The declared digest is report provenance, not independent freeze proof. The
    caller's validator must bind it to actual frozen threshold bytes before use.
    """
    validated = validated_rows(rows)
    output, ids = [], set()
    for point in operating_points:
        name = identifier(point.get("configuration_id"), "configuration")
        if (
            name in ids
            or point.get("selection_split") != "validation"
            or point.get("frozen") is not True
        ):
            raise ValueError("Distinct development-frozen operating points required")
        ids.add(name)
        if not isinstance(point.get("thresholds_sha256"), str) or not re.fullmatch(
            r"[0-9a-f]{64}", point["thresholds_sha256"]
        ):
            raise ValueError("Threshold provenance required")
        approve = probability(point.get("approve_threshold"), "approve threshold")
        reject = point.get("reject_threshold")
        enabled = point.get("auto_reject_enabled")
        if type(enabled) is not bool:
            raise ValueError("Auto-rejection state required")
        if enabled:
            reject = probability(reject, "reject threshold")
            if approve >= reject:
                raise ValueError("Threshold order invalid")
        elif reject is not None:
            raise ValueError("Disabled auto-rejection must have null reject threshold")
        scored = [
            {
                **row,
                "verdict": "REJECT"
                if enabled and row["score"] >= reject
                else ("APPROVE" if row["score"] <= approve else "HOLD"),
            }
            for row in validated
        ]
        for prevalence in prevalences:
            measured = metrics(scored, bin_edges=bin_edges, prevalence=prevalence)
            wrongful = measured["wrongful_auto_rejection_rate"]
            missed = measured["missed_violation_rate"]
            hold = measured["hold_rate_at_prevalence"]
            output.append(
                {
                    "configuration_id": name,
                    "thresholds_sha256": point["thresholds_sha256"],
                    "assumed_prevalence": prevalence,
                    "wrongful_auto_rejections_per_1000": None
                    if wrongful is None
                    else 1000 * (1 - prevalence) * wrongful,
                    "missed_violations_per_1000": None
                    if missed is None
                    else 1000 * prevalence * missed,
                    "review_items_per_1000": None if hold is None else 1000 * hold,
                    "sample_size": measured["sample_size"],
                    "scenario_only": True,
                }
            )
    return output
