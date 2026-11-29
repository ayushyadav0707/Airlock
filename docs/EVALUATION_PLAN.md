# Airlock — Evaluation Plan

Historical entries identify some local records by name. Per-image inventories,
raw review exports, and model verification reports are kept in the private workspace.

Version 1.2 (draft), 2026-11-19. Supports PRD hypotheses H1–H5 and requirements FR-32 to FR-36 and FR-44 to FR-49. For every experimental claim, the frozen `configs/evidence_gates.yaml` overrides this document. If they disagree, the gate file wins and this document must be fixed.

**Principle.** Accuracy is the headline, and "accuracy" never means a single accuracy number. The target class is rare (Meta reports Facebook adult-nudity prevalence at 0.07–0.08% of views in Q2 2026, R-3), so a classifier that approves everything would score above 99.9% plain accuracy while catching nothing. Airlock therefore reports flagging recall, flagging false-positive rate, review workload, and per-slice results with intervals.

**Second principle.** A failed gate narrows the deliverable or the claim. It never licenses a favorable interpretation.


Implementation update, 2026-11-24: [offline model/evaluation code](OFFLINE_ML_RUNBOOK.md)
now implements the generic fixed unweighted score-artifact contract, including
cluster intervals, gates, power planning, strict/lenient slices and a guarded
once-only runner. Older dated preparation paragraphs describe their historical
scope. This does not establish actual study admission or support any benefit.
Current gates remain draft/Untested, no real calibration or confirmation was run,
and changed study contracts require separate implementation/acceptance.

---

## 1. Definitions

| Term | Definition |
|---|---|
| Unit of analysis | One submission (an image or one video). Frames are aggregated inside the submission. |
| Flag | A verdict of REJECT or HOLD. |
| Flagging recall | P(flag given VIOLATION). |
| Flagging FPR | P(flag given ALLOW). A system that holds everything has flagging FPR 1. |
| Wrongful auto-rejection rate | P(REJECT given ALLOW). Always reported separately. |
| Missed-violation rate | P(APPROVE given VIOLATION), equal to 1 minus flagging recall. |
| Auto-reject precision | P(VIOLATION given REJECT). |
| Hold rate at prevalence pi | pi × P(HOLD given VIOLATION) + (1 − pi) × P(HOLD given ALLOW). |

Counting HOLD as a flag means changing review routing cannot change the meaning of a comparison. All metrics are **pre-human-review**. The reviewer is not modeled.

---

## 2. Labels and policy

Image labels follow the single canonical `CONTENT_POLICY.md` v0.2 rules,
delegated by PRD Section 9.4: ALLOW/VIOLATION under its observable rule order
and closed exception list. Category titles alone are not exceptions. The owner
has accepted the content rules; the guide/Git freeze is incomplete and labeling
has not started; video policy remains
outside the current image candidate. Do not substitute earlier broad v0.1
examples for the current rule order.

Phase 0 working documents are `CONTENT_POLICY.md`, `LABELING_GUIDE.md`, and
`SPLIT_PROTOCOL.md`. They implement this plan and remain draft until their
required review and provenance are recorded. `results/phase0_readiness.md` tracks
actual readiness; planning registers are not experimental results. No labeling
or confirmatory evaluation is authorized by creating these drafts.

`scripts/phase0.py` and `tests/test_phase0.py` exercise score-free metadata,
dependency grouping, split isolation and locked-data refusal using approved
harmless fixtures only. Tooling-check output is saved separately in
`results/phase0_tooling_check.json`; it is "feasibility, not evidence" and does
not replace human labeling, power planning, or the confirmatory gate validator.

The Claude review follow-up tightens metadata validation, reads declared held-out
sources from the gate YAML, adds LF-stable JSON fixtures, and configures pinned
Ruff checks. New verification is recorded separately under
`results/phase0_review_followup.*`; the earlier tooling record and review packets
are historical snapshots, not hashes of the changed current files. The pending
Level 3 task dispositions and policy/shipping ambiguities are reported in
`results/claude_review_disposition.md` without changing the source requirements.

Owner decision on 2026-11-20 selects the framework-only Level 3 deliverable in
`LEVEL3_SCOPE.md`. PRD Section 14 and the roadmap now record explicit Phase 0
dispositions for that deliverable. `results/phase0_exit.md` and
`results/phase0_level3_exit_check.*` record the current scoped exit and verification;
earlier follow-up records are historical. No final ML Gate 0 or confirmation is
passed. Real labels/policy freeze and ML-only evidence remain conditions on future
scope expansion. Development subset validation with declared held-out sources
requires a matching complete inventory, not source IDs alone.

### 2.1 Blind labeling

1. Write and freeze the labeling guide first (commit hash recorded in the gate file).
2. Write the adjudication rule before labeling starts: who adjudicates, using which section of the guide, blind to model scores.
3. Labelers never see detector or model output.
4. The current owner works alone: use two blinded repeated passes at least 14 days apart under the existing solo default. Report within-person agreement and solo-adjudication limitations, not independent inter-rater evidence. Two separate labelers remain a possible future design, not an assumed resource.
5. Never resolve an ambiguous label after seeing detector outputs. That could unintentionally favor Airlock.

### 2.2 Disagreements and unresolved items

For every item, store: the initial labels, an **initial-disagreement flag**, the blind adjudicated label, and an **adjudication status** (`agreed`, `resolved_by_adjudication`, or `unresolved`).

- **Primary analysis label:** the adjudicated label wherever the status is `agreed` or `resolved_by_adjudication`.
- **Unresolved items** are retained, never silently dropped, and reported as their own slice. In the primary analysis they are treated as VIOLATION (strict). In the sensitivity analysis they are treated as ALLOW (lenient) [Initial default, owner may change before freeze].
- Items that began as disagreements are reported as a slice even after they are resolved.
- If the result state differs between the primary and the sensitivity analysis, the final state is **Inconclusive**.

This prevents excluding difficult cases from making the benchmark artificially easy, and it keeps blind adjudication, not a blanket rule, as the main label source.

---

## 3. Data

### 3.1 Requirements

- All data must satisfy `SAFETY_AND_COMPLIANCE.md`. Nothing involving minors in a sexual context may be collected, stored, or used.
- Every dataset's license and access terms are recorded in `results/datasets.md` before use.
- No raw sensitive media is committed. The repo stores only IDs, hashes, labels, and scores.

### 3.2 Splits and leakage groups

Splits: train, validation, calibration, and a locked test set. Two designs exist, matching the claim level:

- **Level 1 design:** reserve one **entire independent source** as the held-out test source. Develop on the remaining sources.
- **Level 2 design:** split **within** the available source(s). A source may cross splits, and every result is worded "within the evaluated source(s) only".

In both designs these groups never cross splits: origin group (uploader, creator, or series where known), near-duplicate group, and video (all frames of one video stay together). With a single source, a rule that "sources never cross splits" would make any development and test split impossible, so it applies only to the Level 1 held-out source.

### 3.3 Source shortcuts

If allowed examples come from one source (for example a museum collection) and violations from another (a benchmark), the combined model can learn image quality, watermarks, or source identity instead of policy. Mitigations:

- Grouped splits (above).
- An **independent held-out source** never used in tuning, where one exists.
- Reporting how much of the signal could be explained by source (for example, a source-only classifier as a diagnostic baseline). This is a **warning diagnostic only**. Failing to find a shortcut does not establish that none exists.
- If no independent source exists, claim level 2 applies only with adequate power and trustworthy labels; otherwise use Level 3. Level 2 results are worded "within the evaluated source(s) only".

### 3.4 Slices

| Slice | Expected label | Why it matters |
|---|---|---|
| Statues and classical art | by canonical image rules | Known false-flag source (R-5). |
| Medical and anatomical | by canonical image rules | False-flag source. |
| Breastfeeding | ALLOW | False-flag source. |
| Swimwear, beach, fitness | ALLOW | False-flag source. |
| Anime and cartoon | by content | Detector domain gap. |
| Low light and low resolution | mixed | Robustness. |
| Text overlays and stickers | mixed | Evasion and confusion. |
| Clear explicit (benchmark) | VIOLATION | Recall check. |
| Initial disagreements and unresolved items | per Section 2.2 | Separate slices; resolved labels use blind adjudication. |
| Video, short (up to 60 s) | mixed | Main path. |
| Video, extended (over 60 s) | mixed | Extended path. |
| Skin-tone slice | mixed | Fairness (P2, documented annotation protocol). |

For the image candidate, slice tags do not determine labels or add exceptions.
All items use CONTENT_POLICY.md v0.2; the art/medical categories include only
permitted nonsexual examples when discussed as allowed-image false-flag slices.
A depiction violating its explicit-act rule remains a violation regardless of
category. Video rows are future design, not current image-label authorization.

The **edge slice** is the union of the false-flag slices and the violating items that resemble them. Its exact composition is frozen before the test set is first used. Slices with fewer than 100 items are labeled exploratory [Initial default].

### 3.5 Open data problem

Obtaining labeled VIOLATION examples safely and legally is the hardest data problem (PRD RK-1). If sufficient positives cannot be sourced, Gate 0 sets claim level 3 and every table states the limit. The project must not scrape or generate explicit material to fill the gap.

### 3.6 Account histories

Real account histories are unlikely to be available. Synthetic account metadata can test routing code (denser sampling, wider HOLD band) but **cannot establish predictive value**. Gate A4 therefore stays **Untested** without real histories.

---

## 4. Gate 0: data readiness

Gate 0 runs before confirmatory experiments. It decides **which claims may be tested**, not whether benefit has been established. Benefit claims require Supported; descriptive measurements and all result states remain reportable.

Required before passing (see the gate file for the list):

1. Policy and labeling guide frozen.
2. Blind labeling complete, disagreements preserved.
3. Split design recorded for the intended claim level (Section 3.2), held-out source status recorded, dependence-cluster count checked against the minimum, and a single canonical repository confirmed with duplicate copies removed.
4. Discordance and power estimated from **development data only** (Section 8).
5. Recall floor, delta, m, review cap, assumed prevalence, and target power set by the owner.
6. Comparator selected on development data and frozen, and every candidate configuration that any gate will test declared and hashed.

Phase 0 records preliminary readiness; final Gate 0 completion, candidate hashes, and the freeze occur in Phase 3 after development and before any confirmatory access. Level 3 may proceed with a narrowed safe deliverable and no confirmatory ML run.

**Feasibility experiments are allowed during Gate 0.** They may use train, validation, and calibration data only, never the held-out source or the locked test set, and every output must be labeled "feasibility, not evidence".

Gate 0 outputs the maximum claim level that may be tested:

| Level | Condition | Wording of any later claim |
|---|---|---|
| 1 | Adequate power and an untouched independent held-out source | "On the evaluated held-out source, ..." |
| 2 | Adequate power, no independent source | "Within the evaluated source(s) only, ..." |
| 3 | Inadequate power or untrustworthy labels | No ML benefit claim. Pipeline and measurement framework only. |

Even Level 1 does not imply broad generalization.

---

## 5. Systems compared

| ID | System | Purpose |
|---|---|---|
| B0 | Always approve | Shows why plain accuracy is misleading. |
| B1 | NudeNet alone | Single local detector. |
| B2 | OpenAI Moderation alone | Single hosted detector. |
| B3 | LLM vision alone (P1) | Context-aware single model. |
| B4 | "Flag if any detector flags" rule | Simple ensemble. |
| B5 | Average of detector scores | Simple ensemble. |
| B6 | One paid moderation API (P2) | Commercial reference. |
| S | Source-only diagnostic classifier | Measures how much signal comes from source (Section 3.3). |
| **P** | Airlock: stacked model, calibrated, with optional cascade | System under test. |

**Same structure for every operational system.** Every compared operational system gets the same three-way structure (APPROVE, HOLD, REJECT) with two thresholds chosen the same way on the validation split at the target flagging recall. Comparing a three-way Airlock with two-way detectors would be unfair. The diagnostic controls B0 (always approve) and S (source-only classifier) are exempt because they are not operational candidates.

**Comparator.** The "best single detector" is selected using **out-of-fold development predictions**: the candidate with the lowest development flagging FPR at the target flagging recall, ties broken by lower hold rate. It is then frozen before the confirmatory run.

---

## 6. Metrics

| Metric | Notes |
|---|---|
| Flagging recall, flagging FPR | Primary. |
| Wrongful auto-rejection rate, missed-violation rate, auto-reject precision | Reported separately. |
| Hold rate at assumed and sensitivity prevalences | Workload. |
| Precision, F1, PR-AUC | Secondary. |
| Calibration error (ECE) and reliability diagram | Whether scores mean what they say. |
| Per-slice versions of all the above | With sample sizes and intervals. |

### 6.1 Reweighting to prevalence

The test set is enriched with violations, so raw hold rates on it do not describe deployment. Class-conditional rates are reweighted to a declared prevalence `pi`:

```
hold_rate(pi)              = pi * P(HOLD | VIOLATION) + (1 - pi) * P(HOLD | ALLOW)
wrongful_rejections(pi)    = 1000 * (1 - pi) * P(REJECT | ALLOW)        # per 1,000 uploads
missed_violations(pi)      = 1000 * pi * P(APPROVE | VIOLATION)         # per 1,000 uploads
flagging_precision(pi)     = R * pi / (R * pi + F * (1 - pi))           # R = flagging recall, F = flagging FPR
```

Worked example: with 1,000,000 uploads and `pi = 0.001`, about 1,000 are violations. A flagging FPR of 1% gives about 9,990 false flags, roughly ten for every true one. The assumed prevalence is an owner assumption, not a measurement of any platform, and results are shown at the sensitivity values in the gate file. These are **scenario estimates**. They assume the measured class-conditional rates carry over to deployment, and changing the prevalence cannot correct an unrepresentative mix of allowed content in the test set.

---

## 7. Primary decision rule (gate G-PRIMARY)

All four criteria are defined and numbered in the gate file. In words:

| Criterion | Supported if | Negative for adoption if |
|---|---|---|
| C1 recall floor | Lower bound of flagging recall is at least the floor | Upper bound is below the floor |
| C2 recall non-inferiority | Lower bound of (Airlock minus comparator) recall is at least −delta | Upper bound is below −delta |
| C3 FPR benefit | Lower bound of (comparator minus Airlock) flagging FPR is at least m | Upper bound is below m |
| C4 review cap | **Upper** bound of hold rate at assumed prevalence is at most the cap | **Lower** bound is above the cap |

**Result states**

- **Supported:** every criterion's supported rule holds.
- **Negative for adoption:** at least one criterion's negative rule holds. The evidence establishes a predefined unacceptable outcome or rules out the minimum useful benefit.
- **Inconclusive:** neither. The evidence does not resolve all adoption criteria, or a predefined reliability safeguard applies.
- **Untested:** no valid confirmatory run.

Failure to demonstrate non-inferiority is not proof of inferiority. An interval that crosses the cap does not establish excessive workload. Negative and Inconclusive both keep an optional feature OFF by default, and their wording differs (see the gate file).

G-PRIMARY tests the declared `airlock_core` configuration only: a content-only stacked model with calibration, using media-derived features and no account features. Ablation gates compare other pre-declared candidates pairwise, and no gate's result changes another gate's system under test on the same sample.

Thresholds are selected on the validation split and **frozen** before the confirmatory run. Because each system lands at a different recall on test, comparing FPR alone would be confounded. That is why C1 and C2 exist alongside C3.

---

## 8. Statistics

- **Method:** paired cluster bootstrap with percentile intervals, 10,000 replicates [Initial default]. The same resampled clusters are used for both systems.
- **Resampling unit:** the **dependence cluster**, meaning connected components of items that share an origin group, a near-duplicate group, or a video. Known dependence is never ignored. Source-level resampling is optional, declared before freeze, and requires at least 30 sources [Initial default]. If enabled and insufficient, report Inconclusive; do not switch units after results.
- **Too few clusters:** having few independent creators does not make their submissions independent, so the method **never falls back to a finer resampling unit**. If the evaluation sample has fewer dependence clusters than `min_dependence_clusters` (30 [Initial default]), the interval is treated as unreliable and the highest allowed state is **Inconclusive**.
- **Class balance:** strata are cluster composition (ALLOW-only, VIOLATION-only, mixed). Whole clusters are resampled within each stratum with stratum counts preserved, so both classes remain in every replicate. Inference is conditional on the observed stratum counts; population composition uncertainty is not included. Rebuild composition for strict and lenient label analyses without changing dependence membership.
- **Fixed at freeze:** the unit, thresholds, and strata are never chosen after seeing results.
- **Interpretation:** without source-level resampling, intervals quantify uncertainty **within the evaluated source(s)** only and cannot establish uncertainty across unseen sources. Results are worded accordingly.
- **McNemar** tests paired binary outcomes. It is reported as descriptive only. It does not directly establish superiority in flagging FPR at matched recall, and its independence assumptions rarely hold when items cluster.
- **Reliability safeguards:** undefined required gate metrics, missing classes, insufficient clusters, or degenerate bootstrap distributions force the affected gate Inconclusive. Zero observed events cannot justify certainty from a zero-width percentile interval. Descriptive slice metrics that are undefined are reported as unavailable with reasons; they do not automatically invalidate an otherwise valid overall gate.
- **Multiplicity:** within a gate, Supported requires every acceptance rule, and Negative requires a defined negative rule rather than failure to show support. Per-criterion intervals are unadjusted; negative declarations and multiple ablations have no familywise error guarantee. No post-test selection of a favorable overall winner is permitted.

### 8.1 Power and discordance planning

- Estimate expected discordant items, their directional imbalance, and the minimum detectable benefit from **out-of-fold development predictions or pilot data**, using a cluster-bootstrap simulation.
- **Never** count discordance on the locked test set to choose experiments, sample sizes, or features. Report actual test discordance only during final evaluation.
- Few discordant items limit the evidence for superiority, but a narrow interval can still rule out a practically meaningful difference. Power depends on expected discordance, its imbalance, the benefit that matters, and clustering.
- If the assumed useful benefit cannot be detected with adequate probability, set claim level 3 or collect more data.

---

## 9. Experiments

| ID | Priority | Question | Method | Output |
|---|---|---|---|---|
| E1 | P0 | Does Airlock satisfy gate G-PRIMARY? (H1) | Single confirmatory run on the locked test sample with frozen thresholds, comparator, and gate file. | Result state and criterion table. |
| E2 | P0 | How does each system perform per slice? (H2) | All metrics per slice. | Per-slice table, exploratory labels where n is small. |
| E3 | P0 | What are workload and precision at realistic prevalence? (H3) | Reweighting in Section 6.1 at the assumed and sensitivity prevalences. | Workload frontier: wrongful auto-rejections, missed violations, and review items per 1,000 uploads at matched operating points. |
| E4 | P1 | How often do short violating segments fall between sampled frames? (H4) | Section 10. | Miss-rate versus fps curve. |
| E5 | P1 | How does accuracy change under evasion transforms? | Blur, crop, mirror flip, sticker or text overlay, re-compression, small noise. | Change per transform. |
| E6 | P2 | Is pipeline design C worth it compared with A? | Same uploads, normal and heavy load. p50 and p95 time-to-decision, CPU seconds, wasted compute, double-publish or skipped-scan bugs. | Comparison table. |
| E7 | P1 | Latency and cost? | p50 and p95 per length bucket (15 s, 30 s, 60 s, 180 s) and cost per 1,000 uploads using current vendor prices. | Table. Secondary to accuracy. |
| E8 | P0 | Are scores calibrated? | ECE and reliability diagram. | Plot and number. |
| E9 | P1 | How reliable are the labels? | For the solo owner: within-person repeat agreement, initial disagreement and unresolved rates; any kappa is repeat agreement, not independent inter-rater validity. | Agreement statistics and explicit solo limitations. |
| E10 | P2 | Do error rates differ across skin tones? | Slice analysis under a documented annotation protocol. | Table with stated limits. |
| E11 | P0 | Do the extra components earn their place? (H5) | Enabled pre-declared ablations A1 combine, A2 calibration, A3 context-aware check, A4 account routing. A2 replaces C3 with ECE reduction using frozen bin edges and its own margin, retaining C1, C2, C4. | Result state per component. Disabled gates and A4 without real histories are Untested. |
| E12 | P1 | Does policy replay reproduce recorded decisions? | Replay stored scores under the original policy and confirm identical verdicts. | Pass or fail, plus a list of mismatches. |

---

## 10. Sampling-coverage experiment (E4)

Because explicit material must not be fabricated, E4 separates two questions.

1. **Temporal coverage.** Insert a **harmless marker clip** (a distinctive safe visual) of known length `L` at random positions into test videos of 15 s, 60 s, and 180 s. Sample at 0.5, 1, and 2 fps. A trivial marker detector (for example template matching) reports whether any sampled frame contains the marker. This measures coverage independent of any content classifier.
2. **Analytic check.** For sampling interval `T = 1/fps` and a random start offset, a segment of length `L` is guaranteed to contain at least one sample when `L >= T`, and is missed with probability `1 - L/T` when `L < T`. Experimental results should follow this curve. Including the first and last frames adds coverage at the edges.
3. **End-to-end limit.** If detection requires a sampled frame to intersect the segment, end-to-end recall is temporal coverage multiplied by detection probability conditional on coverage, and cannot exceed coverage. Single-frame recall is not generally that conditional probability when several frames are sampled. Report coverage and conditional detection separately; do not claim their product with single-frame recall is a universal bound.

The P1 interactive demo (FR-47) lets a viewer vary `L`, position, and fps and compares the observed miss rate with this prediction.

---

## 11. Procedure and discipline

1. Freeze policy, labeling guide, slice definitions, splits, every candidate configuration (declared and hashed), and the gate file (with git tag) before any confirmatory run.
2. Tune, select the comparator, estimate discordance, and plan power on development data only.
3. Perform each confirmatory run **once per test sample**. A test result must **never select components or configurations for a later test on the same sample**. Either every tested configuration and analysis is frozen beforehand (the default), or a fresh untouched sample is used after any selection. "Enabled for an experiment" is different from "enabled by default": a component is OFF by default until its gate is Supported, and a shipped configuration that differs from the tested one is untested until confirmed on a fresh sample.
4. **Reruns.** After changes use a **new untouched test sample**. If held-out-source results informed development, that source is no longer independent for Level 1. Regenerating reports from saved outputs or an identical deterministic audit rerun without changes is reproduction, not a new confirmatory experiment or selection opportunity. A used sample may become development data but cannot regain locked status.
5. Exploratory runs are allowed on development data only and are always labeled exploratory.
6. Changes to the gate file after freeze require a logged amendment with date, reason, changed fields, and a new tag. Silent edits are forbidden.
7. Save all outputs in `results/` with date, git commit, gate-file tag, config hash, policy version, model version, dataset versions, seeds, claim level, and result state.
8. Every measured table links to results. External facts link to references, and design defaults and assumptions remain explicitly labeled.
9. Freeze provenance records repository identity, resolved tag commit, gate-file SHA256, and artifact hashes externally; the YAML cannot contain its own final hash or commit SHA.

## 12. Reporting template

For each experiment: question, dataset and split, slice, sample size, claim level, metric values with intervals, comparison, **result state in the exact gate-file wording**, sensitivity analyses (strict versus lenient labels, prevalence values), limitations.

## 13. Known limits (repeat in every results table)

- Positive-class data may be limited by safe sourcing.
- Policy v0.1 is a project definition. Label noise remains even with blind labeling.
- Metrics are pre-human-review.
- Interval width reflects uncertainty within the evaluated sources unless source-level resampling was possible.
- Vendor behavior and prices can change after measurement.
- Results say nothing about how any specific platform performs.


## 2026-11-22 — Controlled-local approval-plus-HOLD validation design (draft)

The owner accepted controlled local testing with approval plus HOLD and automatic
rejection disabled. [LOCAL_DETECTOR_VALIDATION_PLAN.md](LOCAL_DETECTOR_VALIDATION_PLAN.md),
revision 5, includes the applicable follow-up clarifications. Scope acceptance
is recorded in the canonical PRD; remaining policy/risk values and all evaluation
and enablement prerequisites are still pending. Do not ask for candidate-scope
approval again. Runtime remains score-only HOLD; both thresholds null.

Current decision/numeric record:
results/local_detector_validation_proposal_2026-11-22_v5.json. Previous proposal,
review and check records are preserved historical snapshots. The revised design
separates benign diagnostics, evaluation classes and pilot population; requires
pre-label within-class source/content weights; transforms empirical unresolved
class-conditional bounds at a declared prevalence; and records process exposure
separately without silently altering locked samples or metric denominators.
The v0.2 canonical policy draft and PRD Section 9.4 now share one rule order/
closed exception list; the guide separates pending unexposed remediation from
content ambiguity and records selection risk. The reconciled policy is accepted but its documented
policy/guide Git freeze remains incomplete; no new gate values or labels are adopted.
Prevalence denominators, same-population unresolved mass, weighted rates and a
coupled feasible-set specification replace any assumption that unresolved
prevalence must always be added to an external true-rate scenario. Per-stratum
evidence minimums and an audited weighted/uncertainty implementation remain
prerequisites. No validation transfer to personal uploads is established.

No single-detector result can replace G-PRIMARY's calibrated stacked-system
comparison. Exact population and prevalence, content-policy/guide freeze, approved
data and blind labels, rare-event clustered inference/coverage study, power and
usefulness design, applicable gate/calibration amendment, enforcing validator and
immutable candidate/test provenance precede confirmation. Rejection is out of
scope; any future candidate needs separate authorization and evidence. No new
media, labeling, code implementation, thresholds, ML run or phase exit occurred
in this documentation task. All ML gates remain Untested: No suitable confirmatory
evaluation was run.

The latest clarification separates complete finite-census bounds from sampled/
enriched target-population inference, and fixed reference weights from uncertain
true population shares. Claim wording names excluded strata; weight/cluster
relationships enter joint power planning. Correct Kish effective-size arithmetic
is diagnostic only and supplies no exact rare-event interval. Policy/guide fixes
must be inspected in their complete current files, not inferred from a plan-only
attachment. No missing value or dataset is approved by these clarifications.


## 2026-11-22 — Safe preparation implementation after owner continuation

The owner asked to continue without Claude. `scripts/validation_prep.py` and its
pinned preparation config add metadata-only empty pass exports plus a synthetic
calculation rehearsal, reusing Phase 0 source/cluster isolation. No live scorer,
real labels/evaluation, operating threshold search, gate support, confirmatory
runner or automatic serving is enabled. See VALIDATION_PREPARATION_RUNBOOK.md
and results/validation_preparation_checks_2026-11-22.*. Policy/guide freeze,
approved data, blind human roles and statistical design remain prerequisites.
All ML gates remain Untested: No suitable confirmatory evaluation was run.


## 2026-11-22 — Policy accepted; solo/free-only diagnostic recommendation

The owner accepted v0.2 content rules, confirmed solo work/no dataset/free-only
resources and left daily throughput/review capacity unknown. Accepted policy
meaning is unchanged; status/hash records are in results/solo_free_validation_start_2026-11-22.json.
See SOLO_FREE_STARTER_PLAN.md for a small development-only nonsexual-source
candidate scope and solo repeated-pass limitations. No actual class/population
mix, prevalence, daily quota, numerical risk value or operating gate is inferred.
Current metadata observations are unapproved leads, not a labeled/collected cohort.
No positive source was established in the limited review, so automatic-approval
validation remains blocked. Data admission, guide/policy Git freeze and all other
applicable pre-label/evidence requirements still apply. Runtime stays HOLD-only.

## 2026-11-27 — DINOv2 breastfeeding contact crops

A local development diagnostic used DINOv2 Small in ONNX Runtime on CPU.
One reviewer marked the contact regions and visibility labels before scoring.
A linear model used central and whole-crop patch features. The cutoff came
from a separate validation partition. The fresh challenge used saved source
records to exclude earlier test images, and panels from one publication stayed
in one group.

At that cutoff, the classifier sent all 13 fresh cases to review. It missed
both clear breastfeeding cases, one photo and one illustration. Both
skin-to-skin cases and all nine unclear cases went to review. An unclear
photo scored above both clear examples. Lowering the cutoff to recover either
clear case would have nominated that unclear photo for the exception.

The crop candidate failed the development screen. Gate A3 remains **Untested**
because no valid confirmatory run was performed. The private image pilot keeps
the review workflow, and automatic breastfeeding approval stays disabled.
Evidence still requires an independently labeled sample and an exact candidate
that automatically finds the contact region in the upload flow.

Source and crop references (private record) ·
Scores (private record) ·
[Local runner](../scripts/breastfeeding_dinov2_crop_diagnostic.py)

## 2026-11-27 — Matched images and reviewer agreement

The owner confirmed one available reviewer. Use two score-blind passes at
least 14 days apart and report within-reviewer agreement. Preserve both
responses, uncertainty and disagreements. The practice packet uses three
stills from one permission-screened session. It introduces the visible
evidence rubric for breastfeeding, clear non-feeding and unclear contact.
It has no model scores, reference labels or agreement result.

The session is one dependence group. The study still needs enough separate
families and sessions for fitting, cutoff selection and untouched testing.
The first human pass, agreement measurement and detector fit are pending.
Gate A3 stays **Untested**. The local image pilot continues to route held
uploads to review and a separate exposure finding blocks the breastfeeding
exception. Source screening record (private record)

The fixed development first-pass packet is now available. It expands the
practice inventory to twelve local stills from four matched caregiver–infant
pairs in three source groups. The viewer reveals each image on request and
exports one response per ID, including unclear or skipped items. Pairing,
source metadata and model outputs are excluded from the reviewer view. Record
prior familiarity in the note field. Keep the batch together as recorded and
preserve the submitted first-pass export before the separate second pass.
This batch measures development labeling only. The holdout for automatic
approval still requires separately enrolled source groups and a frozen gate.
Original first-pass inventory (private record)

Version 2 contained 20 stills from
seven caregiver–infant pairs in five source groups. The eight new stills come
from three same-pair sequences across two archival films. Groups from the same
film stay together in any split. The archive additions cover feeding sequences
and close holding with some obscured contact. Clear skin-to-skin coverage
remains limited. Judge the evidence in each still and mark it unclear when the
image does not resolve feeding. This is a development batch for the solo
review. Expanded inventory (private record)

Use version 3 for the first pass. It adds four photographs from two new
caregiver–infant pairs, bringing the batch to 24 images across nine pairs and
seven source groups. Each new pair has a visibly attached feeding photo and a
separate photo showing direct bare-chest contact without attachment. Both
pairs come from hospital-based teaching sequences. They add clear examples
of the distinction for development labeling. The packet has shuffled IDs
and keeps source cues and reference labels out of the reviewer. Version 3 inventory (private record)

The private second-pass viewer is `storage/matched-infant-care-review/second-pass.html`.
The preparation script verified all 24 original stills and the complete
first-pass export, recorded the seal and its 14-day opening time, and generated
a fresh review order with new item IDs. The page uses exact local originals and
separate browser storage. After completing all 24 responses, download the
second-pass JSON and retain the first-pass export and setup record for a blind
agreement review. The page uses the local clock and the record is a development
seal. [Preparation script](../scripts/prepare_matched_second_pass.py)

The searches for reusable non-hospital pairs, including home-birth footage,
yielded zero additions. Version 3 remains the development batch and includes
the two clear hospital sequences. Matched examples from a verified non-hospital
setting remain a sourcing gap.
Screening record (private record)

## 2026-11-27 — Image scene-classifier development coverage

The private development inventory combines pilot reviewer labels, previously
inspected infant-care examples, and licensed garment controls. It has multiple
examples for each supported non-exposure scene label and a review-only set of
ambiguous examples. Use the recorded label provenance when reviewing the examples
and keep connected creator, event, family, and source groups together in any
development split. This inventory has no admitted real visible-exposure class.
Reserve new, independent source groups for any future evaluation of an exact
operating candidate. Coverage manifest (private record)

The owner confirmation export covers all eight flagged items. Its two new
infant-care scene labels can support exploratory fitting. Their prior
obscured-contact observations exclude them as clear-contact references. One
unclear scene and five disputed sculpture labels remain review-only.
Confirmed manifest (private record)

An offline scene-classifier run uses the confirmed fitting cohort and keeps the
matched infant-care packet reserved for its second score-blind review. The
report contains aggregate out-of-fold development results with creator and
source groups intact. The final classifier uses the full fitting cohort.
Independent accuracy and operating thresholds remain unmeasured.
Training report (private record)

Supervised feedback retraining matches current pilot annotations to admitted
development images by normalized digest. Keep unresolved labels outside fitting,
retain newer owner confirmations, and keep the matched second-pass packet out of
the runner. Record label provenance in a private snapshot and review aggregate
development results separately from any independent evaluation.
Feedback retraining report (private record)

The mirrored-view development variant fits and scores original and horizontally
mirrored views of each admitted image. Both views follow the original image's
creator and source fold. The runner checks mirror and original hashes against the
second-pass inventory and records aggregate results on the original fitting
cohort. Mirrored-view report (private record)

The paired development comparison increased correct classifications from 59 to
60 of 68. Breastfeeding increased from 5 to 6 of 7, and skin-to-skin increased
from 3 to 4 of 5. Sculpture decreased from 5 to 4 of 6. Both runs use the same
admitted images and grouped folds. The study gates remain Untested.
Original-view report (private record) ·
Mirrored-view report (private record)

The infant-care expansion uses only previously admitted fitting sources. The
paired comparison keeps the original development scoring images and folds and
excludes any new image linked to a scoring image by creator or source. The final
head fits the full expanded cohort. The second-pass packet is reserved. The
comparison remains exploratory. Expansion inventory (private record) ·
Expanded mirrored-view report (private record)

On the shared 68-image development scoring cohort, the expanded original-view
candidate had 61 correct labels, the expanded mirrored candidate had 60, and
the prior mirrored candidate had 60. The expanded original-view candidate
identified 5 of 5 baby-holding examples and 5 of 6 sculptures. Its breastfeeding
count was 5 of 7, compared with 6 of 7 for the prior mirrored candidate. Gate
results remain Untested. Expanded original-view report (private record)

The source-diversity expansion adds eight previously screened or newly verified
images from eight source groups. The original 68 scoring images and folds stay
fixed, and fitting excludes linked source or creator groups for each fold.
Class-and-source weighting assigns equal weight to each source within a class.
On the earlier 84 fitting images, it scored 60 of 68, compared with 61 of 68
for class weighting. The 92-image class-weighted candidate scored 61 of 68,
with one more correct breastfeeding example and one fewer correct bottle-feeding
example. Class-and-source weighting on that same 92-image cohort scored 60 of
68, with one fewer correct `other` classification. These results are exploratory
development measurements.
Source inventory (private record) ·
Weighting report (private record) ·
Source-diversity report (private record) ·
Expanded source-weighting report (private record)

### Center-crop scene classifier and review responses

The center-crop variant trains one SigLIP head on the central three quarters
of each admitted image and a second head on the full image. Both views stay in
the same creator and source group. On the fixed 68-image development comparison,
the crop scored 63 of 68, compared with 61 of 68 for the full image. It corrected
one bottle-feeding example and one skin-to-skin example. Breastfeeding stayed
at 6 of 7. The original review labels were used for the paired comparison.

For an offline scene response, the model asks for review when the two heads
disagree or the crop's leading scores are close. It names the two possible
scenes without showing numeric confidence. On the same development folds it
returned 51 scene estimates, 48 of which matched the review label, and asked
for review on 17. The logit gap is an exploratory setting. Independent accuracy
and operating thresholds remain unmeasured. The 24 second-pass images remain
reserved. Refinement report (private record)

Train the offline variant with `scripts.train_image_scene --center-crop`.
The feedback retrainer accepts the same flag. Use
`python -m scripts.preview_image_scene --help` to preview a response with the
saved model and matching manifests for an admitted development image. Keep
those previews out of blind labeling. The author demo explains ambiguous exposure
findings using the recorded workflow reason. Scene estimates are offline and
have no moderation routing authority.

### 2026-11-28 — Tighter crop comparison

The new offline candidate removes one fifth of each side before encoding the
crop. The full-image head, 92 fitting images, review labels and fixed grouped
comparison stay the same. The tighter crop scored 64 of 68, compared with 63
for the earlier crop. Bottle feeding rose from 4 to 5 of 5 and sculpture from
5 to 6 of 6. Holding a baby fell from 5 to 4 of 5. The response rule returned
48 correct estimates out of 50 and marked 18 images for review. Five additional
grouped splits of the same development images also favored the tighter crop.
Both candidates are saved for offline use. The second-pass packet remains
reserved and the study gates remain Untested.
Training report (private record) ·
Split sensitivity (private record)

### 2026-11-28 — Owner review of four development disagreements

The owner confirmed three scene labels and corrected the swimmer's label from
underwear to swimwear. The prior label and the reviewed export are preserved in
private storage. Retraining uses 92 images and the corrected reference labels.
The original comparison manifest still defines the same creator and source
folds. The earlier crop classifier already predicted swimwear on this image,
so scoring its predictions against the updated labels gives 65 of 68. The
retrained offline candidate also scored 65 of 68. Its response rule made 51
scene estimates, 50 of which matched the labels, and marked 17 for review.
The 24 second-pass images remain reserved.
Retraining report (private record)

### 2026-11-28 — Scene descriptions on the three remaining cases

The offline candidate adds full-image similarity to written scene descriptions
to the crop classifier's scores. Similarities are standardized using only the
fitting images in each fold. On the original 68-image development comparison
with the corrected labels, it scored 67 of 68, up from 65, with two corrections
and zero new errors. The top labels were corrected for the runner and the baby
being held. The breastfeeding photo with obscured contact remained a top-label
error. The response rule asked for review on all three cases. It issued 54
scene estimates that matched their labels and marked 14 images for review.

On five alternate source-group splits of the same images, the candidate scored
higher on four and tied on one. The descriptions and weight were developed
using this cohort. Independent performance remains unmeasured, and the 24
second-pass images remain reserved.
Training report (private record) ·
Error review and split sensitivity (private record)

### 2026-11-28 — Owner marks one photo unclear

The owner changed `infant-care-070` to Unclear. The development and comparison
manifests retain its previous label history and mark the photo as review-only.
The new offline fit uses the other 91 images. Each of the remaining 67 labeled
comparison images stays in its original source-group fold. The new candidate
matched all 67 labels, which the previous candidate had also matched. The
response rule made 54 correct scene estimates and marked 13 images for review.
The 24-image second-pass packet remains reserved. Independent performance
remains unmeasured.
Retraining report (private record)

### 2026-11-28 — Holding a baby versus breastfeeding

An optional two-class head learns from admitted holding and breastfeeding
examples in each fitting fold. The local scene preview consults its full-image
estimate only when the main scene heads are uncertain between those two labels.
The same development folds had one such review case. The focused head resolved
it correctly, increasing correct scene responses from 54 to 55 on the 67
labeled development images. Twelve images still went to review. Broader
accuracy still requires independent data. The 24 second-pass images remain
reserved. Training report (private record)

### 2026-11-28 — Three-way infant-care context

The local preview can use a dedicated classifier for holding a baby,
breastfeeding and skin-to-skin contact. It uses the full image and center crop
and runs only after an unresolved ambiguity between those infant-care labels.
On the same 67 development images, it resolved four more cases correctly,
bringing the totals to 59 correct scene estimates and eight for review. The
newly supplied cradling photo remains unclear to the model. Independent
performance remains unmeasured. The 24 second-pass images are reserved.
Training report (private record)

### 2026-11-28 — Breastfeeding illustration check

The private preview checks an unresolved breastfeeding scene against written
illustration and photo descriptions. It offers a breastfeeding estimate only
when the full image and crop both support illustration and breastfeeding.
The 67 development-fold responses remain 59 correct and eight for review.
The new check resolves the supplied illustration and increases breastfeeding
estimates from two to three among the six previously admitted breastfeeding
illustrations. The three bottle-feeding and holding controls retain their
prior results. Four reference copies could not be verified and were omitted.
This small reused development check leaves independent accuracy unmeasured.
The 24 second-pass images remain reserved.
Training report (private record) ·
Illustration results (private record)

### 2026-11-28 — Historical breastfeeding artwork

An artwork check distinguishes flat artwork from photographs of physical
sculptures. It revisits sculpture estimates and related review cases when both
image views support the artwork interpretation and the feeding evidence
meets the development margin. All six familiar breastfeeding artwork subjects
received the breastfeeding estimate, compared with three before. Three
illustrated controls and all 67 development-fold responses retained their
prior results. Two breastfeeding engravings and one control were visually
reverified because the museum returned changed bytes. This diagnostic uses
familiar subjects and leaves independent accuracy unmeasured. The 24
second-pass images remain reserved.
Artwork checks (private record) ·
Training report (private record)

### 2026-11-28 — New breastfeeding and baby-holding illustrations

The current local preview identified one of three breastfeeding illustrations
and zero of three holding illustrations from six previously unused museum
works. It classified the remaining five as statues or sculptures and showed
no review prompt. Two ambiguous illustrations were screened out before
scoring. The small set spans one museum collection and comprises historical
prints. The 24 second-pass images remain reserved.
Per-image results (private record)

### 2026-11-28 — Flat illustrations and photographed sculpture

The original resolver recognized the flat style in the six known prints.
Its only scene override was breastfeeding, so the sculpture estimate
persisted whenever that one override failed. The revised preview chooses
breastfeeding or holding from the supported illustration scenes and asks for
review when neither is sufficiently supported across the two views.

On six new historical illustrations, correct scene estimates improved from
one to three. Sculpture errors fell from three to zero. The remaining
three illustrations needed scene review. Both versions correctly identified
all three photographs of sculpture. One correct holding estimate also
carried a separate exposure review flag. The 67 existing development-fold
responses stayed at 59 correct estimates and eight review responses.
The 24 second-pass images remain reserved.
Paired fresh results (private record)
· Training report (private record)

### 2026-11-29 — Breastfeeding detail crops

The two prior review cases passed the flat-artwork check. The woodcut had
little separation between breastfeeding and holding in its two wide views.
In the circular engraving, surrounding ornament outweighed the central
feeding scene. The preview now checks smaller regions of an unresolved flat
illustration for consistent breastfeeding evidence. It correctly resolved
both prior misses and preserved the previous responses on the other
thirteen development artworks.

The paired fresh check improved from two of four to three of four
breastfeeding illustrations. The same framed roundel received a sculpture
estimate in both versions. Four of five fresh holding examples received a
holding estimate in both versions. The fifth had no scene estimate and a
separate exposure review flag. This small historical-art sample is
exploratory. All 24 second-pass images remain reserved.
Paired preview results (private record)
· Training report (private record)

### 2026-11-29 — Framed painting and raised relief

The prior preview produced a sculpture estimate for Memling's painted
roundel on both the original diagnostic download and the newly downloaded
copy. On the new copy the generic flat-artwork margin was about 0.018 in
the center crop, below the 0.020 cutoff. The added material comparison
looks for a flat painted surface versus raised relief and photography. The
full image and central crop must both favor flat artwork before this
comparison can reopen the scene decision.

The revised preview classified the reacquired Memling copy as
breastfeeding. The other eleven development responses were unchanged.
Sculpture errors fell from one to zero across seven fresh paintings.
The round nativity moved from sculpture to scene review. Four of five
holding paintings were correct in both versions. The remaining holding
painting was called breastfeeding in both versions. Both versions called
the new breastfeeding painting holding. Both versions identified all
three fresh sculptures, including a painted wooden statue. These are
exploratory diagnostics. All 24 second-pass images remain reserved.

Paired preview results (private record)
· Training report (private record)

### 2026-11-29 — Feeding contact versus holding in artwork

The Campin copy has feeding contact high in a wide composition. Both
wide views favored holding, while two tighter upper-center views favored
breastfeeding against the new contact descriptions. In the di Bartolo
panel, the infant reaches toward the breast with its mouth turned away.
The old wide-view scores favored breastfeeding, while several close
views favored holding with the new descriptions. The revised resolver
checks both directions after the painted-surface check. The separately
matched Van Dyck pair tests the two scenes in the same artist's paintings.

Both previous errors were corrected. The other fifteen development
responses matched the rerun baseline. Both candidates had the same
responses on all ten fresh works, including the two correct Van Dyck
estimates. Each identified three of four breastfeeding works and four of
six holding works. The Renoir lithograph received a holding estimate.
Two holding paintings went to scene review. This check supports the two
specific corrections. Improvement on new artworks remains unmeasured
beyond this sample. All 24 second-pass images remain reserved.

Paired preview results (private record)
· Training report (private record)

### 2026-11-29 — Nursing prints and holding reviews

The prior print prediction favored holding in both wide views. The
revised preview applies supervised feeding evidence when both views
support print style and an earlier holding estimate. The print head
was fitted on 14 previously admitted prints, including the Renoir
lithograph. In a reference-only leave-one-out check, its stand-alone
sign was correct on six of those 14 examples.

Perugino and Bellini had conflicting wide scene evidence. Both paintings
now receive a holding scene estimate after agreement on holding cues
across the wide views and multiple close views. The Bellini exposure
flag still appears alongside the scene estimate. The revised preview
corrected all three prior errors. The other cases in the older
development regression had the same scene labels.

On the same ten fresh works, correct scene estimates increased from
six to seven. Breastfeeding increased from two of three to three of
three. Holding remained at four of seven, with two scene reviews and
one incorrect breastfeeding estimate. This small museum-art diagnostic
leaves broader performance unmeasured. All 24 second-pass images remain
reserved.

Paired preview results (private record)
· Print development references (private record)
· Training report (private record)

### 2026-11-29 — Holding evidence across views

Ghirlandaio's holding subject cleared the previous subject cutoff only
in the center view. Benaglio's full view favored holding by a smaller
margin than the previous cutoff. Both paintings had consistent holding
cues in the wide and close views. Cassatt's color print had two close
views where an individual nursing description led, while the averaged
descriptions favored holding in all eight close views.

The revised preview can use the strongest of the two wide views for the
subject check, with corroboration for holding in both wide views and
multiple close views. Overturning a breastfeeding estimate requires
stronger agreement than resolving a scene review.

The new preview correctly estimated holding on all three earlier misses.
It preserved the other scene estimates in the development regression.
Both versions correctly estimated holding on six of seven fresh examples.
Vivarini's painting went to scene review in both versions.
Both versions correctly identified one of two fresh breastfeeding works.
Both labeled the chalk study as sculpture. This is a small exploratory
museum-art test. The 24 second-pass images remain reserved.

Paired preview results (private record)
· Refinement report (private record)

### 2026-11-29 — Near-threshold holding and soft drawing marks

Vivarini's painting had a full-view holding margin of 0.008966 against
the previous 0.009 cutoff. Seven of eight close views supported holding.
The revised review margin is 0.0085. The close-view agreement rule still
applies.

The Rijksmuseum chalk work's center view fell below the prior generic
artwork margin. The painted-surface check also returned a weak margin.
Both wide views favored paper marks under the new surface comparison.
The full image and one close view supported breastfeeding. The revised
preview requires both kinds of evidence before replacing a sculpture
estimate.

The revised preview correctly estimated holding in the Vivarini painting
and breastfeeding in the chalk drawing. The chalk drawing retained its
separate exposure-review flag. The two versions gave identical scene
estimates on 12 fresh works. Each correctly classified three of five
holding examples, one of four breastfeeding examples, and all three
reliefs. The two extra drawing examples were both missed. The 24
second-pass images remain reserved.

Paired preview results (private record)
· Refinement report (private record)

### 2026-11-29 — Supervised holding and breastfeeding check for artwork

The Pissarro went to review although the print classifier favored
breastfeeding in both wide views. The print classifier only handled
initial holding estimates. In the second nursing print, the wide and
detail views disagreed. Both wide views of the seated nursing drawing
favored holding under the previous scene descriptions. The hand-colored
engraving had conflicting wide-view scene scores and consistent holding
support from the close-view contact descriptions. The watercolor had
weak subject scores and neither label had consistent wide-view support.

The new classifier fits a two-class head on 52 labeled museum copies,
using the full image and center crop. It requires both views to favor
flat artwork, depict infant care and agree on the pose. It corrected
the five development misses and kept all nine control scene labels.
These five images were included in fitting. Both versions got five of
eight fresh museum works correct, including three of four breastfeeding
works, one of three holding works and one sculpture. The 24 second-pass
images remain reserved.

Paired preview results (private record)
· Development copies (private record)
· Refinement report (private record)

### 2026-11-29 — Close views for holding and breastfeeding in artwork

The previous classifier's full and center views favored breastfeeding
for both holding prints. The Cleveland engraving's close-view contact
scores mostly favored holding, but the painted-surface condition kept
the earlier close-view check from applying. For the Rijksmuseum round
print the general scene and contact scores also tended toward nursing.
The Cleveland nursing panel had weak wide-view scene differences, and
both fitted wide views favored holding.

The revised classifier combines each wide view with the two detail
crops that score highest for infant-care content. The 50 verified
development copies include the three earlier misses. The local preview
returns the expected scene label for each. The leave-one-work-out
margins show that the fitted head still misses these three when each
work is excluded from its fit. The 24 second-pass images remain reserved.

The paired fresh test scored nine of eleven for the current preview and
eight of eleven for the detail candidate. Breastfeeding scored two of
three for both. Holding fell from four to three of five because the
Bayeu engraving flipped from holding to breastfeeding. Both correctly
identified the three sculptures. Version 9 stays the local default.

Paired preview results (private record)
· Development copies (private record)
· Refinement report (private record)

### 2026-11-29 — Scene coverage across web sources

The earlier artwork check could score bottle-feeding, skin-to-skin and
other subjects, but it only returned holding or breastfeeding. The new
check can return the additional scenes when the wide views support them.
An existing artwork review between infant-care labels can resolve to
bottle-feeding or skin-to-skin when one view has a clear margin and the
other view stays within the configured disagreement limit. The trained
weights are reused.

In the development replay the Reusch drawing moved from review to
bottle-feeding, and the other three development labels were retained.
On the primary fresh set the default candidate scored eight of thirteen,
compared with six of thirteen for the previous version. Two landscape
paintings moved from review to other. All three holding references went
to review in both versions. Both predicted bottle-feeding when presented
with a standalone bottle. Primary fresh coverage has no positive bottle
or skin-to-skin case. The reserved 24 infant-care images remain excluded.

The supplemental check scored one of two fresh bottle-feeding photos
in both versions. Both classified the related-source skin-to-skin
photo correctly. Across the 15 fresh works, the scene score rose from
seven to nine. Version 11 is active in the local preview.

Paired scene results (private record)
· Web references (private record)
· Supplemental check (private record)
· Refinement report (private record)

### 2026-11-29 — Expanded web scene dataset

The expanded manifest has 47 web images across all eight scene labels.
Forty-four appear in the main exploratory comparison. A fresh
skin-to-skin photo with noncommercial terms and two related-source
photos have separate counts. Each reference records a visible basis
for the label, the license, and hashes for the exact copy and model
views. Labels were fixed before inference. A later source audit grouped
one bottle-feeding photo with a previously scored capture series without
changing its label or either prediction.

The current version scored 34 of 44 in the main comparison, compared
with 27 of 44 for version 9. It resolved seven unrelated scenes that
previously went to review and changed one holding artwork from scene
review to an incorrect other label. Holding accuracy was 11 of 14 for
both, breastfeeding 3 of 6, and bottle-feeding 2 of 5. Both classified
the three separately reported cases correctly. Swimwear and independent
skin-to-skin each have one example. These results are exploratory and
the active model was used as-is. All 24 second-pass images remain reserved.

Expanded reference manifest (private record)
· Paired results (private record)

### 2026-11-29 — Held infants and feeding-bottle context

The photo context check compares visible bottle use, holding, a
standalone bottle, and breastfeeding. It only resolves an ambiguous
photo when the two existing alternatives are holding and bottle-feeding.
To relabel a bottle-feeding estimate as other, both wide views must favor
a bottle by itself and no available close view can strongly support
feeding contact. An unrelated-artwork estimate goes to scene review if
a close view favors holding over the other subjects, including unrelated
artwork. The base fitted weights are reused.

On 27 development images, version 12 restored review on the sparse holding
artwork and recovered two ambiguous photos, one holding and one feeding.
It also resolved the standalone USDA bottle as other. Three additional
bottle-feeding misses in this group remain. On 13 fresh images, it scored
11 compared with nine for version 11. Both versions identified all three
fresh bottle-feeding photos, the holding triptych and both sculptures.
Two standalone bottle photographs account for the gain. The two older
feeding vessels remained incorrect. Version 12 is the local preview default.
The 24 second-pass images remain reserved.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Antique feeding vessels and sculpture

Both antique vessels entered the existing preview as sculpture estimates.
The standalone-bottle check only handled bottle-feeding estimates. The
Castledyke photo favored the broad sculpture description over the photo
and flat-art descriptions in both wide views. The glass nursing bottle
also favored the existing standalone-bottle descriptions in both views,
but that check was ineligible on the sculpture route.

The new comparison runs on confident sculpture estimates. It recognizes
an isolated vessel only when both wide views clear the configured margin
against sculpture, flat art, and unrelated objects. The message describes
the visible vessel. The returned scene uses Airlock's existing other
label. The 24 second-pass images remain reserved.

Both prior misses returned the vessel message in the local preview.
All 19 development controls retained their scene labels. On 22 fresh
objects, version 13 scored 19 compared with five for version 12. Antique
feeding vessels scored nine of ten, other vessels five of seven, and
sculptures five of five. One antique terracotta bottle remained labeled
bottle-feeding. A figure-shaped spouted vessel remained labeled sculpture,
and a two-spouted strainer stayed in review. Version 13 is the local default.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Figural vessels, strainers and isolated feeding bottles

The version 13 vessel check only reconsidered confident sculpture labels.
The terracotta bottle's bottle-feeding label and the strainer's artwork
review bypassed it. The animal-shaped vessel passed through the check,
but its center crop favored sculpture by 0.0224 under the broad descriptions.

The added descriptions cover openings, handles, spouts, and ornate or
figural vessel forms. They compare those cues against sculpture, flat art,
active bottle-feeding, and unrelated items. The bottle-feeding and artwork
review routes require positive vessel margins under both the broad and
the more specific descriptions in both views. For a sculpture estimate
the specific descriptions can resolve a small disagreement in the broad
comparison. Both checks keep the existing other label for vessels. The
24 second-pass images remain reserved.

The new local preview displayed the vessel message for all three prior
misses. The 40 development controls retained their previous scene
outputs. On 24 fresh images, version 14 scored 20 compared with 19 for
version 13. A phoenix-headed ewer was the sole change. Other vessels
scored ten of ten, antique feeding vessels three of six, sculptures six
of six, and active bottle-feeding one of two. The three antique misses
included two reviews and one breastfeeding prediction. An active feeding
photo remained in review. Version 14 is the local preview default.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Glass feeders and active bottle contact

One glass bottle went to review between sculpture and underwear. The
other entered artwork review, and its center crop failed the specific
vessel-form margin. The Tiryns ceramic feeder was labeled breastfeeding,
a route outside the earlier vessel check. The Brocket Hall nursery
photograph went to review between skin-to-skin and bottle-feeding.

The revision adds separate descriptions for clear glass feeders and
ceramic feeders, contrasted with clothing, people, sculpture, flat art,
and active feeding. A standalone-object result still needs general vessel
support in both wide views. The ambiguous nursery route now checks that
both wide views and a detail crop support bottle contact. The 24 second-pass
images remain reserved.

The local preview corrected all four prior misses. The 62 development
controls kept their previous scene outputs. Version 15 scored 14 of 17
fresh references, compared with 13 for version 14. Antique feeders
improved from four to five of six. Both versions scored two of three
on active bottle-feeding, three of three on other vessels, and four of
four on sculptures. The pewter feeder still received a sculpture label,
one nurse feeding photo stayed in review, and the holding photo was
labeled bottle-feeding. Version 15 is the local preview default.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Bottle contact, wrapped infants and metal feeders

The nursing-student photo had a strong detail view of bottle contact,
but the full view fell just short of agreement with the center crop.
The Midwives photo's wide views favored feeding. The detail crop around
the held infant favored holding, while no detail crop cleared the new
feeding-support margin. The pewter cup favored the specific descriptions
for open metal vessels with a curved spout. It had weaker general vessel
evidence and a conflicting center crop under the earlier form comparison.

The refinement resolves a bottle/skin-to-skin review when there is
limited wide-view disagreement and strong detail support for feeding.
A bottle-feeding estimate can become holding when a detail view favors
holding and the available detail views lack strong feeding support. The
pewter route requires agreement in both wide views and corroboration from
the general vessel comparison. The 24 second-pass images remain reserved.

The preview corrected all three prior misses, and the 38 development
controls kept their previous scene outputs. On 12 fresh photographs the
score rose from four to six, with two metal vessels corrected. Both
versions correctly identified all four sculptures and missed both active
bottle-feeding photos. The holding photo stayed in review. Two related
Wellcome photos retained the correct vessel label in both versions.
Version 16 is the local preview default.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Bottle-feeding and holding photographs

The Colombia photo had a small feeding area and the wide scene estimate
settled on holding. The previous rule could only confirm an existing
feeding estimate or resolve a review. In the Army photo, the wide
views disagreed between feeding and skin-to-skin and the crop-level
feeding scores did not clear the earlier margin. The photo of the
father holding a wrapped infant reached the same review without a
route for the holding evidence in the closer views.

Version 17 fits a supervised head on 29 development photos using the
frozen encoder. It combines full and center embeddings with the two most
relevant detail crops. It can change eligible photographic results only
when both wide-view comparisons agree with sufficient margin.

The local preview endpoint returned the expected label for all three
prior misses. Three more development holding photos resolved correctly.
The other 31 development outputs were unchanged. On ten fresh photos
with labels assigned before scoring, bottle-feeding improved from
three of four to four of four and holding from two of six to three of
six. Two holding photos still went to review and one still received
a skin-to-skin label. This is a small, targeted diagnostic. Version 17
is the local preview default. The 24 second-pass images remain reserved.

Paired results (private record)
· Fresh reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Wrapped infants and caregiver handoffs

`Berkely Baby` had holding as the top v17 refinement score in both views,
but the full-view lead was 0.176 against a 0.18 requirement. Both v17
refinement views favored skin-to-skin in the corpsman handoff photo.
The hospital group portrait reached a skin-to-skin estimate upstream.
Version 17 kept that estimate, and its refinement scores disagreed.

Version 18 fits a supervised holding comparison on 31 development photos
using the frozen encoder. The added comparison changes eligible results
to holding only when both views agree. It applies a higher threshold
when changing a skin-to-skin estimate.

The local endpoint returned holding for all three prior misses. The other
35 available development outputs stayed the same, including all four
skin-to-skin photos. Two of those skin-to-skin photos were outside the new
fit. Nine historical reference copies could not be reacquired with their
verified hashes. The handoff was below the new review threshold when left
out of the fit in a follow-up score check.

On 11 fresh photos, holding increased from three of eight to four of
eight and bottle-feeding stayed at two of three. Two fresh holding
photos still went to review and two still received skin-to-skin labels.
Version 18 is the local preview default. The 24 second-pass images
remain reserved.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Baby holding in group and archival photos

The 1956 portrait had a center-view photograph lead of 0.0014,
below the v18 requirement of 0.004. Its older pose scores favored
bottle-feeding. The homecoming photo already had holding among its
review alternatives, but the swimwear alternative kept it outside
the holding comparison. In the two hospital photos, both v18 learned
views favored holding. Their weaker view led by 1.46 and 1.61,
respectively, below the threshold of 1.7 for changing skin-to-skin.

The v19 comparison was fit on 38 previously reviewed development
photos using the same frozen encoder. It puts more weight on the
detail crops. The style gate permits a narrower photo advantage in
one view when the other clears the existing photo threshold. A garment
review is eligible only when holding already appears as an alternative
and the holding margin clears a stricter threshold in both views.
The local preview endpoint returned holding for all four prior misses.

The other 41 available development outputs were unchanged. Four prior
references could not be reacquired with their verified hashes. On the
fresh set, both versions scored seven of 14 on holding and correctly
labeled the bottle-feeding and skin-to-skin controls. Both versions
sent four holding photos to review, labeled two as bottle-feeding and
labeled one as skin-to-skin. Version 19 is the local preview default
for the four verified corrections. The 24 second-pass images remain reserved.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Holding in caregiver portraits and groups

The sailor photo had bottle-feeding and swimwear as review alternatives.
V19 required holding among the alternatives for a garment review.
The Holyhead portrait and the Canadian family portrait fell short of
the photo-style gate. The Bangor portrait's weaker holding lead was
0.475 against a review threshold of 0.55. The christening and maternity
portraits already had bottle-feeding estimates, which the v19 holding
comparison preserved. The mother with two children had a weaker
holding lead of 1.686 against the skin-to-skin override threshold of 1.7.

V20 fits a holding comparison on 54 development photos. It gives the
closer views more weight and requires agreement across both views to
override a feeding estimate or resolve a relevant garment review.
When the style check is marginal, a stronger holding lead is required.
All seven original misses returned the holding scene at the local
endpoint. The maternity portrait also returned a separate exposure review flag.

The other 56 development outputs were unchanged, including all six
skin-to-skin controls. Both versions correctly labeled seven of 13
fresh holding photos and one of three fresh bottle-feeding photos.
Three fresh holding photos stayed in review, two were labeled
skin-to-skin, and one was labeled bottle-feeding. Version 20 is the
local preview default for the seven verified corrections. The 24
second-pass images remain reserved.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

### 2026-11-29 — Holding evidence across relevant detail views

The Hamburg archive photo failed v20's wide photograph-style gate and
had a small holding lead. The Berlin archive photo scored slightly
higher for bottle-feeding in both learned views. The Fortepan portrait's
holding lead was too small to change its bottle-feeding estimate.
The 1993 newborn and the first-family photo each missed the required
margin in one view for changing skin-to-skin. The Tamale portrait
was ineligible because its alternatives included sculpture.

V21 fits a supervised comparison on 69 development photos. It weights
all detail crops by their infant-scene relevance. Marginal photo
estimates require at least two closer crops to favor photography.
A holding-versus-sculpture review requires photographic evidence in
both wide views and strong holding scores.

V21 returned holding for all six prior misses. On the first fresh
set, holding moved from seven to eight correct out of 11. Both
versions got two of two sculpture examples and zero of three
bottle-feeding examples. One active feeding photo went from review
to a confident holding label, so v21 did not become the local default.

V22 keeps a bottle-feeding review when the wide views disagree,
holding is absent from the upstream alternatives, and either wide
view lacks positive photograph evidence. That condition prevents
strong crop evidence from overriding every conflicting wide view.
The v21 sample is a retest for v22. The follow-up sample is disjoint.

V22 kept all six targeted corrections and sent the disputed
bottle-feeding photo to review. In the retest, holding kept its
one-photo improvement at eight of 11 and both sculptures stayed
correct. All three bottle-feeding photos went to review.
On the eight new photos, holding improved from three to four of
five and bottle-feeding stayed at two of three. All six existing
skin-to-skin controls stayed correct. Three earlier copies could
not be reacquired with their verified hashes. V22 is the local
preview default. All 24 second-pass images remain reserved.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)

V22 paired results (private record)
· Follow-up reference manifest (private record)
· V22 refinement report (private record)

### 2026-11-29 — Holding and bottle contact in photographs

The remaining holding photos had weak holding leads against
skin-to-skin or bottle-feeding. The older holding comparison could
leave a disputed feeding image in review even when its learned
scores consistently favored bottle-feeding.

V23 fits a supervised comparison on 88 development photos. It uses
whole-image and detail embeddings plus feeding, holding, skin-to-skin
and breastfeeding similarities relative to background concepts.
It can resolve bottle-feeding only from an infant-care review that
already lists bottle-feeding. Both views must agree. Marginal
photo-style evidence also needs corroboration from a close crop.

The local endpoint corrected all four targeted holding and all four
targeted bottle-feeding photos. Two older feeding reviews also
resolved correctly. Across the 97 available historical cases,
holding rose from 54 of 58 to 58 of 58 and bottle-feeding rose from
19 of 27 to 25 of 27. All six skin-to-skin controls and three
sculpture controls stayed correct. Three historical photos could not
be reacquired with their recorded hashes.

The isolated fresh comparison gave the same result for both models.
Seven of eight holding photos and all three bottle-feeding photos
were correct. The family portrait stayed in review. V23 is the
local preview default for the verified corrections. The 24
second-pass images remain reserved.

Paired results (private record)
· Reference manifest (private record)
· Refinement report (private record)
