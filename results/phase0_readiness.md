# Phase 0 preliminary readiness

Date: 2026-11-20 (Asia/Calcutta). Status: scoped exit recorded for the owner-approved
Level 3 framework; effective on passing `phase0_level3_exit_check.json`.
Record type: planning/readiness inventory, not an experiment or measured result.
Starting repository commit: `1c7e4b3` (resolve with Git for full SHA).
Current config/artifact hashes: `phase0_level3_exit_check.json`.
The original `phase0_tooling_check.json` identifies the pre-review snapshot, not
the changed current inputs. No experimental config is frozen.
Policy: v0.1 draft. Model version: not_used. Dataset versions: harmless colors v1
for tooling only; no real-world evaluation dataset admitted.
Seeds: not_used. Evidence-gate tag: none. No test sample exists or was accessed.

Owner-selected scope and claim ceiling: **Level 3 — No ML benefit claim. Pipeline and
measurement framework only.** This conservative ceiling reflects absent admitted
evaluation data and labels; it is not a completed power analysis. G-PRIMARY and A1–A4 are
**Untested**: "No suitable confirmatory evaluation was run."

| Phase 0 task | Current evidence | Remaining work |
|---|---|---|
| Policy and labeling guide | `docs/CONTENT_POLICY.md`, `docs/LABELING_GUIDE.md` drafted | Deferred before actual labeling under the approved framework-only scope; definitions remain open |
| Adjudication rule | Blind rule drafted before any labeling | Record adjudicator identity and freeze guide |
| Dataset sourcing and safety | `results/datasets.md`; deterministic harmless-color fixture scope approved and generated | Current safe scope documented; real-world sources remain unapproved and outside the deliverable |
| Split design | `docs/SPLIT_PROTOCOL.md`; fixture inventory and cluster manifest saved under `tests/fixtures/phase0_colors/` | Real evaluation inventory, groups, assignment seed, manifest, custodian and locked ledger if pursuing ML |
| Blind labeling | Process and record fields documented | Not applicable to simulated workflow fixtures; required before future real evaluation |
| Dependency/provider checks | Official license families checked; dated findings and provider caveats in `third_party_review.md` | Pin implementation dependencies, check weights/transitives, settle project license and account-specific provider approval before use |
| Canonical repository | Project root is the Airlock repository root; one live PRD and one gate file found under workspace | Inner repository is canonical. Parent Codex snapshot refs/objects preserved; all project commits/tags belong in the inner repository. |
| Feasibility experiments | Metadata/fixture smoke check completed, "feasibility, not evidence"; test output and hashes saved | Actual detector feasibility awaits approved development data and setup; tooling does not establish performance |
| Discordance/power | Not estimated | Not applicable to current framework-only scope; development evidence required before future ML work |
| Owner operating values | Null; no values fabricated | Not applicable to mocked framework decisions; rationale required before future ML confirmation |
| Comparator feasibility | No approved, installed, versioned detector | B1 awaits license/weights checks, B2 terms/configuration, B3 provider choice; no eligible comparator selected |
| Preliminary Gate 0 | Owner selected Level 3; scoped Phase 0 exit recorded | No final ML Gate 0 pass or confirmation authorized; expansion requires actual readiness/freeze |

## Owner decision register

No owner-value defaults exist in PRD OQ-9. Leave these null in the gate file.

| Choice | Value | Evidence/rationale needed |
|---|---|---|
| Recall floor | TBD | Acceptable missed-violation risk and development feasibility |
| Recall margin delta | TBD | Largest acceptable loss relative to comparator |
| Useful FPR reduction m | TBD | Smallest useful reduction in false flags and workload |
| Review cap | TBD | Available review capacity under the assumed prevalence |
| Assumed prevalence | TBD | Declared deployment scenario; not a platform view-prevalence estimate |
| Target power | TBD | Desired probability of passing all criteria under declared assumptions |
| A2 ECE margin and bin edges | TBD | Development calibration evidence; freeze before confirmation |

## Development handoff and exit

Historical ML-path handoff: settle repository consolidation, review policy/guide and assign labelers,
admit safe datasets through the sourcing checklist, then construct score-free
inventory and split artifacts. Do not label before policy/guide freeze. Run
feasibility and power planning only after development data and detector setup
exist. No feasibility, discordance, power, latency, or performance figures have
been fabricated to fill these gaps.

Phase 1 has not started. The owner-approved scope has an explicit disposition
for each Phase 0 task in the roadmap and `phase0_exit.md`. Applicable safe data,
policy/process drafts, fixture split design and tooling feasibility are documented;
ML-only work is not applicable or deferred. Scoped Phase 0 exit does not pass final
ML Gate 0, authorize labeling, or imply any empirical benefit.

## Work completed without owner decisions

Initially added standard-library tooling for deterministic harmless fixtures, transitive
dependency grouping, exact-duplicate leakage checks, score-free packet export,
and held-out/locked-data refusal. See `docs/PHASE0_RUNBOOK.md` for commands,
limitations, and the exact owner handoff. The fixture inventory is not a real
evaluation split and has no human labels. No actual detector, hosted call,
calibrated score, power simulation, or confirmatory run was executed.

## Independent review and engineering follow-up

The owner supplied Claude's review of packet v2. Claude reports independently
rerunning the original tests on Linux and validating the original packet hashes;
the original review text is retained in `claude_review_received.txt`. This is an
attributed external report, not a transcript of commands executed in this workspace.
The engineering response and still-open specification decisions are recorded in
`claude_review_disposition.md`. Current tooling uses pinned PyYAML and Ruff in the
project-local environment; validation, deterministic output, failure cleanup and
regression coverage have been updated. Historical PDF/review packets predate
these changes and are not current evidence. The owner's later Level 3 choice and
current scoped exit are recorded in `phase0_exit.md`, with new checks kept separately.
