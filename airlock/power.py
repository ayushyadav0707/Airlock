"""Development-only whole-cluster power planning from explicit assumed scenarios.

No files, models or locked samples are read. Supplied score/verdict scenarios are
resampled intact; the planner never invents an effect by perturbing scores. All
power is conditional on the supplied empirical development scenario and source
mix. A simulated Supported event is not an actual scientific gate result.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence

from airlock import evaluation as ev
from airlock.modeling import GROUPS, dependence_clusters
from scripts.phase0 import identifier


def _digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _positive_int(value, name, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("Invalid bounded power option: " + name)
    return value


def _limits(values: Mapping) -> dict:
    names = {
        "max_scenarios",
        "max_source_rows",
        "max_cluster_count",
        "max_simulations",
        "max_bootstrap_replicates",
        "max_simulated_rows",
        "max_nested_row_visits",
    }
    if not isinstance(values, Mapping) or set(values) != names:
        raise ValueError("Explicit power work envelope required")
    result = {key: _positive_int(value, key, 100_000_000) for key, value in values.items()}
    if (
        result["max_scenarios"] > 20
        or result["max_source_rows"] > 10000
        or result["max_cluster_count"] > 5000
        or result["max_simulations"] > 5000
        or result["max_bootstrap_replicates"] > 20000
    ):
        raise ValueError("Power work envelope exceeds safety ceiling")
    return result


def _paired_development(system, comparator, held_out_sources: set[str], limit: int):
    if (
        not isinstance(system, (list, tuple))
        or not isinstance(comparator, (list, tuple))
        or not 2 <= len(system) <= limit
        or len(system) != len(comparator)
    ):
        raise ValueError("Bounded paired development rows required")
    for row in [*system, *comparator]:
        if (
            not isinstance(row, Mapping)
            or row.get("split") != "train"
            or row.get("out_of_fold") is not True
            or row.get("held_out", False) is not False
            or row.get("touched_for_selection", False) is not False
        ):
            raise ValueError("Power planning requires untouched out-of-fold train predictions")
        if identifier(row.get("source_id"), "source_id") in held_out_sources:
            raise ValueError("Held-out source forbidden for power planning")
        if row.get("cluster_id") is not None:
            identifier(row["cluster_id"], "cluster_id")
    system, comparator = ev._paired(system, comparator)
    if any(a.get("cluster_id") != b.get("cluster_id") for a, b in zip(system, comparator)):
        raise ValueError("Paired explicit cluster identities differ")
    # Validate and retain blind adjudication instead of dropping disputed items.
    ev.resolve_labels(system, strict=True)
    ev.resolve_labels(comparator, strict=True)
    return system, comparator


def _strata(rows: list[dict]) -> dict[tuple, list[list[int]]]:
    result = defaultdict(list)
    for component in dependence_clusters(rows):
        composition = tuple(sorted({rows[index]["label"] for index in component}))
        result[composition].append(component)
    return dict(result)


def _allocation(strata: dict, count: int) -> dict:
    """Largest-remainder cluster counts; retain each observed nonempty stratum."""
    if count < len(strata):
        raise ValueError("Hypothetical count cannot retain every observed stratum")
    total = sum(len(members) for members in strata.values())
    raw = {name: count * len(members) / total for name, members in strata.items()}
    allocation = {name: math.floor(value) for name, value in raw.items()}
    for name in sorted(strata, key=lambda key: (-(raw[key] - allocation[key]), key))[
        : count - sum(allocation.values())
    ]:
        allocation[name] += 1
    for missing in sorted(name for name, value in allocation.items() if value == 0):
        donors = [name for name in allocation if allocation[name] > 1]
        donor = min(donors, key=lambda name: (-allocation[name], name))
        allocation[donor] -= 1
        allocation[missing] = 1
    return allocation


def _draw(
    rows: list[dict],
    comparator: list[dict],
    strata: dict,
    allocation: dict,
    rng: random.Random,
    simulation: int,
):
    system_sample, comparator_sample = [], []
    copy_index = 0
    for name in sorted(strata):
        for _ in range(allocation[name]):
            component = rng.choice(strata[name])
            prefix = f"simulation-{simulation}-cluster-{copy_index}"
            for member_index, index in enumerate(component):
                for source, destination in ((rows, system_sample), (comparator, comparator_sample)):
                    record = copy.deepcopy(source[index])
                    record["item_id"] = f"{prefix}-item-{member_index}"
                    # A copied connected component represents a new hypothetical
                    # independent cluster. Bind all its members and remap every
                    # other identity so no copy accidentally rejoins its parent.
                    record["origin_group"] = prefix
                    for group in GROUPS:
                        if group == "origin_group" or record.get(group) is None:
                            continue
                        mapped = _digest([prefix, group, record[group]])
                        record[group] = mapped if group == "media_sha256" else "sim-" + mapped
                    destination.append(record)
            copy_index += 1
    return system_sample, comparator_sample


def discordance(system: Sequence[Mapping], comparator: Sequence[Mapping]) -> dict:
    """Directional correctness differences for the paired binary flag decision."""
    system, comparator = ev._paired(system, comparator)
    better = worse = same = 0
    per_class = {
        label: {"system_better": 0, "comparator_better": 0, "same_flag": 0}
        for label in ("ALLOW", "VIOLATION")
    }
    for first, second in zip(system, comparator):
        label = first["label"]
        a, b = first["verdict"] != "APPROVE", second["verdict"] != "APPROVE"
        if a == b:
            same += 1
            per_class[label]["same_flag"] += 1
        elif a == (label == "VIOLATION"):
            better += 1
            per_class[label]["system_better"] += 1
        else:
            worse += 1
            per_class[label]["comparator_better"] += 1
    n = len(system)
    return {
        "items": n,
        "discordant_items": better + worse,
        "system_better": better,
        "comparator_better": worse,
        "same_flag": same,
        "directional_imbalance": (better - worse) / n if n else None,
        "per_class": per_class,
    }


def monte_carlo_interval(successes: int, trials: int, confidence: float) -> dict:
    """Wilson Monte Carlo uncertainty; not a population-performance interval."""
    _positive_int(trials, "trials", 5000)
    if type(successes) is not int or not 0 <= successes <= trials:
        raise ValueError("Invalid Monte Carlo success count")
    confidence = ev.probability(confidence, "Monte Carlo confidence", interior=True)
    z = statistics.NormalDist().inv_cdf((1 + confidence) / 2)
    if not math.isfinite(z) or z <= 0:
        raise ValueError("Monte Carlo confidence exceeds numerical resolution")
    p, z2 = successes / trials, z * z
    center = (p + z2 / (2 * trials)) / (1 + z2 / trials)
    radius = z * math.sqrt(p * (1 - p) / trials + z2 / (4 * trials * trials)) / (1 + z2 / trials)
    return {
        "estimate": p,
        "lower": max(0, center - radius),
        "upper": min(1, center + radius),
        "confidence": confidence,
        "method": "Wilson binomial Monte Carlo interval",
        "successes": successes,
        "trials": trials,
    }


def _design_effect(system, comparator, strata, *, replicates, seed):
    labels = [row["label"] == "VIOLATION" for row in system]
    differences = [
        int((a["verdict"] != "APPROVE") == label) - int((b["verdict"] != "APPROVE") == label)
        for a, b, label in zip(system, comparator, labels)
    ]
    independent_variance = statistics.pvariance(differences) / len(differences)
    if independent_variance == 0:
        return {
            "estimate": None,
            "reason": "ZERO_ITEM_VARIANCE",
            "metric": "paired binary-flag correctness difference mean",
        }
    rng, means = random.Random(seed), []
    for _ in range(replicates):
        indices = [
            i
            for name in sorted(strata)
            for component in rng.choices(strata[name], k=len(strata[name]))
            for i in component
        ]
        means.append(sum(differences[i] for i in indices) / len(indices))
    variance = statistics.pvariance(means)
    if variance == 0:
        return {
            "estimate": None,
            "reason": "DEGENERATE_CLUSTER_VARIANCE",
            "metric": "paired binary-flag correctness difference mean",
        }
    return {
        "estimate": variance / independent_variance,
        "reason": None,
        "metric": "paired binary-flag correctness difference mean",
        "interpretation": "Descriptive conditional bootstrap variance divided by iid-item reference variance; not an independence claim or universal sample-size correction.",
    }


def plan_power(
    scenarios: Sequence[Mapping],
    *,
    cluster_counts: Sequence[int],
    simulations: int,
    bootstrap_replicates: int,
    confidence: float,
    min_clusters: int,
    seed: int,
    target_power: float,
    prevalence: float,
    bin_edges: Sequence[float],
    criteria: Mapping,
    readiness_scenario_id: str,
    planned_cluster_count: int,
    limits: Mapping,
    held_out_sources: Sequence[str] = (),
) -> dict:
    """Estimate all-criterion adoption probability under each explicit scenario.

    Readiness is attached to one predeclared scenario/sample-size pair, never to
    whichever grid result happens to look favorable. Adequate requires the lower
    Monte Carlo bound to meet target power. No gate or serving state is changed.
    """
    limits = _limits(limits)
    if (
        not isinstance(scenarios, (list, tuple))
        or not 1 <= len(scenarios) <= limits["max_scenarios"]
    ):
        raise ValueError("Explicit bounded power scenarios required")
    if (
        not isinstance(cluster_counts, (list, tuple))
        or not cluster_counts
        or any(type(count) is not int for count in cluster_counts)
        or list(cluster_counts) != sorted(set(cluster_counts))
    ):
        raise ValueError("Explicit increasing hypothetical cluster grid required")
    for count in cluster_counts:
        _positive_int(count, "cluster count", limits["max_cluster_count"])
    _positive_int(simulations, "simulations", limits["max_simulations"])
    _positive_int(bootstrap_replicates, "bootstrap replicates", limits["max_bootstrap_replicates"])
    if bootstrap_replicates < 2:
        raise ValueError("At least two bootstrap replicates required")
    _positive_int(min_clusters, "minimum clusters", limits["max_cluster_count"])
    if min_clusters < 2 or type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("Explicit valid minimum cluster count and seed required")
    if type(planned_cluster_count) is not int or planned_cluster_count not in cluster_counts:
        raise ValueError("Planned cluster count must be predeclared in grid")
    target = ev.probability(target_power, "target power", interior=True)
    coverage = ev.probability(confidence, "confidence", interior=True)
    pi, edges = ev.probability(prevalence, "prevalence", interior=True), ev.frozen_bins(bin_edges)
    if len(edges) > 101:
        raise ValueError("Power ECE grid exceeds work envelope")
    if not isinstance(held_out_sources, (list, tuple, set, frozenset)):
        raise ValueError("Held-out declaration must be an explicit sequence")
    held_out = {identifier(source, "held-out source") for source in held_out_sources}
    fields = {"recall_floor", "delta", "m", "review_cap", "benefit"}
    if (
        not isinstance(criteria, Mapping)
        or not fields <= set(criteria)
        or set(criteria) - fields not in (set(), {"wrongful_rejection_cap"})
    ):
        raise ValueError("Explicit complete gate criteria required")
    if not isinstance(criteria["benefit"], str):
        raise ValueError("Invalid predefined benefit statistic")
    identifier(readiness_scenario_id, "readiness scenario")
    # Reuse the exact gate's validators before spending any simulation work.
    gate_options = {**criteria, "enabled": True, "valid_run": True}
    ev.evaluate_gate({}, **gate_options)
    scenario_names, prepared, work = set(), [], 0
    for scenario in scenarios:
        if (
            not isinstance(scenario, Mapping)
            or set(scenario)
            != {"scenario_id", "predeclared", "assumed_benefit", "system", "comparator"}
            or scenario["predeclared"] is not True
        ):
            raise ValueError("Scenario arrays must be explicitly predeclared")
        name = identifier(scenario["scenario_id"], "scenario_id")
        if name in scenario_names:
            raise ValueError("Duplicate power scenario identity")
        scenario_names.add(name)
        try:
            finite_benefit = type(scenario["assumed_benefit"]) in (int, float) and math.isfinite(
                scenario["assumed_benefit"]
            )
        except OverflowError:
            finite_benefit = False
        if not finite_benefit or not -1 <= scenario["assumed_benefit"] <= 1:
            raise ValueError("Explicit finite assumed benefit required")
        system, comparator = _paired_development(
            scenario["system"], scenario["comparator"], held_out, limits["max_source_rows"]
        )
        strict, other = (
            ev.resolve_labels(system, strict=True),
            ev.resolve_labels(comparator, strict=True),
        )
        strata = _strata(strict)
        observed = ev._statistics(
            ev.metrics(strict, bin_edges=edges, prevalence=pi),
            ev.metrics(other, bin_edges=edges, prevalence=pi),
        )
        effect = observed[criteria["benefit"]]
        if effect is None or not math.isclose(
            effect, scenario["assumed_benefit"], abs_tol=1e-12, rel_tol=1e-12
        ):
            raise ValueError("Assumed benefit must match explicit scenario score/verdict arrays")
        maximum_cluster_size = max(
            len(cluster) for members in strata.values() for cluster in members
        )
        work += len(system) * bootstrap_replicates  # Descriptive design-effect resampling.
        for count in cluster_counts:
            _allocation(strata, count)
            if maximum_cluster_size * count > limits["max_simulated_rows"]:
                raise ValueError("Simulated row work envelope exceeded")
            work += maximum_cluster_size * count * simulations * bootstrap_replicates * 4
        prepared.append((name, scenario["assumed_benefit"], system, comparator, strict, strata))
    if readiness_scenario_id not in scenario_names or work > limits["max_nested_row_visits"]:
        raise ValueError("Readiness scenario or nested simulation work envelope invalid")
    results, diagnostics = [], []
    for scenario_index, (name, effect, system, comparator, strict, strata) in enumerate(prepared):
        observed_discordance = discordance(strict, ev.resolve_labels(comparator, strict=True))
        diagnostics.append(
            {
                "scenario_id": name,
                "source_rows_sha256": {
                    "system": _digest(system),
                    "comparator": _digest(comparator),
                },
                "item_ids": [row["item_id"] for row in system],
                "source_ids": sorted({row["source_id"] for row in system}),
                "observed_discordance": observed_discordance,
                "dependence_clusters": sum(len(members) for members in strata.values()),
                "stratum_cluster_counts": {
                    "|".join(composition): len(members)
                    for composition, members in sorted(strata.items())
                },
                "cluster_size_distribution": dict(
                    sorted(
                        Counter(
                            len(cluster) for members in strata.values() for cluster in members
                        ).items()
                    )
                ),
                "missing_dependence_metadata_items": sum(
                    not any(row.get(group) for group in GROUPS) for row in system
                ),
                "clustering_design_effect": _design_effect(
                    strict,
                    ev.resolve_labels(comparator, strict=True),
                    strata,
                    replicates=bootstrap_replicates,
                    seed=seed + scenario_index,
                ),
            }
        )
        for count_index, count in enumerate(cluster_counts):
            rng = random.Random(seed + scenario_index * 1000003 + count_index * 10007)
            allocation = _allocation(strata, count)
            states, discordant_counts = Counter(), []
            for simulation in range(simulations):
                first, second = _draw(system, comparator, strata, allocation, rng, simulation)
                analysis = ev.evaluate_with_label_sensitivity(
                    first,
                    second,
                    bootstrap_options={
                        "prevalence": pi,
                        "bin_edges": edges,
                        "replicates": bootstrap_replicates,
                        "confidence": coverage,
                        "min_clusters": min_clusters,
                        "seed": rng.randrange(2**32),
                    },
                    gate_options=gate_options,
                )
                states[analysis["state"]] += 1
                discordant_counts.append(
                    discordance(
                        ev.resolve_labels(first, strict=True),
                        ev.resolve_labels(second, strict=True),
                    )["discordant_items"]
                )
            interval = monte_carlo_interval(states["Supported"], simulations, coverage)
            results.append(
                {
                    "scenario_id": name,
                    "assumed_benefit": effect,
                    "hypothetical_dependence_clusters": count,
                    "simulations": simulations,
                    "state_counts": {
                        state: states[state]
                        for state in (
                            "Supported",
                            "Negative for adoption",
                            "Inconclusive",
                            "Untested",
                        )
                    },
                    "probability_all_acceptance_criteria_pass_under_assumed_effect": interval,
                    "expected_discordant_items": sum(discordant_counts) / simulations,
                    "adequate": interval["lower"] >= target,
                    "stratum_cluster_allocation": {
                        "|".join(composition): n for composition, n in sorted(allocation.items())
                    },
                }
            )
    selected = next(
        row
        for row in results
        if row["scenario_id"] == readiness_scenario_id
        and row["hypothetical_dependence_clusters"] == planned_cluster_count
    )
    detectable = {
        str(count): min(
            (
                row["assumed_benefit"]
                for row in results
                if row["hypothetical_dependence_clusters"] == count
                and row["adequate"]
                and row["assumed_benefit"] > 0
            ),
            default=None,
        )
        for count in cluster_counts
    }
    return {
        "schema_version": 1,
        "data": "development_only",
        "method": "cluster_bootstrap_simulation",
        "scope": "feasibility, not evidence",
        "ml_result_state": "Untested",
        "target_power": target,
        "adequate": selected["adequate"],
        "readiness_scenario_id": readiness_scenario_id,
        "planned_cluster_count": planned_cluster_count,
        "minimum_detectable_benefit": detectable[str(planned_cluster_count)],
        "minimum_detectable_benefit_by_cluster_count": detectable,
        "minimum_detectable_benefit_interpretation": "Smallest adequately powered supplied positive-effect grid point only; not an interpolated or universal MDE.",
        "expected_discordant_items": selected["expected_discordant_items"],
        "directional_imbalance": {
            row["scenario_id"]: row["observed_discordance"]["directional_imbalance"]
            for row in diagnostics
        },
        "clustering_design_effect": {
            row["scenario_id"]: row["clustering_design_effect"] for row in diagnostics
        },
        "probability_all_acceptance_criteria_pass_under_assumed_effect": selected[
            "probability_all_acceptance_criteria_pass_under_assumed_effect"
        ],
        "design": {
            "cluster_counts": list(cluster_counts),
            "simulations": simulations,
            "bootstrap_replicates": bootstrap_replicates,
            "confidence": coverage,
            "min_clusters": min_clusters,
            "seed": seed,
            "prevalence": pi,
            "bin_edges": list(edges),
            "criteria": dict(criteria),
            "limits": dict(limits),
            "nested_row_visit_upper_bound": work,
            "held_out_source_ids": sorted(held_out),
        },
        "scenario_diagnostics": diagnostics,
        "scenario_results": results,
        "limitations": [
            "Conditional empirical within-source scenarios; no power or generalization across unseen source populations is established.",
            "Original dependence components are resampled whole within strict-label-composition strata; inner strict/lenient bootstrap rebuilds composition without splitting clusters.",
            "Hypothetical stratum counts use largest-remainder allocation with every observed stratum retained; copied identities represent assumed new independent clusters, not new acquired data.",
            "Monte Carlo uncertainty describes simulation randomness only, not uncertainty in the assumed effect or development population.",
            "Adequacy refers only to the explicitly selected readiness scenario/sample size and the lower Monte Carlo bound; no favorable scenario selection is inferred.",
            "All labels/scores/verdicts are supplied predictions; their admission, OOF validity and provenance need external verification. No thresholds, scores or operating values are fit here.",
            "Simulation Supported events never change actual gate states, authorize confirmation or enable serving.",
        ],
    }
