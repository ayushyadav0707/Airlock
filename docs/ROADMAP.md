# Airlock — Roadmap (phases with exit gates)

Version 1.2 (draft), 2026-11-19. There is **no fixed deadline**. Work proceeds in phases, and a phase may not start until the previous phase's exit gate passes. Priorities refer to `PRD.md` Section 6. If scope must shrink, cut P2 first, then P1 items. Never cut evaluation, safety rules, the audit log, or the evidence-gate discipline.

Offline engineering follow-up, 2026-11-24: adapters, score-only model integration,
training/calibration, cluster statistics/power and guarded frozen-score evaluation
are implemented; see [the runbook](OFFLINE_ML_RUNBOOK.md). Synthetic checks do not
close real-data training/calibration/confirmation or production acceptance.

**The original project remains unfinished.** The recorded local exits do not
complete real detector/model evidence or production readiness. See
[the full requirement ledger](PROJECT_STATUS.md). The owner requested continued
independent engineering on 2026-11-24: live revocation, worker readiness/metrics,
managed private service and concurrent acceptance are implemented separately from
those scientific prerequisites. No new scientific phase exit is declared.

Rule of thumb: a polished pipeline on top of weak evidence is a weak project. A failed gate narrows the deliverable or the claim. It never licenses a favorable interpretation.

Current local scope update, 2026-11-24: the owner authorized completion of the
remaining Level 3 framework. Phases 0/1/2 retain their recorded local exits;
Phase 3 has the local progression disposition below. Phase 4/5 local exits are
complete against the actual
[completion report](../results/framework_completion_2026-11-24.md) and
check record (private record). Those records contain
observed results, preliminary failures, the final skip, environments and limits.
The scientific roadmap is deferred where stated, not passed or waived. See
LEVEL3_SCOPE.md and PRD Sections 4/6/14.

Independent operations follow-up, 2026-11-24: verification/CI preparation,
handled-response HTTP hardening, metadata deployment preflight and a disposable
restore drill supplement the scoped exits. See
[operations preparation](OPERATIONS_PREPARATION.md). These add no scientific
pass, public deployment or production completion.

---

## Phase 0 — Policy, labeling, data, Gate 0

Started 2026-11-20; owner selected the framework-only Level 3 deliverable. Track artifacts and outstanding work in
[`results/phase0_readiness.md`](../results/phase0_readiness.md). Preliminary
scope is Level 3; harmless fixtures and metadata tooling checks now exist. No
real-world evaluation dataset, human labels, or detector-feasibility measurements
exist. The accepted scope is in `LEVEL3_SCOPE.md`; the scoped exit record is in
`results/phase0_exit.md`. The general task criteria below apply to the ML path;
the framework-only dispositions below implement the owner's narrowed deliverable.

| Task | Priority | Done when |
|---|---|---|
| Content policy v0.1 and labeling guide written and frozen | P0 | Commit hash recorded in the gate file. |
| Adjudication rule written before labeling | P0 | Rule recorded in the gate file. |
| Dataset sourcing, licenses, access terms, safety review | P0 | `results/datasets.md` complete. No minors in sexual contexts, confirmed. |
| Source-aware splits with leakage groups | P0 | Split manifest saved. Held-out source status recorded. |
| Blind labeling with disputed items retained | P0 | Labels exist without any model scores shown. |
| Dependency license checks and provider terms checks | P0 | Dated notes recorded. |
| Consolidate everything into one Git repository, choose one canonical location for the PRD and `configs/evidence_gates.yaml`, and delete duplicate copies | P0 | Exactly one copy of each file exists, and the freeze tag will apply to that repository. |
| Feasibility experiments on development data only | P0 | Every output labeled "feasibility, not evidence". |
| Discordance and power estimation from development data | P0 | Report saved. Minimum detectable benefit stated. |
| Owner records preliminary recall floor, delta, m, review cap, prevalence, and target power with rationale | P0 | Draft choices and remaining development needs recorded; no fabricated final artifacts. |
| Comparator feasibility checked on available development data | P0 | Eligible detector pool and outstanding work recorded. Final selection is frozen before Phase 3 confirmation. |
| Record preliminary Gate 0 readiness and the maximum testable claim level | P0 | Claim level and outstanding development tasks recorded. Final candidate hashes and freeze occur in Phase 3 before confirmation. |

**Exit gate:** data access, policy, blind-labeling process, split design, and preliminary feasibility are documented. Record outstanding development tasks for final Gate 0 completion in Phase 3. If data cannot support an ML comparison, record Level 3 and the narrowed deliverable; safe pipeline work may continue without a confirmatory freeze.

### Framework-only task dispositions

Owner-approved Level 3 scope changes the deliverable, not the safety rules or the
conditions for later ML work. This table resolves the applicable exit criteria
for that scope under PRD Section 14 and `LEVEL3_SCOPE.md`.

| Phase 0 task | Level 3 disposition |
|---|---|
| Content policy and labeling guide | Drafts and open policy questions documented. Freeze deferred until actual labeling; no labeling is authorized. |
| Adjudication rule | Blind rule drafted before any labeling; human assignments/freeze deferred with labeling. |
| Dataset access and safety | Harmless authored color-fixture scope admitted and available locally. Real-world evaluation data unapproved and not required for the current deliverable. |
| Split design and groups | Fixture inventory and cluster manifest saved; common generator stays in train. No held-out source or locked test sample exists in this scope. |
| Blind human labels | Not applicable to simulated workflow fixtures; deferred before any real evaluation. Fixture metadata is not human ground truth. |
| Dependency/provider checks | Dated checks cover the local Python/PyYAML/Ruff tooling. Other dependencies, weights and hosted permissions remain deferred before relevant use. No provider is enabled or called. |
| Canonical project repository | Code/specifications live in the inner project repository with one live PRD and gate file. Parent Codex snapshot metadata is preserved; it is not another canonical project source. |
| Feasibility | Fixture reproduction, metadata safeguards, CLI and development-tool checks demonstrate tooling feasibility only, labeled "feasibility, not evidence". Detector feasibility is outside this deliverable. |
| Discordance and power | Not applicable without an ML comparison; no report or minimum detectable benefit asserted. |
| Owner operating values | Not applicable to mocked framework decisions; remain null. Required with development rationale before future ML confirmation. |
| Comparator feasibility | No eligible detector/comparator in the current scope; no selection or comparative claim. Future ML work must establish feasibility and freeze selection. |
| Preliminary readiness and claim level | Level 3 scope and limitations recorded. Final ML Gate 0 is not passed; all ML gates remain Untested. |

For this scope, Phase 0 exit does not depend on inventing ML-only artifacts.
Policy questions still block real labeling, and dependency/license/provider
conditions still block unreviewed integration. Safe Phase 1 work may begin only
after the scoped exit record and checks pass.

## Phase 1 - Local SQLite image workflow (Level 3)

Owner decision, 2026-11-21 (Asia/Calcutta): "finish Phase 1 as the local SQLite
framework. Fix the applicable findings from Claude, update the exit criteria,
and run the checks." This replaces the original Phase 1 distributed-stack and
model-baseline exit for this deliverable. It does not authorize real media,
hosted calls, ML claims or public deployment. Phase 0's scoped exit remains valid.

| Original task | Level 3 disposition and exit check |
|---|---|
| Docker Compose / Redis / Postgres / MinIO | Replaced by a separate loopback API/worker sharing private SQLite BLOB storage and durable jobs. `python -m airlock demo` starts, verifies and stops both. Distributed deployment deferred outside this exit. |
| Upload API and private quarantine | Exact approved harmless fixtures only; authentication before multipart parsing, body size/total receive time bounds and author ownership checks. No public media before PUBLISHED. |
| State machine and audit | Illegal transitions/publication refused; transactional audit/decisions/jobs; append-only SQL guards including replacement; idempotency, concurrency, stale leases and kill/restart checks pass. |
| Detector interface / NudeNet / OpenAI adapters | Common-result mock adapter only, explicitly enabled in framework_mock. Real adapters/provider checks deferred. Errors, invalid output, blocking calls and deadlines cannot approve; stalled detector work bounded to one daemon thread per worker. |
| Three-way configured verdict logic | All three outcomes reachable with labeled synthetic scores; invalid config refused. Mock escalation stays unpublished, hides details/media from author and retains operator metadata. |
| Operational baselines / development metrics | Deferred with real detectors/evaluation. No invented baselines or accuracy/calibration/latency benefit claims. All ML gates remain Untested. |
| Nothing publishes outside APPROVED | State/decision guards, real HTTP demo and crash recovery pass. A committed approving decision is required for publication. |

**Scoped exit:** verify applicable rows with local lint/format, pinned dependency
consistency, unit/regression tests, six-scenario real HTTP demo, worker force-kill/
restart and live slow/chunked-body checks. Record commands, platform, versions,
skips, config/source hashes and limits in `results/phase1_local_exit.*`.
This is Windows-local framework verification, not production readiness, a Git
freeze, Linux/Python 3.11 validation of this revision, general media decoding or
ML evidence. Real adapters must receive separate process/resource isolation
review; a bounded thread cannot terminate arbitrary code.

Decision history, reviewer roles/blurred previews, video and appeals remain in
Phase 2 or their listed later phase. Before adding human decisions, migrate the
single automatic-decision schema to immutable history with a guarded latest
effective decision. Do not wire HELD/APPEALED mutations into the current schema.

## Phase 2 — Video, reviewer queue, inspector

Owner-approved design/technical selections were followed by implementation
and the instruction to finish remaining Phase 2 work. The local schema-3 reviewer,
offline maintenance, admitted color-video path, timeline and descriptive E4 are
implemented. See PHASE2_RUNBOOK.md and results/phase2_completion.* for commands,
coverage and limits. Isolated headless Chromium fixture browser checks passed
2026-11-23, including screenshots, retries, image/video decisions, timelines,
expiry, and convenience upload/reviewer flow. The user's browser/profile was not
used; native Chrome and other browser coverage are not claimed. See
results/phase2_headless_browser_acceptance_2026-11-23.md. Independent verification
of the fixes is now partial: Claude reports a fresh Linux regression and selected
static/video probes, but key modules and the browser rerun remain unreviewed.
See results/phase2_independent_partial_review_disposition_2026-11-23.md. Complete
independent verification remains pending. The owner
authorized a local follow-up audit while Claude was unavailable; its findings,
fixes and Windows checks are recorded separately in
results/phase2_self_audit_2026-11-23.md. This does not complete independent review.
On 2026-11-23 the owner accepted the documented local Level 3 exit with the
independent review still partial. See
results/phase2_scoped_acceptance_2026-11-23.json. This is local scope acceptance,
not broader platform/production certification or detector validation. Phase 3
package A readiness reporting is implemented; the plan records its dated work
packages. Subsequently implemented local appeals and the schema-5 extension are
recorded in the current Phase 3/4 dispositions below.
The exit requirements below are preserved.


| Task | Priority | Done when |
|---|---|---|
| ffmpeg probe, proxy, frame sampling (first and last frames, max frames) | P0 | Sampled frame count matches config. |
| Frame-to-video feature aggregation | P0 | Unit-tested. |
| Hold queue and **decision inspector** with blurred frames | P0 | A reviewer sees scores, disagreements, thresholds, reasons, and history. |
| Video score timeline with unsampled intervals marked | P1 | Gaps are visible. |
| Extended path for videos over 60 s | P1 | Longer videos use the sparser config. |
| Escalation stub with mocked trigger | P0 | Escalated items hidden from the normal queue. |
| Sampling-coverage experiment E4 | P1 | Observed curve compared with the analytic formula. |

**Exit gate:** a short video goes end to end, a reviewer resolves a held item in the inspector, and E4 reports its comparison with the formula, including explained or unresolved discrepancies.

## Phase 3 — Stacked model, ablations, confirmatory runs

Phase 2's local exit is accepted. The owner subsequently authorized readiness,
admission/custody preparation, appeals and the remaining local framework. The
dated PHASE3_PLAN.md describes those packages and their scientific blockers;
this current canonical disposition supplies the later local progression decision.
Readiness reporting, preparation worksheets/rehearsals and appeals are implemented
at their stated boundaries. No study admission, personal attestation or scientific
outcome is supplied by progression to local operator tooling.

| Task | Priority | Scientific requirement and current local disposition |
|---|---|---|
| Stacked model S1 (logistic regression and gradient boosting) on train split | P0 | Deferred/Untested; suitable admitted data and development design are absent. No training or learned stack is claimed. |
| Calibration on its own split | P0 | Deferred/Untested; no ECE/calibration evidence. The experimental local score is uncalibrated. |
| Threshold selection on validation and frozen | P0 | Deferred/Untested; both real thresholds remain null and every real output HOLD. Mock cutoffs are simulation configuration only. |
| Workload frontier and prevalence reweighting | P0 | Deferred/Untested pending labels, population/prevalence/weight meaning and suitable inference. Local queue rates are observed workflow only. |
| Ablations and configuration choices on development data (exploratory) | P0 | Deferred/Untested pending permitted data/design; no locked-data selection or synthetic evidence of model benefit. |
| Complete Gate 0, declare/hash candidates, freeze/tag before test access | P0 | Scientific prerequisites remain incomplete and blocking. Metadata readiness/admission/custody tools are preparation, not full validator, admission, freeze or completed Gate 0. |
| OCR, account-risk routing, LLM check and S2 development candidates | P1 | Deferred/Untested; optional real automatic features stay disabled. No sensitive hosted calls. Future default use requires the original support/exact-configuration safeguards. |
| A4 (account signals) | P1 | Untested without real histories; synthetic routing/property checks cannot establish predictive value. |
| Appeals flow | P1 | Local implementation and dated fixture checks exist; schema 5 retains the schema-4 appeal functionality. Owning author request, separate task/history, eligible reviewer and publication guards remain. Broader deployment is deferred. |
| Single locked-sample confirmatory pass for G-PRIMARY and declared ablations | P0 | Not run/Untested; Level 3 runs no confirmation. All applicable design, data, freeze/tag and untouched-sample safeguards remain required for future expansion. |
| Changed shipped combination/configuration | P0 | No real automatic configuration is enabled or selected. Any later different configuration stays untested until its required fresh confirmation. |

**Local Phase 3 progression:** recorded for the authorized framework: preparation
and appeals exist, declared ML gates are **Untested** ("No suitable confirmatory
evaluation was run."), optional real automatic features remain disabled, and
deferred scientific tasks above are explicit. This permits local Phases 4/5.
It is not a scientific Gate 0 pass or a real-study exit; real-study readiness
remains **BLOCKED_FOR_REAL_STUDY**. No owner understanding/blindness/process
attestation or instruction/gate freeze is backfilled.

## Phase 4 — Operator tooling and demos

| Task | Priority | Local Level 3 disposition and exit evidence |
|---|---|---|
| Policy replay tool and E12 | P1 | Implemented on saved mock fixture metadata only. Original recorded decisions reproduce; proposed policy changes are isolated; missing features require rescoring; locked/held-source/dependence misuse refuses before score-file reads. Synthetic-label error arithmetic is labeled, missing labels remain unknown. No serving writes or model-validity claim. Final record must identify checks actually run. |
| Layer 2 rescan and exposure | P1 | Implemented as explicit operator mock actions on published admitted fixtures. Separate immutable decisions/audit preserve original approval; nonapproval conservatively removes, REMOVED cannot republish. Exposure is explicit committed synthetic demo-event count before removal, not media GETs, unique viewers or human reach. Real deeper scanning/scheduling/LLM is deferred. |
| Failure-recovery demo panel | P1 | Implemented with isolated disposable fixture stores for error, timeout, lease-expiry restart simulation and duplicate actions. Shows private HOLD/stale-result refusal. The panel does not kill a process or alter the user's store. Historical real process-kill checks retain only their recorded scope. |
| Interactive sampling demo | P1 | Implemented bounded finite-grid marker-position enumeration beside the applicable continuous reference; cap/quantization limits shown. No actual content classifier or probabilistic detector-accuracy inference. Prior decoded E4 fixtures remain separate evidence. |
| Stats page | P1 | Implemented local lifecycle/verdict counts, explicit-denominator hold/appeal/overturn rates and bounded recorded latency percentiles. Empty/missing values remain null; observed workflow is not population workload or comparative service latency/cost E7. |
| Demo app and script | P1 | Existing one-command `ui-demo` exposes author/reviewer/operator workflows, using temporary owned stores and harmless fixtures. Mock controls require operator/mock mode and refuse real/local-source use. Final isolated headless browser/API checks and limits belong in the completion record. |

**Scoped exit complete, 2026-11-24:** a single local demo exposes the applicable
tools; replay, mock removal/exposure, roles, stale/idempotent/failure behavior and
safe output passed their recorded checks on harmless fixtures. Evidence is in
results/framework_completion_2026-11-24.md and framework_checks_2026-11-24.json
for this local exit. Current schema is 5: saved schemas 1–4 require an
explicit stopped-service backup/migration, never silent startup conversion.
No owner store or practice DB is migrated during implementation.

## Phase 5 — Hardening and final reporting

| Task | Priority | Local Level 3 disposition and exit evidence |
|---|---|---|
| Evasion E5, comparative latency/cost E7, label reliability E9 | P1 | Deferred/Untested as scientific experiments: no suitable dataset/labels/design. Local timings and repeated solo practice do not substitute; two solo passes are not independent-person agreement evidence. |
| Final consistency/hardening | P0 | Final regression and documentation reconciliation are recorded, including platform/tool/config/source provenance, commands, preliminary failures/final skip, bounded review and fixture checks. Scientific unknowns remain explicit. |
| Limits in README/pitch | P0 | Require accurate local/prototype boundaries, HOLD-only real outputs, all ML gates Untested, partial external model review, same-team self-review, OS-owner custody and deployment limits. Project license is TBD; distribution deferred. |
| Saved-report reproduction (SC-2) | P0 | Implemented strict manifest-selected saved metadata rendering to deterministic Markdown/JSON with provenance/input/tool/output hashes and exclusive new outputs. Reproduction neither reruns confirmation nor selects a configuration; final records must demonstrate the actual saved report. See FRAMEWORK_REPORT_RUNBOOK.md. |
| Skin-tone E10, design C E6, paid B6 and remaining P2 | P2 | Deferred; no optional stretch work, paid service or evidence claim is needed for the approved local deliverable. |

**Scoped exit complete, 2026-11-24:** the applicable SC-1–SC-5
interpretations in PRD Section 4.1 are recorded in the final report/check records. In
particular SC-1 uses explicit narrowing, SC-2 reproduces saved local outputs,
SC-3 demonstrates mocked verdicts locally, SC-4 traces factual claims, and SC-5
preserves its conditional prohibition: Gate 0/freeze remain incomplete and no
confirmation is performed. The full validated ML product is not complete.

## If something fails

| Situation | Response |
|---|---|
| Gate 0 fails | Lower the claim level, narrow the deliverable, state it in the README. |
| No independent held-out source, with otherwise adequate evidence | Claim level 2, wording "within the evaluated source(s) only". |
| A gate is Inconclusive or Negative | The optional feature stays OFF by default. Offline development may continue. Report the state in the exact wording. Do not move margins to rescue it. |
| A rerun is wanted after changes | Use a new untouched test sample. The old sample becomes development data. |
| Positive-class data is too limited | Claim level 3. The project remains a measurement and decision-workflow framework. |
