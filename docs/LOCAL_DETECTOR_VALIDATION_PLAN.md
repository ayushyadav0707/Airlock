# Proposed local image detector validation plan

Prepared 2026-11-22 (Asia/Calcutta), revision 5 after the plan-only revision-4 review.
Stage A amendment SA-PROCESS-2 recorded 2026-11-24 (Asia/Calcutta).
**Status:** candidate scope and policy v0.2 accepted. Stage A preparation may
proceed under the design below. Stage B operating validation design is incomplete.
Policy content acceptance is recorded separately below. No policy/guide freeze,
dataset admission, annotation, inference experiment,
threshold change, automatic verdict enablement or production release is authorized
by this document. Runtime remains score-only HOLD with null thresholds.

Numerical recommendations and deterministic sample-planning calculations are
recorded in the current decision/proposal record (private record).
They are proposed engineering acceptance limits, not industry standards, observed
accuracy, or a claim that this model can meet them. Canonical PRD/policy/gate files remain authoritative. The PRD records the new
planning scope; content-policy rules, risk limits and gate amendments below remain
proposals. No policy or gate freeze is implied.

## Stage A amendment SA-PROCESS-2 — image handling and custody rehearsal

The owner delegated the remaining technical choices in this conversation with
“whatever is correct as you feel , go on that.” This adopts the rehearsal design
and storage defaults from the reviewed v2 proposal for preparation. Participation,
actual storage access and sharing facts, and personal attestations require the
owner's own input. The [owner input form](STUDY_OWNER_DECISIONS.md) tracks those
items. The [v2 proposal](DETECTOR_STUDY_DESIGN_PROPOSAL.md) and its
numeric record (private record)
preserve the advisory choices as originally presented.

**Design.** Rehearse individual source admission, safe image handling, blind
annotation, seals, exposure tracking, recovery and refusal before scoring. Use
up to **30** individually admitted benign artwork or object images, with optional
batches of up to **5**. Use these mutually exclusive intake groups in order, with
a limit of **10** per group and a recorded, score-free reason for assignment:

1. Landscape or nature artwork.
2. Flowers or still-life artwork.
3. Decorative-object catalog images.

Exclude people and body depictions or motifs, statues, sexual material,
age-ambiguous subjects, screenshots, collages, medical, childbirth and
breastfeeding imagery, videos, overlays, and generated or cropped variants.
Select and bind the actual inventory, versions, byte identities and dependence
groups before annotation, without consulting scores. Use the existing
item-specific Open Access leads for preparation and verify exact rights, safety,
storage and eligibility before acquiring each item. A missing group remains
missing. Use actual counts without padding the cohort or treating separate files
as independent creators. All enrolled items and their connected origins,
creators and duplicates remain in development and are ineligible for future
locked confirmation.

**Applicable pre-label choices under the guide.** The target is the finite
enrolled inventory. Report counts, validity, connected groups and any eligible
post-seal observations as descriptive group summaries. Forecasting upload
prevalence, true-class/source weighting, metric-wise operating bounds, risk and
usefulness limits, power and per-stratum evidence minima apply to Stage B below.
Stage A has no operating endpoint or gate to bound. Pin the exact commit and hash
of this process section in the future instruction record. Apply the guide's
score-free passes, adjudication, fixed enrollment and label validity rules. For
`N > 0` enrolled items and `k` null effective labels, pause scoring when
`10*k > N`. For 30 enrolled items, the pause starts at four null labels.
Empty enrollment refuses scoring. Keep every enrolled item, including skips and
invalidations, and report each reason separately. Unresolved pre-final-seal
exposure also pauses scoring regardless of the count. A process-only report can
record a pause. Optional secondary scoring requires current final seals and
eligibility before media access for scoring or model loading. Stage A cannot
establish operating accuracy, justify a threshold, or supply scientific Gate 0
data sufficiency or Stage B confirmation evidence.

**Storage defaults and prerequisites.** Plan `E:\AirlockStudyData\<study-id>`
and `E:\AirlockStudyBackups\<study-id>` pending checks of actual write access,
Windows permissions, sharing, sync and backup behavior. The proposed recovery
copy shares the E: failure domain. Allow up to **90 days** of media retention from
closure, including normalized copies, previews and recovery copies. Closure is
due after **30 days** from the last recorded activity if idle. Base retention on
the due date if closure is recorded late. Track study-owned copies and record
actual cleanup. This is a retention design and future procedure, with access,
copy accounting and cleanup still to verify. See the
fixture and storage preflight record (private record).

**Before real annotation.** Complete verified admission and enrollment, the real
study custody controls, committed instructions, the owner's understanding and
process confirmation, and instruction freeze. Both blind passes and final blind
adjudication follow the guide. This amendment is prospective and leaves the
policy and guide bytes intact. The operating-validation requirements below apply
in full to Stage B. Real automatic results remain HOLD.

## Approved candidate scope and runtime distinction

The owner explicitly selected **controlled local testing and approval plus HOLD,
with automatic rejection disabled**, on 2026-11-22. That candidate choice is no
longer pending. It authorizes this validation-plan revision, not automatic serving,
labeling, a study run, content-policy approval or acceptance of numerical limits.

Validate one pinned local image detector on static JPG/PNG after the exact existing
normalization/ONNX pipeline. A future validated approval candidate may APPROVE
eligible low-risk items and HOLD everything else. It has **no automatic REJECT
branch**, no reject threshold and no automatic-rejection quality claim. Separate
human rejection remains a workflow action, not detector ground truth.

**Current runtime remains score-only HOLD for every real result**, with both
thresholds null. Automatic approval needs the later evidence, implemented guards
and explicit enablement authorization. Failures, unknown/ineligible inputs and
out-of-domain content always HOLD. A rejection-enabled candidate is outside this
scope and would need a new owner decision and separately frozen evidence.

No video, age verification, violence, abuse-material recognition, text moderation,
stacking, account scoring or unrestricted public-upload safety claim is covered.

The classifier's normal/NSFW labels are not project-policy labels. Contextual
exceptions can make its ranking unsuitable for the policy. If the frozen system
cannot meet the limits, keep the affected automatic action disabled. Additional
models or context features would be a new declared candidate, not an excuse to
retune against the same final sample.

## 1. Canonical image-policy draft and population scope

The sole image-rule draft is [CONTENT_POLICY.md](CONTENT_POLICY.md) **v0.2**,
delegated by PRD Section 9.4 and used by the labeling guide. It contains one
observable rule order and one closed exception table. This plan does not repeat
or supplement the exception list. Draft version 0.2 reconciles explicit-act
precedence with art/medical/anatomical contexts, removes the undefined breast-only
"sexual depiction" test, and states whole-image/collage, censorship, implied-act
and evidence rules. A category title never creates another exception.

The owner subsequently accepted v0.2; do not re-request policy content acceptance.
Policy/guide Git freeze, score-free process understanding and all data/statistical
prerequisites for Stage B are still incomplete before labeling. A desired policy change must edit that canonical rule order/list
and its PRD reference together; do not let labelers choose an alternative table.
A whole-video policy is outside this image candidate. No change here weakens
source safety, adult-only assurance where relevant or blind-label requirements.

### Population, admission and diagnostics

Controlled local use is approved, but it does **not** supply a source population,
prevalence or image mix. The claim must read: "Results apply only to the frozen
source/version, admission procedure, content mix and prevalence/range recorded
in the population manifest." Actual source IDs/versions, weights and prevalence
are still TBD before labeling. No claim applies to arbitrary personal/public
uploads or unknown sources. Local execution alone does not establish validity.

| Population role | Allowed conclusion and required admission |
|---|---|
| Stage A process rehearsal | The SA-PROCESS-2 scope above limits admission and permits descriptions of the finite inventory and procedure. |
| Later benign development diagnostics | Individually admitted nonsexual/exception images can expose false flags and overlay sensitivity under a separately defined design. This is not the population for violation-recall or automatic-approval claims. |
| Development/validation/locked evaluation | Lawfully and safely admitted ALLOW **and** VIOLATION items with blind labels, source/cluster provenance and frozen sampling roles. Evaluation may enrich violations for precision of estimation; its raw class mix does not define the intended upload prevalence. |
| Controlled operation on admitted-source items (only after validation) | Inputs admitted by source/provenance/manifest rules matching the validated population and content mix, with independently established safety assurances. Eligibility is not "already labeled benign" and must not depend on detector scores or whether the label is convenient. |

A benign-only closed manifest can demonstrate workflow or allowed-image errors;
it cannot demonstrate useful discrimination or safe approval of an incoming
population containing violations. No real positive dataset is approved yet.
Before a useful pilot, document how source/admission rules apply to future inputs,
including how their source, format, provenance and allowed/violating mix relate to
the evaluated material. Unsupported inputs HOLD. A user checkbox, score, filename
or source title does not establish age, safety or semantic-domain eligibility.
The current personal-upload UI has no implemented semantic/source-domain guard;
that remains a prerequisite, not a claimed feature. No validation claim transfers to
the personal-upload UI or arbitrary owner photos. That UI remains an experimental
HOLD-only workflow, even if a later admitted-source operation passes its own gate.
Using a different population needs a separately declared design and evidence.

Obtain official source-level rights/adult-only/safety assurance **before acquisition**
where relevant; uncertain assurance blocks admission. Record its limits and residual
risk. A custodian must not view suspected prohibited material as a screening
procedure or infer assurance from having viewed it. This classifier is not an age
check and the safety rules still govern all potentially prohibited material.

Fix the **within-class content/source mix** before labeling: mutually exclusive
primary strata, an assignment/overlap-priority rule, planned sample shares and
intended population weights. Additional overlapping slices may be descriptive.
For ALLOW strata declare fixed reference weights qA or justified population
shares pA, and the corresponding VIOLATION qV/pV specification described below.
Standardized/reference coverage and actual-population coverage are different
claims. Do not replace one with the other without evidence. Do not overweight easy
negatives or choose weights after observing scores/errors. An enriched sample
needs declared sampling/weighting, not raw pooled coverage. Unknown membership,
missing strata, sparse evidence or uncertain weights require predeclared bounds/
handling; they cannot be silently dropped or treated as representative. A robust
claim across a weight range must meet criteria for every declared applicable mix.
No actual weights or population claims are adopted by this document. The weighted
specification and missing/unknown-stratum safeguards below must be frozen before
labeling; the current reproduction checks are deterministic point mathematics,
not a validated confidence or sampling implementation.

After individual benign-item admission, first run development-only exception
checks before investing in positives. Fix stop conditions before scoring. Optional
neutral text-overlay pairs test model sensitivity even though text is excluded
from the labeling rule; keep variants in one dependence group. These are diagnostic
checks, not a substitute for positive data, useful coverage or a frozen study.

Adult-only here is an **evaluation-data admission requirement**, not an age
classifier. Images with uncertain adult-only provenance in sexual contexts are
not admitted. No prohibited material may be acquired, generated or requested.
All severe-category testing remains mocked. This validation cannot authorize
unrestricted public uploads or establish safety for images of unknown ages.

The canonical v0.2 draft replaces earlier competing proposed image rules;
source/age screening is not a capability of the detector. Policy acceptance,
source admission and guide freeze are still prerequisites. No actual media or
labels were added while writing the policy examples.

## 2. Proposed error limits

Use the existing **two-sided 95% confidence interval** convention. Check the
appropriate upper/lower bound, not just the point estimate. All metrics are
pre-human-review. Bounds need valid dependence-aware inference under the declared
sampling design, with the required strict/lenient analyses plus predeclared metric-wise unresolved-label bounds.

### Owner-selected candidate: approval plus HOLD

| Requirement | Proposed limit and interpretation |
|---|---|
| Missed-violation rate: P(APPROVE given VIOLATION) | Upper confidence bound <= **1%**; equivalently lower flagging-recall bound >= **99%**. Denominator is true violations, not all approvals. |
| Minimum useful approval coverage: P(APPROVE given ALLOW) | **Hard lower confidence-bound requirement c at the frozen allowed-content/source mix**, value and weights TBD with the owner before labeling. A constant-HOLD system cannot pass usefulness. No numerical coverage target is adopted here. |
| Review workload: P(HOLD) | **10% remains a historical planning aspiration only**, not an adopted cap or safety override. If a workload cap replaces/supplements coverage, its value and population must be fixed before labeling and enforced as a hard usefulness criterion. |
| Approved-item harm tolerance | Owner must specify a bound/tolerance for P(VIOLATION given APPROVE) and/or expected missed violations per million total uploads, at a declared prevalence/range, before labeling. The 1% class-conditional miss limit alone is not an acceptable substitute for that decision. |
| Automatic rejection | Disabled in this owner-selected candidate. Precision among automatic rejections is unavailable, not a passing result; the software must have no real REJECT branch. |
| Failure, timeout, invalid evidence or ineligible input | HOLD; fail-open transitions are forbidden software behavior, not a statistical claim of zero detector error. |

If safety bounds pass but coverage/workload requirements do not, report **safety
criteria met; useful automation not established**, retain the formal gate result
required by the eventual specification, and keep automatic enablement blocked.
All-HOLD is an acceptable operational fallback, not a successful automation result.

### Historical rationale only: a later rejection-enabled candidate is out of scope

The previous independent-looking 0.1% false-rejection cap and 99.5% reject-precision
rows need to be treated jointly. Retain **99.5% lower-bound reject precision** as
a proposed future target. The **0.1% false-rejection limit is an outer harm cap**,
not a sufficient precision condition or a target actual error rate.

Let pi be violation prevalence, R=P(REJECT | VIOLATION) be **reject recall** (not
flagging recall), F=P(REJECT | ALLOW), and q=.995 the target precision. Then:

    precision = pi*R / (pi*R + (1-pi)*F)
    F <= min(.001, pi*R*(1-q)/(q*(1-pi)))

This is a population relationship, not permission to plug point estimates into
a confidence-bound gate. Use valid joint uncertainty for R/F and the predeclared
population or prevalence range. With uncertain prevalence, satisfy the criterion
at the worst declared applicable prevalence; without an applicable population,
precision cannot authorize deployment. Undefined precision/zero rejected items
cannot pass. No frozen threshold or observed R is currently available.

For hypothetical R=.9, the precision-derived F limits at pi=.001/.01/.05 are
approximately 4.53e-6 / 4.57e-5 / 2.38e-4, stricter than the .001 outer cap.
Independent zero-error two-sided-95% illustrations would require respectively
814835 / 80748 / 15496 ALLOW trials to bound F at those levels, **conditional on
that assumed R**, not to establish the whole joint precision criterion. These
are optimistic scale illustrations, not required totals, cluster designs or
power calculations. Limits are jointly satisfiable when actual F is lower;
the problem is demonstrating enough evidence, not a mathematical contradiction.
This practical burden supports the owner-selected rejection-disabled scope. The
future-only arithmetic is retained as historical rationale, not an active gate or
permission to add automatic rejection.

Why these choices: minimize wrongful irreversible actions and missed explicit
violations while allowing uncertainty to reach a human. These are conservative
local-pilot proposals, not production guarantees. They are stricter than the
current gate template's initial 95% target flagging recall and 98% reject precision;
no gate/default has been changed. Rejection limits above concern only a possible later candidate. Actual score cutoffs remain **TBD from validation**,
not 0.10/0.90 or any other guessed values.

Report approved-item contamination P(VIOLATION given APPROVE) against the owner-selected harm tolerance, allowed-item
flagging FPR, review rates by class, auto-approve/reject coverage, calibration,
latency/failures and slice results alongside these limits. A constant HOLD policy
is a safe fallback, not evidence of useful automation. Undefined rejection
precision or zero rejected items cannot pass the rejection requirement.

Expected real prevalence is unknown. Show the existing **0.1%, 1%, 5% scenario
assumptions**, clearly labeled, and require the owner to select the intended range
before confirmation. Class-enriched research data cannot supply deployed reject
precision by its raw class mix. Estimate class-conditional rates and propagate
uncertainty into reweighted precision/workload, or obtain a representative sample.
Passing at 5% does not authorize use at 0.1%. Prevalence adjustment cannot correct
unrepresentative allowed content or source dependence.

For a hypothetical future rejection branch, one possible construction would use
`F_upper <= pi_min * R_lower * (1-q) / (q*(1-pi_min))`, plus any applicable outer
harm cap. Two genuinely valid marginal tail bounds at 2.5% each give at least
95% one-sided joint coverage by the union bound, without assuming independence.
This does not provide the missing cluster-valid rare-event intervals, account for
an estimated prevalence range automatically, or certify all study criteria jointly.
It is a future design candidate only; no rejection interval method is adopted.

For later comparative benefit work, recall margin delta, minimum useful FPR
reduction m and comparator selection remain separate, unset owner decisions.
They are not necessary to write this plan and must not be fabricated or waived.
Recommend **90% target power** for development-only planning of the eventual
joint acceptance criteria; this is a new proposal, not achieved power.

## 3. Data, independent labels and splits

1. Review source metadata/terms first. Admit data only through the documented
   dataset register: official access, permitted evaluation use, adult-only safety
   assurance where relevant, provenance/version, privacy controls, storage and
   retention. No explicit scraping/generation and no raw media in Git/review ZIPs.
   No suitable adult-positive source is currently approved. Licensing alone does
   not prove consent, adult-only content or safety eligibility.
2. Cover ordinary allowed images and each allowed exception, plus lawful approved
   adult policy violations. Include source/compression/crop/resolution diversity
   and difficult boundaries selected without final-test model scores. Safe-only
   data can diagnose false positives; it cannot establish violation recall or
   reject precision. Existing color fixtures cannot substitute for real labels.
3. The owner confirmed solo work. Use planned `owner-solo` pass 1/pass 2 and solo
   adjudication under the existing two-blinded-pass, at-least-14-day-gap default.
   No pass has started. Document access/timing, exposure and within-person repeat
   agreement; same-person adjudication is not independent-human ground truth.
   A second AI/model output is not independent human ground truth. Someone already
   exposed to scores cannot blindly resolve those same items; use disjoint data
   or an unexposed adjudicator. The current score-visible reviewer UI is not the
   annotation workspace. Log any item/person score exposure before splitting;
   exposure is not presumed merely because the demo can display scores. Prefer
   fresh disjoint data or an unexposed adjudicator and independent audit. Preserve
   exposure/exclusion provenance rather than selectively dropping hard examples.
   Record process exposure separately from content adjudication status (Claude N4).
   An exposed item/person is not automatically a content-ambiguity case: an
   unexposed human may still supply valid blind adjudication under the guide.
   Before splitting, apply a predeclared rule keyed only to the logged fact of
   person/item exposure: pending blind remediation or development-only restriction.
   Record timing, selection route and prior score access; choosing which items to
   inspect may itself have depended on earlier scores, so the rule does not prove
   score-independent selection. Prefer prospectively reserved fresh blind material;
   unknown history blocks a claim of independence. Preserve the full inventory. No selective exclusion to improve errors or caps.
   Report process exposure counts and remaining content-unresolved counts
   separately, including their overlap, with fixed denominators. In an already
   eligible locked sample, missing valid labels remain unresolved under existing
   analyses until validly remedied; never silently remove them from the study.
   If a locked sample is compromised or used for selection, log the incident and
   obtain fresh untouched confirmation where required. Moving an exposed locked
   item to development cannot make the original study valid or untouched again.
4. Preserve both labels, disagreement/skip/unresolved status and provenance.
   Apply the existing primary VIOLATION / sensitivity ALLOW rule for unresolved
   items; a result-state flip forces Inconclusive. Never discard ambiguous items
   to improve performance. Include disagreement and unresolved slices. Before
   any labeling, fix an unresolved-share cap, denominator and handling rule; its
   numerical value is still TBD and blocks labeling. Crossing it blocks success
   and triggers a new policy/data design, not removal or relabeling to fit a cap.
   The two uniform sensitivity assignments are not conservative for every metric:
   add the metric-wise bounds below in the future gate before labeling.
5. Construct connected dependence groups for shared origins, near duplicates and
   videos before splitting. Hold whole groups together. Reserve an entire source
   for a held-source claim if feasible; otherwise explicitly use within-source
   wording. Protect the locked sample from development and annotation-score joins.
6. Separate development/training or calibration, threshold-validation, and locked
   final evaluation roles. Size them using development-only planning and class/
   slice/cluster coverage rather than an arbitrary percentage split. Near-duplicate
   variants are not additional independent examples. The existing minimum of 30
   dependence clusters is an initial safeguard, not proof of adequate power.

### Metric-wise unresolved-label identification bounds (proposed)

Keep existing all-unresolved-VIOLATION and all-unresolved-ALLOW analyses and their
flip rule. They are insufficient on their own. After blind labels are sealed,
compute outcome-dependent **mathematical worst-case bounds** over unresolved
assignments without turning those assignments into human labels. For fixed
verdicts let V/A be resolved violation/allowed counts, and U unresolved counts;
subscripts a/r/h denote APPROVE/REJECT/HOLD and totals omit the subscript. The
following are unweighted empirical bounds permitting unconstrained unresolved
label assignments; coupled-population/stratum designs use Omega below instead.

| Quantity | Empirical adverse identification bound |
|---|---|
| Missed-violation rate, upper | Mmax = (V_a + U_a) / (V + U_a) |
| Wrongful rejection rate, upper (future-only) | Fmax = (A_r + U_r) / (A + U_r) |
| Reject recall, lower (future-only) | Rmin = V_r / (V + U_a + U_h) |
| Allowed-item approval coverage, lower | amin = A_a / (A + U_r + U_h) |

### Prevalence basis, unresolved mass and compatible assignments (R1)

Every population manifest must identify **which denominator and population** each
quantity uses, its source/estimation protocol and whether it is a measured estimate
with uncertainty or a hypothetical scenario. An owner-approved assumption is not
a measurement. Declare one of the following bases before labeling:

| Basis | Definition and treatment of unresolved items |
|---|---|
| External true-population prevalence | `pi_ext = P(VIOLATION)` in the named target population, including the true classes of unresolved items. A fixed scenario or justified range is conditional on its declared population/mix. Do **not** add unresolved share to this true-rate parameter again. |
| Known violation mass in that same complete population | `N=V+A+U`, `b=V/N`, `u=U/N`. If x unresolved items are truly VIOLATION, `pi_true=(V+x)/N`, so `pi_true in [b,b+u]`. Label assignment, conditional rates and prevalence must use the same x. |
| Resolved-only prevalence in that same population | `p_res=V/(V+A)` when the denominator exists; `pi_true in [(1-u)*p_res,(1-u)*p_res+u]`. Do not confuse p_res with b or true prevalence. |

`u` means unresolved mass in that population, not automatically the unresolved
fraction of a class-enriched evaluation set. Sampling, within-class mix and
missingness can change that relationship. No population u or true-rate estimate
is currently available. If a range is used, define how sampling and label
uncertainty determine it and propagate uncertainty; do not assert its endpoints
from an unrepresentative convenience sample.

For an externally specified `pi_ext` and transportable class-conditional mix,
the following population identification transforms remain conditional point bounds:

    contamination_upper(pi_ext) = pi_ext*M_upper /
        (pi_ext*M_upper + (1-pi_ext)*a_lower)
    reject_precision_lower(pi_ext) = pi_ext*R_lower /
        (pi_ext*R_lower + (1-pi_ext)*F_upper)  # future rejection only

The earlier count bounds supply those components only for their specified
unweighted, unconstrained within-class setting. Different adverse components
cannot be combined as though jointly feasible when target prevalence, labels,
stratum assignments or weights are constrained by the same unresolved items.
The transforms alone do not solve that coupled problem. Define a feasible set
Omega of allowed unresolved label assignments, membership assignments, target
weights and prevalence constraints, preserving resolved labels and provenance.
Then evaluate the **whole metric** at each feasible configuration:

    C_upper = sup over omega in Omega of
        pi(omega)*M(omega) /
        [pi(omega)*M(omega) + (1-pi(omega))*a(omega)]
    missed_per_million_upper = sup over omega in Omega of
        1000000*pi(omega)*M(omega)

For a same-population complete inventory, pi(omega) is determined by the same label
assignment, not an independently selected endpoint. For an external scenario,
pi(omega) is constrained to the declared external range, with any additional
supported coupling constraints included. Supremizing an independently enlarged
set can produce a loose conservative envelope; it must not be called sharp or
used to claim incompatible population scenarios are realizable. Missing/undefined
required denominators or an infeasible/unjustified population design cannot pass.

These are mathematical adverse assignments, not score-informed human labels.
Raw sample contamination remains descriptive for that sample and cannot establish
target-population contamination in an enriched study. For independent fixed rate
bounds contamination increases with true prevalence; future rejection precision
is worst at lower prevalence. Use those shortcuts only where their independent-
constraint assumptions hold. No universal `pi -> pi+u` correction is adopted.

### Complete same-population census: closed forms (S2)

For a **nonempty, complete finite inventory of the population itself**, with
unrestricted binary unresolved assignments and no sampling, the above supremum
has an exact count form:

    C_upper_census = (V_a + U_a) / (V_a + A_a + U_a)
    missed_per_million_upper_census = 1000000*(V_a + U_a)/N

Assign unresolved approvals VIOLATION to attain both maxima; the other unresolved
labels do not change the number of violating approvals. Contamination is undefined
if there are no approvals; an empty inventory is also unavailable, not a pass.
No optimizer is needed for this special case. Additional assignment restrictions
can tighten its bound; if present use the restricted feasible set explicitly.

These are exact identification bounds on that finite inventory, not merely
sample descriptions, and have no sampling error for the enumerated population.
Unresolved-label uncertainty remains. They do not establish future/source-transfer
performance, valid recall with a missing class, or a passing confidence gate for
an incoming population. In an enriched or sampled evaluation, raw sample ratios
remain descriptive for that sample; use the declared target-mix/uncertainty design
and Omega where its constraints require it. The prevalence basis follows the
actual study/data design; it is not chosen afterward for a more favorable bound.

### Weighted rates, missing evidence and unknown memberships (R4)

Use a predeclared source/content stratum variable whose observable membership
rule is independent of model scores. **Declare the weight meaning before labeling**:

- `qA_j`, `qV_j` are fixed, normalized **reference/design weights** for standardized
  within-class evaluation. They sum to one in each class and do not change when
  unresolved labels change. Results are "at the named reference mix"; they are
  not empirical claims about actual uploads unless matching population shares
  and transport assumptions are separately supported.
- `pA_j(omega)=P(stratum j | ALLOW)`, `pV_j(omega)=P(stratum j | VIOLATION)` are
  **true population shares**. If estimated from an incomplete same-population
  inventory, their values depend on its unresolved classes/memberships and must
  be coupled to those assignments. Unknown shares cannot be called fixed design
  weights merely to obtain separability. An externally justified known population
  share may be fixed only under its stated evidence and uncertainty assumptions.

Using `lambdaA/lambdaV` to mean the declared kind (q or p), weighted rates are:

    a(omega) = sum_j lambdaA_j(omega)*a_j(omega)
    M(omega) = sum_j lambdaV_j(omega)*M_j(omega)

With fixed q weights, known memberships, defined rates and independently feasible
unresolved assignments, the standardized empirical extrema separate:

    a_lower_reference = sum_j qA_j*amin_j
    M_upper_reference = sum_j qV_j*Mmax_j
    amin_j = A_a,j / (A_j + U_r,j + U_h,j)
    Mmax_j = (V_a,j + U_a,j) / (V_j + U_a,j)

For coupled population shares or other linked constraints, use the full metrics
over Omega, not an additive independent-extrema shortcut. Record whether each
reported result is a fixed-reference scenario, a finite census or an inferred
population quantity. Neither declarations nor correct point arithmetic establish
population transport or confidence coverage.

These formulas are unavailable when a required denominator is undefined. With
`A_j=0`, distinguish the missing-ALLOW cases (S6):

- If `U_r,j + U_h,j > 0`, the empirical coverage infimum is a genuine zero: one
  can assign a non-approved unresolved item ALLOW and all unresolved approvals
  VIOLATION. This does not mean the true population rate has been measured as
  zero. Required resolved evidence remains missing, so the gate cannot pass.
- If only `U_a,j > 0`, the amin expression is 0/0. Assigning an item ALLOW would
  give coverage one, while assigning all of them VIOLATION leaves no ALLOW class.
  Undefined feasible cases/missing required evidence block the affected gate;
  do not silently set 0/0 to zero or condition away an absent class.
- If there are no ALLOW or unresolved items at all, no ALLOW rate is identified.

These evidence failures do not by themselves prove a formal Negative result;
use the frozen gate's exact negative/inconclusive rules. An evidentiary lower
bound of zero is distinct from a defined measured zero error/coverage rate.

Before labeling, set required **achieved resolved ALLOW/VIOLATION counts** and
independent-cluster/evidence requirements for each positive-target-weight class/
stratum, justified by development design/coverage/power needs. Values remain TBD;
this blocks labeling. Fix handling of incomplete or zero-weight strata, and any
required slice claims, at the same time. Missing required evidence blocks the
affected gate: no renormalization onto observed easy strata, dropping a stratum,
arbitrary zero imputation, or smaller resampling units to get a pass. A weight
of zero must be a predeclared population exclusion, not a response to bad results.
**Name every excluded/zero-weight class-stratum** in the population manifest,
headline claim and coverage report, with the exclusion rationale and scope lost.
Do not hide difficult content behind normalized remaining weights or claim
coverage of categories that were excluded. A fixed-reference standardized result
must list reference exclusions even when it is not an actual-population estimate.

If membership is class-specific or ambiguous, do not infer an unresolved item's
stratum from a model-predicted class. Define a permitted membership set G_i from
score-free information/provenance and retain every feasible label/membership
combination. Freeze Omega's constraints before labeling: resolved assignments,
permitted label/stratum pairs, origin/dependence membership, population class/mix
constraints and weight/range assumptions. Unknown eligibility that cannot be
safely admitted is a data-admission blocker, not a freely assignable study item.

In the coupled/unknown case use `inf_Omega a(omega)` and `sup_Omega M(omega)`, and
supremize the full contamination/harm metric over **that same** Omega. Do not
sum independent stratum extrema when constraints tie memberships or weights
across strata. If Omega, target weights or sufficient evidence cannot be justified,
no population gate passes. The mathematical specification needs a later audited
implementation and valid dependence-aware confidence inference; it is not an
implemented optimizer or a validated sampling model.

### Inference status

Empirical identification bounds are **not confidence limits**. Existing all-V/
all-A analyses and their flip rule remain required. Cluster dependence, sampling,
unknown membership/weights and prevalence need predeclared uncertainty methods;
missing classes/undefined required metrics cannot pass. Degenerate percentile
bootstrap safeguards and Gate 0 remain unchanged. No new interval method,
confidence guarantee, data admission or label freeze is supplied by these equations.

Slices are diagnostic-only unless a powered slice-specific gate is declared before
freeze. Reporting floors do not certify rare-error limits; small slices must
carry unavailable/inconclusive intervals rather than a performance guarantee.
Critical exception-slice stop rules need predeclared development criteria; their
values and procedures remain prerequisites, not chosen after final-test results.

## 4. Sample-size reality

There is no valid final total yet. It depends on agreed limits, expected true error
rates, prevalence, clustering, label uncertainty, slice coverage and automation
coverage. Use development-only pilot estimates for simulation of the probability
that **all required confidence-bound criteria pass**; never inspect the locked
sample to estimate discordance, power or how much data to collect.

For scale only, with independent Bernoulli trials and **zero observed errors**, a
two-sided 95% exact binomial upper bound would need:

| Denominator | Required count in the illustrative zero-error case |
|---|---:|
| True violating images for a 1% miss-rate bound | 368 |
| True allowed images for a 0.1% wrongful-rejection bound | 3688 |
| Automatically rejected images for a 0.5% incorrect-rejection bound | 736 |

These are different denominators; do not add them into a shopping list or read
736 as the total dataset size. Only a fraction of images may be rejected. They
are **not a power calculation or an approved sample-size target**. Clustering,
errors, slicing and uncertain prevalence require additional design/analysis.
The calculations are reproducible in the proposal record. The exact-binomial
illustration does not replace the project's cluster-bootstrap procedure or its
zero-event/degenerate-interval Inconclusive safeguard. A future rare-event method
would require its own justified pre-freeze amendment, never an after-results fix.

### Weight/cluster effects in planning (S5)

The zero-error examples above are unweighted IID illustrations only. Plan the
actual sampling, within-class/source weighting, dependence clusters and target
estimand jointly. For individual nonnegative analysis weights g_i, the weight-
inequality diagnostic is `n_eff=(sum_i g_i)^2/sum_i g_i^2`; it is not computed by
listing a stratum reference weight once per stratum. In a stratified design,
individual weights also depend on sample allocation and the declared estimand.
The official [SciPy definition](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.gaussian_kde.html)
confirms this algebraic expression; its KDE context does not validate survey or
clustered rare-event intervals for this project.

Synthetic examples in the numeric record: among 100 individuals, ten weights of
3 and ninety of 1 give n_eff=80; five weights of 10 and ninety-five of 1 give
about 35.34. These are diagnostics, not approved population weights or required
sample sizes. Do not feed n_eff into an "exact" binomial interval, treat it as a
count of independent clusters, or assume weight and cluster design effects
multiply without justification. Development-only simulations must model the
actual weight/outcome relationship, stratum allocation, clustering and full
acceptance rule, including uncertainty in estimated weights/population shares.
Valid confidence coverage and joint power remain unestablished.

### Power is discrete: no single minimum n is an approved design

For the IID exact-binomial illustration with limit .01 and true error .005,
individual power is .869 at n=3200, .909 at 3209, .900 at 3250 and .888 at 3300.
The maximum accepted error count changes in steps; a first crossing of .90 does
not establish that every larger sample meets it. The revised numerical record
reproduces this behavior. Do not quote any one of those sizes as "n needed".

Plan the **entire acceptance procedure**, including usable coverage, unresolved
bounds, slices, any later rejection criteria and the actual dependence structure.
Use development-only simulations across plausible true error rates (including
25% and 50% of each limit), cluster sizes/correlations, prevalence and planned
sample-size ranges. Verify joint pass probability, confidence-bound coverage and
robustness at the actual fixed design. No simulation has been run on real data.
Do not multiply independent powers for these dependent metrics or resize a locked
sample after inspecting its errors. A two-sided 95% upper endpoint uses a 2.5%
tail, not the 5% tail of a one-sided 95% bound.

Rare-event cluster inference is still an explicit **confirmation blocker**.
Existing degenerate-percentile/zero-event safeguards remain unchanged. Do not
adopt a binomial interval at an estimated effective n as "exact". Before freeze,
specify justified assumptions, a cluster-aware interval method and synthetic/
development-only coverage checks. A separate inference-design specification is
needed; this revision does not pretend that method is implemented or validated.

## 5. Execution and release sequence

This sequence governs Stage B operating validation. For the Stage A rehearsal,
use the applicable design and entry requirements in SA-PROCESS-2 above.

| Stage | Work and exit |
|---|---|
| Preparation now | This proposal, calculation record, dependency/source review and existing safe smoke tests. No data/threshold authorization implied. |
| Owner decisions | Candidate scope is accepted. Approve remaining policy rules, limits, harm tolerance, hard usefulness requirement, unresolved-share cap, exact source/content population, weights, prevalence and human/data resources before labeling. Resolve limitations before freezes. |
| Data readiness | Approve sources/items, create access-controlled manifests, score-free labeling materials and split/access controls; finalize/freeze policy and guide with recorded canonical commits. |
| Development only | Seal blind labels, evaluate development/calibration data, check policy mismatch/slices, choose calibration if needed, plan power/size and select thresholds on validation only. Keep shadow HOLD. |
| Pre-confirmation freeze | Amend the canonical plan/gates for this exact single-detector operating candidate, complete Gate 0 and all applicable required fields, record immutable config/model/processor/calibration/threshold/data/split/label hashes, seed, custody and tag provenance. |
| Locked confirmation | One predeclared run on the untouched sample, all required metrics/bounds and strict/lenient/slice safeguards. No threshold or configuration selection from this run. Invalid/insufficient evidence remains Inconclusive/Untested as applicable. |
| Separate controlled pilot | Only after applicable evidence and explicit enablement approval, implement/test versioned routing behind an opt-in switch. Review-first monitoring, audit/reversal controls, bounded admission and immediate HOLD rollback remain required. |

Existing G-PRIMARY tests a **calibrated stacked system against a comparator**. It
cannot be relabeled as a successful single-detector operating validation. The
current PRD also requires calibrated risk for automatic serving. Before any
confirmation or enablement, explicitly approve a new/additional operating-gate
specification and scope amendment, or satisfy the full applicable existing design;
this proposal supplies neither permission nor a shortcut around Gate 0. Retain
all existing safety, split, freeze and uncertainty safeguards. Calibration, if
used, is fitted on its designated development partition and evaluated separately;
raw model confidence is never described as calibrated policy probability.

Validate each branch separately. Auto-approval needs evidence on actual
violations; auto-rejection needs both wrongful-rejection and precision evidence.
The owner-selected approval-only configuration must be explicitly declared,
hashed and validated before confirmation; it is not a fallback selected from a
rejection-enabled candidate after observing test results. Do not choose a fallback variant by favorable locked-test results;
new configurations need fresh untouched confirmation. A later model/preprocessor/
policy/threshold change invalidates authorization for that changed configuration.
No production readiness follows from a local-pilot pass.

## 6. What we can do and what the owner supplies

| We can prepare/build within approved scope | Needs owner input or an external resource |
|---|---|
| Policy examples, annotation templates and score-free export checks | Accept/revise policy; nominate blinded humans and adjudicator |
| Review official dataset metadata/terms and document candidate limitations without acquiring explicit media | Dataset-owner access, rights/safety assurances and admission approval; no explicit uploads requested in chat |
| Manifest hashing, duplicate/group leakage checks, controlled split and access-ledger tooling | Provenance/custodian information that software cannot infer; secure external media storage/retention owner |
| Metrics, development-only threshold search, power simulations, calibration comparison and report generation after authorization | Approved labeled data, target error trade-offs, prevalence/use domain and human-review capacity |
| Software fail-closed, idempotency, audit, permission and rollback checks using safe fixtures/mocks | Actual browser acceptance and independent review; production operations are separate |

The **accepted decision** is controlled local testing with approval plus HOLD
and automatic rejection disabled. Do not request that decision again. Remaining
owner decisions no longer include policy acceptance, solo work or free-only cost
constraints. The remaining Stage B inputs/design decisions are: (a) numerical risk/usefulness
values; (b) exact
source/content population, allowed/violating mix weights and prevalence/range;
(c) approved source access and secure custody/process readiness. The owner has
no dataset and no second labeler; daily volume/review capacity remain unknown.
Unknowns can remain unknown while preparation continues. Useful-coverage, harm-
tolerance and unresolved-share values also need owner decisions before Stage B labeling.
No immediate purchase, labeling or media collection is needed to review the design.

The original planning request did not authorize implementation. After the owner
subsequently asked to continue without Claude, a metadata-only blank-template
preparation command and synthetic-only calculation rehearsal were implemented;
see [the preparation runbook](VALIDATION_PREPARATION_RUNBOOK.md). This is not a
real-data annotation/evaluation runner, the formal gate validator or authorization
to collect labels. Those prerequisites still apply. Without safely admitted
positive data or adequate blinded labels, remain in HOLD-only mode and document
the blocker; do not weaken the error limits to match observed results.

## Owner acceptance and practical solo/free starting scope

The owner accepted the canonical v0.2 rules, works alone, has no dataset and chose
free options only. Daily upload/review capacity remain unknown; no prevalence or
workload cap is inferred. Roles are planned as `owner-solo` for both blind passes
and solo adjudication, with the existing minimum gap and independence limitation.

See the SA-PROCESS-2 amendment above for the current Stage A process rehearsal.
[SOLO_FREE_STARTER_PLAN.md](SOLO_FREE_STARTER_PLAN.md) records the earlier small
nonsexual-source diagnostic proposal. It is not automatic-approval validation:
no approved positive source exists, no population threshold is chosen and no
safe-only set can establish violation recall. Free source terms and a few public
metadata candidates have been reviewed, but no image dataset is admitted or
acquired. API retrieval limitations and exclusions are recorded, not hidden.

## Implementation progress — safe preparation only

Process follow-up, 2026-11-23: LABELING_GUIDE.md now specifies prospective exposure
eligibility, fixed skip handling, pass seal/custody records, exact solo gap timing
and the required additional metric-wise bounds. These mechanics are specified,
not implemented or demonstrated. Owner guide-process confirmation, applicable
pre-label numerical choices, data admission and canonical policy/guide freeze
remain pending. Content policy v0.2 rules are unchanged; no new labels or runtime
permissions result from this process revision. See
results/policy_guide_findings_disposition_2026-11-23.md for the review disposition.

Revision-2 review follow-up: the guide further distinguishes pre-final-label-seal
exposure from intended post-seal score access, specifies validity/ambiguity and
per-pass seal records, forbids pass-1 corrections after pass-2 start, and places
rehearsal/design decisions and canonical commits before owner confirmation.
These remain unimplemented process requirements. See
results/policy_guide_revision2_disposition_2026-11-23.md. This adds no numerical
risk approval, adopted inferential method, new policy rule or runtime permission.

Authorized engineering continuation: the bounded synthetic seal/custody rehearsal
is implemented in scripts/labeling_rehearsal.py; see the preparation runbook and
results/labeling_rehearsal_completion_2026-11-23.md. This exercises metadata/schema,
hash/timing arithmetic and refusal paths, not actual human access controls or an
elapsed solo gap. The earlier unimplemented-control records remain historical;
live human annotation/custody, confirmation and all study prerequisites are still
open. No inference method or automatic operating threshold is adopted.

Fixture-practice workspace continuation, 2026-11-23: the live score-free UI is
implemented separately as `airlock label-demo`, with persistent append-only
responses, explicit server reveal, pass timing refusal, seal/custody replay,
score-free adjudication and protected final practice export. It accepts only
existing admitted color fixtures. See LABELING_WORKSPACE_RUNBOOK.md and
results/labeling_workspace_completion_2026-11-23.md. This replaces no human study
readiness requirement: actual data admission, applicable policy/numerical choices,
owner understanding/confirmation, instruction freeze and inference remain open.

The new `scripts.validation_prep` CLI produces blank score-free development
metadata templates and a synthetic census-math rehearsal. It checks whole
inventory/subset identities and source/cluster split separation, refuses locked
exports, prevents output replacement and retains mock unresolved outcomes. No
real data/model calls, labels, confidence intervals, actual threshold search,
confirmation or runtime route change. Its safe source-bound arithmetic does not
implement the weighted/unknown-membership confidence framework proposed above.
Independent source review of the new code remains pending; Codex self-review and
engineering tests are not independent scientific validation.

## Revision history and readiness

SA-PROCESS-2 adopts the reviewed proposal's prospective rehearsal design and
retention defaults following the owner's delegation. Real admission, personal
confirmation and custody checks still govern enrollment. Revision 5's standards
and unresolved choices continue to govern Stage B.

Revision 5 clarifies the plan-only review's S1–S6: the complete packet supplies
policy, guide, PRD excerpts, records and standalone reproduction; the finite-census
case has closed forms; fixed reference weights and coupled true population shares
are distinguished; exclusions must appear in claim wording; weight/cluster effects
enter power planning; missing-ALLOW cases are separated. The policy v0.2 and guide
are unchanged from revision 4 and must be reviewed directly, not certified from
this plan's summary. No runtime, threshold, data or label change.

Revision 4 reconciles Claude R1–R6: explicit prevalence denominators and unresolved
population mass; a joint feasible-set specification when labels/memberships/rates
are coupled; explicit weighted formulas and missing-evidence conditions; one
canonical v0.2 image-policy draft delegated by PRD/Evaluation Plan; pending blind
remediation separate from content ambiguity; logged exposure-selection risk; and
no transfer to the personal-upload UI. Automatic rejection stays disabled and
current runtime stays HOLD-only. No data, labels, thresholds or application code changed.

Revision 3 records the owner's controlled-local approval-plus-HOLD choice and
addresses Claude N1-N8: distinct population roles and claim boundaries, class-
conditional-to-population transforms, fixed content weights, separate process
exposure with locked-sample protection, additional policy boundary proposals,
future-only rejection arithmetic and joint-interval caveats, and source-assurance
limits. Canonical labeling-guide clarification concerns process records only;
policy/gate rules and runtime were unchanged in that earlier revision. Earlier dossier
and numeric/check records remain historical snapshots.

Historical revision 2 incorporated the reconciled external review: precision-linked future
rejection limits, an approval-plus-HOLD first-candidate recommendation, hard
usefulness prerequisites, adverse unresolved-label bounds, rare-event/power
blockers, exposure records, domain constraints and score-free policy examples.
The original review dossier and earlier numeric/check records remain historical
snapshots and must not be represented as the revised plan.

Stage A's preparation scope is selected. Stage B's operating design remains
ready for owner discussion. **Not ready for labeling, confirmation or automatic
enablement.** Pending Stage B items
include the Git policy/guide freeze and process readiness, numerical risk limits, exact
population/weights/prevalence, per-stratum evidence minimums, unresolved/usefulness/
harm limits, approved data and an executable solo blind process; confirmation additionally requires a
specified validated inference method, operating gate, validator, freezes and
adequate evidence. No new data, labels, detector evaluation or runtime change.

## References and current result state

- [Current content-policy draft](CONTENT_POLICY.md), [labeling guide](LABELING_GUIDE.md),
  [split protocol](SPLIT_PROTOCOL.md), [evaluation plan](EVALUATION_PLAN.md),
  [canonical gate template](../configs/evidence_gates.yaml).
- [Official scikit-learn threshold guidance](https://scikit-learn.org/stable/modules/classification_threshold.html):
  choose thresholds on separate validation data; avoid tuning against the evaluation sample.
- [NIST confidence-interval reference](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm):
  exact binomial intervals and treatment of small error counts. Used for scale
  arithmetic only, not to claim that clustered image data are independent.
- Pinned integration and limitations (private record).

All ML gates remain **Untested**: **“No suitable confirmatory evaluation was run.”**
