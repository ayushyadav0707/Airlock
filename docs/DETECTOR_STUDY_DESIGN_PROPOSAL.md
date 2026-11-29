# Detector study-design proposal

Version 2, prepared 2026-11-24, Asia/Calcutta after Claude's advisory response.
**Proposal only; owner answers
pending.** The owner authorized preparation and recommendations, not acceptance
of risk limits, data acquisition, labeling, a freeze or automatic enablement.

Recommendation: consider a small **Stage A real-image process and custody rehearsal**
first. Treat **Stage B automatic-approval validation** as a conditional later
project, with the concrete planning recommendations below. Do not buy data or
assume a second labeler. Existing policy v0.2 acceptance, solo/free-only resources,
approval-plus-HOLD candidate and disabled automatic rejection remain recorded.

Real detector routing remains **HOLD**, both thresholds null. All ML gates remain
**Untested: No suitable confirmatory evaluation was run.**

Every new numeric choice below is a **proposed design default**, not an observed
result, accepted risk level, powered sample size or validated model threshold.
Numbers and conditional arithmetic are recorded in
the revision-2 record (private record),
which retains the original proposed defaults and references the unchanged v1 record.
Its stdlib reproduction code (private record)
does not access images, models, labels, live databases or gate settings.

## 1. Stage A: optional real-image process and custody rehearsal

Purpose: establish actual source admission, score-free solo annotation, custody,
normalization and enforceable pre-scoring separation on a small real-image
inventory. This is primarily an engineering/process exercise; the owner may
decide that its calendar and review effort is not worthwhile. Limited post-seal
score observations are optional secondary output. Their distribution is unknown;
do not predict near-zero scores or useful variation before measuring. This cannot establish
violation recall, safe automatic approval, calibration, population workload or
general accuracy. A high NSFW score is not itself a policy violation.

| Choice | Recommendation |
|---|---|
| Cohort | Up to 30 individually admitted, nonsexual no-person artwork/object images; optional batches of up to 5. These are workload ceilings, not statistical sample-size targets. |
| Ordered mutually exclusive curation groups | Landscape/nature artwork; then flowers/still-life artwork; then decorative-object catalog images. Cap each at 10; use this order for overlaps and record score-free assignment reasons. |
| Exclusions | People/body depictions, statues/body motifs, sexual material, age-ambiguous subjects, screenshots, collages, medical/childbirth/breastfeeding imagery, videos, overlays and generated/cropped variants in this first diagnostic. This is a narrow intake boundary, not a change to which content policy v0.2 allows. |
| Source | Start metadata research with item-specific Met Open Access candidates already listed in the admission packet. One source is acceptable for this limited diagnostic; no held-source/general-upload claim. No entire collection is admitted. |
| Selection | Freeze actual enrolled IDs/bytes/groups and score-free selection procedure before annotation. Prefer fresh items whose scores the owner has not seen. Never select items by their detector scores. |
| Dependence | Keep shared creator/origin, duplicates and variants in connected groups; report achieved groups. Unknown creator/origin does not manufacture a new independent group. No statistical independence is inferred from a different filename. |
| Splits | Development only. No locked/calibration sample, random percentage split, threshold search, model training or calibration fit. |
| Future confirmation | All Stage A items and their connected origin/creator/duplicate groups remain development history and are ineligible for any later locked confirmation. The exclusion is prospective, not selective removal after errors. |
| Group summaries | Report actual counts and distributions. Optional standardized descriptors use fixed reference group weights of one third each; these are not actual upload shares or a claim about class-conditional approval coverage. If a group/required denominator is absent, report unavailable; do not renormalize onto easy groups. |
| Evidence minimum | No inferential minimum or accuracy pass gate. Partial inventory is reported as partial; do not pad the cohort with variants to reach a target. Record every group's achieved resolved labels, unknowns and connected groups. |
| Unresolved handling | Effective valid label null includes unresolved/skip/incomplete viewing and invalidated labels. Keep all enrolled items. For fixed actual N>0 and k null valid labels, pause iff **10*k>N**, equivalently at **k>=floor(N/10)+1**. For N=30 this starts at 4, for N=10 at 2, and for N=5 at 1. N=0 refuses scoring. A process-only incomplete report is permitted. This is a process rule, not evidence of safe automation. |
| Exposure | Any unrepaired pre-final-seal score exposure pauses the scoring join. Preserve incidents, original responses/seals and null validity; a solo exposed owner cannot claim unexposed remediation. Log content ambiguity separately from exposure, including overlap. |
| Output | Inventory/provenance, admission and validity counts, descriptive sealed-label/group score summaries, processing failures and limitations. Runtime HOLD is fixed by design; do not advertise its HOLD/flag rate as detector discrimination or calculate policy false-positive/miss rates from an invented score cutoff. |
| Stop conditions | Missing rights/safety/identity, changed enrolled media/instructions, unsafe or unknown intake, invalid custody/seals, unresolved exposure or a processing failure requiring investigation pauses the affected study operation. Retain inventory and incident history; do not erase hard items or replace them to improve the report. |

Any attempted pre-seal detector execution is a process violation and must be
refused by the future runner. If one occurs outside it, pause and investigate;
do not invent evidence that the owner viewed scores. Actual pre-seal score access
has the guide's exposure/label-validity consequences; unknown access history
blocks eligibility pending investigation. Same-person memory and access limits
are recorded even when application controls pass.

Required fixture proof before real use: a named **pre-scoring seal check** must
refuse missing, partial, mismatched, superseded or invalid final blind seals and
exposure-invalid inventories **before loading the model, reading media for
scoring, or joining scores**. The test must demonstrate no such calls occurred.
This control is already specified by the guide/custody contract, but the real-
study runner and proof remain unimplemented; a written rule is not enforcement.

The source recommendation is based on the official
[Met image policy](https://www.metmuseum.org/policies/image-resources) and
[API documentation](https://metmuseum.github.io/), rechecked as text on the
preparation date. OA designation is item-specific; a title, metadata flag or URL
does not prove safety or complete admission. Current API documentation describes
paginated v1.1 search; no successful new API retrieval or media access is claimed.

### Explicit proposed amendment; not an existing exemption

The current [validation plan](LOCAL_DETECTOR_VALIDATION_PLAN.md) requires
population, weights, risk/usefulness, unresolved and evidence choices before
labeling. It does not presently exempt this starter cohort. **Until the owner
accepts this prospective Stage A narrowing and it is reconciled in the canonical
instructions before any annotation, those existing blockers remain.**

The proposed narrowing replaces only Stage A's operating-validation requirements:

| Requirement | Proposed Stage A treatment |
|---|---|
| Target population/prevalence | Exact finite enrolled development inventory only; no estimate of future traffic or prevalence. No reweighting to a public-upload population. |
| True-class/source weights | Recorded curation groups and optional fixed-reference descriptors only. No VIOLATION mix, transport or population-share claim. |
| Numerical operating risk/usefulness limits | Not assessed; no threshold, automation decision or pass gate. Stage B limits do not need accepting to perform this explicitly narrowed descriptive stage. |
| Required class/stratum evidence | Actual achieved evidence reported; no missing-class pass or confidence claim. No positive-class evidence is supplied by benign candidates. |
| Unresolved/exposure rules | Stage A's fixed-denominator process pause above, retained unknowns and strict score-separation controls. No weakening of the guide's validity or retention rules. |
| Admission, committed instructions, personal comprehension, freeze, blind passes, custody and safety | **Still required.** Existing fixture practice does not authorize real-image study import. |

This amendment is forward-looking. It does not relabel prior uploads/practice as
study data or convert prior scores into blind evidence. Stage A results cannot
select which later confirmation items are kept or establish a deployment gate.
Its media, labels and scores count toward neither scientific Gate 0 data
sufficiency nor Stage B confirmation. Reusable controls tested on disjoint
fixtures can support engineering preparation; they do not establish a scientific
gate pass. The rehearsal is not evidence for the difficult policy rules or
exceptions excluded by its intake. Source feasibility for Stage B should be
examined in parallel, before committing to the rehearsal's calendar cost.

## 2. Storage and solo annotation recommendation

Propose new locations outside **both** existing Git checkouts:

- Study material: `E:\AirlockStudyData\<study-id>`.
- Same-volume recovery copies: `E:\AirlockStudyBackups\<study-id>`.

Choose a private study location outside any Git working tree. No new
study folders have been created. The proposed locations require future permitted
write access and an actual Windows permissions/sharing/sync check before media.
Paths alone do not establish private custody. The directory name is not a
resilience guarantee. Same-drive recovery copies do not protect
against drive failure or provide independent custody; an already-owned separate
device can be used if available, without requiring a purchase.

Recommend retaining Stage A media, normalized copies, previews and their backups
for **90 days after the final rehearsal/closure report**, then applying a logged
owner-approved deletion process to all copies. If abandoned, issue a closure
report so the retention clock starts. Add a proposed **30-day maximum idle
period**, measured from the last recorded study activity. Closure becomes due at
that point; calculate the retention deadline from that due date, not a much later
app restart or administrative report. A late check cannot silently extend
retention. This idle period is a new recommendation pending owner choice. The
required accounting/check procedure is not implemented, and an offline app
cannot guarantee timely cleanup; record missed deadlines rather than pretend
deletion happened. Keep only approved nonsensitive provenance,
hashes, validity/seal records, aggregate results and reproducibility metadata for
the project lifetime unless the owner requests deletion or applicable withdrawal
conditions require it. Do not retain personal free text unnecessarily.
Original-media rescoring is unavailable after deletion; hashes do not recreate
images. This proposal performs no deletion and enables no cleanup job.

Maintain an owned-copy inventory covering originals, normalized copies,
previews, recovery copies, exports, and any deliberately used isolated browser
profile/cache, download and thumbnail locations. Prefer a controlled no-store
preview route with no normal-profile downloads. Record where copies can still
escape and apply an explicit bounded cleanup procedure, including owned recycle-
bin entries where safely identifiable. Do not wipe the user's general browser,
caches, recycle bin or unrelated files, or promise complete discovery/secure
physical erasure on SSDs. Cloud/OS backup and antivirus submission behavior need
actual checking and owner facts; a local file deletion does not prove those
copies are gone. Unknown copy locations block a claim of complete cleanup.

Planned labeler/adjudicator remains `owner-solo`. Follow the guide: separately
randomized score-free passes, at least **14 complete days from pass-1 seal to
pass-2 start**, previous responses/notes hidden, then blind adjudication and final
seal before any scoring join. Curator memory and OS-owner access remain limits;
two solo passes are within-person repeat labeling, not independent-person
agreement or a validated assessment. Do not reuse the score-visible reviewer UI
for ground truth, change the clock, bypass the gap or alter the saved practice DB.

## 3. Stage B: recommended planning targets, not current authorization

This is a later **single-detector approval-plus-HOLD** operating candidate using
the current pinned local model/processor. It is separate from G-PRIMARY, which
tests a stack against a comparator. No fine-tuning, stack, paid/hosted service or
real REJECT branch is proposed. Missing/unsupported/invalid evidence stays HOLD.
Raw scores are uncalibrated; no 0.10/0.90 or other guessed cutoff is adopted.

| Selection | Recommended planning choice and limit |
|---|---|
| Missed violations | Upper confidence bound for P(APPROVE given VIOLATION) at most **1%**. |
| Useful allowed-image approval | Lower confidence bound for P(APPROVE given ALLOW) at least **50%** at the declared reference mix. A safety pass with no useful automation cannot enable approval. |
| Harm among approvals | Upper bound for P(VIOLATION given APPROVE) at most **0.1%**, over all compatible declared scenarios/uncertainty. This is a proposed owner risk choice, not an established acceptable harm rate. |
| Review capacity | Remains unknown. Use the explicit useful-coverage requirement for planning, rather than inventing a production review cap. No adopted 10% workload budget. |
| Prevalence basis | Plan basis 1: external true-prevalence **hypothetical** scenarios at 0.1%, 1% and 5%, covering that range when the declared constraints permit. Do not add unresolved share to an external true rate or infer prevalence from enriched sampling. |
| Weight meaning | Fixed reference/design q weights for standardized reporting, not unknown true-population p shares. Exact source versions, positive strata and qV values await source feasibility; define qA/qV before the relevant enrollment. Stage A's equal curation weights do not automatically transfer. |
| Intended use | Only a separately declared admissible source/domain with supported matching within-class mix and prevalence assumptions. Scenario calculations alone cannot authorize deployment. Unsupported or arbitrary personal/public uploads remain HOLD. |
| Unresolved evidence | Propose a maximum **1%** of the original fixed enrolled inventory overall and within each fixed positive-weight intake stratum. Keep skips/disputes. Define observable membership before labeling; uncertain class/membership uses compatible assignments, never model-predicted membership. Exceeding the cap blocks adoption and triggers design review. The cap itself does not prove the miss bound. |
| Invalid confirmation labels | No unrepaired score-exposure/custody-invalid labels permitted for successful confirmation. Retain affected inventory and incidents; no silent exclusion. A compromised confirmation needs the existing fresh-sample safeguards. |
| Feasibility minimums, expected to need larger final counts | Start feasibility planning with at least **100 resolved items and 30 connected dependence clusters per required positive-weight class/stratum**. These are proposed screening safeguards only, not final achieved-count requirements or proof of adequate rare-event evidence. Final class/stratum/group counts must be justified and fixed from permitted development design before that stage's labeling. |
| Uncertainty and power | Preserve two-sided **95%** reporting; plan for **90% joint probability that all required criteria pass** under the declared development scenarios. Do not infer joint coverage/power by multiplying marginal quantities. Valid rare-event/cluster-aware joint inference and coverage/power checks remain blocking technical work. |
| Sensitivity | Preserve all-unresolved-VIOLATION/all-unresolved-ALLOW analyses and result-flip rule, plus whole-metric worst-case bounds over the existing compatible-assignment set Omega. Point identification bounds are not confidence limits. |
| Splits/sample size | Whole connected origin/creator/duplicate groups stay together. Separate development/calibration/threshold-validation/locked roles. No guessed split percentages or fixed total n; select the actual design through development-only planning and freeze before confirmation. No resizing after locked errors. |

The exact class/source mix, achieved evidence counts, inference method,
calibration approach and final sample sizes cannot honestly be finalized without
admissible positive/negative sources and a feasible development design. These are
technical/data blockers for us to resolve, not statistics the owner must invent.
No Stage B labeling is authorized while they remain unresolved. Any preliminary
positive-data development study also needs its own approved admission/design;
Stage A's benign scope does not authorize it.

### Arithmetic check on the proposed limits

For conditional point rates, let M be the miss rate, a allowed-image approval
coverage and pi true prevalence. Then
`C = pi*M / (pi*M + (1-pi)*a)`. At M=1% and a=50%:

| Assumed prevalence | Violations among approvals | Missed violations per million total inputs |
|---|---:|---:|
| 0.1% | about 0.002002% | 10 |
| 1% | about 0.020198% | 100 |
| 5% | about 0.105152% | 500 |

At the last scenario the proposed 0.1% approval-harm cap is tighter: at a=50%, M
must be at most about **0.950951%**. The requirements are jointly feasible when
actual rates are better; a miss-cap pass alone does not guarantee the harm cap.
These are conditional algebraic checks, not measured probabilities, confidence
bounds or population estimates. Actual gating must propagate joint uncertainty
and compatible unresolved/weight/prevalence assignments under the validation plan.

For scale only, a two-sided 95% exact binomial upper endpoint with independent
trials and zero errors needs denominators of **368** for a 1% bound and **3,688**
for a 0.1% bound. The latter denominator is approved items if directly bounding
approval contamination, not automatically total images. These are different
conditional denominators, not a shopping list or powered design. For n=30 the
same zero-error upper endpoint is about **11.57%**; Stage A does not even supply
a valid VIOLATION sample to make such a calculation meaningful for misses.
The [NIST exact-binomial discussion](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)
supports only this IID illustration. It does not validate a clustered analysis.
Do not use effective n as an exact-binomial sample count or let a degenerate
zero-event percentile bootstrap pass the gate. Final planning must simulate the
whole discrete acceptance procedure; there is no universal rounded minimum n.

These separate denominator illustrations are **not a universal combined
requirement of 368 violations plus 3,688 approved images**. The latter applies
to directly bounding contamination from an IID approved-item sample. A justified
class-conditional construction can bound contamination through miss/coverage and
declared prevalence instead. The review arithmetic (private record)
gives a hypothetical fixed-policy IID counterexample with 500 violation trials
and 100 allowed trials, zero misses/all allowed approved, tighter component
intervals and a valid tail allocation; it does not adopt an actual study method
or sample size. At n=100, the zero-error two-sided-95% upper endpoint is about
3.621669%, confirming that the feasibility minimum alone cannot certify a 1%
miss limit. Actual clustered/mixed-source feasibility and joint power remain
unknown; no universal allowed-image total or solo infeasibility verdict follows
from multiplying the two separate illustrations.

## 4. Order of work and division of responsibility

1. Owner answers the short [decision form](STUDY_OWNER_DECISIONS.md). Accepting
   Stage A is separate from accepting Stage B risk limits or enabling inference.
2. Reconcile an accepted Stage A amendment in the canonical plan/guide. Implement
   and test real-study admission/import, blinded custody, backup/restore and the
   later descriptive scoring runner using disjoint harmless fixtures first.
   Existing `label-demo` remains fixture-only; do not turn its saved DB into a
   study DB or assume it already provides these study controls.
3. Finalize applicable design and instructions, demonstrate the controls, then
   commit the final canonical policy/guide. Owner personally completes all nine
   understanding responses, rule/guide references, correction/help/exposure
   history and actual completion time against the real commit/blob/hash
   identities. Confirm the solo process and record policy/guide freeze only
   after these match. Willingness now is not that later attestation.
4. Complete source/item/use rights, safety, access, retention and custody records
   through the canonical dataset register. Define and authorize the exact bounded
   safe preview/review route **before any media access**, then perform actual
   item review before original acquisition/enrollment. Ordinary titles/OA flags
   cannot approve images, and suspected prohibited material must not be inspected
   to resolve uncertainty. Current source leads remain metadata only.
5. Freeze actual Stage A enrollment, perform and seal both blind passes with
   the required gap, adjudicate blindly, and seal final validity/labels. Keep
   unresolved/skipped/exposed inventory and every seal/incident. Only then join
   local model scores in a separate evaluation location and produce the limited
   descriptive report, subject to stop conditions.
6. Run metadata-only source-feasibility work for Stage B in parallel with
   preparation; do not wait for the rehearsal to finish. Present the actual population/design,
   source/positive access and cost/work requirements, numerical risk choices,
   inference/calibration/sample-size design and source/domain enforcement for
   separate owner approval before relevant labeling. Implement the full
   enforcing validator, complete Gate 0, freeze/tag artifacts and use untouched
   confirmation before any separately authorized enablement.

The bounded source-feasibility check (private record)
identifies unapproved request-based research leads. It establishes no suitable
approved positive source here; it does not prove no free source exists. No media
or dataset access was obtained and no provider was contacted.

### Proposed amendment text for later canonical reconciliation

**Draft SA-PROCESS-2; not effective or accepted.** Subject to actual owner
acceptance, verified admission and committed/confirmed instructions, Stage A is
a real-image process/custody rehearsal using the finite benign development
inventory and rules above. It has no operating-validation pass gate and does not
waive safety, source admission, blind validity, actual timing, instruction freeze
or custody requirements. All Stage A items and their connected provenance groups
are development-only and permanently excluded from later locked confirmation.
For fixed N>0, k effective-null valid labels pauses scoring iff 10*k>N; N=0
refuses. Final blind seals and eligibility must be verified before any study
model/media scoring or score join. No Stage A media/labels/scores establish
scientific Gate 0 sufficiency or Stage B confirmation. Tested fixture controls
may support technical preparation only. Any change to this scope must be
prospective and recorded before affected enrollment or labeling.

This versioned text is prepared for later reconciliation into the canonical
plan/guide. Those files are deliberately unchanged while owner acceptance is
pending; Claude's PROPOSED reply is advice, not the owner's answer.

We can handle metadata research, proposed admissions, design/arithmetic, manifest
and leakage checks, tooling, fixture tests and reports. Owner participation is
needed for actual known access/provenance facts, storage/sharing decisions,
personal comprehension/process attestations, item admission where human review is
required and genuine blind labeling. AI-generated answers or two AI opinions do
not supply those facts or independent human labels.

No dataset, owner answer, label, study folder, operating cutoff, freeze, Git tag,
new ZIP or validation result is supplied by this proposal. The earlier completed
local Level 3 framework remains usable under its existing documented limits.

## 5. Evidence and checks

- Revision-2 preparation/arithmetic record (private record).
- Revision-2 reproduction code (private record), which reads the unchanged v1 numeric record.
- Revision-2 checks and exact identities (private record).
- Claude feedback disposition (private record).
- Original v1 checks (private record) remain a historical snapshot; their proposal-document hashes are not claims about this revision.
- [Existing validation plan](LOCAL_DETECTOR_VALIDATION_PLAN.md), [canonical guide](LABELING_GUIDE.md),
  [personal exercise](SOLO_POLICY_CHECK.md), [admission packet](PHASE3_ADMISSION_PACKET.md)
  and [custody contract](PHASE3_CUSTODY_AND_DIAGNOSTICS_SPEC.md).

