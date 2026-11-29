# Airlock — Decision Log

## 2026-11-24 — Implement remaining independent offline ML code

Owner: "so what are we waiting for ?" after asking to continue unfinished work.
Continue disabled detector adapters, HOLD-only integration, offline train/calibrate/
threshold/comparator code, metrics/power/diagnostics and guarded fixed-artifact
evaluation. Use mock scores and harmless fixtures only. No real data, labels,
attestation, numerical operating values, canonical freeze or hosted call is
authorized or fabricated by code development. Update the original-scope ledger
to distinguish executable code from actual model/data evidence. See
OFFLINE_ML_RUNBOOK.md and the dated offline implementation/check record.


## 2026-11-24 — Continue engineering and correct full-project completion status

After the distinction between local framework completion and the unfinished
original project was clarified, the owner asked "can you do this /". Continue
independent engineering with opt-in live bearer revocation, matching worker
readiness/metrics, private fixture service lifecycle, configured API concurrency,
concurrent local acceptance and single-host templates. Do not deploy, acquire
study data or supply personal confirmations. Track remaining original requirements
explicitly in PROJECT_STATUS.md; no scoped local exit becomes an ML/production
pass. Real detector outputs stay HOLD, thresholds null and rejection off.

## 2026-11-24 — Complete independent operations preparation

Owner: "complete the things which can be done without me" after discussion of
production work and saving a local Git checkpoint. Add repeatable local/CI
checks, read-only operational preflight, HTTP response cache/header hardening
and disposable restore/restart acceptance. Prepare a reviewed local checkpoint
without pushing, deploying or creating scientific freeze tags. Personal stores,
attestations, labels, dataset admission and numerical operating decisions remain
untouched. No hosted call, model download or real automatic decision is enabled.
See OPERATIONS_PREPARATION.md and the dated independent operations report.

Version 1.2 (draft), 2026-11-19. Records what was decided, why, and what was rejected, so that a reader (human or LLM) does not re-litigate settled points or repeat earlier mistakes.

---

## Decisions

| ID | Decision | Reason | Rejected alternative |
|---|---|---|---|
| D1 | Build an **orchestration and evaluation layer**, not a new base model. | Capable detectors already exist and are cheap or free (R-4, R-5). A from-scratch nudity model would likely lose to them and would add data and safety burden. | Train a classifier from scratch. |
| D2 | The differentiator is **measurable, reviewable, and reproducible decisions**. Accuracy on hard cases is a hypothesis tested under evidence gates, not an assumed advantage. | Combining moderation APIs alone is familiar. The project stands out through evidence, workload analysis, inspectability, and reliable publication control. | Position as "faster moderation" or "more accurate than X". |
| D3 | A **flag** is REJECT or HOLD. Primary metrics are flagging recall and flagging FPR. Wrongful auto-rejections are reported separately. | Changing review routing must not change what is compared. A system that holds everything must not look good. | Count only REJECT as a flag. |
| D4 | Three outcomes: **APPROVE, REJECT, HOLD**. Prefer HOLD for unclear cases. | A wrongful block harms legitimate users. | Binary approve or reject. |
| D5 | Build **Pipeline A** (scan, then publish) first. Pipeline C is a P2 experiment. | A is simple. C's benefit depends on load and scan speed, and few uploads are flagged. | Commit to C by intuition. |
| D6 | **Fail-closed** by default: timeouts and detector errors produce HOLD. | Prevents unscanned publishing. | Fail-open. |
| D7 | Use a **stacked model** with calibration to combine detectors and context, and test it with ablations. | It is the project's own ML contribution, and ablations show whether each part earns its place. | Hard-coded "any detector flags" rule only (kept as baseline B4). |
| D8 | **Frame sampling** for video: 1 fps default, 2 fps for risky accounts, first and last frames always included. | Scanning every frame is too slow for a pre-publish gate. | Scan all frames. |
| D9 | **Length tiers**: normal up to 60 s, extended above that up to a configurable maximum. | Reported platform maximums conflict (3, 15, and 20 minutes appear, R-6), while content performing best is reported at 30–60 s (R-7). Averages hide the tail. | Assume all videos are short. |
| D10 | Layer 2 (post-publish) rescan exists alongside Layer 1. | Layer 1 is time-limited and sampled. | Single pre-publish scan only. |
| D11 | **No claims about what Instagram or any platform does at upload.** | Public data does not say. Meta's definition of proactive rate excludes time-to-detect and views (R-2). | "Instagram does not scan uploads." |
| D12 | **Account risk is routing-only**: denser sampling, wider HOLD band, request review. Account features are excluded from the rejection scorer, so they cannot raise a score toward REJECT. Gate A4 evaluates routing on **real** histories; broader rejection scoring needs a separate predefined design and fresh confirmation. | New accounts and links also occur in legitimate uploads, so rejection on these signals risks unfair outcomes. Synthetic account metadata cannot establish predictive value. | Stricter reject thresholds for risky accounts (original design). |
| D13 | Strict **data safety rules**: no minors in sexual contexts, no scraping, no explicit media in repo, escalation tested by mock only. | Legal and ethical risk. | Collect any available data. |
| D14 | **Pre-registered evidence gates** in one frozen, tagged YAML file (`configs/evidence_gates.yaml`), with an amendment log. | Prevents "evidence gated" from becoming "we found a favorable metric". One file is maintainable for a solo builder. | Informal criteria, or process spread over many documents. |
| D15 | Policy v0.1 treats artistic nudity, medical, breastfeeding, swimwear, and fitness as ALLOW. | These are the known false-flag cases. | Treat all nudity as a violation. |
| D16 | **No fixed deadline.** Work proceeds in phases with exit gates. | The owner prioritizes a high-quality result. Gates prevent endless scope growth. | A fixed four-week plan, or unlimited unstructured time. |
| D17 | **Gate 0 limits which benefit hypotheses may be tested; it does not establish benefit.** A benefit claim requires Supported; descriptive measurements and all result states remain reportable. | Adequate power and a held-out source do not establish improvement. | Treating Gate 0 as permission to claim. |
| D18 | **Claim levels:** 1 held-out source, 2 within-source only, 3 no ML benefit claim. Level 2 is legitimate. Level 1 still says "on the evaluated held-out source". | An independent source may not exist. Overstating generalization is the risk. | A hard requirement for an independent source. |
| D19 | **Four-part primary rule:** absolute recall floor, recall non-inferiority, minimum useful FPR benefit, review cap checked against the upper confidence bound. | Non-inferiority alone passes when both systems perform poorly. Thresholds frozen on validation land at different recalls on test, so FPR alone is confounded. | Compare FPR at a nominal recall only. |
| D20 | **Four result states** with defined logic: Untested, Supported, Negative for adoption, Inconclusive. Failure to show non-inferiority is not proof of inferiority. Negative and Inconclusive both keep an optional feature OFF by default. Offline development may continue. | "No evidence either way" merged three different situations. | A binary pass or fail. |
| D21 | The **comparator** (best single detector) is chosen on out-of-fold development data and frozen before confirmation. | Choosing it on the test set would compromise the test set. | Choosing the best baseline after seeing test results. |
| D22 | Every operational comparison system gets the **same three-way structure** and threshold-selection procedure. Diagnostic controls B0 and S are exempt. | Comparing a three-way Airlock against two-way detectors is unfair. | Tuning only Airlock. |
| D23 | The **resampling unit is the dependence cluster** (items sharing an origin group, near-duplicate group, or video), fixed at freeze and never replaced by a finer unit. Too few clusters caps the state at Inconclusive. Without source-level resampling, intervals describe the evaluated source(s) only. | Choosing "source or video" after results is a researcher degree of freedom. | Choosing the resampling unit after seeing results. |
| D24 | **Blind labeling.** Store the initial disagreement flag, the blind adjudicated label, and an adjudication status. The primary analysis uses the adjudicated label where resolved. Unresolved items are retained and treated strictly in the primary analysis and leniently in the sensitivity analysis. If the state flips, the result is Inconclusive. | Resolving ambiguity after seeing detector output could favor Airlock. Excluding hard items makes the benchmark artificially easy. | Moving disagreements to an excluded BORDERLINE class. |
| D25 | **Discordance and power are estimated on development data only.** Actual test discordance is reported after the confirmatory run. | Counting on the locked test set compromises it. | Using test discordance to plan. |
| D26 | **Feasibility experiments are allowed in Gate 0** on development data only and labeled "feasibility, not evidence". | Gate 0 must not block all experimentation. | Forbidding every model experiment before Gate 0. |
| D27 | A **rerun after changes needs a new untouched test sample** from the same distribution. A new source is needed only if the claim needs source independence. | Reuse of a test sample turns it into development data. | Requiring a new source for every rerun. |
| D28 | The **reviewer UI is a decision inspector** (frames, scores, disagreements, thresholds, reasons, history, video timeline). Scores are shown as inputs, not as model reasoning. Frames are blurred by default. | Makes the engineering visible and decisions reviewable. | A plain queue with a verdict. |
| D29 | **Policy replay, interactive sampling demo, and failure-recovery demo** are P1. | They give versioned policies, the sampling limit, and the reliability claims a visible purpose. | Leaving them as P2. |
| D30 | **Workload is reported with quality**: wrongful auto-rejections, missed violations, and review items per 1,000 uploads at matched operating points, reweighted to a declared prevalence. | A system can avoid mistakes by sending everything to HOLD. The test set is enriched, so raw hold rates mislead. | Reporting hold rate on the enriched test set. |
| D31 | **McNemar is descriptive only.** | It tests paired binary outcomes and does not establish FPR superiority at matched recall. Clustering breaks its independence assumptions. | McNemar as the primary test. |
| D32 | Name: **Airlock**. Tagline: "A moderation gateway that makes automated decisions measurable, reviewable, and reproducible." | The name fits the quarantine-then-release design. Availability of the name has not been checked. | "SafeGate" (placeholder). |
| D33 | **Two split designs.** Level 1 reserves an entire independent source. Level 2 splits within the available source(s), keeping origin group, near-duplicate group, and video intact. | A rule that sources never cross splits makes any split impossible with one source. | One split rule for every claim level. |
| D34 | **Configurations are declared and hashed before any confirmatory run.** No test result selects a configuration for a later test on the same sample. "Enabled for an experiment" differs from "enabled by default". Default use requires support for the component and confirmation of the exact shipped configuration. A different combination remains untested until confirmed on a fresh sample. | Confirming components and the primary comparison on one sample would otherwise let test results choose the system under test, and OFF-until-Supported would be circular. | Confirming components and the primary gate together with selection in between. |
| D35 | **G-PRIMARY tests `airlock_core` only**: a content-only stacked model with calibration. | A fixed system under test prevents selection from ablation results. | Testing whichever configuration the ablations favor. |
| D36 | **One canonical repository**, one copy of the PRD and the gate file. The external freeze manifest and run ledger record repository identity, resolved tag commit SHA, and gate-file hash; the YAML does not contain its own final hash or commit SHA. | A tag in a different repository would not freeze these specifications. | Keeping documents outside the code repository. |
| D37 | **The gate file defines conditional required fields, value ranges, enabled flags, and hash identifiers** for the model, thresholds, split manifest, and comparator. The validator is a requirement and does not exist yet. | A template that says every null must be filled contradicts its own disabled criteria. | Descriptive names instead of hashes. |
| D38 | **Prevalence reweighting is a scenario estimate.** It assumes class-conditional rates transfer to deployment and cannot fix an unrepresentative mix of allowed content. | Overstating what reweighting proves. | Treating reweighted rates as measured deployment workload. |
| D39 | **The source-only classifier is a warning diagnostic**, and diagnostic controls B0 and S are exempt from the three-way structure. | Failing to find a shortcut does not prove its absence. Controls are not operational candidates. | Treating S as proof of no shortcuts. |
| D40 | **Phase 0 is preliminary readiness; final Gate 0 completion and artifact freeze precede Phase 3 confirmation.** | Model, threshold, and candidate hashes do not exist before development. Level 3 may continue safe pipeline work without a confirmatory freeze. | Freezing nonexistent artifacts in Phase 0. |
| D41 | **Invalid or degenerate intervals cannot support adoption or rejection of benefit.** Record Inconclusive with the reason; insufficient clusters never license finer resampling. | Zero observed events and zero-width percentile intervals must not imply certainty. | Treating an unreliable interval as confirmatory evidence. |
| D42 | **Default use differs from offline experiments, and audit reproduction differs from a new confirmation.** | Prevents circular OFF-until-Supported rules and permits reproducible reports without test-driven selection. | Blocking all experiments or treating report regeneration as a new hypothesis test. |

---

## Corrections made during planning

| Earlier claim | Correction |
|---|---|
| "Instagram does not scan at upload and only removes content after reports." | Incorrect. Meta reports high proactive detection. Whether scanning is before or after publication is not stated publicly. No claim is made either way. |
| "Skipping transcoding for flagged posts saves significant compute." | Weak. Few uploads are flagged. Design C is an experiment, not a premise. |
| "Reels are short, so long videos do not matter." | Typical content is short, but the platform maximum is much longer and adversaries can use it. Hence the extended path. |
| "One accuracy number shows quality." | Misleading for a rare class. Replaced by flagging recall, flagging FPR, workload, and per-slice results. |
| "Risky accounts get stricter reject thresholds." | Removed. Account signals are routing-only; A4 evaluates routing on real histories, not permission for a new rejection scorer. |
| "Count discordant predictions on the test set to plan." | Compromises the locked test set. Use development data. |
| "Use McNemar for the primary comparison." | It does not establish FPR superiority at matched recall. Primary rule is the four-criterion gate with paired cluster bootstrap. |
| "A big dataset with few disagreements proves nothing." | Overstated. A narrow interval can rule out a practically meaningful difference. Power depends on discordance, imbalance, target benefit, and clustering. |
| "Independent source is a hard stop." | Too strict. Claim level 2 is legitimate with explicit limits. |
| "Gate 0 sets which claims may be made." | It sets which claims may be tested. Claims need a Supported result. |
| "Failed non-inferiority means inferior. Crossing the cap means too much workload." | Neither is established by those results alone. States are Supported, Negative, Inconclusive, or Untested with defined logic. |
| "BORDERLINE items are excluded from primary metrics." | Could make the benchmark artificially easy. Disputed items are retained with strict and lenient analyses. |
| "A rerun needs a new held-out source." | A new untouched test sample is enough unless the claim requires source independence. |
| "Resample at a finer level when there are fewer than 30 clusters." | Invalid. Too few independent creators does not make their submissions independent. Dependence is preserved, and too few clusters caps the state at Inconclusive. |
| "Sources never cross splits." | Contradicts the Level 2 fallback. Applies only to a Level 1 held-out source. |
| "Account-risk score is an input to the stacked scorer, and a test checks that `t_reject` never decreases." | An account feature could raise the combined score above an unchanged threshold. Account features are now excluded from the rejection scorer, and the test holds content scores constant. |
| "Component confirmations and the primary confirmation run together." | Test results could select components for the primary test. Configurations are declared and hashed first, and G-PRIMARY tests `airlock_core` only. |
| "Every null field must be filled." | Contradicted conditional fields. The gate file now defines conditional required fields and ranges. |
| "All disputed items are VIOLATION in the primary analysis." | Went beyond the agreed rule. The adjudicated label is primary where resolved, and only unresolved items use the strict default. |

---

## Open items (see PRD Section 12.3)

Project name availability, solo or team, judging rubric, dataset sources and labelers, paid baseline budget, LLM vision provider and terms, dependency licenses, project license, and the owner's values for recall floor, delta, m, review cap, and assumed prevalence.

## Phase 0 working record — 2026-11-20

- Started policy, blind-labeling/adjudication, and split-protocol drafts plus
  sourcing and third-party review registers. These drafts are not frozen;
  labeling has not started. No implementation dependency was introduced.
- Recorded the preliminary Level 3 ceiling and `framework_only` design in the
  draft gate file because no approved dataset or trustworthy labels are available
  in the project. This is not a measured power result or a final rejection of
  higher claim levels. No owner operating values or final hashes were invented.
- Retained the populated project repository as the canonical specification location. The workspace parent also contains
  a Git repository initially described as empty (corrected below after examining
  its Codex snapshot refs); no metadata was deleted. Consolidation remains open
  and must be resolved before the canonical-repository task can pass.
- Phase 0 exit remains pending; Phase 1 has not begun. Detailed outstanding
  work is in `results/phase0_readiness.md`.

### Phase 0 continuation — 2026-11-20

- Approved only deterministic nonrepresentational color fixtures for metadata
  tooling checks. Added inventory/cluster/blind-packet artifacts and integrity
  tests; no real-world evaluation data or labels are implied.
- Checked official dependency license families and additional provider terms.
  No package/weights installed and no hosted calls made. Project-license choice,
  exact dependency versions and weight/transitive checks remain outstanding.
- Correction to the initial workspace observation: the parent has no branch
  commits, but it contains Codex snapshot refs and objects. It is not empty
  disposable metadata. Preserve it; the inner repository remains canonical.
- Added `docs/PHASE0_RUNBOOK.md` with the exact owner decisions and subsequent
  human/data work needed for exit. No Phase 1 work or policy freeze performed.

### Independent review follow-up — 2026-11-20

- The owner supplied Claude's executed review of packet v2. Preserve the original
  review and prior verification records; record current checks separately.
- Fixed source declaration checks, canonical identifier syntax, explicit split
  validation, filename-only fixture paths, LF-stable JSON and cleanup on handled
  fixture failures. Added regression and CLI coverage. Syntax does not establish
  opaque IDs, trustworthy metadata or a full gate validator.
- Added project-local pinned PyYAML and Ruff after license review. Configured
  formatting/linting and Git text/binary attributes; generated `output/` is ignored.
- Clarified score access sequencing for solo labelers and documented unresolved
  content-policy boundaries. No labeling or policy freeze is authorized.
- Reported the Level 3 roadmap dispositions, incomplete Level 3 condition wording,
  and core-calibration/default-shipping ambiguity in the review disposition.
  Do not silently change those requirements or declare Phase 0 exit.

### Owner selects Level 3 framework — 2026-11-20

- Owner answered: "Level 3 for now: safe workflow framework, with no ML benefit
  claim". This authorizes the narrowed deliverable in `LEVEL3_SCOPE.md`, not the
  unfinished policy or real-media labeling. No owner-value defaults are invented.
- Reconciled PRD Section 14 and the roadmap with explicit framework-only task
  dispositions. Draft gate wording includes insufficient admitted evaluation
  data in Level 3 and records the absence of a current held-out source/comparator.
  Final ML Gate 0 requirements and confirmation safeguards remain in force;
  no ML confirmation is authorized.
- Inner repository is the canonical project source with one live PRD/gate;
  parent Codex snapshot metadata remains untouched. Phase 0 scoped exit is
  recorded in `results/phase0_exit.md`, effective on its fresh checks passing.
- Latest Claude review confirms Linux checks of v3 and portable fixture bytes.
  Added complete-inventory evidence for development subset checks, duplicate YAML
  rejection and targeted regressions. Source declarations remain trusted metadata,
  not proof of actual data provenance. Fixture generation no longer needs PyYAML.
- Content-policy definitions/freeze remain due before real labeling, dependency
  and license choices before integration, and calibration/shipping semantics
  before ML serving. No Phase 1 implementation started in this change.

### Phase 1 local workflow — 2026-11-20

- Owner authorized starting Phase 1. Implement the accepted safe framework with
  approved color fixtures and mocked outputs; no real labeling, model claims,
  hosted calls or public deployment is added.
- Docker is unavailable. The first runnable slice uses a separate API and worker
  with SQLite private BLOB storage and durable leased jobs. This is explicit local
  infrastructure, not an implementation of the original Redis/Postgres/MinIO stack.
  The original deployment task stays open; no full Phase 1 exit is claimed.
- Pin and review the API/server/client dependency closure before local use.
  Project license and later distribution/component decisions remain open. No
  copyleft service or detector weights are installed by this change.
- Authenticate before multipart parsing, bound requests and admit only exact
  approved fixture bytes. Fixed synthetic author identities come from distinct
  environment credentials. Raw uploads, filenames and tokens do not enter logs.
- Decisions/audit/job state commit atomically. Expired worker leases hold the
  item and stale completions are refused. Publication requires an approving
  decision and APPROVED state, guarded in application code and SQLite.
- Keep real thresholds unset. Mock cutoffs and outputs are visibly synthetic and
  versioned separately in `configs/framework.yaml`. Workflow checks are not ML
  evidence; prior Phase 0 and review records are historical, not rewritten.

### Phase 1 local scope and review fixes - 2026-11-21

Owner authorized finishing Phase 1 as the local SQLite framework, fixing Claude
findings, updating exit criteria and running checks. ROADMAP records per-row
replacement/deferment. No evidence-gate freeze or distributed-stack completion
is implied. Fixes cover author escalation privacy, blocking deadlines, audit
replacement, huge config values, POSIX storage privacy, queue resilience,
disabled docs routes, duplicate idempotency headers, total body deadlines and
per-launch server identity checks. Real adapter process isolation, immutable
decision history before human writes, Linux/Python 3.11 CI and project licensing
remain explicit future work. New evidence and finding dispositions are in
results/phase1_local_exit.* and results/phase1_review_disposition.md. Historical
records are preserved. No additional review archive is requested or created.

### Phase 2 reviewer specification only - 2026-11-21

The owner requested the Phase 2 decision-history and reviewer-permissions
specification and explicitly prohibited starting implementation. Added
PHASE2_REVIEW_SPEC.md with proposed immutable history, effective approval,
reviewer assignment/access, blurred inspection, idempotent resolution, migration
and future acceptance scenarios. Linked it from PRD, ARCHITECTURE and ROADMAP.
Proposed conservative defaults and unresolved configuration/policy choices are
marked for review; the full Phase 2 exit is unchanged. No code, tests, runtime
configuration, dependency or database was changed, and no new archive created.
Phase 1 evidence remains a historical snapshot of its recorded source/spec
hashes; these documentation additions do not rewrite that evidence.

### Phase 2 design recommendations approved - 2026-11-21

The owner approved the six recommendations and requested a specification update.
PHASE2_REVIEW_SPEC.md now records: no ordinary override for scan-failure HOLD;
separate synthetic roles with atomic capped self-claim and linked self-review
protection; pinned mock review policy/hash; client-memory claim capabilities
with digest-only storage; genuine server-blurred previews before inspector
completion, with a placeholder/explicit harmless-fixture reveal interim; and
private fixture history until explicit demo reset, with explicit post-validation
migration-backup cleanup. Appeals, escalation-media access and operator overrides
remain excluded from the first review slice. Concrete dependency/configuration,
identity/client, policy-refresh and cleanup selections remain to be specified.
PRD and ROADMAP links reflect the approval. This approval updates design only:
implementation remains on hold. No code, tests, configuration, dependencies,
database, reset/cleanup operation or review archive was changed or created.

### Phase 2 technical selections finalized - 2026-11-21

Owner requested finalization of the remaining technical selections without
implementation. Selected a prospective Pillow 13.0.0 in-memory fixture-only PNG
renderer after checking official release/API/license sources, finite versioned
initial bounds, separate fixed synthetic reviewer identities, a same-origin
vanilla-JS client with memory-only credentials/capabilities, an exact mock policy
artifact identity and transactional offline task refresh, and dedicated marked
storage with explicit guarded reset/backup cleanup. Details and default rationale
are in PHASE2_REVIEW_SPEC.md and results/phase2_design_selections.md. Pillow wheel
hashes/bundled notices/advisories remain checks before an authorized installation,
not an unchosen design. No package was installed, no runtime policy/marker was
created, no data was reset, and code/tests/configuration/databases remain unchanged.
Implementation remains on hold; full Phase 2 exit and ML gates are unchanged.

### Phase 2 first history and reviewer implementation - 2026-11-21

Owner said "then start" after the design and technical selections were finalized.
Implemented immutable automatic/human history, guarded effective/publication
references, explicit backed-up schema migration, uncertainty-only review tasks,
separate reviewer credentials/person checks, claim/release/inspection/reveal/
decision APIs, strict idempotency and server-side fixture PNG renditions. Added
a same-origin memory-only static client and regression/live-HTTP/client-logic
checks. Verified the selected Windows Pillow wheel against PyPI and reviewed its
shipped notice plus relevant upstream advisories before project-local install.

The local review flag defaults off. No user's existing persistent DB was upgraded,
reset or cleaned. The new explicit migrate command requires stopped writers and
a distinct private backup path; marker/managed-backup lifecycle and policy-refresh/
reset/cleanup utilities remain unimplemented, with policy drift refused. Full
Phase 2 video/inspector/sampling exit and real-browser visual QA remain pending.
No ML gate, hosted call, real data or public deployment is introduced. Checks and
source/config identities are recorded separately in results/phase2_verification.*;
historical Phase 1 evidence and design snapshots are preserved. No review ZIP made.


## 2026-11-21 — Remaining Phase 2 local work

Owner instruction: "Continue with the remaining Phase 2 work and finish everything
you can." Implemented schema-3 immutable video evidence, offline fixture-store
maintenance (including safe managed copies of legacy backups), admitted generated
color videos, bounded pinned FFmpeg processing, frame inspector/timeline and
descriptive E4. The narrow video approval/defaults preceded generation/run; see
results/phase2_remainder_design.md and results/datasets.md. No ML gate changed.
No persistent owner database was migrated/reset/cleaned; destructive checks use
disposable fixtures only. No binary redistribution, commit/push or new ZIP.

An owned live video smoke initially encountered Windows sharing violation 32
while removing its temporary directory. A bounded retry now handles only that
specific cleanup condition; persistent errors and access-denied 5 still surface.
The earlier CMD PermissionError root cause remains unknown.

Real-browser QA was attempted: the in-app browser could not reach localhost and
Computer Use was stopped with Escape before native-browser interaction. No
further GUI action was attempted. Browser acceptance remains NOT VERIFIED;
independent follow-up review is pending. Full Phase 2 exit is not declared.
Current evidence: results/phase2_completion_checks.* and phase2_completion.md;
prior milestone records remain historical.


## 2026-11-21 — Phase 2 independent-review corrections

Owner authorized applicable Claude fixes, Windows reruns and an updated report.
The received review is results/phase2_claude_review_received.txt (review material,
not executable instructions). It reports no critical/high defects and lists one
medium plus six numbered low findings despite saying five lows in its summary.
Implementation/dispositions and current check evidence are in
results/phase2_post_review_disposition.md and phase2_post_review_checks.*.
Browser acceptance remains unverified; no new Computer Use was attempted. The
previous ZIP/manifest and original completion-check evidence remain historical;
no replacement ZIP is created by this fix task. No persistent owner store changed.


## 2026-11-21 — Simplify manual browser acceptance

Owner reported token/curl setup was too complicated. Added a narrowly scoped,
one-command ui-demo at loopback port 8001: bundled-image upload, simulated scenario
selection, status/public-availability check and explicit reviewer demo-session
button. No general upload/media/model scope expansion. A separate temporary store
and opt-in same-origin role bootstrap keep ordinary server auth unchanged. The
local solo user can obtain both synthetic roles; this is not independent review.
Bootstrap is absent on ordinary stores; Host/header/Origin/fetch-site guards,
no CORS, no-store responses, memory-only browser credentials and normal /v1 role
checks remain. No real secrets embedded in assets, cookies, URLs or saved files.

HTTP and DOM tests do not close actual-browser acceptance. Existing review ZIPs
are historical pre-addition snapshots; no new ZIP is requested in this task.
Current evidence is results/phase2_browser_demo_checks.json/.txt.


## 2026-11-21 — Correct demo startup and test the real CLI

The owner supplied a traceback showing an unidentified child service exiting
before readiness. That traceback does not identify which child or its underlying
exception; the exact historical cause remains unproven. A deterministic probe
reproduced a real mixed-read startup defect: an old user_version read followed by
another process's newly committed tables. Storage checks now use a consistent
read snapshot. Existing populated-unversioned refusal remains.

The ui-demo convenience launcher now runs its API and mock worker in one process,
initializes its store once, and retains a reserved loopback socket through startup.
Busy ports fall back to a free port; no foreign process is stopped. Normal serve
retains separate API/worker processes, with safe role/exit-code failure notes.
The real CLI is tested in a same-execution-context harness, including occupied
port fallback and full HTTP approve/reject flow; only its owned child is forcibly
terminated for that fault-cleanup test. Native Ctrl+C visual acceptance is separate.

Computer Use was attempted after explicit owner instruction to test. It stopped
because Chrome's current URL could not be determined confidently enough for policy
enforcement. No further UI actions were attempted. The owned browser test server
was stopped cleanly with its explicit local stop file and temporary data removed.
An isolated cross-execution-context HTTP probe timed out; it is not recorded as
browser success. Current evidence: results/phase2_startup_fix_checks.* and
phase2_startup_fix.md. Browser acceptance and independent verification remain open.


## 2026-11-22 — JPG/PNG owner-image manual testing

Owner explicitly requested normal JPG/PNG uploads of their own images. Authorized
scope is the ephemeral local demo, benign owner-authorized inputs, no real model
or labeling/evaluation claim. This updates the PRD/Level 3 intake scope and dataset
register before automated use. New versioned images.yaml defaults precede tests
in results/personal_image_intake_design_2026-11-22.md. Automated tests use generated
nonrepresentational patterns only, never the owner's photos.

Implemented a bounded short-lived local normalizer, metadata-free RGB PNG storage,
session-only hash admission shared by the single-process API/worker/reviewer,
quotas, raw-body authenticated upload and file picker with stable unknown-outcome
retries. Default remains HOLD; the UI explicitly says scenario, not content,
determines mock results. Ordinary servers, permanent fixtures and schema stay
unchanged. No real personal media, original filenames or secrets are added to
logs/source/review packets. Normal shutdown cleans the session; hard termination
can leave private temporary files. No production isolation/secure-erasure claim.

Current evidence: results/personal_image_checks_2026-11-22_final.* and the intake report.
Full actual-browser acceptance and independent review remain pending. Previous
review ZIPs are pre-addition snapshots; no replacement ZIP is requested here.


## 2026-11-22 — Windows short TEMP path startup correction

Owner supplied a generic ValueError startup screenshot. The exact screenshot
exception text was unavailable, but a real Windows short-name path reproduced
"Data directory must be canonical". The fix validates original reparse ancestors
before canonicalizing only the owned temporary demo base. Normal configured store
and maintenance validation stay unchanged. Safe literal setup messages are now
exposed without echoing arbitrary exception text. New tests cover real 8.3 TEMP,
cleanup, reparse refusal and safe error messages; real CLI forces short TEMP/TMP
and exercises JPG/PNG approval/rejection. No owner store, credentials, fixture,
schema, media admission policy, ML gate or review ZIP is changed. Current evidence:
results/ui_demo_temp_path_checks_2026-11-22.*. Browser acceptance remains pending.


## 2026-11-22 — Real local image scores without automatic verdicts

The owner explicitly chose “Show real scores but HOLD everything until validation”.
Integrate pinned quantized ONNX normal/NSFW CPU scoring only in the temporary image
demo; keep default mocks and null thresholds. Success and failure both HOLD;
only successful scored HOLDs are eligible for separate human workflow review.
Keep real evidence out of simulated_score, store immutable model/input/runtime
provenance, expose uncalibrated scores, and refuse mock scenario selection.

Dependency/weight/source review preceded installation/inference; see the dated
review and design records. No hosted image calls, remote model code, explicit
media acquisition or training-data verification. The conversion's incomplete
license declaration and unavailable proprietary training data remain limitations;
no redistribution approval or accuracy equivalence is inferred. A disposable
local-only history guard supports scored review; persistent migration semantics
remain unchanged. Real-browser acceptance and independent review remain pending.
Validation-derived operating thresholds require a separate approved data/policy
and evaluation plan. All ML gates remain Untested: “No suitable confirmatory
evaluation was run.”


## 2026-11-22 — Controlled-local approval-plus-HOLD candidate accepted

Owner: "Yes, go with controlled local testing and approval plus HOLD for now.
Update the validation plan with Claude’s applicable findings, keeping automatic
rejection disabled." Candidate scope is accepted; do not treat it as pending.
Runtime remains score-only HOLD with null thresholds; automatic serving,
policy/risk-value approval, data admission and labeling are not authorized.

Validation-plan revision 3 addresses population definition, allowed-mix weights,
prevalence-adjusted sensitivity bounds, exposure/partition provenance and policy
boundary proposals. The canonical PRD records the scope; the evaluation-plan
pointer and draft labeling-guide process clarification are aligned. No gate,
content-policy artifact, runtime code, personal data, previous review packet or
threshold was changed. Source/population weights/prevalence, policy/risk choices,
blind labels, rare-event inference, operating gate/calibration/validator and
frozen evidence remain prerequisites. See the dated revision-3 record/report.


## 2026-11-22 — Validation revision 4 and single draft policy

The owner requested applicable Claude fixes and policy/guide reconciliation while
keeping automatic rejection disabled. CONTENT_POLICY.md is now the one v0.2 image
draft with a closed exception list and observable rule order; PRD Section 9.4
and the evaluation plan delegate to it instead of carrying competing examples.
Undefined breast-only sexual-appearance criteria are removed; visible-act,
exposure, context and full-image aggregation rules are explicit. This draft
revision is not a policy/guide freeze or authorization to label/evaluate data.

The guide records pending unexposed remediation separately, preserves eligible
missing-label sensitivity handling, and logs selection routes/residual exposure
bias without claiming score independence. Validation-plan revision 4 distinguishes
external true prevalence, known-positive population mass and resolved-only shares;
weighted rates and coupled Omega bounds are specified, with undefined/missing
required evidence refusing a gate pass. Exact populations/weights, evidence
minimums, risk values and inference implementation remain pending. No runtime,
threshold, frozen gate, data admission or earlier review packet changed. Current
real runtime still HOLDs all results; automatic rejection remains disabled.

For current image-rule detail, this reconciled v0.2 draft supersedes D15's earlier
broad category shorthand; D15 is retained as decision history, not a parallel
exception list. Canonical content rules remain in CONTENT_POLICY.md only.


## 2026-11-22 — Plan-only review limitations and complete follow-up packet

Claude reviewed only revision-4 plan text and could not verify absent policy,
guide, PRD or reproduction files. Those corrections remain subject to independent
review of actual source. Revision 5 adds finite-census closed forms, reference-
versus-population weight semantics, explicit excluded-stratum claims, weighting/
cluster power caveats and missing-ALLOW cases, and provides the complete scoped
review dossier with required sources and standalone arithmetic. The v0.2 policy
and guide bytes are preserved. No repeated scope approval, data acquisition,
labeling, thresholds, runtime implementation or automatic rejection is added.


## 2026-11-22 — Continue without Claude: preparation tooling

Owner said "we are out of tokens on claude, so continue". Continue the accepted
controlled-local approval-plus-HOLD path with Codex self-review and metadata-only
safe preparation: blank development templates and a synthetic calculation CLI.
Reuse existing metadata/split guards instead of inventing a new admission rule.
Do not infer answers about data, budget, policy/risk values or human roles.
Rehearsal emits no scientific result; real runtime stays HOLD-only and automatic
rejection stays disabled. No positive media, real labeling, actual threshold
selection, confirmatory run or independent acceptance is asserted. The dated
preparation design, check report and runbook record implementation and limits.


## 2026-11-22 — Policy accepted, solo and free-only resources confirmed

Owner: "I accept the policy. I’m working alone, have no dataset and want free
options only. Daily volume and review capacity are unknown. Recommend a practical
starting scope and continue with what you can."

Record v0.2 content acceptance without changing the rule order/exceptions.
Apply the existing solo repeated-pass process plan with `owner-solo` in both
passes and solo adjudication, explicitly not independent inter-rater validation.
Acceptance does not complete Git freeze, data admission or study authorization.
Recommend a small free nonsexual-source development diagnostic, not safe-only
certification of an approval threshold. Official source/terms and selected object
metadata were researched; no images, labels or real dataset were obtained.
Direct API failures, exclusions and the missing positive source are recorded.
No budget, daily capacity, actual prevalence, risk value, commit/tag or automatic
decision is invented. See SOLO_FREE_STARTER_PLAN.md and the dated owner/source records.

## 2026-11-23 — Accept Phase 2 locally and prepare Phase 3 plan

After the recommendation to accept Phase 2 within the documented local
experimental scope and prepare the next plan, the owner said "go ahead".
Record that scoped exit with partial independent review and the existing
browser/video, maintenance-custody and logout limits. Earlier pending-exit
records remain historical; this is not completed independent certification.

Prepare PHASE3_PLAN.md for the existing solo/free-only Level 3 deliverable.
Prioritize validation readiness and development diagnostics, reusing existing
metadata/practice tools. No Phase 3 implementation, new dataset, user attestation,
freeze, training, calibration, threshold or confirmation is supplied by planning.
Real detector output stays HOLD and automatic rejection stays disabled.
See results/phase2_scoped_acceptance_2026-11-23.json for evidence bindings.

## 2026-11-23 — Implement Phase 3 package A

Owner: "go on and continue" after the scoped acceptance and Phase 3 plan.
Implement only the first ordered readiness package now: bounded fixed-catalog
metadata observations, hash checks, explicit missing/stale evidence and refusal
of real-study/confirmation modes. Reuse strict metadata decoding and preparation
limits. No media, live database, detector execution or new automatic routing.
The tool deliberately grants no authorization, including when metadata hashes
match. Guide-candidate mismatch is reported, not repaired into a fictitious
freeze. See PHASE3_READINESS_RUNBOOK.md and the dated implementation/check records.

## 2026-11-23 — Continue package B admission preparation

Owner: "keep going" after the readiness tool. Recheck existing official-source
text leads and prepare item-level rights/safety/storage/retention/dependence
worksheets. No visual review, image acquisition, approval, enrollment, human
response or source-wide permission is inferred. Actual reviewer/timestamp and
media identity fields remain null. Preserve unknown creator identity and the
shared Van Gogh/source grouping. See PHASE3_ADMISSION_PACKET.md and its dated
source, worksheet and check records. This is metadata/documentation work only.

## 2026-11-23 — Defer personal attestations; continue technical preparation

After clarification that Codex can independently review/test/build preparation
but cannot supply the owner's understanding, blind labels or attestations, the
owner said "go ahead and complte it". Leave the exercise/process pending and
prepare the remaining custody/recovery and diagnostic technical contract.
Demonstrate recovery only on a new admitted color-fixture store with explicitly
synthetic responses/time. No real-study import/backup endpoint, live-store access,
instruction freeze, source admission, actual owner completion or validation is
inferred. Source custody/diagnostic requirements remain enforceable prerequisites
for later real work. See PHASE3_CUSTODY_AND_DIAGNOSTICS_SPEC.md.

## 2026-11-24 — Implement local author appeals

Owner explicitly requested building the local appeals flow and testing harmless
fixtures. Implement FR-26's one appeal per rejected submission with author-only
authority, stale/idempotency binding, immutable request/history, appeal task kind,
normal expiring reviewer capabilities and guarded publication. Exclude the
submission's own person and prior human rejecting person from deciding its appeal.
No new real automatic rejection or detector threshold is added.

Use schema 4 and explicit backed-up offline migration for saved moderation
schemas 1/2/3. Do not auto-migrate saved stores or touch the labeling practice DB.
Add the author demo appeal/retry button and distinguish appeal tasks in the
existing inspector. Existing source/evidence/label restrictions remain unchanged.
See LOCAL_APPEALS_RUNBOOK.md and results/local_appeals_2026-11-24.md for checks,
source/platform coverage and limitations. No new study/production certification.
