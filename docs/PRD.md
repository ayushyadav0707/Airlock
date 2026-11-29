# Airlock — Product Requirements Document (PRD)

| Field | Value |
|---|---|
| Document version | 1.2 (draft for review) |
| Date | 2026-11-24 (local framework scope update; scientific design remains draft) |
| Status | Authorized local Level 3 framework complete with recorded regression, browser and saved-report reproduction checks, 2026-11-24. Replay, mock Layer 2, recorded demo exposure, operator tooling and local Phase 4/5 exits are documented in results/framework_completion_2026-11-24.md. Current moderation schema is 5. Phase 3 has a local-only progression disposition; scientific readiness remains blocked, every ML gate Untested. Real detector outputs remain HOLD. No real-data training, validated operating thresholds, empirical confirmation, public release or distributed deployment is claimed. |
| Working title | **Airlock** (availability of the name has not been checked, see OQ-1) |
| Owner | [TBD] |
| Project type | Personal portfolio project (solo confirmed 2026-11-22; no fixed deadline) |
| Tagline | A moderation gateway that makes automated decisions measurable, reviewable, and reproducible. |
| Evidence rules | `configs/evidence_gates.yaml` (template until frozen) |
| Source-of-truth order | PRD.md > ARCHITECTURE.md > EVALUATION_PLAN.md > SAFETY_AND_COMPLIANCE.md > all other files. Exception: once frozen and tagged, `configs/evidence_gates.yaml` is binding for every experimental claim and overrides any other file. |

Legend used in this document: **[Sourced]** = backed by an entry in `REFERENCES.md`. **[Assumption]** = a working assumption that has not been verified. **[Initial default]** = a starting value that will be tuned using measurements. Nothing marked [Assumption] or [Initial default] may be presented as a result.

---

## Image-only release scope — 2026-11-26

The owner selected a local milestone for still images. Video and video-specific
operations move to a later phase, with deployment deferred. The private image pilot accepts JPEG and PNG
uploads, normalizes them, and stores them with their decisions across restarts.
The default pilot sends every successful local exposure scan to review.
A reviewer records the decision and can label confirmed breastfeeding. The special breastfeeding
decision is unavailable when the validated scan also indicates independent
exposure. The pilot runs on loopback with separate, revocable role credentials.
It keeps images private after approval.
After revealing an image on a held review or appeal, the reviewer can optionally
record the scene before saving a verdict. The scene label is stored locally with
the review receipt and associated human decision. Labels collected in the live
workflow are candidate development data. Any model training and acceptance
testing are separate offline steps.
Reviewers can also label swimwear, underwear, visible intimate-area exposure,
and statues or sculptures as separate examples for development.
The reviewer can also reveal a selected, automatically approved image from
the primary local author by submission ID and record a scene label. This
creates a local annotation tied to the original approval, outside the review queue.
The reviewer can also update their saved label after revealing the approved image
again. The most recent label is current, and earlier labels remain in the audit log.
A link containing several approved submission IDs lets the reviewer select each
one in the same session. Each selection requires a separate reveal before labeling.
The pilot has a separate limit for total stored image count and bytes. Capacity
changes apply when the pilot restarts, and admission stops at either limit.

For solo use on the same PC, the owner can enable direct browser uploads with
the local-author launcher option. Same-origin loopback requests may upload,
check the primary author's submissions, and request an available appeal.
Reviewer and operator actions require their respective credentials.

The owner can also enable experimental three-way routing for private local
images. A successful scan approves when it finds no exposure or returns a single
uncontradicted genital, anal, or buttock finding below the configured review
threshold. An independent genital, anal, or buttock finding at or above the
rejection threshold rejects. Other findings, including breast-only exposure and
conflicting signals, go to review.
Failed scans stay held. The routing configuration applies at upload time and keeps
each earlier submission's recorded policy, findings and decisions.

The recorded pilot checks use harmless generated images. Release requirements
for real-image model accuracy, public identity and host operation still apply.
Production automatic verdicts and automatic breastfeeding labels require
validation of the exact candidate on suitable independent data. No evidence
gates were changed.

An opt-in local scene preview lets the owner try the saved development
classifier on a JPG or PNG. It uses a separate loopback page and processes the
photo in memory. The local preview checks for visible intimate-area exposure
before estimating a scene. A possible exposure finding, conflicting evidence
or a failed exposure check leads to a request for review. A confident scene
estimate for infant care or sculpture can appear alongside the exposure flag.
The local preview can record a human-reviewed false positive for an exact
image and region. It applies that correction only to its own display and
continues to show other exposure findings.
The preview leaves uncertain scene labels blank. The preview has no submission,
verdict, publishing or training routes.
See [pilot operations](../deploy/IMAGE_PILOT.md) and [current release status](PROJECT_STATUS.md).

## Stage A preparation decision — 2026-11-24

The owner's reply “whatever is correct as you feel , go on that” delegates the
technical choices. The validation plan records the selected real-image process
and custody rehearsal under amendment SA-PROCESS-2. It covers a finite, benign
development inventory, retains unresolved records and excludes enrolled items
and their connected groups from later confirmation. Stage B operating validation
and its proposed numerical limits remain separate.
[Stage A amendment](LOCAL_DETECTOR_VALIDATION_PLAN.md#stage-a-amendment-sa-process-2--image-handling-and-custody-rehearsal)

For Stage A, the guide's admission, blind labeling, adjudication, timing, sealing
and custody rules apply. The guide's operating analyses and their corresponding
bound and gate design apply when evaluating an operating candidate. Stage A has
no operating metric or gate. Bind the applicable Stage A plan section along with the
policy and guide in the eventual instruction record. This preserves the exact
guide bytes that the existing fixture practice ledger verifies.

The proposal and review disposition record the earlier advice. The current
readiness report lists metadata leads awaiting item admission and the open entry
checks. Real media use still requires verified admission, storage and custody,
the owner's own understanding and process confirmation, and an instruction
freeze before annotation. Real automatic results remain HOLD with null thresholds.
[Proposal](DETECTOR_STUDY_DESIGN_PROPOSAL.md) ·
Review disposition (private record) ·
[Remaining owner inputs](STUDY_OWNER_DECISIONS.md) ·
Stage A readiness (private record)

The current path uses harmless fixtures and catalogue metadata. The real-image
rehearsal and personal labeling work are deferred until the owner wants to
resume them. The selected Stage A design remains available for that decision.

Fixture follow-up, 2026-11-24. A disposable practice ledger verifies the proposed
pre-scoring refusal order using an inert callback. The real-study runner remains
pending. A read-only storage check confirms that both proposed folders are absent
and share the E: volume. Folder permissions and sync still require verification.
See the fixture and storage record (private record).

## Authorized local framework completion — 2026-11-24

Offline ML implementation follow-up, 2026-11-24: the owner requested continuing
the remaining independent code. Disabled real score adapters, HOLD-only model
integration, deterministic stacking/calibration, development thresholds and OOF
comparator, cluster metrics, power planning, diagnostics and guarded frozen-score
evaluation are implemented with synthetic tests. See [the offline runbook](OFFLINE_ML_RUNBOOK.md).
This is code completion for those paths, not actual dataset/label/model evidence,
freeze, scientific support, serving enablement or host acceptance.

Further independent engineering, 2026-11-24: after clarification that the full
project remained unfinished, the owner requested continuing that work. Implement
opt-in live bearer revocation, worker launch-bound readiness/aggregate metrics,
managed private fixture service lifecycle, API concurrency bounds and disposable
concurrent acceptance. Prepare single-host service templates without installing
or deploying them. [Full requirement status](PROJECT_STATUS.md) explicitly retains
the unimplemented real detector/stack/evaluation work; [service details](PRIVATE_SERVICE_RUNBOOK.md)
describe the implemented boundary. No scientific freeze, real data/label, new
automatic routing or production-scale scope (NG8) is supplied by this follow-up.

Independent operations follow-up, 2026-11-24: the owner requested completion of
work that can proceed without personal input. Local HTTP cache/header hardening,
repeatable checks, prepared CI, read-only operational metadata preflight and a
disposable current-schema restore drill are added. See
[operations preparation](OPERATIONS_PREPARATION.md) and its dated result record.
This authorizes local engineering/checkpoint preparation; it supplies no data,
human confirmation, scientific freeze, hosting credentials or public deployment.

The owner requested: "Go ahead and finish the remaining framework work, starting
with policy replay. Test it with harmless fixtures and keep real detector outputs
on HOLD." This extends the accepted local Level 3 deliverable under SC-1; it
does not accept or waive the prerequisites for scientific evaluation. See
[the scope record](../results/framework_completion_scope_2026-11-24.md),
LEVEL3_SCOPE.md and ROADMAP.md for the per-task dispositions.

Implemented local additions are read-only replay of saved mock fixture metadata;
operator-triggered mock post-publication retain/removal; immutable explicit demo
view events; observed local workflow statistics; isolated failure exercises; a
finite-grid sampling demonstration; and deterministic reports regenerated from
saved metadata/provenance. Replay does not write serving policy or live decisions.
Its synthetic-label arithmetic is not a measured detector error rate. Demo view
events are not unique viewers, delivered media or human reach. The restart panel
simulates lease expiry on a private clock; it is not a process-kill experiment.

The local Phase 3 progression condition is recorded: readiness/preparation and
appeals exist, all ML gates are Untested, optional real automatic features remain
disabled, and data-dependent tasks are explicitly deferred. This supersedes the
earlier planning-only statements that did not themselves declare an exit. It
does not complete Gate 0, the full confirmatory validator, policy/guide or gate
freeze, real-study custody, admission, labels, calibration or owner attestations.
The scientific path remains blocked on those prerequisites.

Final local verification and the completed Phase 4/5 local exit assessment are recorded in
[the final report](../results/framework_completion_2026-11-24.md) and
machine-readable checks (private record). These contain
observed evidence, with test environments, preliminary failures, the final skip
and reproduction hashes reported explicitly. The document/artifact check record
completes the consistency assessment. Same-team code/model review is self-review; earlier
external model review remains partial, with no independent human certification.
The project license is TBD and distribution remains deferred.

Current moderation stores use schema 5. Saved schemas 1–4 require explicit
stopped-service backup/migration; startup never silently upgrades them. No saved
owner moderation or labeling-practice store was modified for this work. All ML
gates remain **Untested**: **No suitable confirmatory evaluation was run.**
Claim: **No ML benefit claim. Pipeline and measurement framework only.** Real
outputs remain HOLD, both real thresholds null, automatic rejection disabled.

## Historical local appeals implementation — 2026-11-24 (schema 4 stage)

Owner explicitly requested the local appeals flow and harmless-fixture tests.
FR-26 is implemented locally: an authenticated owning author can request one
appeal per rejected submission, creating a distinct review task while preserving
the rejection. The original human rejecting person cannot decide the appeal.
Claims, expiry, release, policy checks and publication guards remain enforced.
The author demo exposes an appeal/retry action; history appends a human decision
rather than rewriting the rejection. See LOCAL_APPEALS_RUNBOOK.md and
results/local_appeals_2026-11-24.md for exact coverage and limits.

At that stage, schema 4 preserved existing data through explicit offline
backup/migration from schemas 1/2/3. Schema 5 above supersedes that current-version
description; normal startup does not silently upgrade old stores. The labeling
practice DB is separate. No saved owner store was migrated during development.
The earlier Phase 2 acceptance and dated preparation records remain historical.
No data/label/attestation, new operating threshold or ML validity is supplied by
appeals; real detector routing remains HOLD-only and automatic rejection stays
disabled. Full Phase 3 exit is not declared by this functional addition.

## Scoped Phase 2 acceptance and Phase 3 planning — 2026-11-23

Owner asked to defer personal attestations and complete independent technical
preparation. The custody/development-diagnostic contract and disposable fixture
recovery drill are now prepared; see PHASE3_CUSTODY_AND_DIAGNOSTICS_SPEC.md and
results/phase3_independent_preparation_2026-11-23.json. The drill uses synthetic
responses/private simulated time and does not touch the owner's saved practice
store. Human understanding/process confirmation, real-study data/custody and
validation remain pending; no owner answers, freeze or automatic decisions are
supplied by this continuation.

Further continuation prepared package B's metadata admission worksheet and
rechecked the four existing official source leads. See PHASE3_ADMISSION_PACKET.md
and results/phase3_admission_checks_2026-11-23.json. Actual item-level rights,
visual safety, storage/retention decisions and acquisition remain pending; no
dataset approval, media, labels or automatic behavior is added by these forms.

Subsequent owner instruction "go on and continue" authorized the first Phase 3
implementation package. The read-only metadata readiness CLI now inventories
existing evidence, checks available bindings, and explains blockers. It has no
study/confirmation mode or authorization path. The saved instruction candidate
has an older guide identity; the CLI reports that mismatch without rewriting
the candidate or canonical guide. See PHASE3_READINESS_RUNBOOK.md. The planning
record below retains the scope of its earlier step; it is not the current
implementation status. No data, labels, thresholds or frozen gate were added.

After reviewing the local-prototype readiness recommendation, the owner said
"go ahead". Record the local Level 3 Phase 2 exit as accepted with the disclosed
limits: independent review remains partial; browser/video results cover their
recorded environments; maintenance assumes OS-owner custody; logout does not
revoke captured credentials. This acceptance permits the next planning stage,
not certification of broader coverage or detector validity. See
results/phase2_scoped_acceptance_2026-11-23.json and PHASE3_PLAN.md.

Phase 3 begins with a plan for validation readiness and development diagnostics,
using the existing solo/free-only scope and preparation tools. No Phase 3
implementation, data admission, owner attestations, instruction/gate freeze,
training, threshold selection, confirmation or automatic enablement is claimed
by this planning step. Both real operating thresholds stay null. This current
acceptance supersedes earlier pending-acceptance statements; their dated evidence
records remain unchanged. It does not approve outstanding numeric risk choices.

## Owner-approved validation candidate — 2026-11-22

The owner selected controlled local testing with an approval-plus-HOLD validation
candidate and automatic rejection disabled. See LOCAL_DETECTOR_VALIDATION_PLAN.md,
revision 5. This approves planning scope only: real runtime remains score-only
HOLD, both thresholds null. No auto-approval enablement, numerical risk-value approval, admitted evaluation
dataset, labeling, freeze, confirmatory run or
production release is granted. Exact population/source mix/prevalence, blind
labels, suitable inference, gate/calibration design and enforcing validation
remain prerequisites. Earlier statements that candidate-scope acceptance is
pending are historical; safety rules and evidence-gate discipline still apply.
Automatic rejection would require a new separately authorized candidate.

## Owner policy/resources decision — 2026-11-22

Preparation follow-up, 2026-11-23: the canonical instructions now have a
freeze-candidate hash manifest and a score-free policy-understanding exercise.
Neither is a completed freeze or labeling authorization. The source shortlist
remains unapproved metadata; see results/diagnostic_readiness_2026-11-23.md and
SOLO_POLICY_CHECK.md. The accepted rules and HOLD-only runtime are unchanged.

The owner accepted CONTENT_POLICY.md v0.2, works alone, has no dataset and selected
free options only. Daily volume and review capacity remain unknown. The accepted
rule text is unchanged; acceptance and hashes are recorded in
results/solo_free_validation_start_2026-11-22.json. Do not re-request that policy,
solo-resource or free-only decision. Acceptance is not the Git policy/guide freeze,
data admission, labels, risk-value approval or automatic enablement.

SOLO_FREE_STARTER_PLAN.md recommends a small development-only candidate cohort
from individually reviewed free nonsexual sources, separate from real positive-
class operating validation. Solo repeated blind passes/solo adjudication follow
the recorded default with explicit independence limitations. No daily throughput,
true prevalence, future coverage or review budget has been invented. Automatic
rejection remains disabled; runtime remains score-only HOLD with null thresholds.

## Continuation: safe validation preparation — 2026-11-22

Partial external review follow-up, 2026-11-23: a fresh Linux regression and
selected code/video checks were reported by Claude, with explicit unread modules
and no independent browser rerun. See
results/phase2_independent_partial_review_disposition_2026-11-23.md. This is
partial model review, not independent human oversight. The later scoped owner
acceptance above permits local progression with these disclosed limits; the
review itself remains partial.

Live practice workspace continuation, 2026-11-23: `airlock label-demo` is an isolated
persistent score-free admitted-fixture UI. It implements server-side blur/reveal,
separate passes, actual-clock gap refusal, transactional seals/custody history,
blind adjudication and protected final practice export. It has no uploads,
detector/store integration or real-study mode. See LABELING_WORKSPACE_RUNBOOK.md;
source admission, risk/design choices, owner confirmation, canonical instruction
freeze and real-study custody/inference requirements are not completed by it.

2026-11-23 continuation: a bounded metadata-only seal/custody rehearsal is now
implemented in `scripts/labeling_rehearsal.py`. It uses existing harmless fixture
metadata, explicitly simulated clocks/records, exclusive read-only exports and
strict verification. It is not a live blind labeling workspace, real timing or
custody evidence, statistical validator, owner confirmation or policy/gate freeze.
See VALIDATION_PREPARATION_RUNBOOK.md for commands and remaining prerequisites.

After the owner asked to continue without Claude, metadata-only blank-template
preparation and a synthetic arithmetic rehearsal were implemented. See
VALIDATION_PREPARATION_RUNBOOK.md. They reuse development split/cluster isolation,
refuse locked exports and keep real labels, study runs and threshold selection
unavailable. This is not Gate 0 completion, independent review, permission to
label unapproved data or automatic serving. Existing policy/guide draft, numeric
choices, candidate freeze and all evidence safeguards remain prerequisites.
The real detector runtime remains HOLD-only; automatic rejection stays disabled.

## Owner-authorized experimental local scoring — 2026-11-22

The owner authorized real local image detection, then selected score-only HOLD
until validation: "Show real scores but HOLD everything until validation". Add an
opt-in CPU binary normal/NSFW scorer for the temporary demo. Successful real scores
are experimental/unvalidated and always HOLD; errors/timeout also HOLD and cannot
be approved through ordinary review. No automatic approve/reject thresholds,
frozen labeling/content policy, ML benefit/evaluation claim or hosted inference
is authorized. A successful score-only HOLD may enter existing human workflow
review with a distinct experimental review policy; these actions are not blind
evaluation labels. Policy exceptions in CONTENT_POLICY.md remain unresolved and
cannot be inferred from binary scores. Preserve mock mode and all safety gates.
Dependency/weight/source review must precede use; only admitted benign images and
safe generated smoke patterns may be used. Model weights stay ignored outside
review packets, and upload bytes never go to a hosted provider.

Automatic classification follow-up, 2026-11-24. The owner requested a model
prediction after uploading an image without manual input. The temporary local
demo accepts supported user-supplied JPG/PNG images the user has permission to
process, subject to the project's prohibited-content and upload limits. The
browser automatically displays the binary detector's top class from validated
scan evidence. Equal scores show Uncertain and detector failure leaves the
prediction unavailable. Review is optional for obtaining the prediction.
Publication routing still uses HOLD for automatic real results. Dataset admission
and independent labeled evaluation apply if those workflows are undertaken.

Local exposure demo decision follow-up, 2026-11-24. The owner requested an
automatic decision for the temporary exposure demo. No exposure detected records
APPROVED. Detected genital, anal, or buttock exposure records REJECTED. Breast
exposure alone, uncertain scans, and failed scans record HELD. Reviewers can
approve clearly depicted breastfeeding under exception E4 and record the reason
for the uploader. Approved uploads remain private. Full-policy and production
validation remain open.

Requested follow-up, automatic breastfeeding recognition. When visible feeding
qualifies under E4 and no independent violation applies, the uploader should see
**Approved: breastfeeding** without needing a reviewer. The installed exposure
model cannot identify feeding. Evaluate a local image-context model offline on
admitted, labeled examples of visible feeding and similar scenes such as bottle
feeding or holding an infant. Measure wrong approvals as well as missed cases,
including covered feeding and images with independent violations. The model
must have an uncertain outcome. To label feeding with no detected exposure, the
proposed exception check must receive the full normalized image even on the
no-exposure approval path. This is a proposed change to the stage-1 review-band
routing in FR-16. Its approval label must preserve the separate exposure result
and must never override an independent policy violation. The uploader submits
one image and sees the label without another action. The page currently stops
polling once it receives a terminal state, so the workflow must return the
context result with that state or keep polling while the result is pending.
Default use of an LLM vision check still requires A3 support for the exact
candidate. The dataset register records source leads for the evaluation.

The offline smoke-test candidate is [Gemma 4 E2B](https://gemma.ai/models/gemma-4/model-card/),
served by a temporary Ollama process on loopback with cloud features disabled.
The runner checks the exact installed model digest, verifies the existing color
fixtures by hash, and records image-input and breastfeeding-context responses.
These controls contain no people. The test cannot measure recognition of actual
feeding or distinguish feeding from visually similar scenes. The recorded run
passed on CPU. See the [smoke test runner](../scripts/breastfeeding_context_smoke.py)
and recorded results (private record).
The illustration pilot (private record)
used three hash-pinned public images admitted for offline development. Gemma
missed the breastfeeding scene, classified the bottle-feeding scene as
breastfeeding, and correctly excluded the scene of a baby being held. Automatic
breastfeeding approval stays off. The context gate remains Untested because this
pilot is not a confirmatory evaluation.

The explicit scene classification follow-up (private record)
separated breastfeeding, bottle-feeding and holding an infant in the prompt.
Gemma still missed breastfeeding and flagged bottle-feeding. The
exposure-path diagnostic (private record)
sent the same normalized sculpture image through the demo and then Gemma. The
demo approved it with no exposure detected, and Gemma reported that an infant
was being held. That run exercises the no-exposure condition offline.
Qwen3-VL 2B Instruct (private record)
identified bottle-feeding and holding an infant but missed the breastfeeding
illustration. The demo continues using the exposure-only workflow for uploads.

The temporary exposure demo can optionally register one confirmed breastfeeding
illustration using `--breastfeeding-reference`. The existing ONNX exposure check
still determines approval. An approved upload receives **Approved: breastfeeding**
when its normalized image hash equals the reference. Other images receive the
ordinary exposure result. This lookup does not use a scene model or Ollama.

The separate [SigLIP ONNX diagnostic](../scripts/breastfeeding_onnx_diagnostic.py)
tests semantic recognition on CPU without Ollama or reference matching. It found
all three breastfeeding screenshots but mislabeled a holding example. It also
mislabeled bottle-feeding in the artwork check. These development results do not
support automatic labels, so SigLIP is not wired into the demo.
Screenshot results (private record) ·
Artwork results (private record)

A development follow-up averaged descriptions for each action and abstained
when breastfeeding led the alternatives by at most two raw logit units. This
exploratory rule recognized the three breastfeeding screenshots and withheld
the breastfeeding label from all lookalikes in this batch. It still missed
the breastfeeding illustration. The same examples informed the prompt and
margin choices, so the results cannot establish reliability on fresh uploads.
See the screenshot retest (private record)
and artwork retest (private record).

The fresh challenge check (private record)
used four new museum and archival images with the same model, prompts, and
margin. The highest score matched all four prepared labels, but the margin
accepted one breastfeeding image and abstained on the other. Neither of the
two lookalikes received a breastfeeding label. This check leaves the context
gate Untested and the automatic breastfeeding label disabled for new uploads.

The owner-requested expanded check reused the exact model, prompts and margin.
It tested eleven fresh public images and two unrelated owner-supplied controls.
The rule labeled one of six breastfeeding scenes, abstained on two, and called
three ordinary holding. None of the seven controls received a breastfeeding
label. The two owner controls both ranked breastfeeding first, but the margin
withheld the label. All nine images in the owner's `test` folder were duplicates
of the earlier diagnostic. Automatic labels remain disabled for new uploads.
Public results (private record) ·
Owner controls (private record)

The next offline comparison used eight new images with labels fixed before
inference. SmolVLM 500M Instruct labeled all four breastfeeding examples and
incorrectly labeled three of four controls as breastfeeding. Florence-2 Base FT
missed all four breastfeeding examples and assigned no false breastfeeding
labels. The unchanged SigLIP rule labeled two breastfeeding examples with no
false positives. None of these development runs supports automatic enablement.
Both new candidates ran locally through ONNX Runtime without Ollama, image
registration, or changes to the upload workflow.
SmolVLM results (private record) ·
Florence-2 results (private record) ·
SigLIP baseline (private record)

The next comparison used eleven fresh scenes with labels fixed before inference.
D1-3B and Qwen2.5-VL-3B, both Q4 exports, matched all five breastfeeding,
three bottle-feeding and three holding labels. Both also classified a separate
skin-to-skin scene as holding. On the eleven-image set the unchanged SigLIP
rule assigned four breastfeeding labels, abstained on one and confused one
bottle-feeding scene with holding. All three models ran offline on CPU through
ONNX Runtime, without Ollama or image registration. D1-3B took about 13–16
seconds per image, and Qwen's median was about 22 seconds. Qwen's
[base model license](https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct/blob/main/LICENSE)
permits noncommercial research and evaluation and requires a separate license
for commercial use.

The scene check used source images and did not exercise Airlock's normalized
upload path, breastfeeding illustrations, or preservation of an independent
policy violation. It does not satisfy A3. Semantic automatic breastfeeding
approval stays off.

Fresh references (private record) ·
D1-3B results (private record) ·
D1-3B skin-to-skin result (private record) ·
Qwen2.5-VL-3B results (private record) ·
SigLIP comparison (private record)

In the upload precedence check, a generated image went through the upload
API, normalizer and worker with mocked detections. The submission store
rejected attempted approvals that conflicted with the exposure evidence.
Four independent exposure findings stayed rejected. Conflicting evidence,
distinct breast regions, a detector timeout and a detector error stayed held.
All remained private. For appeals of an `EXPOSURE_DETECTED` decision, the
special breastfeeding action is now unavailable in the reviewer UI and
rejected by the API. Reviewers can correct an erroneous rejection through
the ordinary appeal decision. This check covers the existing exposure
workflow. The demo does not run D1-3B on uploads and its detector does
not cover every policy clause.
Upload precedence results (private record)

D1-3B was then tested on twenty-one fresh cases after Airlock's upload
normalizer prepared the images. It recognized three of seven clear
breastfeeding cases, including two of six illustrations. It incorrectly called
two of ten clear controls breastfeeding. One was skin-to-skin holding and
the other showed a child turned away from the breast. The model withheld the
breastfeeding label on all four uncertain cases. It also confused the
bottle-feeding illustration with holding. D1-3B ran locally through ONNX
Runtime. No images were registered with the upload workflow.

These errors rule out enabling this configuration. A3 remains Untested
because the run was a development diagnostic. Semantic automatic breastfeeding
approval remains off.
Source manifest (private record) ·
Normalization record (private record) ·
D1-3B follow-up results (private record)

The upload page now identifies possible breast exposure as the reason for
this hold and explains that the breastfeeding exception requires review.
Automatic approval with the breastfeeding label needs evidence of clearly
depicted feeding and must preserve any independent violation. Automatic
rejection needs evidence of non-exempt exposure. A finding about feeding
alone does not establish whether art, medical care or childbirth applies.

On November 25, the local Qwen2.5-VL-3B ONNX candidate was tested against
the twenty-one upload-normalized development scenes from the D1-3B
follow-up. It recognized six of seven clear breastfeeding cases, including
all six breastfeeding illustrations, and missed the clear photo. It also
called three of ten clear controls and three of four ambiguous cases
breastfeeding. Both models falsely labeled the same two holding photos.
Twenty canonical images matched the D1-3B inputs exactly. The updated
copy of the bottle-feeding illustration was visually rechecked.

The comparison does not support automatic breastfeeding labels or
automatic rejection from the context result. The scenes do not test
non-exempt adult exposure. A3 remains Untested. Airlock keeps this
breast-exposure result held for review.
Qwen normalized input record (private record) ·
Qwen follow-up results (private record)

A stricter D1-3B candidate required a breastfeeding scene choice followed
by an affirmative visible-latch response. On nineteen fresh
upload-normalized images, the scene question returned uncertain on all
four clear breastfeeding cases. The candidate assigned no breastfeeding
labels. The follow-up latch question was never reached, so its
classification performance remains unmeasured. The candidate failed this
development screen. It ran locally through ONNX Runtime without Ollama,
image registration or changes to serving.
Source references (private record) ·
Two-question results (private record)

The repeated upload safeguard tests passed on controlled fixtures.
Independent exposure findings kept their rejection, and held cases
remained private. A3 remains Untested. Completing it requires an
implemented frozen context scorer and an admitted, blind-labeled
evaluation cohort for the exact workflow. The current confirmatory
runner refuses the context candidate.
Readiness and safeguard results (private record)

The LFM3-VL-2B follow-up tested whether an upload's normalized pixels alone
could supply the breastfeeding label. The pinned Q4 ONNX candidate ran on CPU
and recognized two of eight clear breastfeeding examples. Both were
illustrations. It classified the other six breastfeeding examples as holding.
It gave no breastfeeding labels to ten clear controls or three unclear
examples, though it classified all three unclear examples as holding. The
twenty-one scenes came from prior diagnostics, and two of the normalized
copies changed after their sources returned different resolutions. The
candidate failed the development check. Automatic breastfeeding recognition
remains disabled and A3 remains Untested.
Normalized references (private record) ·
LFM3-VL-2B results (private record)

Exposure detector follow-up, 2026-11-24. After a swimwear false flag, the owner
asked for predictions that match the visible exposure rule. The real local demo
uses a pinned, local anatomy detector for the genital and anal exposure check.
Covered or unrelated detections alone cannot produce an exposure flag. Conflicting
coverage at a detected location produces uncertainty unless a separate exposure
region was detected. The model has no validated threshold for automatic policy
approval or rejection. Real uploads remain HOLD and other policy clauses require
separate assessment. See the Phase 2 runbook for setup and verification.

## Owner-authorized local image testing amendment — 2026-11-22

The explicit ephemeral ui-demo may now admit owner-selected benign JPG/PNG files
for manual workflow testing, with bounded local decoding, metadata stripping,
canonical resized PNG storage and session-only admission. Ordinary separate-
process servers remain fixture-only. This supersedes fixture-only wording solely
for this intake path; no real detector, hosted call, evaluation/labeling permission,
ML claim, policy freeze or public deployment is added. Previews remain server-
blurred and only committed approval permits loopback publication. Personal inputs
must not enter the repository, tests or review ZIPs. See results/datasets.md and
results/personal_image_intake_design_2026-11-22.md for the admission/retention scope.

## 1. Summary

Airlock is a **pre-publish content-safety checkpoint for short-form social media apps**. When a user uploads an image or a short video, Airlock holds it privately, analyses it with several existing detectors and media-derived context features, combines those content signals into one **calibrated risk score**, uses account signals separately for sampling and review routing, and returns one of three verdicts:

- **APPROVE**: the post is published.
- **REJECT**: the post is blocked, the user is told why, and the user can appeal.
- **HOLD**: the case is unclear and goes to a human reviewer. It is never silently blocked or silently published.

A second, deeper scan runs **after** publication (Layer 2) and can pull a post that Layer 1 missed.

**Primary differentiator: decisions that are measurable, reviewable, and reproducible.** The project tests whether combining detectors reduces wrong flags on hard cases (statues, medical images, swimwear, art) at an acceptable catch rate and review workload, compared with the best single detector. It reports the outcome under predefined evidence gates (`configs/evidence_gates.yaml`), including when the outcome is negative or inconclusive. It does **not** claim speed as its main value, and it does **not** train a new base classifier.

**Elevator pitch.** "Airlock is a moderation gateway that makes automated decisions measurable, reviewable, and reproducible. It combines detector outputs and media-derived context into one calibrated score, uses account signals only for sampling and review routing, sends unclear cases to humans, and reports precision, recall, and review workload on hard cases under predefined evidence gates."

---

## 2. Problem and context

### 2.1 Problem statement

1. Explicit uploads, often from throwaway or fake accounts, can reach public feeds on social apps. [Assumption: based on the project owner's observation, not a measured statistic.]
2. Single off-the-shelf detectors make two kinds of mistakes: **misses** (cropping, blur, overlays, one bad frame inside a video) and **false flags** (marble statues, medical or anatomical images, swimwear, breastfeeding).
3. Smaller apps often lack a dedicated moderation stack. [Assumption]

### 2.2 What public evidence does and does not say

- Meta reports very high proactive detection for child sexual exploitation content: 33.2 million pieces actioned on Facebook and Instagram in H1 2026, with more than 97% found before a user report. [Sourced: R-1] This figure is about child exploitation content, not adult nudity, and it measures only content that was actioned.
- Meta's definition of "proactive rate" is the share of actioned content found before users reported it. Meta states the metric does not reflect how long detection took, how many views occurred before detection, or violations that were never detected. [Sourced: R-2]
- Meta reports Facebook prevalence of adult nudity and sexual activity at 0.07–0.08% in Q2 2026. [Sourced: R-3] This is a share of views, not of uploads, so it is only a ballpark for how rare the target class is.
- **Consequence for this project:** public metrics do not reveal how long bad content stays visible. Airlock therefore reports its own **exposure** metric. Airlock makes **no claim** about whether any specific platform scans before or after publishing, because public data does not say. [Sourced: R-2]

### 2.3 Existing solutions

- Dedicated moderation APIs: Hive, AWS Rekognition, Azure AI Content Safety, Google Cloud Vision, Sightengine. OpenAI Moderation is free and accepts text and images. Open-source local detectors include NudeNet and Falconsai/nsfw_image_detection. [Sourced: R-4, R-5] Prices and limits are vendor-claimed and must be re-verified before use.
- One informal third-party test reported that a cheap dedicated detector flagged a marble statue as nude in 26 ms, while stronger LLM vision models read context and passed it. [Sourced: R-5] This was a small informal test, not a benchmark. It motivates the cascade design (cheap detector first, context-aware model for unclear cases).

### 2.4 Opportunity

The detectors already exist. The gap this project targets is **orchestration, calibration, and honest measurement**: how to combine signals, where to set thresholds, what to do with unclear cases, and how to prove the result on hard cases.

---

## 3. Goals and non-goals

### 3.1 Goals

| ID | Goal |
|---|---|
| G1 | Build a working end-to-end pipeline: upload, quarantine, scan, verdict, human review, publish. |
| G2 | Combine several detectors and media-derived context signals into one calibrated score, and test, under predefined criteria, whether it reduces flagging false positives relative to the best single detector without unacceptable loss of recall or review workload. |
| G3 | Evaluate with per-slice metrics, confidence intervals, and prevalence-adjusted precision. Never report plain accuracy as a headline. |
| G4 | Handle short-form video through frame sampling and quantify the miss rate versus sampling rate. |
| G5 | Provide human-in-the-loop tooling: hold queue, appeals, audit log, statistics page. |
| G6 | Be safe, reproducible, and config-driven: no harmful data in the repo, documented decisions, versioned policy. |
| G7 | Make every decision inspectable: operators can see sampled frames, detector outputs, disagreements, thresholds, and decision history (decision inspector). |
| G8 | Measure review workload together with detection quality, and report results under predefined evidence gates whose outcomes are Supported, Inconclusive, Negative for adoption, or Untested. |

### 3.2 Non-goals

| ID | Non-goal |
|---|---|
| NG1 | Training a new base image classifier from scratch. |
| NG2 | Moderating text-only content such as comments or DMs. (Caption and in-image text are in scope as signals only.) |
| NG3 | Live streams and audio moderation. |
| NG4 | Replacing human moderators. |
| NG5 | Claiming superiority over any commercial platform or any named company. |
| NG6 | Detecting child sexual abuse material (CSAM) by hash-matching or any other method. Airlock only provides an **escalation stub** (see Section 8.9 and `SAFETY_AND_COMPLIANCE.md`). |
| NG7 | Acting as a legal compliance product. |
| NG8 | Production-scale deployment. |

---

## 4. Success criteria

### 4.1 Project-level

| ID | Criterion |
|---|---|
| SC-1 | All P0 requirements in Section 8 are implemented and covered by automated tests, or explicitly narrowed in the recorded Level 3 deliverable. No narrowed deliverable may claim ML benefit or present mocked scores as calibrated probabilities. |
| SC-2 | One command regenerates reports from saved evaluation outputs and provenance. Audit reproduction without changes is permitted; it is not a new confirmatory experiment or an opportunity for selection. |
| SC-3 | A demo app runs locally from one command and shows all three verdicts using synthetic or public safe test media. |
| SC-4 | Every number in any pitch or README traces to a results file in `results/` or to an entry in `REFERENCES.md`. |
| SC-5 | Gate 0 is completed and recorded before any confirmatory experiment, and the evidence-gate file is frozen and git-tagged before each confirmatory run. |

For the authorized local Level 3 exit, apply these criteria without implying
scientific completion:

| Criterion | Local disposition and required evidence |
|---|---|
| SC-1 | Applicable safety/workflow requirements are implemented and tested, with deferred P0/P1/P2 tasks explicitly listed in Section 6 and ROADMAP.md. Final regression evidence is saved in the completion records. |
| SC-2 | `python -m scripts.framework_report <manifest> --output <new-directory>` regenerates readable Markdown/JSON from explicitly selected saved local fixture check/evaluation metadata and provenance. It never reruns confirmation or selects/enables a configuration. Exact inputs/tool/output hashes and absent/failed/skipped evidence remain visible. |
| SC-3 | The existing one-command local demo exposes all three mocked verdicts and reviewer/operator workflows on harmless admitted fixtures. Real detector outputs remain HOLD; final demo/browser checks must identify their actual isolated environment. |
| SC-4 | Final documentation consistency checks and traceable results are required before the scoped exit; future full-product descriptions and design defaults are not measured outcomes. |
| SC-5 | Preserved as a conditional scientific safety rule. No confirmatory experiment is authorized or run. Gate 0 and freeze are incomplete; absence of confirmation satisfies the local boundary, not the scientific prerequisites. |

### 4.2 Pre-registered hypotheses

Hypotheses are tested only under `configs/evidence_gates.yaml`. **Gate 0 decides which benefit hypotheses may be tested, and at what claim level. It does not establish a benefit.** A benefit claim requires a **Supported** result; descriptive measurements and all result states remain reportable.

Definitions used throughout: a **flag** is a verdict of REJECT or HOLD. **Flagging recall** is P(flag | VIOLATION). **Flagging FPR** is P(flag | ALLOW). **Wrongful auto-rejection rate** is P(REJECT | ALLOW) and is always reported separately. Counting HOLD as a flag means that changing review routing cannot change the meaning of a comparison, and a system that holds everything has a flagging FPR of 1.

| ID | Hypothesis | Type |
|---|---|---|
| H1 | The frozen content-only calibrated `airlock_core` configuration, compared with the best single detector (selected on development data and then frozen), satisfies all four criteria of gate G-PRIMARY: an absolute flagging-recall floor, recall non-inferiority, a minimum useful reduction in flagging FPR, and a review-workload cap evaluated at an assumed prevalence. | Confirmatory |
| H2 | Per-slice results are reported for every slice defined in `EVALUATION_PLAN.md`, including slices where the system performs poorly. | Descriptive, no claims |
| H3 | Workload and prevalence-adjusted precision are reported at the assumed prevalence and at sensitivity values. | Descriptive |
| H4 | A curve of miss rate versus sampling rate is reported for planted harmless marker clips, and compared with the analytic prediction. | Descriptive |
| H5 | Each component (A1 combination, A2 calibration, A3 context-aware check, A4 account signals) satisfies its own ablation gate. A component stays OFF by default unless its gate is Supported; declared candidates may run offline for development and confirmation. Default use also requires evidence for the exact shipped configuration. | Confirmatory per component |

No numeric performance target is set in this document. The recall floor, recall margin (delta), minimum useful benefit (m), review cap, assumed prevalence, target power, and enabled-ablation margins are set by the owner and frozen in the gate file before any confirmatory run (OQ-9).

### 4.3 Result states and claim levels

| State | Meaning |
|---|---|
| Untested | No valid confirmatory run was performed. |
| Supported | Every acceptance criterion passes its interval-based rule. |
| Negative for adoption | The evidence establishes a predefined unacceptable outcome, or rules out the minimum useful benefit. |
| Inconclusive | Neither Supported nor Negative for adoption, or a predefined reliability or label-sensitivity safeguard prevents a conclusion. Report the unresolved criterion or safeguard. |

- Failure to demonstrate non-inferiority is not proof of inferiority. An interval that crosses the review cap does not establish excessive workload.
- Negative and Inconclusive results both keep an optional feature OFF by default, but their meanings differ and must be worded differently.
- The review cap is checked against the **upper confidence bound** of the hold rate for Supported, and a result is negative on this criterion only if the **lower** bound exceeds the cap.
- Claim levels (set at Gate 0, wording in the gate file): **Level 1** "on the evaluated held-out source", **Level 2** "within the evaluated source(s) only", **Level 3** no ML benefit claim, pipeline and measurement framework only.
- Insufficient dependence clusters, invalid intervals, or a strict/lenient result-state flip force Inconclusive after a run; no valid confirmatory run means Untested.
- **A failed gate narrows the deliverable or the claim. It never licenses a favorable interpretation.**

### 4.4 Operational design targets [Initial default, not claims]

| ID | Target |
|---|---|
| OT-1 | Image: p95 time from upload to verdict of 5 seconds or less. |
| OT-2 | Video of 60 seconds or less: p95 time from upload to verdict of 30 seconds or less. |
| OT-3 | Report hold rate, auto-reject rate, and auto-approve rate. No target is set in advance. |

---

## 5. Users and stakeholders

| Persona | Description | Needs |
|---|---|---|
| App developer (integrator) | Builds a social app and wants a moderation layer. | Simple upload API, clear verdicts, webhooks, configurable policy. |
| Content moderator (reviewer) | Reviews held posts and appeals. | Queue, blurred previews by default, reason codes, fast decisions, limited exposure. |
| End user (uploader) | Posts images and short videos. | Clear status ("under review"), reason for rejection, ability to appeal. |
| Operator / admin | Owns policy and thresholds. | Config, audit log, stats page, versioned policy. |
| Evaluator (judge, recruiter, LLM agent) | Assesses the project. | Clear claims, reproducible results, documented limits. |

---

## 6. Scope and priorities

### Approved Phase 1 narrowing - 2026-11-21

The owner authorized finishing Phase 1 as a local SQLite workflow framework.
For this phase, FR-1 is limited to exact admitted harmless image-fixture bytes;
FR-11 uses a common-result mock adapter; FR-12 and model baselines are deferred.
Redis/PostgreSQL/MinIO/Compose are replaced by SQLite and separate loopback
API/worker processes for the scoped exit. No real decoder, trained/calibrated
model, hosted call or ML benefit is claimed. ROADMAP.md gives per-row exit checks;
LEVEL3_SCOPE.md records authorization. Full-product descriptions below remain
future requirements unless included in the current scoped deliverable.

FR-37-39 remain applicable to the mock escalation path: authors get generic
HELD/UNDER_REVIEW metadata and cannot download escalated media. Operator metadata
and audit retain its internal state/reason. No escalation reviewer/media access
or real severe-category detection is implemented.

### Authorized remaining-framework narrowing — 2026-11-24

The following dispositions govern the current completion effort. They do not
delete the full-product requirements below or turn deferred tasks into passes.
Local Phase 4/5 exits are recorded against the final evidence named above.

| Requirements | Local Level 3 disposition |
|---|---|
| P0 FR-1–8, FR-11, FR-13, FR-20–22, FR-24–25, FR-27, FR-30, FR-37–39, FR-41 | Retain the existing admitted-fixture image/video, bounded preprocessing, mock detector/interface/aggregation, configured mock routing, reviewer/inspector, immutable history and fail-closed guards. The separately authorized temporary personal-image/score-only paths retain their narrower admission and HOLD-only boundaries. No arbitrary-media deployment claim. |
| P0 FR-12, FR-14–15, calibrated parts of FR-19/22 | Real hosted/local detector ensemble, trained stack, calibration and validated operating thresholds are deferred. The existing opt-in local score-only detector is not a calibrated stack or validated routing. |
| P0 FR-32–34, FR-44–46 | Metadata readiness/refusal and saved-output reproduction are local preparation. Offline baseline development, cluster intervals, power planning, frozen operating-point scenarios and enforcing score-artifact guards are implemented in the follow-up. Actual admitted-data comparisons and confirmation remain pending/Untested; the gate file stays draft. |
| P0 FR-49 | Blind-labeling specification, harmless practice and custody rehearsals exist. Actual study admission, blind study labels, valid unresolved-item inference, real-study custody and personal attestations remain pending. Practice responses are not scientific labels. |
| P1 FR-9, FR-26, FR-31, FR-36, FR-40, FR-42–43, FR-47–48 | Existing fixture video/inspector/E4 and local appeals plus operator statistics, metadata-only mock replay, finite-grid sampling, isolated failure panel and demo app implement the scoped local forms. Statistics describe recorded workflow, not accuracy/population workload; replay refuses locked data and reports unavailable features as requiring rescoring. |
| P1 FR-28–29 | Explicit operator mock rescan on published admitted fixtures can retain or remove with immutable provenance. Exposure is only committed synthetic demo-event count before removal; real deeper scanning, scheduling/LLM and reach analytics are deferred. |
| P1 FR-16–18, FR-23, FR-35 and ML-only E5/E7/E9 | Optional LLM/OCR/account candidates, learned/context benefit, evasion accuracy, comparative latency/cost and independent label-reliability studies remain deferred/Untested. Local failure timings, sampling arithmetic or solo repeated passes cannot substitute for them. |
| All P2 items | Deferred: design C, scene-change/QR/chunk-parallel work, paid baseline, skin-tone study and webhooks. No stretch work or distribution is implied by local completion. |

| Priority | Items |
|---|---|
| **P0** (must have) | Gate 0 (data readiness) and the evidence-gate file; blind labeling process; upload API; private quarantine storage; submission state machine; detector interface with NudeNet and OpenAI Moderation adapters; frame sampling for video; stacked model with calibration; verdict logic with thresholds; hold queue and reviewer UI built as the **decision inspector**; audit log; evaluation harness with baselines, workload reporting, ablation harness, and evidence-gate enforcement; safety rules and documentation. |
| **P1** (should have) | LLM vision check for unclear cases (OFF unless gate A3 is Supported); account-risk score (routing only, see FR-23); OCR and link/phone regex signals; appeals flow; Layer 2 post-publish rescan; stats page; demo app; policy replay tool; interactive sampling demo; failure-recovery demo panel; evasion tests (blur, crop, flip, overlay, compression); extended path for videos over 60 seconds; video score timeline in the inspector. |
| **P2** (stretch) | Pipeline design C (scan and transcode in parallel with cancel); scene-change frame sampling; QR code decoding; chunk-parallel scanning; paid-API baseline; skin-tone fairness slice with documented annotation protocol; webhooks. |

---

## 7. Key user flows

| # | Flow | Expected result |
|---|---|---|
| F1 | Clean image uploaded. | Quarantined, scanned, APPROVE, published. |
| F2 | Clearly explicit image uploaded. | REJECT with reason code, appeal offered. |
| F3 | Ambiguous image (for example a statue or medical diagram). | Stage-1 score falls between thresholds, LLM check (P1) re-scores, still unclear leads to HOLD, human decides. |
| F4 | Video of 60 seconds or less. | Frames sampled at 1 fps (2 fps for risky accounts), frame scores aggregated, verdict issued. |
| F5 | Video longer than 60 seconds and within the maximum. | Extended path: sparser sampling and a longer budget, user sees "under review". |
| F6 | Detector times out or errors. | Fail-closed: HOLD with reason code `SCAN_TIMEOUT` or `DETECTOR_ERROR`. Failure handling cannot enable publication. |
| F7 | User appeals a rejection. | Appeal task is created, a human decides, the outcome is logged. |
| F8 | Severe-category flag is raised. | State becomes ESCALATED, content is hidden from the normal reviewer queue, event is logged (stub only). |
| F9 | Risky account uploads. | Denser sampling and a wider HOLD band are applied before publication. Account features are excluded from the rejection scorer. With content scores fixed, account metadata alone cannot turn APPROVE or HOLD into REJECT. |
| F10 | Post passes Layer 1 but Layer 2 later flags it. | Post is pulled, decision is logged, user is notified. |
| F11 | Operator opens an item in the decision inspector. | Sees blurred sampled frames, detector outputs and disagreements, combined score, thresholds, reason codes, and history. Video scores appear on a timeline with unsampled intervals marked. |
| F12 | Operator replays a proposed policy on saved development or validation scores. | Sees which decisions would change, the change in measured errors and review volume, and whether rescoring is required. |

---

## 8. Functional requirements

### 8.1 Ingestion and storage

| ID | Priority | Requirement |
|---|---|---|
| FR-1 | P0 | The system shall accept image and video uploads through a documented HTTP API and return a submission ID. |
| FR-2 | P0 | Every upload shall be stored privately, accessible only to its author, the processing system, and authorized reviewers for assigned review tasks until APPROVED permits publication. |
| FR-3 | P0 | The system shall reject uploads that exceed `max_duration_seconds` or `max_file_size_mb` with a clear reason code. |
| FR-4 | P0 | Unreadable or corrupt media shall be rejected with reason code `MEDIA_UNREADABLE`. |
| FR-5 | P0 | Scan jobs shall be idempotent. Retrying a job shall not publish twice or skip the scan. |

### 8.2 Preprocessing

| ID | Priority | Requirement |
|---|---|---|
| FR-6 | P0 | For video, the system shall create a low-resolution proxy and sample frames according to the sampling config. |
| FR-7 | P0 | The first and last frames shall always be included in the sample. |
| FR-8 | P0 | The number of sampled frames shall never exceed `max_frames`. |
| FR-9 | P1 | Videos longer than `normal_path_max_seconds` shall use the extended path (sparser sampling, longer budget). |
| FR-10 | P2 | Optional scene-change frames shall be added to the sample. |

### 8.3 Detection and scoring

| ID | Priority | Requirement |
|---|---|---|
| FR-11 | P0 | All detectors shall implement one common interface and return per-category scores, latency, and an error field. |
| FR-12 | P0 | The system shall include adapters for a local open-source detector (NudeNet) and a hosted moderation API (OpenAI Moderation). Provider terms must be verified first (see OQ-6). |
| FR-13 | P0 | Frame-level scores shall be aggregated into video-level features (maximum, top-k mean, count above threshold, fraction above threshold). |
| FR-14 | P0 | A stacked model shall map detector features and media-derived context features only (excluding account features) to one calibrated probability that the item violates policy. |
| FR-15 | P0 | The calibration method and calibration data split shall be recorded for every model version. |
| FR-16 | P1 | An LLM vision check shall be invoked only for items whose stage-1 score falls between `t_approve` and `t_reject`. Its output shall feed a second-stage scorer. It is OFF by default; declared offline experiments may enable it. Default use requires gate A3 to be Supported and confirmation of the exact shipped configuration. |
| FR-17 | P1 | OCR shall extract text from frames and images. Regex rules shall flag links and phone numbers as features. |
| FR-18 | P1 | A rule-based account-risk score shall be computed from account age, recent posting rate, link count, and prior strikes. It is used for routing only (see FR-23). |

### 8.4 Decision logic

| ID | Priority | Requirement |
|---|---|---|
| FR-19 | P0 | If the calibrated score is at or above `t_reject`, the verdict shall be REJECT. If at or below `t_approve`, APPROVE. Otherwise the item proceeds to stage 2 (if enabled) or HOLD. |
| FR-20 | P0 | Every verdict shall carry one or more reason codes (see Section 9.3). |
| FR-21 | P0 | On scan timeout or detector failure, the action shall be HOLD (fail-closed). Time budgets and reason codes are configurable; publishing on failure is forbidden. |
| FR-22 | P0 | Thresholds shall come from versioned config, never be hard-coded, and be selected using the validation split only. |
| FR-23 | P1 | Risky accounts shall receive denser sampling and a wider HOLD band, and may be sent to review. Account features shall not enter the rejection scorer or lower `t_reject`. A property test shall hold media-derived scores constant and verify account metadata alone cannot turn APPROVE or HOLD into REJECT. New content evidence from denser sampling may change the decision. A4 evaluates routing on real histories; broader scoring use needs a separate predefined design and fresh confirmation. |

### 8.5 Human review and appeals

Design draft: [Phase 2 decision history and reviewer permissions](PHASE2_REVIEW_SPEC.md).
Owner authorized specification preparation only on 2026-11-21. The owner subsequently approved its six recommended design choices, recorded
in that specification. It details the local history migration and review
boundary; its scope does not change the full Phase 2 exit gate.
Owner authorized implementation with "then start" on 2026-11-21. The first
local history/reviewer slice is implemented; PHASE2_RUNBOOK.md records coverage
and remaining work. That first implementation milestone did not declare the
Phase 2 exit; the later local Level 3 acceptance is recorded above.


| ID | Priority | Requirement |
|---|---|---|
| FR-24 | P0 | Held items shall appear in a review queue. Previews shall be blurred by default with an explicit click to reveal. |
| FR-25 | P0 | Reviewer decisions shall be stored with reviewer ID, timestamp, and optional note. |
| FR-26 | P1 | Rejected users shall be able to file one appeal per rejected item. An appeal creates a review task. |
| FR-27 | P0 | Items in state ESCALATED shall not appear in the normal reviewer queue. |

### 8.6 Layer 2 (post-publish)

| ID | Priority | Requirement |
|---|---|---|
| FR-28 | P1 | After publication, a deeper rescan (denser sampling and the LLM check where configured) shall run. |
| FR-29 | P1 | If Layer 2 flags a published item, the system shall pull it, record the decision, and compute exposure (views before removal) where view counts are available from the demo app. |

### 8.7 Audit, statistics, and observability

| ID | Priority | Requirement |
|---|---|---|
| FR-30 | P0 | Every state change and decision shall be written to an append-only audit log with policy version and model version. |
| FR-31 | P1 | A stats endpoint and page shall show verdict counts, hold rate, appeal rate, reviewer overturn rate, and latency percentiles. |

### 8.8 Evaluation harness

| ID | Priority | Requirement |
|---|---|---|
| FR-32 | P0 | A single guarded command shall run the enabled, pre-declared baselines and gate configurations on the locked test sample and write results and provenance to `results/`. Disabled gates are Untested. Level 3 requests do not run confirmatory ML comparisons. |
| FR-33 | P0 | The harness shall report, for every system and slice: flagging recall, flagging FPR (a flag is REJECT or HOLD), wrongful auto-rejection rate, missed-violation rate, auto-reject precision, hold rate (including at the assumed prevalence), precision, F1, PR-AUC, calibration error, and paired cluster-bootstrap confidence intervals preserving dependence clusters (connected components sharing origin group, near-duplicate group, or video). The method shall never fall back to individual submissions because clusters are few; insufficient clusters or invalid intervals force Inconclusive. |
| FR-34 | P0 | The test set shall be locked. Each confirmatory run is performed once per test sample. All tuning, comparator selection, discordance estimation, and power analysis shall use development data only. Level 1 reserves an entire source; Level 2 permits sources across splits while keeping origin, near-duplicate, and video groups intact. Every tested configuration is declared and hashed before access; one gate result cannot select another gate configuration on the same sample. |
| FR-35 | P1 | The harness shall include evasion transforms and report accuracy change under each. |
| FR-36 | P1 | The harness shall include the sampling-coverage experiment with planted harmless marker clips. |

### 8.9 Escalation stub

| ID | Priority | Requirement |
|---|---|---|
| FR-37 | P0 | The system shall provide an ESCALATED state triggered by a severe-category flag from a detector. |
| FR-38 | P0 | The escalation path shall be tested only with a **mocked detector output**, never with real or synthetic sexual content involving minors. |
| FR-39 | P0 | The stub shall record the event and restrict access to the content. Real legal reporting is out of scope and must be handled by the operator of a real deployment. |

### 8.10 Demo app

| ID | Priority | Requirement |
|---|---|---|
| FR-40 | P1 | A small demo app shall let a user upload media, see status ("scanning", "under review", "approved", "rejected"), and let a reviewer work the queue. |

### 8.11 Evidence, inspection, and replay

| ID | Priority | Requirement |
|---|---|---|
| FR-41 | P0 | The reviewer UI shall be a **decision inspector** showing, for each item: sampled frames (blurred by default), per-detector outputs, where detectors disagree, the combined score, the applicable thresholds, reason codes, and the review and publication history. Scores shall be presented as inputs, not as proof of a model's reasoning. |
| FR-42 | P1 | For video, the inspector shall plot scores on a timeline and clearly mark unsampled intervals. |
| FR-43 | P1 | A policy replay tool shall recompute verdicts from saved scores under a proposed policy or thresholds, list the decisions that would change, and show the change in measured errors and review volume. It shall state when a change requires new features or detector calls (rescoring). It shall operate only on development or validation data and shall refuse to read the locked test set. |
| FR-44 | P0 | The harness shall refuse any confirmatory run unless the gate file has `status: frozen`, its tag resolves to the canonical repository revision, applicable required fields are populated and in range, candidate and split hashes match, the test sample was not touched for selection, and the comparator is frozen. Repository identity, resolved commit SHA, and gate-file SHA256 are recorded in an external freeze manifest and run ledger, avoiding self-referential hashes. Changes after freeze require a logged amendment and a new tag. The guarded score-artifact validator is implemented; actual study admission, freeze and confirmation remain incomplete. |
| FR-45 | P0 | The harness shall run enabled, pre-declared ablations A1 to A4 and record disabled or ineligible gates as Untested. A2 replaces the FPR benefit criterion with a predefined ECE reduction criterion, using frozen bin edges and its own benefit margin. A4 requires real account histories. |
| FR-46 | P0 | The harness shall report the workload frontier: at matched operating points, wrongful auto-rejections, missed violations, and review items per 1,000 uploads, with class-conditional rates reweighted to the assumed prevalence. These are scenario estimates assuming class-conditional rates transfer; reweighting cannot repair an unrepresentative allowed-content mix. Frontier thresholds are selected on development data, never optimized on the locked test set. |
| FR-47 | P1 | An interactive demo shall let a viewer change marker duration, position, and sampling rate, show whether sampled frames capture the marker, and compare the observed miss rate with the analytic prediction. |
| FR-48 | P1 | A demo panel shall simulate detector timeouts, worker restarts, and duplicate jobs, and show that submissions stay private, recover correctly, and publish only after approval. |
| FR-49 | P0 | Labeling shall be blind to model scores. Store initial labels, the initial-disagreement flag, blind adjudicated label, and adjudication status. Primary analysis uses the adjudicated label where resolved. Unresolved items remain in the strict primary and lenient sensitivity analyses; initial disagreements and unresolved items each form slices. A result-state flip forces Inconclusive. |

---

## 9. Decision logic details

### 9.1 Verdict flow

1. Preprocess: proxy, frames, OCR (P1).
2. Run detectors on each sampled frame.
3. Aggregate frame results into video-level features.
4. Stage 1: stacked model (S1) outputs calibrated score `p1` using cheap signals.
5. If `p1 >= t_reject` then REJECT. If `p1 <= t_approve` then APPROVE.
6. Otherwise, if the LLM check is enabled (P1), run it and feed its output with `p1` into stage 2 (S2) to get `p2`. Apply the same two thresholds to `p2`. If `p2` is still between thresholds, or the LLM check is disabled, then HOLD.
7. Any escalation flag overrides everything and sets ESCALATED.
8. Any timeout or detector failure forces HOLD; failure handling cannot publish.
9. Account features do not enter S1 or S2. With content scores fixed they may only add review or change sampling, never cause REJECT.

### 9.2 Threshold selection [Initial defaults, set after baseline measurement]

- `t_approve` is chosen on the validation split so that recall of "REJECT or HOLD" on violations meets `target_recall_for_flagging` (initial value 0.95).
- `t_reject` is chosen on the validation split so that precision of auto-REJECT meets `target_precision_auto_reject` (initial value 0.98).
- Require `0 <= t_approve < t_reject <= 1`. If validation cannot establish auto-reject precision, disable auto-rejection and route flagged items to HOLD. If flagging recall cannot be established, do not assert the target was met. Report workload and limitations.
- Every operational comparison system (single detectors, ensemble baselines, and Airlock) receives the same three-way structure, with two thresholds selected the same way on the validation split. Diagnostic controls B0 (always approve) and S (source-only) are exempt. Freeze all thresholds and any auto-reject-disable flag with the candidate configuration.

### 9.3 Reason codes

Current framework-only reasons additionally include MOCK_APPROVE, MOCK_UNCERTAIN,
MOCK_REJECT, CONFIG_ERROR, CONFIG_MISMATCH, MOCK_SCAN_STARTED, WORKER_INTERRUPTED,
STORAGE_INTEGRITY_ERROR, UPLOAD_ACCEPTED, PRIVATE_STORAGE, APPROVED_PUBLICATION,
SCAN_PENDING and author-facing UNDER_REVIEW. These are simulated routing or
infrastructure events, not model findings. SEVERE_CATEGORY_ESCALATION is restricted
to operator metadata/audit while an item is escalated.

`EXPLICIT_CONTENT_HIGH`, `EXPLICIT_CONTENT_UNCERTAIN`, `ACCOUNT_RISK_HIGH`, `TEXT_LINK_SUSPECT`, `SCAN_TIMEOUT`, `DETECTOR_ERROR`, `DURATION_EXCEEDED`, `MEDIA_UNREADABLE`, `SEVERE_CATEGORY_ESCALATION`, `LAYER2_FLAG`, `HUMAN_DECISION`.

### 9.4 Content policy v0.3 working rules (project-defined; not frozen)

The canonical detailed image proposal is [CONTENT_POLICY.md](CONTENT_POLICY.md),
v0.3, updated at the owner’s direction. It supplies **one rule order and one closed exception list**, replacing
this section's older unqualified v0.1 examples. An observable explicit act takes
precedence. The exposure rule covers visible adult female breasts, genitals, anus
and bare buttocks, subject to the closed nonsexual-context exceptions. The exact criteria, image-level aggregation, censorship
and permitted materials live only in that file, not a parallel exception table.
This reconciles artistic/medical/anatomical wording with explicit-act precedence.
No broad category name overrides the detailed rule order. Any amendment changes
the canonical draft before labels, rather than selecting among competing lists.

The owner has accepted this policy; the documented Git policy/guide freeze and
labeling prerequisites remain incomplete. Do not treat content acceptance as
completed freeze or labeling authorization. It does not decide source admission,
risk values, calibration, thresholds or automatic enablement. The current candidate
is controlled-local approval plus HOLD with automatic rejection disabled; current
runtime still HOLDs all real results. ALLOW/VIOLATION are blind ground-truth labels,
not automatic serving commands. Initial disagreement and unresolved adjudication
remain statuses; preserve labels/metadata and required primary/sensitivity analyses
and result-state flip rules from the guide/gates. A whole-video policy is not
frozen by this image-only revision.

### 9.5 Video length tiers [Initial defaults]

| Tier | Condition | Sampling | Budget |
|---|---|---|---|
| Normal | Duration up to 60 s | 1 fps (2 fps for risky accounts) plus first and last frames | `layer1_budget_seconds` (initial 30) |
| Extended | Duration over 60 s up to `max_duration_seconds` (initial 180) | 0.5 fps plus first and last frames (scene-change frames P2), capped by `max_frames` | Longer budget, user shown "under review" |
| Over limit | Duration above `max_duration_seconds` | Not scanned | Rejected with `DURATION_EXCEEDED` |

Reason for tiers: platform maximum Reel lengths are reported inconsistently across sources (3, 15, and 20 minutes appear), while short-form content performing best is reported at 30–60 seconds. [Sourced: R-6, R-7] The 60-second line and the maximum are therefore config values, not facts.

---

## 10. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | **Reproducibility:** fixed random seeds, pinned dependencies, versioned config, and recorded model and policy versions in all results. |
| NFR-2 | **Privacy:** uploads are retained only as long as needed. Retention periods are configurable. Raw media is never written to application logs. |
| NFR-3 | **Safety:** no real explicit content is stored in the repository. Test fixtures are synthetic or safe public media (see `SAFETY_AND_COMPLIANCE.md`). |
| NFR-4 | **Reliability:** failure of any detector must not cause an unscanned publish. |
| NFR-5 | **Extensibility:** adding a new detector requires only a new adapter implementing the detector interface. |
| NFR-6 | **Transparency:** every decision is explainable by stored scores and reason codes. |
| NFR-7 | **Testability:** core logic (state machine, thresholds, aggregation) is unit-tested. Detector calls are mockable. |
| NFR-8 | **Evidence integrity:** the gate file is committed and git-tagged before any confirmatory run. Changes after freeze require a logged amendment. Locked test data is never used for selection, tuning, comparator choice, or planning. |
| NFR-9 | **Inspector safety:** frames in the decision inspector and reviewer UI are blurred by default. |

---

## 11. Risks and mitigations

| ID | Risk | Likelihood / impact | Mitigation |
|---|---|---|---|
| RK-1 | Labeled positive data is hard to obtain safely and legally. | High / High | Data sourcing protocol in `SAFETY_AND_COMPLIANCE.md`. Use established benchmarks under their licenses. Evaluate edge-case negatives and unresolved slices where data is easy. State the limit openly. |
| RK-2 | The combined model does not beat the best single detector, or the data cannot show it either way (H1 is Negative or Inconclusive). | Medium / Medium | Pre-registered. Reported with the exact result-state wording. Value remains in the pipeline, inspector, and measurement. |
| RK-3 | Base rate is tiny, so precision collapses at low prevalence. | Certain / High | Report prevalence-adjusted precision. Prefer HOLD for unclear cases. |
| RK-4 | Short violating segments fall between sampled frames. | High / Medium | Measure miss rate versus fps. Layer 2 and risky-account dense sampling. State the limit openly. |
| RK-5 | Provider terms restrict sending explicit or user content to third-party APIs. | Medium / High | Verify terms first (OQ-6). Keep detectors swappable. Explicitly configured local-only mode is available; failure of an enabled required hosted detector still causes HOLD. Use only safe test media with hosted APIs. |
| RK-6 | Label noise and single-labeler bias. | High / Medium | Labeling protocol, re-label sample after a gap, report agreement. |
| RK-7 | Detector bias across skin tones and body types. | Medium / High | Slice analysis where feasible (P2), documented limits. |
| RK-8 | Scope creep. | High / Medium | Strict P0/P1/P2 tiers. Cut P2 first. |
| RK-9 | Reviewer exposure to harmful content. | Medium / Medium | Blur by default, queue limits, reviewer notes optional. |
| RK-10 | Overclaiming in pitch. | Medium / High | Claims policy in Section 13. |
| RK-11 | The evaluation data cannot support the decisions (policy ambiguity, source shortcuts, label bias, low power). | High / High | Gate 0, blind labeling, source-aware splits, held-out source where available, power analysis on development data, claim levels. |
| RK-12 | Favorable-metric drift: choosing margins, thresholds, comparator, or clustering after seeing results. | Medium / High | Freeze and tag the gate file, amendment log, harness enforcement. |
| RK-13 | Review workload hidden by hold-everything behavior. | Medium / High | A flag includes HOLD, workload cap at assumed prevalence, workload frontier reporting. |
| RK-14 | Account signals look useful or harmful without real account histories. | High / Medium | Routing-only use. Gate A4 stays Untested without real histories. |

---

## 12. Assumptions, dependencies, and open questions

### 12.1 Assumptions

- A1: Solo developer with no fixed deadline. Work proceeds in phases with exit gates (see `ROADMAP.md`). [Assumption]
- A2: Local deployment through Docker Compose is sufficient. [Assumption]
- A3: Per-frame detector latency of roughly 0.1 s is a planning figure only and must be benchmarked. [Assumption]
- A4: Vendor prices and limits quoted in `REFERENCES.md` may be outdated. [Assumption]
- A5: The prevalence used for workload estimates is an owner-chosen assumption and is always accompanied by sensitivity values. [Assumption]

### 12.2 Dependencies

Python, FastAPI, Redis, PostgreSQL, S3-compatible storage (MinIO), ffmpeg, NudeNet, an OCR library, scikit-learn or LightGBM, and optionally an LLM vision provider. **Licenses of each dependency must be checked before use.**

### 12.3 Open questions

| ID | Question | Default if unanswered |
|---|---|---|
| OQ-1 | Is the Airlock name available for the intended use? | Name is Airlock; availability remains unchecked. |
| OQ-2 | Solo or team? Fixed deadline? | Solo, no fixed deadline. |
| OQ-3 | Is there a judging rubric or format this must meet? | Resume and portfolio use. |
| OQ-4 | Which datasets will supply labeled data, and who labels? | Public benchmarks plus self-labeled edge cases. |
| OQ-5 | Is a paid-API baseline within budget? | Free tiers only. |
| OQ-6 | Which LLM vision provider, and do its terms permit moderation use with this content? | Verify before building FR-16. |
| OQ-7 | Do the licenses of NudeNet and other dependencies fit the intended project license? | Verify before first commit. |
| OQ-8 | Project license? | TBD. |
| OQ-9 | What are the recall floor, delta, m, review cap, assumed prevalence, target power, and enabled-ablation margins (including A2 ECE bins and margin)? | No owner-value defaults. Set and justify on development evidence before the final freeze. Seeds and artifact hashes are recorded, not inferred from results. |
| OQ-10 | Is an independent held-out source available? | Decided at Gate 0. Without one, use Level 2 only with adequate power and trustworthy labels; otherwise Level 3. |
| OQ-11 | Who labels, and who adjudicates? | One labeler with two blind repeated passes; the 14-day gap is precisely defined in LABELING_GUIDE.md Section 2. Adjudication rule written before labeling. No independent-person evidence is implied. |

---

## 13. Claims policy

**May be claimed:**
- "Designed to combine detector outputs and media-derived context into one calibrated score, with separate account-based sampling and review routing."
- Any measured result, together with its dataset, slice, sample size, and confidence interval; descriptive reporting does not imply a supported benefit.
- A gate outcome, using the exact state wording and claim-level wording in `configs/evidence_gates.yaml`.
- "Meta publishes that its proactive rate does not capture time to detect or views before detection." [Sourced: R-2]

**May not be claimed:**
- That Instagram or any named platform does or does not scan before publishing. Public data does not say.
- That Airlock is more accurate than any commercial service, unless measured on the same data.
- Any accuracy, recall, speed, or cost number that is not in `results/`.
- That the system detects CSAM.
- That a "single accuracy figure" demonstrates quality.
- That a component helps, or does not help, when its gate state is Inconclusive or Untested.
- Any benefit without the claim-level wording (held-out source, or within-source only).
- That account signals predict violations, unless gate A4 is Supported on real account histories.

---

## 14. Milestones

### Current local Phase 3/4/5 disposition — 2026-11-24

The authorized local Phase 3 progression is recorded above and in ROADMAP.md:
readiness/preparation and appeals are complete at their scoped engineering
boundaries, ML gates remain Untested, and scientific work remains blocked.
Phases 4/5 complete the remaining local framework: final regression, isolated
browser/API demos, saved-report reproduction and consistency checks are recorded
in the completion evidence. Only the scoped local exit is complete. The full ML roadmap remains future work under
its original evidence safeguards. Earlier dated milestone paragraphs below
describe their historical stage and do not override this disposition.

### Phase 1 local implementation started on 2026-11-20

The owner authorized starting Phase 1. The current Level 3 slice implements a
local API and separate mock worker with SQLite-backed private media, durable
leased jobs and an append-only audit log. One command runs the local workflow.
The architecture's named infrastructure products remain a future integration
target; the original Docker Compose stack has not been implemented or tested.
Only admitted harmless fixtures are accepted. General media decoding, real
detectors, calibration, trained baselines and hosted calls are not implemented.
The new `configs/framework.yaml` cutoffs are synthetic routing defaults, separate
from the real thresholds that remain unset in the evidence gates. See
`PHASE1_RUNBOOK.md` for implemented behavior and current limitations. No full
Phase 1 exit is asserted by the local slice.

### Approved framework-only scope on 2026-11-20

The owner selected "Level 3 for now: safe workflow framework, with no ML benefit
claim". `LEVEL3_SCOPE.md` records the narrowed deliverable permitted by SC-1.
Phase 0 may exit for that deliverable once its applicable safety, policy/process,
data access, fixture split-design and tooling-feasibility records are complete.
Real labeling and policy/guide freeze are deferred until labeling is proposed;
that instruction freeze follows finalized adjudication/process wording, owner
understanding/process confirmation and data/custody readiness, before annotation.
It is separate from the final gate/config freeze after development and before
confirmatory access/runs. The specified seal/custody mechanics in LABELING_GUIDE.md
still require implementation and demonstration; no seal or freeze is completed.
ML-only comparator, power and operating-value tasks are not applicable to this
deliverable. Their absence is not fabricated evidence or a passed final ML Gate 0.
The gate file remains draft, ML gates remain Untested, and no confirmation is
authorized. Content-policy ambiguities remain unresolved before any real labeling.
The roadmap records each task's disposition for this scope.

See `ROADMAP.md`. There is no fixed deadline. Work proceeds through the applicable
recorded phase exits. The full scientific path includes policy/data readiness,
stack/calibration development and candidate freeze before confirmation; it remains
deferred for this local deliverable. Phase 4 implements local operator tools and
demos. Phase 5 hardens/reports the scoped framework from saved outputs, without
new confirmation or result-driven configuration selection. A later scientific
expansion must satisfy its unsatisfied prerequisites before proceeding.

---

## 15. Glossary

| Term | Meaning |
|---|---|
| Quarantine | Private storage state where an upload is accessible to its author, processing services, and authorized reviewers for assigned tasks. |
| Layer 1 | Scan performed before publication. |
| Layer 2 | Deeper scan performed after publication. |
| Verdict | APPROVE, REJECT, or HOLD. |
| Stacked model | A small model that takes outputs of several detectors as inputs and produces one score. |
| Calibration | Adjusting predicted violation probabilities so items assigned about 0.9 have about 90% observed violations in the evaluated population. |
| Prevalence | Share of items (or views) that are violating. |
| Proactive rate | Share of actioned content found before a user report (Meta definition). |
| Fail-closed | On failure, default to the safer action (HOLD). |
| Slice | A subset of the test set, such as "statues" or "swimwear". |
| Exposure | Number of views a violating post receives before removal. |
| Flag | A verdict of REJECT or HOLD. Used for flagging recall and flagging FPR. |
| Wrongful auto-rejection | A legitimate (ALLOW) item that receives REJECT. Reported separately. |
| Evidence gate | A predefined set of criteria in `configs/evidence_gates.yaml` that decides whether a result is Supported, Negative for adoption, Inconclusive, or Untested. |
| Gate 0 | Data-readiness gate. Decides what may be tested and at which claim level, never what may be claimed. |
| Comparator | The best single detector, selected on development data and then frozen. |
| Discordant item | An item on which paired binary flagging decisions differ; report which system is correct under the frozen label. |
| Held-out source | An evaluation source never used in tuning. |
| Decision inspector | Reviewer view showing frames, detector outputs, thresholds, reasons, and history for one decision. |
