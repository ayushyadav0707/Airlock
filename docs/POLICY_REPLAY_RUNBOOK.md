# Read-only mock policy replay

Implemented 2026-11-24 for the local Level 3 framework. Replay recomputes
automatic mock dispositions from saved simulated scores. It first checks that
the original policy reproduces the recorded decisions, then lists changes under
a proposed mock policy. It never changes the running policy, writes decisions,
publishes media, runs inference or authorizes a real threshold.

## Use the bundled example

From the project root, with the existing environment:

```powershell
& .\.venv\Scripts\python.exe -m scripts.policy_replay --fixture
```

For an exclusive saved result, add `--report results\new-replay.json` using a
new filename. The saved completion example is
`results/framework_replay_cli_2026-11-24.json`. Its input comes from
`tests/fixtures/phase0_colors/inventory.json` and the declared mock defaults in
`configs/framework.yaml`, rather than real model outputs or human labels.

The browser alternative is **Open operator tools** in `airlock ui-demo`, then
**Start demo operator**, **Load fixture replay packet**, and **Replay proposed
policy**. This uses the same replay engine. No tokens need to be copied.

## Proposed policy and saved packets

A proposed-policy JSON object has exactly these fields:

```json
{
  "policy_version": "mock-proposal-v1",
  "approve_max": 0.6,
  "reject_min": 0.95,
  "required_features": ["mock_violation_signal"]
}
```

These are illustration-only mock cutoffs, not selected real operating values.
Use `--fixture --proposed-policy PATH.json` to compare them. Values must satisfy
`0 <= approve_max < reject_min <= 1`; version and feature names are bounded.
An added required feature produces `rescoring_required: true` with null proposed
decisions/metrics. Replay does not infer a missing feature from the saved score.

The file-based interface is:

```powershell
& .\.venv\Scripts\python.exe -m scripts.policy_replay --inventory DEV.json --complete-inventory COMPLETE.json --scores PACKET.json --proposed-policy POLICY.json
```

The inventory formats are the existing preparation-tool fixture metadata format.
This implementation accepts only the canonical admitted color-fixture inventory,
with complete source/dependence membership and permitted train/validation splits.
The complete inventory must retain every canonical item; a selected inventory
must retain all members of each selected dependence group. Calibration, locked
test, unapproved sources, cross-split groups and trimmed membership refuse.
**Both inventories are checked before the score or proposed-policy file opens.**
This is a local fixture contract, not a general real-study replay importer.

The packet has exactly `schema_version` (1), `kind` (`mock_fixture_replay`),
`inventory`, `complete_inventory`, `inventory_sha256`, `original_policy`,
`original_policy_sha256`, `model_version` and `records`. Inventories must match
the separately checked files. Hashes use the preparation tools' canonical JSON
encoding. The original policy has the same schema as the proposal and requires
only `mock_violation_signal`. The declared model version must identify a mock;
it is recorded as **unverified**, not treated as authenticated model provenance.

Each record has exactly `item_id`, `simulated_score`, `recorded_state`,
`failure_reason`, `escalated`, and `synthetic_label`. There must be one record per
selected inventory item. Recorded states describe the original automatic routing
target (APPROVED, HELD, REJECTED or ESCALATED), not a subsequent human decision or
the PUBLISHED lifecycle state. `synthetic_label` is null, ALLOW or VIOLATION.
Operational failures remain HELD and escalation remains ESCALATED/HOLD.
Malformed/duplicate/nonfinite JSON, invalid scores or bindings refuse.

## Interpret the report

`original_reproduction.passed` is false if any original decision fails to
reproduce; mismatches are listed explicitly. A successful command does not hide
that failed reproduction. `changed_decisions` describes the hypothetical
proposal only. `routing_changed` and inference/publishing/confirmation
authorizations remain false.

Review-volume numerators and denominators refer to this selected synthetic
inventory, not population workload. Error calculations use supplied synthetic
arithmetic labels only; missing labels are retained. Absent class denominators
produce null rates, and an entirely unlabeled packet has null error estimates.
These values cannot establish accuracy, calibration, confidence coverage,
prevalence, an operating threshold or an evidence-gate result.

`tests/test_policy_replay.py` covers original and changed policies, failed
reproduction, strict provenance/split checks, trimmed inventories, operational
failures, absent labels, new-feature refusal and actual mock-worker decision
reproduction without store mutation. HTTP and browser coverage is recorded in
[the framework completion report](../results/framework_completion_2026-11-24.md).

All ML gates remain **Untested**: **No suitable confirmatory evaluation was run.**

