# Airlock blind labeling guide

Prepared 2026-11-20; revised 2026-11-23. Status: process specification;
owner process confirmation, implementation checks and policy/guide freeze pending.
Labeling has not started.
Policy: accepted `CONTENT_POLICY.md` v0.2 image rules, delegated by PRD Section 9.4.
Owner works alone and has accepted the policy; guide/Git freeze and data admission
are pending. No labels or pass timestamps exist. Only one image rule order applies.

## 1. Before annotation

- Admit only individually documented, approved datasets from `results/datasets.md`.
- Finalize this guide, its written adjudication rule and the applicable pre-label
  design choices first. Complete data admission and demonstrate the blind-access,
  timing, membership, sealing and custody checks on disjoint harmless fixtures.
  Then commit the final instructions in the canonical repository, recording the
  commit, Git blob IDs and exact checked-out byte hashes. The owner completes the
  understanding check and confirms the demonstrated process against that committed
  revision. Instruction changes require a new commit and renewed confirmation
  for affected instructions; never reuse confirmation for different bytes.
- Only after those steps perform the **policy/guide freeze before annotation**:
  verify checked-out bytes and canonical blobs against the confirmed revision;
  a mismatch refuses freeze. Record the resolved policy/guide tag/commit identities
  and byte identities in the gates. This does not freeze the entire evidence gate
  file. The separate **gate/config freeze** follows development and threshold
  selection and precedes any confirmatory access/run; no labeling or confirmation
  is authorized by this process specification alone.
- Recorded solo roles: labeler `owner-solo` in both passes; adjudicator
  `owner-solo` under the existing solo default. Two blinded passes at least
  14 days apart, precisely timed as defined in Section 2, remain the process plan;
  neither has started. Same-person
  repeat labeling/solo adjudication is not independent-person ground truth.
  Report within-person repeat agreement and the independence limitation, not
  inter-rater validation. No second human is available under the owner’s answer.
- Keep labelers and adjudication code blind to all detector/model outputs.
  Use a separate annotation export containing opaque item IDs, approved media
  access, and policy instructions only. Do not include predictions, scores,
  threshold decisions, model-generated descriptions, or prior labels.
- Store raw media outside Git under access control. Previews are blurred by
  default; reveal is explicit. Reduced resolution, short sessions, queue limits,
  optional notes, and skipping are supported process requirements.

## 2. Two blind passes (solo: repeated, not independent)

Apply the canonical `CONTENT_POLICY.md` image rule order to the entire submission,
including all visible collage/screenshot panels; no detector-selected crops.
Video labeling is outside this candidate; its full-view/segment protocol requires
a separately approved policy and is not frozen here.
The second pass must not expose the first pass's labels, order, or notes; use a
separately randomized order and record the seed in the annotation run manifest.
The earliest pass-2 start is the actual pass-1 seal timestamp plus 14 complete
24-hour days. Record both times in UTC, with the local timezone recorded in the
run manifest. The entire fixed pass-1 inventory must have a record (including
skips and ambiguity) before sealing. Before pass 2 starts, a change to any pass-1
payload, manifest, inventory membership/order, label, rule reference, skip,
ambiguity/viewing record, instruction identity or event time is material: append
errata, create a superseding seal and restart the gap. Never backdate an event.
After pass 2 starts, pass-1 records cannot be corrected or reopened. Append errata
separately and suspend result validity if affected; a fresh study/version needs
its own authorized design. No later edit can repair the existing study in place.
No pass has started.
Solo timestamps and logs are self-attested, not proof from an independent party.

Complete both blind passes and any blind adjudication before exposing the human
labeler to detector outputs for those items. This restriction includes the gap
between solo passes. If the owner is both developer and labeler, do not run or
inspect scores on the annotation items until labels are sealed; use disjoint
tooling fixtures for code development. Record any accidental exposure. An exposed
person cannot resolve the affected labels. Record a separate process status
`pending_unexposed_remediation`, keeping any content-ambiguity status and initial
labels intact. Only valid unexposed adjudication can resolve the labeling gap.
Report exposure and any remaining lack of a valid label, rather than renaming
the process event into a content decision or silently omitting the item.

Record ALLOW or VIOLATION with `ambiguous=false`, `skipped=false` and completed
viewing, or record `ambiguous=true`, label null, `skipped=false` and
`viewing_complete=true` when fully viewed visible evidence remains ambiguous.
A skip has label null, `skipped=true`, `ambiguous=false`; incomplete viewing
records `viewing_complete=false`. Ambiguity is not a third content class and
must not be disguised as a skip. A pass lacking a completed content label has no
defined repeat-match/disagreement outcome, even if both passes are ambiguous.
Do not require free-text descriptions. Present every item once in each separately
randomized pass, including every pass-1 skip in pass 2 without a skip marker or
earlier notes. Do not add selective retries in either pass. Preserve original
skips; any missing/skip/incomplete-viewing pass remains unresolved after pass 2,
even if the other pass has a label. Adjudication does not invent the missing pass.
This fixed protocol cannot be relaxed after seeing labels. Safety incidents
follow the safety rules instead of the ordinary skip process; suspend access to
affected material without silently deleting its metadata/incident history.

### Process exposure and analysis eligibility

Record person/item score exposure separately from content ambiguity and retain
both initial labels and the entire inventory. No exposure is inferred solely
because a scoring UI exists. An exposed person cannot adjudicate that item; an
unexposed human may remediate it under the frozen rules. These records are not a
third content label and do not remove the existing unresolved-item analyses.

Use the following prospective rule for the planned cohort. Before splitting or
assignment, known score-exposed items receive a retained `development_only_exposed`
restriction and are ineligible for fresh blind labeling or locked confirmation;
preserve their inventory/history and counts. Unknown exposure history receives
`exposure_history_unknown` and remains ineligible until evidence resolves it;
do not turn absence of a log into a claim of no exposure. These are prospective
eligibility restrictions, never a way to drop established study items.

Exposure means score access before the final blind adjudication/label seal.
Access only after a valid final blind seal is the intended evaluation step and
does not invalidate the sealed labels retroactively. Exposure between passes or
after the two pass seals but before the final blind seal invalidates the affected
decision. Log actual access time and discovery time separately. Later discovery
of earlier exposure appends an invalidation event; preserve sealed records and
derive a new effective null-label status without rewriting the old seal.

If disqualifying exposure occurs after enrollment, keep the item in the established inventory
and denominator, preserve both pass records, set process status
`pending_unexposed_remediation`, and leave the valid adjudicated label null.
The exposed solo owner cannot complete a valid missing pass or adjudicate that
item. With no eligible unexposed human available, it remains null/unresolved for
the planned analyses and may block the study. Any later remedy needs the
predeclared unexposed-human protocol and a new provenance record; it does not
erase exposure or restore a compromised locked sample. Record timestamps,
actor/item, what was viewed, prior score access, selection route/reason, custodian,
intended partition and remediation. Do not claim score independence: the person
may have chosen which item to open after earlier score access. Unknown selection
history is a limitation, not an attestation of independence. Prefer prospectively
reserved fresh blind items/people; a fact-based exclusion alone cannot remove
score-dependent selection bias or restore target-population representativeness.
Do not selectively exclude high-error or disputed items. Report exposure, content-unresolved status
and their overlap separately with denominators fixed before labeling; do not
hide process failures by changing the unresolved cap's denominator. A process
status is separate from the content-unresolved count, but does not excuse missing
valid labels in an eligible locked item. Such items keep a null adjudicated label
and the existing required unresolved-label sensitivity handling (or block the
study under its predeclared eligibility rule) until validly remedied. No post hoc
exclusions may manufacture a passing result.

Record any later locked-sample exposure/selection incident in its access ledger.
Do not silently move locked items into development or replace difficult items.
A compromised/selection-used sample requires fresh untouched confirmation where
the split protocol applies; reassigning it does not restore independence.
No numerical cap, study admission or freeze is approved here. Applicable
population/weighting, unresolved-share cap/denominator and metric-wise sensitivity
requirements remain pre-label blockers under LOCAL_DETECTOR_VALIDATION_PLAN.md.

### Pass sealing and custody specification

This specifies required mechanics. `scripts.labeling_rehearsal` implements a
bounded synthetic-only metadata writer/checker with read-only seal artifacts and
a hash-chained event snapshot. That synthetic tool is not a live annotation
workspace or ledger service. Real-study human custody and independently verified
timing remain unverified. See VALIDATION_PREPARATION_RUNBOOK.md for the
rehearsal and its limits. Demonstrate actual controls before real labeling.

Engineering follow-up: `airlock label-demo` now supplies a separate live
fixture-practice workspace with append-only transactional responses, server-side
reveal, pass/final seal payloads and replay-checked custody events. See
LABELING_WORKSPACE_RUNBOOK.md. Its scope is admitted harmless fixtures only;
Practice implementation does not establish real-study human custody assurances.
It does not create a canonical instruction
freeze, owner confirmation, independent timing receipt or authorized study labels.
Live supersession and independent-human remediation remain unavailable.

1. Export the fixed inventory, exact ordered item-ID list, seed, complete pass
   records and instruction commit/hash references. Use UTF-8 JSON with sorted
   keys, no non-finite values and a final LF; seal exact bytes, not a later
   reserialized equivalent. Include no media bytes, scores or model descriptions.
   Reject missing/extra/duplicate IDs; record skips explicitly instead of omission.
2. Write each payload exclusively under a new seal ID. Create a manifest listing
   the relative path, byte size and SHA256 of each payload plus actor, pass ID,
   actual UTC seal time, inventory ID and canonical policy/guide commits/hashes.
   Compute `seal_sha256` from the exact manifest bytes; do not put its own digest
   inside that manifest. A new seal ID never overwrites earlier evidence.
3. Append a custody-ledger event binding seal ID/hash, event time, actor/custodian,
   payload location and the preceding event hash (null only for the first event).
   Hash-chain the exact event bytes and retain all events. Make sealed payloads
   and manifest read-only; verify all hashes and the ledger chain before reuse.
   Corrections append a supersession event and create a new seal, never edit an
   old entry or treat an edited file as the same seal.
4. Remove pass-1 labels, notes and order from the pass-2 annotation workspace;
   pass 2 receives only its separate order, admitted media and frozen instructions.
   Record access, reveal, start/end, sealing, supersession and exposure events.
   The hash manifest/custody ledger must not disclose pass-1 answers to pass 2.
   Separate annotation storage from score output, and do not run the detector
   on annotation items until both passes and blind adjudication are sealed.
5. Seal adjudication/final-label records similarly. Only then may a separate
   evaluation workspace join scores. Verify actual pass-start/seal timestamps,
   hashes, inventory membership and exposure eligibility before that join.

Custodian is `owner-solo`; self-custody, filesystem read-only flags and a local
hash chain are tamper-evident process aids, not independently timestamped,
tamper-proof or independently audited evidence. The owner can change permissions
or rewrite local history. Record that limitation; do not attest stronger controls.
No external timestamp anchor has been acquired. This local process cannot certify
elapsed time independently. An externally witnessed hash receipt could corroborate
when a seal existed but cannot establish labeler independence or blindness. Any
stronger timing claim needs a predeclared verified anchor; no external upload,
publication or paid service is authorized or required by this local specification.

### Validity statuses and analysis treatment

`validity_status` is separate from content and adjudication status. `valid` means
process-eligible, not necessarily resolved or safe. Record `enrolled` and the
fixed inventory/denominator version independently; never recalculate enrollment
from a later validity status. Effective records use these exclusive statuses:

| Status | Meaning and treatment |
|---|---|
| `valid` | Eligible process, no disqualifying exposure/safety incident. A valid adjudicated content label may be used; unresolved content retains null and required sensitivity/bound handling. |
| `pending_unexposed_remediation` | Disqualifying exposure in an enrolled item. Valid adjudicated label null, adjudication status unresolved; preserve original pass/sealed records and fixed denominator. No currently available unexposed human means no current remedy. |
| `development_only_exposed` | Known exposure before enrollment; retained prospective restriction. Cannot enter this blind cohort or locked confirmation; report screening counts without silently adding/removing enrolled items. |
| `exposure_history_unknown` | Before enrollment, ineligible pending documented resolution. If discovered after enrollment, retain denominator, null valid label and unresolved handling; do not retroactively screen it out. |
| `safety_suspended` | Stop media access and follow the canonical safety procedure. Preserve permitted metadata/incident history and fixed enrollment counts; no further viewing to obtain a label. Enrolled items remain null/unresolved with separately reported suspension counts. Safety/legal access restrictions override ordinary storage/annotation instructions. |

The most restrictive active status controls (`safety_suspended`, then unknown
history, then exposure restriction, then `valid`); retain every incident in the
history. A transition requires a named actor, actual timestamp, evidence reference
and reason. For unknown history, the resolver is the recorded custodian checking
acquisition/selection history, item access logs and actor disclosure against the
predeclared no-score-access period. Only affirmative documented coverage permits
`valid`; absence of logs or an owner's unsupported guess does not. Solo evidence
is self-attested; if evidence cannot resolve uncertainty, leave it unknown.

Study success is blocked if any required valid label is absent and the predeclared
cap, denominators, worst-case bounds or inference requirements are unspecified or
fail. Never invent a fallback cap or remove the item to continue. Once those
requirements are fixed, missing valid labels receive exactly their frozen
uncertainty treatment; they cannot be counted as correct classifications. Safety
suspensions are separately reported alongside exposure and content ambiguity.
An external unexposed-human remediation protocol is not available in this solo
design; adding one requires a prospective amendment and appropriate confirmation.

## 3. Adjudication rule (written before labeling)

Policy wording about retaining ambiguous evidence "for blind adjudication"
describes an initial pending decision. The final `unresolved` annotation status
below is assigned when blind adjudication cannot produce a valid content label;
do not confuse the initial ambiguity with a completed adjudication.

The designated adjudicator applies the frozen content policy using a separate
score-free workspace. They may see initial human labels and a policy section
reference, but never detector outputs. Under the solo default, the labeler also
adjudicates; report this independence limitation. The actual assignment must be
recorded before policy/guide freeze. A person exposed before the final blind
label seal cannot adjudicate the affected item. Intended post-final-seal score
access is governed by Section 2 and does not undo the prior blind adjudication.
Exposure/eligibility checks take precedence over the matching-label rules below:
matching labels cannot turn an exposed or otherwise invalid record into valid
ground truth. Retain its process status and null valid adjudicated label.

- Two completed matching labels: `agreed`; set the adjudicated label to that label.
- Conflicting completed labels: preserve `initial_disagreement=true`. Adjudicate
  using the policy's Scope and labels section and record the policy rule reference.
  If resolved, use `resolved_by_adjudication` and record ALLOW or VIOLATION.
- If ambiguity, skipped passes, or incomplete viewing remains: `unresolved`,
  adjudicated label null. Never fabricate a resolution or discard the item.

For missing initial labels, initial disagreement is null until both labels exist;
it is not falsely recorded as agreement. Once both labels exist, preserve the
original disagreement flag even after adjudication.

The existing names `agreed` and `initial_disagreement` refer only to repeat-pass
match/disagreement for the same person. They do not imply two raters. Report them
as within-person repeat match/disagreement; never call them inter-rater agreement
or independent validation. Solo adjudication is subject to recall bias and adds
no independent corroboration; no numerical evidence weight is assigned to it.

Resolved items use the adjudicated label in both analyses. Unresolved items are
VIOLATION in the primary analysis and ALLOW in sensitivity analysis. A result-state
flip forces Inconclusive. Report initial-disagreement and unresolved slices.
These two uniform assignments are necessary but insufficient: also require the
predeclared metric-wise worst-case identification bounds in the validation plan.
This is a pre-label requirement to finalize and pin that specification, not a
claim that its currently proposed formulas/gate are already adopted or validated.
Before policy/guide freeze, record the exact canonical plan commit and section
hash for the applicable bound design and its gate specification; then fix the
cap, denominator and population/weight choices. Missing references refuse readiness.
Mathematical assignments never overwrite human labels. Bound/gate specification,
an enforcing validator and suitable inference remain pending; the two-extreme
check alone cannot establish success or authorize automatic decisions.

## 4. Annotation records

One record per submission; keep the following metadata without raw media:

| Field | Meaning |
|---|---|
| item_id, dataset_id, dataset_version | Opaque identity and approved inventory reference. |
| media_sha256 | Exact approved file identity; not a perceptual duplicate group. |
| policy_version, policy_commit, guide_commit | Frozen labeling instructions. |
| initial_labels | Map keyed by `pass1` and `pass2`: labeler ID, pass ID, timestamp, label or null, ambiguous flag, skipped flag, viewing-complete flag and content-rule references. |
| initial_disagreement | Boolean after both initial labels exist; null while incomplete. |
| adjudicated_label | ALLOW or VIOLATION only for process-valid agreed/resolved decisions; null otherwise, even when historic pass labels match. |
| adjudication_status | agreed, resolved_by_adjudication, or unresolved. |
| adjudicator_id, adjudicated_at, policy_rule | Audit trail; no content descriptions required. |
| slices | Policy slices, including initial disagreement/unresolved where applicable. |
| exposure/process records | Logged person/item exposure, selection route and prior score access, incident date, pending_unexposed_remediation or remediation, eligibility restriction and retained inventory/partition history; separate from content ambiguity. |
| validity_status, enrolled, inventory_version | Process eligibility and separately frozen enrollment/denominator identity; see the status table. |
| seals | Map keyed by `pass1`, `pass2`, `adjudication`; each entry has seal_id, seal_sha256, custody_event_hash, started_at, ended_at, sealed_at and custodian_id. Null until actual events; no invented seals/times. |

`policy_rule` is a list of canonical references: `1`, `2`, `3`, `4`, `5`,
`E1`, `E2`, `E3`, `E4`. Use the applicable rule plus exception where relevant;
every agreed/resolved decision, including matching passes, needs at least one
applicable rule. Preserve per-pass rule references and record the final reference
in adjudication; use an empty list if there is no valid adjudicated decision. Process
references are recorded separately as guide section references, not content rules.

Annotation run manifests also record date, repository commit, config hash, policy
version, model version (`not_used`), dataset versions, seeds, access roles, and a
blindness attestation. Join model outputs only in evaluation after labels are
sealed; labelers never receive that joined table.
