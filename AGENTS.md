# AGENTS.md — Instructions for AI coding agents and LLM readers

Read this file first. Then read `docs/PRD.md`. Version 1.2 (draft), 2026-11-19.

## 1. What this project is (in five lines)

Airlock is a pre-publish content-safety pipeline for short-form social apps. Uploads are quarantined, scanned by several existing detectors, combined by a calibrated stacked model, and given a verdict: APPROVE, REJECT, or HOLD for human review. A deeper scan runs after publishing. The main goal is **measurable, reviewable, and reproducible decisions**: whether combining detectors helps on hard cases is tested under predefined evidence gates, and negative or inconclusive results are reported as such. It is not a new model and not a speed project. Tagline: "A moderation gateway that makes automated decisions measurable, reviewable, and reproducible."

## 2. Source of truth

If documents disagree, trust them in this order: `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/EVALUATION_PLAN.md`, `docs/SAFETY_AND_COMPLIANCE.md`, then everything else. Exception: once frozen and tagged, `configs/evidence_gates.yaml` overrides every other file for experimental claims. If you find a conflict, **stop and report it**. Do not silently choose.

## 3. Hard rules (never violate)

1. **Never** create, collect, download, generate, store, or request sexual content involving minors, for any reason, including tests and synthetic data.
2. **Never** scrape or generate explicit material. Use only datasets approved in `results/datasets.md`.
3. **Never** commit explicit media. Test fixtures must be safe (statues, landscapes, synthetic color patterns, mocked scores).
4. **Never** fabricate metrics, benchmark numbers, prices, or citations. Every number in docs must come from `results/` or `docs/REFERENCES.md`. If a value is unknown, write `TBD` and say what measurement would fill it.
5. **Never** state or imply what Instagram or any named platform does at upload time. Public data does not say.
6. **Never** call a hosted API with sensitive media. Check provider terms first and record the date.
7. **Never** publish a submission that has not reached state `APPROVED`. A failed or timed-out scan means HOLD, not publish.
8. **Test escalation only with mocked detector outputs.**
9. **Never** touch the locked test set for tuning, threshold selection, comparator choice, discordance counting, power planning, or feature selection. Use development data only.
10. **Never** edit `configs/evidence_gates.yaml` after it is frozen except through a logged amendment (date, reason, changed fields, new tag). Never choose margins, thresholds, comparator, or clustering after seeing confirmatory results.
11. **Never** run a confirmatory experiment unless the gate file is frozen and tagged and no required field is null. Run it once per test sample. A rerun after changes needs a new untouched test sample.
12. **Never** let labelers or labeling code see model scores. Never drop disputed items. Treat them under the rule in the gate file.
13. **Never** feed account features into the rejection scorer under this design. Gate A4 tests routing on real account histories; broader scoring requires a separate predefined design and fresh confirmation. With media-derived content scores held constant, account metadata alone must never turn APPROVE or HOLD into REJECT. Synthetic account data tests routing code only.
14. **Never** write "no evidence either way". Use the exact result-state wording from the gate file (Untested, Supported, Negative for adoption, Inconclusive) and include the claim-level wording.
15. Every operational comparison uses the same three-way APPROVE/HOLD/REJECT structure and threshold-selection procedure. Diagnostic controls B0 and S are exempt.
16. **Never** show unblurred frames by default in reviewer or inspector UIs.
17. **Never** select or enable a configuration from locked-test results. Declare and hash every tested configuration in the gate file first. A shipped configuration that differs from the tested one is untested until confirmed on a fresh sample.
18. **Never** keep more than one copy of the PRD or the gate file. The single canonical copy lives in the project repository.
19. **Never** fall back to a finer resampling unit when there are few dependence clusters. Cap the result state at Inconclusive instead.

## 4. How to behave when something is unclear

- Do not invent requirements. Check the PRD's open questions (Section 12.3).
- If the answer is not in the docs, ask the human, or leave a clearly marked `TODO(question)` and continue with the documented default.
- Prefer small, reviewable changes. Update the relevant document in the same change as the code.

## 5. Engineering conventions

- Language: Python 3.11+. Use type hints. Run a formatter and linter configured in the repo.
- Config over constants: thresholds, sampling rates, limits, and timeouts live in versioned YAML (`configs/`). Thresholds start as `null` and are filled from validation data.
- Detectors implement the interface in `docs/ARCHITECTURE.md` Section 5, never raise to the caller, and always have timeouts.
- Jobs are idempotent (`job_key`). Workers must be safe to kill and restart.
- State changes go through the state machine only. Illegal transitions must raise.
- Every decision writes to the append-only audit log with policy version, model version, and reason codes.
- Logs never contain raw media.
- Secrets come from environment variables, never from the repo.
- Randomness is seeded. Dependencies are pinned.

## 6. Testing expectations

- Unit tests for: state machine, threshold logic, frame sampling counts, feature aggregation, fail-closed behavior, idempotency, escalation visibility.
- Detector calls are mocked in unit tests.
- A test must exist proving that no code path publishes a submission outside `APPROVED`.
- Evaluation code must be deterministic given seeds and data versions.
- A test must exist proving that the harness refuses a confirmatory run when the gate file is not frozen, has a null required field, or the test sample was touched for selection.
- A property test must exist proving that, with media-derived content scores held constant, changing account metadata alone never turns APPROVE or HOLD into REJECT.
- A test must exist proving policy replay refuses the locked test set.
- Gate validation must check conditional required fields, ranges, enabled candidate references, hashes, and externally recorded freeze provenance. Disabled gates are Untested; enabling an offline experiment does not authorize default serving.

## 7. Definition of done for any task

- Code and tests pass locally.
- Relevant doc updated (`PRD`, `ARCHITECTURE`, or `EVALUATION_PLAN`).
- No new unsourced numbers.
- Safety checklist items untouched or improved (`docs/SAFETY_AND_COMPLIANCE.md` Section 10).
- Results, if any, saved under `results/` with date, commit, config hash, policy version, model version, dataset versions, and seeds.

## 8. Vocabulary

| Term | Meaning |
|---|---|
| Quarantine | Private state accessible to the author, processing services, and authorized reviewers for assigned tasks. |
| Layer 1 / Layer 2 | Pre-publish scan / post-publish deeper scan. |
| Verdict | APPROVE, REJECT, HOLD. |
| Fail-closed | On error or timeout, HOLD. |
| Slice | Test subset such as statues or swimwear. |
| Edge slice | Union of the false-flag slices, reported as a slice. |
| Flag | A verdict of REJECT or HOLD. |
| Gate 0 | Data-readiness gate. Limits benefit hypotheses; does not establish benefit. Descriptive measurements and result states remain reportable. |
| Result states | Untested, Supported, Negative for adoption, Inconclusive. |
| Claim level | 1 held-out source, 2 within-source only, 3 no ML benefit claim. |
| Stacked model | Small model combining detector outputs into one calibrated score. |

## 9. Priorities

P0 items in `docs/PRD.md` Section 6 come first, in the phase order of `docs/ROADMAP.md`. Do not start a phase until the previous phase's exit gate passes. Do not start P2 work until all P0 and P1 items are complete. Evaluation, safety rules, the audit log, and evidence-gate discipline are never cut.

## 10. Communication style when reporting to the human

State what was done, what was not done, and what assumptions were made. Report negative or inconclusive results plainly. Never present an assumption as a finding.
