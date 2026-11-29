# Approved Level 3 framework scope

Owner decision recorded 2026-11-20 (Asia/Calcutta):
"Level 3 for now: safe workflow framework, with no ML benefit claim".
This chooses the deliverable direction. It does not approve the unfinished
content policy, authorize real-media labeling, or freeze an ML configuration.

## Deliverable

Build a local, safe workflow framework using the admitted harmless fixtures and
explicitly mocked detector outputs. Demonstrate quarantine, fail-closed scanning,
legal state transitions, idempotent jobs, audit history, three-way verdicts and
human review workflows as their phases are implemented. Mocked decisions and
scores are labeled as simulations; they are never described as calibrated
probabilities or evidence of moderation accuracy. No real user moderation or
public deployment is authorized by this scope.

Retain all applicable safety and evidence-integrity requirements: only APPROVED
submissions may publish; detector failures route to HOLD; account metadata cannot
cause rejection with media-derived scores fixed; severe-category escalation uses
mock outputs only; previews remain blurred by default. No explicit media is
scraped/generated, and no sexual content involving minors is ever used.

## Phase 0 disposition

For this deliverable, Phase 0 exit documents the actual safe data access, policy
draft and blind-labeling process, fixture/dependence split design, applicable
tooling/license checks and framework feasibility. Human labeling and policy/guide
freeze are deferred until labeling is proposed. Model experiments, comparator
selection, discordance/power reports and owner operating values are not applicable
to the current framework-only deliverable; do not fabricate them. The roadmap's
per-row dispositions and the exit record make these limitations explicit.

The final ML Gate 0 requirements remain unsatisfied. The evidence gates stay
draft and untagged, model/threshold hashes and operating values stay unset, and
ML confirmation remains forbidden. Every ML gate is Untested: "No suitable
confirmatory evaluation was run." Claim wording: "No ML benefit claim. Pipeline
and measurement framework only."

## Conditions before expanding scope

Resolve operational content-policy definitions and freeze the accepted policy
and guide with commit hashes before any real human labeling. Obtain and approve
datasets through the safety/access/license process, collect blind labels, and
create real dependence/split artifacts before evaluation. Finish release/weight/
dependency and provider checks before integrating real detectors or hosted APIs.
An ML comparison requires development evidence, justified owner values, adequate
power and all final freeze artifacts before locked-test access. Resolve the
calibration/default-shipping question before choosing an ML serving configuration.

No license for the project has been selected. That decision and exact component
checks are due before relevant integration/distribution, not prerequisites for
using the already-reviewed local Phase 0 tooling. Future work proceeds in the
roadmap's phase order. Phase 0 exit does not implement or start Phase 1.

## Phase 1 owner decision - 2026-11-21

The owner approved finishing Phase 1 as the local SQLite framework and fixing
applicable independent-review findings. ROADMAP.md now records each original
row's narrowed exit. Redis/PostgreSQL/MinIO/Compose, real detector adapters and
operational baselines are deferred, not prerequisites for this Phase 1 exit.
This does not satisfy ML gates or license public deployment. Reviewer tooling,
decision-history migration and video remain future work in phase order. Exit
evidence and limitations are recorded in results/phase1_local_exit.*.


## 2026-11-22 — Owner-selected JPG/PNG intake amendment

The owner requested local uploads of their own normal JPG/PNG images for manual
testing. The temporary ui-demo may admit benign non-explicit owner-selected files
through a bounded normalization subprocess and a session-only admission registry.
This replaces fixture-only input wording solely for that path. Normal separate-
process servers remain fixture-only. It does not enable real moderation, labels,
hosted calls, dataset redistribution, model benefit claims or public deployment.
No personal photographs are collected by the coding agent; generated harmless
patterns exercise the automated tests. See results/datasets.md and the dated
personal_image_intake_design_2026-11-22.md. Core publication/review guards remain.


## 2026-11-22 — Experimental local score-only integration

Owner explicitly authorized a real local detector but chose HOLD for every real
score until validation. This permits an opt-in local CPU scoring experiment;
it supersedes mock-only wording solely for that score-only path. No automatic
approve/reject, frozen policy/labels, calibrated risk, ML gate claim, dataset
acquisition or hosted inference is approved. Dependencies/weights were reviewed
before integration in results/local_detector_dependency_review_2026-11-22.json.
Thresholds stay null. Successful score-only HOLD may enter existing separate human
workflow review; operational failures remain private and ineligible. Test only
admitted benign inputs and safe generated patterns, with no real-photo collection
by the agent. The experimental result does not resolve the draft content policy.

## 2026-11-24 — Remaining local framework completion

The owner requested: "Go ahead and finish the remaining framework work, starting
with policy replay. Test it with harmless fixtures and keep real detector outputs
on HOLD." The [dated scope record](../results/framework_completion_scope_2026-11-24.md)
and canonical PRD/ROADMAP now govern the local Phase 3/4/5 dispositions. Earlier
phase paragraphs above describe their dated stage; later authorized amendments
do not retroactively change those historical results.

This scope includes the implemented local additions below, verified by the final
recorded checks:

- Metadata-only replay of saved mock fixture scores/decisions, proposed-policy
  isolation, locked/held-source/dependence refusal, and explicit rescoring-needed
  output. No live decisions, policy or publications are changed. Synthetic-label
  error arithmetic is not measured model performance.
- Explicit operator mock rescan of PUBLISHED admitted fixtures, with a separate
  immutable secondary history/audit that preserves the original approving
  decision. Nonapproval conservatively removes the item; removal cannot republish.
- Explicit synthetic demo view events and their committed count before removal.
  These are not unique viewers, delivered media or actual human exposure, and
  media/status requests do not implicitly count as views.
- Local operator workflow statistics with visible denominators/null unknowns,
  finite-grid marker sampling arithmetic, and isolated harmless-fixture failure
  exercises. The restart panel advances a private test clock past a lease; it is
  not a process-kill check. Recorded latencies are not an E7 service benchmark.
- Deterministic saved-result report regeneration from an explicit bounded metadata
  manifest and provenance hashes, without study execution or configuration
  selection. Outputs go exclusively to a new directory. See
  FRAMEWORK_REPORT_RUNBOOK.md and OPERATOR_RUNBOOK.md.

Phase 3's local progression condition is recorded: readiness/preparation and
appeals exist, declared ML gates are Untested, optional real automatic features
remain disabled, and data/statistical tasks are explicitly deferred. This
authorizes progression to the remaining engineering work; it does not pass
scientific Gate 0 or real-study readiness. The full enforcing confirmatory
validator, training/calibration, real threshold selection, workload/ablation
studies, E5/E7/E9 and confirmation remain deferred/Untested. Scientific expansion
must satisfy its original prerequisites. Preparation/practice is not real labels,
owner confirmation, instruction/gate freeze or accepted study custody. No
attestation is supplied on behalf of the owner. The policy acceptance already
recorded elsewhere is not a completed policy/guide freeze.

Current moderation schema is 5. Fresh disposable stores initialize at that
version; saved schemas 1–4 require explicit stopped-service backup/migration.
Startup never silently upgrades old stores. The labeling-practice DB is
separate, and no saved owner store is modified by implementation/checks.

Phase 4/5 local exits are complete against the actual
[completion report](../results/framework_completion_2026-11-24.md) and
checks (private record). These record observed
checks, preliminary failures/final skip, environments and hashes. Browser checks
use fresh headless contexts; the user's browser
and profile are excluded. Previous external model review remains partial;
same-team review is self-review, not independent human certification.

Project licensing remains TBD and distribution/public deployment deferred. No
ZIP, new paid service, hosted call, source acquisition or real data/label
collection is authorized here. Real outputs stay HOLD, both real thresholds
remain null and automatic rejection remains disabled. The approved future
approval-plus-HOLD candidate still needs validation before any enablement.
All ML gates remain **Untested**: **No suitable confirmatory evaluation was run.**
Claim: **No ML benefit claim. Pipeline and measurement framework only.**
