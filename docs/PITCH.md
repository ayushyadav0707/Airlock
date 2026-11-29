# Airlock — Pitch Kit

Version 2.0 (working snapshot), 2026-11-24. This pitch describes the local Level 3 framework. Use the [completion report](../results/framework_completion_2026-11-24.md) for the checks actually run and their limitations; do not turn planned evaluation into a result.

## One-liner

Airlock is a local moderation workflow prototype that keeps uploads private until approval and makes decisions, reviews, appeals and later removals traceable.

## 30-second pitch

Airlock demonstrates what happens between an upload and publication: quarantine, a decision, human review when needed, an appeal and an audit trail. Its local operator page shows observed workflow counts, explains video sampling gaps, exercises failure recovery and compares proposed mock policies without changing live decisions. A fixture-only post-publication rescan can remove an already published mock item while preserving its original approval.

The demonstration uses harmless fixtures and simulated detector decisions. An optional local image detector can show real scores for benign test uploads, but every automatic result stays on HOLD. We have built the framework for a later evaluation; we have not established detector accuracy, calibrated operating thresholds or an improvement over another system.

**Level 3 — No ML benefit claim. Pipeline and measurement framework only.**

## Two-minute pitch outline

1. **Problem to investigate.** Automated moderation needs a defined content policy, careful treatment of uncertainty and a way to inspect and correct decisions. Whether a detector is useful under that policy requires evidence that a software demo cannot supply.
2. **What exists.** A local SQLite workflow with private media, immutable decision history, reviewer permissions, human review, appeals, audit events and maintenance tools. Current schema version is 5; migrations are explicit operations, not permission to alter an owner's saved store automatically.
3. **What the operator can demonstrate.** Observed state counts and rates with explicit denominators; finite-grid temporal sampling coverage; isolated mock failures; saved mock development-policy replay; and explicit fixture-only post-publication actions with synthetic view events.
4. **What replay proves.** Saved mock decisions can be reproduced and proposed policy changes compared without modifying active routing. Missing features require rescoring instead of guessed outcomes. Locked/held-out inputs are refused. Any displayed error comparison uses synthetic labels only.
5. **What the real detector does today.** Opt-in local image inference exposes scores for experimentation while all automatic results remain HOLD. Both operating thresholds remain null and automatic rejection is disabled.
6. **What remains scientific work.** Approved data, a confirmed labeling process, valid labels, a declared evaluation population, statistical methods and a suitable untouched confirmation sample. The intended first validation candidate is approval plus HOLD; automatic rejection remains disabled.
7. **Current result.** All ML gates are **Untested**: **No suitable confirmatory evaluation was run.** Engineering verification is reported separately with its exact environment and scope.

## Local demonstration

From the repository root, using the prepared virtual environment:

```powershell
& .\.venv\Scripts\python.exe -m airlock ui-demo
```

Use the URL printed by the command. The normal demonstration uses mock detector scenarios. Open its operator link, or `/operator?demo=1` on that same local origin, and click **Start demo operator**. Credentials stay in page memory; the prototype is intended for loopback use.

1. **Private upload and publication.** Submit a registered harmless fixture with a selected mock approval scenario. Show quarantine, the recorded decision and publication. This is a workflow example, not evidence that the model recognized a clean image.
2. **Human review and appeal.** Submit harmless fixtures with mock HOLD and REJECT scenarios. Exercise the reviewer flow and an appeal. Show the original decision alongside later human decisions; an appeal does not erase its history. Follow the [appeals runbook](LOCAL_APPEALS_RUNBOOK.md).
3. **Admitted video review.** Use a registered harmless color video to inspect sampled frames and the review workflow. No real violating clip or classifier recall claim is needed for this demonstration.
4. **Observed statistics.** Open the operator page. Explain the numerator and denominator of hold, appeal and reviewer-overturn rates. Empty denominators are unavailable, not zero. Timestamp percentiles describe recorded local workflow turnaround, not a production throughput benchmark.
5. **Sampling gaps.** Change marker length and sampling settings. The page enumerates all starts at which a synthetic marker fits in the finite clip and counts missed windows for the actual first/last/capped sample plan. Its uncapped continuous reference has different boundary assumptions. This is temporal coverage, not detector recall.
6. **Failure recovery.** Exercise the isolated error, timeout, restart and duplicate cases. The panel's restart case simulates lease expiry with a private clock and refuses stale approval; it does not kill a process. Historical process-kill tests are separate evidence. These exercises keep the fixture private and leave the main store unchanged.
7. **Read-only policy replay.** Load the supplied mock development packet and change proposed cutoffs. Show original reproduction, changed decisions, synthetic review/error counts and any rescoring requirement. Replay does not adopt a policy or change publication state.
8. **Post-publication removal.** Load a published mock fixture, record explicit synthetic view events and run a selected mock rescan. Show RETAIN or REMOVE and the separate immutable rescan history. Recorded events are not media GETs, unique viewers or measured human exposure. Follow the [local Layer 2 runbook](LOCAL_LAYER2_RUNBOOK.md).

The [operator runbook](OPERATOR_RUNBOOK.md) defines the controls and their limits. The [saved-report runbook](FRAMEWORK_REPORT_RUNBOOK.md) explains how to reproduce reports from selected saved check records without rerunning a scientific experiment.

## Future vision — not a current result

The broader research proposal is to compare existing detectors and possible combinations under the accepted [content policy](CONTENT_POLICY.md), validate any routing thresholds, measure errors and review burden, and test robustness across declared slices. Account signals, a calibrated detector combination, a real deeper post-publication scan and stronger deployment guarantees would each need their own evidence and authorization.

Policy acceptance does not supply labels, a study freeze or an evaluation. Before any scientific claim, the applicable policy/guide freeze, data admission, label process, development choices, gate freeze and confirmation requirements must be completed and recorded. The policy/guide freeze and the later gate freeze are separate events. No suitable confirmatory evaluation was run.

## Questions and honest answers

| Question | Answer |
|---|---|
| Does it automatically recognize and reject harmful images? | Mock scenarios demonstrate routing. The opt-in real detector shows scores but automatically routes every result to HOLD. Real automatic rejection is disabled. |
| Is it more accurate or cheaper than another detector or service? | No comparison or benefit is established. All ML gates remain Untested: No suitable confirmatory evaluation was run. |
| Does the dashboard show classifier accuracy? | Its live counts and rates describe observed local workflow records. Mock replay error counts use explicitly synthetic labels; they do not estimate real-world detector accuracy. |
| Does the rescan show how many people saw a violation? | No. It counts explicit synthetic demo view events before fixture removal. It does not measure unique people, production reach or violations never found. |
| Has it been independently reviewed? | Independent review is partial. Consult the completion report for the current checks, unresolved limits and provenance. Local Windows and isolated headless-browser checks do not establish production readiness. |
| What real validation dataset was used? | No suitable real confirmatory dataset or completed detector validation is claimed. Harmless fixtures exercise software behavior; they are not a representative content dataset. |
| Can someone deploy or distribute it now? | This is a local prototype. Dependency-license compatibility and distribution decisions remain TBD; a runnable demo is not release clearance or a production deployment assessment. |
| What if later evaluation fails? | Report the predefined gate outcome and keep unsupported automatic features disabled. The workflow and reproducible engineering checks remain inspectable. |

## Claims policy

Claim the implemented local workflow and only the engineering checks actually recorded, with their environment and limitations. Do not claim calibrated thresholds, validated real data, detector superiority, exposure reduction, measured cost savings, platform-scale performance or completed independent review. A mock APPROVE/REJECT example does not enable real automatic routing.

Current scientific statement: **All ML gates remain Untested: No suitable confirmatory evaluation was run.** Current claim level: **No ML benefit claim. Pipeline and measurement framework only.** See [PRD Section 13](PRD.md) and the [completion report](../results/framework_completion_2026-11-24.md).
