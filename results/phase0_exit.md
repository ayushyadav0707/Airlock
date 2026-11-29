# Phase 0 scoped exit record

Date: 2026-11-20 (Asia/Calcutta). Scope: owner-approved Level 3 framework only.
Decision: "Level 3 for now: safe workflow framework, with no ML benefit claim".
Authority and scope: `docs/PRD.md` Section 14, `docs/LEVEL3_SCOPE.md`, and the
roadmap's explicit framework-only task dispositions.

**Scoped exit passes only with a passing `phase0_level3_exit_check.json`.**
This record does not assert that final ML Gate 0 passed, that policy/guide are
frozen, or that ML benefit has been demonstrated. Phase 1 has not been started
by this work. No public deployment or real-user moderation is authorized.

## Applicable readiness

| Exit area | Evidence and disposition |
|---|---|
| Owner deliverable choice | Explicit Level 3 choice recorded in `docs/LEVEL3_SCOPE.md`; no ML benefit claim. |
| Policy and blind-labeling process | Draft policy/guide, adjudication and score-exposure controls exist. Definitions, assignments and freeze deferred before actual human labeling. No real labels are needed for synthetic workflow scenarios. |
| Safe data access | `datasets.md` admits only deterministic harmless authored colors for tooling. Actual files and hashes exist locally; no real-world evaluation source is approved. |
| Split/dependence design | Fixture inventory and cluster manifest exist; shared generator stays in train. No independent held-out source or locked test sample exists in the scope. |
| Tooling feasibility | Fixture reproduction, metadata/CLI safeguards, strict declaration parsing, lint/format and regression checks are recorded as "feasibility, not evidence". No detector performance is measured. |
| Dependencies/providers | Local Python, PyYAML and Ruff terms/notices recorded. Other components and hosted permissions deferred until integration/use; no provider called. |
| Canonical project source | Working code/specs are in the Airlock repository root, with one live PRD and gate file. Parent Codex snapshot metadata preserved, not a separate canonical project code/spec source. Future project tags/commits must use the inner repository. |
| ML-only tasks | Human evaluation labels, comparator selection, discordance/power and operating values are explicitly not applicable or deferred under the roadmap dispositions. No substitute evidence fabricated. |
| Evidence status | Claim level 3; gate YAML draft and untagged; all ML gates Untested: "No suitable confirmatory evaluation was run." |

## Remaining conditions

Before real labeling: resolve content definitions and video/materials rules,
assign humans, commit/freeze policy and guide, record their hashes, and use only
admitted data with blind labeling. Before integrating additional libraries,
detectors, weights or providers: complete applicable license, compatibility,
access and data-handling checks. Before any ML comparison/confirmation: establish
trustworthy labels, suitable data/splits, development power/comparator evidence,
justified owner values and all final freeze artifacts. Resolve core calibration
and default-shipping semantics before selecting an ML serving configuration.

These are future-use conditions, not fabricated Phase 0 achievements. Current
work is local and uncommitted; the verification record names its base commit
and hashes. Historical review packets/records remain unchanged. Scope expansion
must be recorded explicitly; selecting Level 3 does not approve unfinished policy.
