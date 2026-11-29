# Airlock — Architecture

Version 1.2 (scientific design draft); local framework update 2026-11-24.
Implements the requirements in `PRD.md`. If this file and the PRD disagree, the
PRD wins and this file must be fixed. Once frozen and tagged, the evidence-gate
file overrides other documents for experimental claims.

Tags: **[Initial default]** = starting value to be tuned. **[Suggested]** = recommended but swappable.

## Current Level 3 implementation

The persistent [private image pilot](../deploy/IMAGE_PILOT.md) uses a dedicated
store bound to its profile and config hash. The author submits a JPEG or PNG to
the authenticated raw-image endpoint, and the decoder subprocess supplies only
a bounded, metadata-free PNG to storage and the worker. The worker records
validated exposure evidence with a HOLD decision. Reviewer claims and role
credentials govern preview, reveal and final decisions. The API and the store
guard against publication from this profile. Video and mock fixture endpoints
are outside the pilot. The temporary solo demo continues to use its own
ephemeral stores and decision policy.

The default real local image demo uses the pinned NudeNet 320n exposure check.
The worker reduces localized exposed female breast, genital, anal and buttock detections to a possible exposure,
no exposure detected, or uncertain result. Overlapping coverage conflicts are
handled per region. The authenticated author status omits boxes; validated scan
evidence preserves them for assigned reviewers. The exposure model and its config
are bound to that evidence. The separate legacy general image flow reports `detector_prediction` alongside
the existing scores in the authenticated submission status. The top validated
score determines the model label, with Uncertain for a tie. The browser queries
status automatically after upload and surfaces unavailable predictions on
failure. The UI labels an NSFW prediction as Possible NSFW and explains that
clothing that conceals genitals or anus does not count as visible exposure.
The broad binary detector does not report whether those body parts are visible.
The prediction does not participate in the publication state machine.

Offline implementation follow-up, 2026-11-24: disabled adapters and HOLD-only
`ScoreOnlyPipeline` connect category outputs to fixed hashed model artifacts.
Offline modeling fits logistic stacks, separates isotonic calibration and uses
validation-only common thresholds with explicit OOF comparator provenance. The
cluster metric/power/diagnostic modules and guarded frozen-score runner now exist.
The runner binds instruction/model/threshold/feature/input provenance, reserves
an external immutable ledger before locked packet access and appends hashed
completed/failed outcomes; it never trains or selects on those packets. Exact
fixed semantics, group membership, shared calibration-ablation fit, resource
bounds and label/slice sensitivity are enforced. [The offline runbook](OFFLINE_ML_RUNBOOK.md)
records contracts and limits: all canonical gates are draft/Untested, real routing
remains HOLD, and real package/model/data/custody/host acceptance is not supplied.

Private service follow-up, 2026-11-24: optional `AIRLOCK_REVOCATIONS_FILE` hot-reloads
a strict digest denylist during credential authentication and fails closed if its
configured file is invalid/unavailable. It preserves existing static actor IDs;
it is not an identity/tenant provider. Optional `AIRLOCK_HEARTBEAT_FILE` records
bounded worker progress bound to data/config/launch nonce outside moderation
storage. Operator-only readiness and metrics use bounded read-only DB queries.
`scripts.staging_service` requires these controls, dedicated explicit paths and
fixture-only intake; it supervises separate API/worker processes on loopback,
stops on lost readiness/child exit and forwards configured API concurrency bounds.
Proxy headers are not trusted by the API. No schema change or automatic data
migration is introduced. [The private service runbook](PRIVATE_SERVICE_RUNBOOK.md)
records credential rotation, lifecycle, signal semantics and target-host limits.

Operations follow-up, 2026-11-24: Gateway normalizes Cache-Control: no-store,
X-Content-Type-Options: nosniff and Referrer-Policy: no-referrer on handled HTTP
responses, including early authentication/body refusals. Route CSP is retained.
Unexpected 500 responses from the outer error layer are outside that wrapper's
guarantee. Services remain loopback-only. The metadata preflight never constructs
a Store or opens model/media bytes; header inspection is not database integrity
or worker readiness. A disposable restore drill starts real API/worker processes
on a restored fixture copy and checks publication guards and new processing.
See [operations preparation](OPERATIONS_PREPARATION.md).

As of 2026-11-24, the ordinary `airlock/` service implements an admitted-fixture
FastAPI service and separate worker with a local SQLite backend. The separately
authorized temporary personal-image and real score-only modes are described
below; they do not enable real automatic approval/rejection. Approved fixture bytes are private BLOBs in
the database, not publicly mounted files. Multipart requests are authenticated
before parsing and bounded in memory. Authors access only their submissions;
operators receive audit metadata, not blanket private-media access.

Durable jobs are claimed in write transactions with an expiring token. Completion
requires the current token, unexpired lease and SCANNING state; stale results are
refused. Interrupted scans recover to HOLD. State transitions/audit writes and
decisions/job completion each commit atomically. Publication is a separate guarded
transaction requiring APPROVED and a committed approving decision. SQLite triggers
also prevent invalid transitions, publication bypass and audit update/delete/replace.

The fixture adapter is a mock returning Section 5 result fields. Fixture startup requires
framework_mock mode and explicit mock_scenarios: true. Synthetic authors select
a demonstration scenario; the operator reads metadata/audit and does not upload.
No real adapter is wired to this fixture mode, and mock scores are not probabilities.

Factory/call execution runs in one daemon thread per Worker with its own asyncio
loop. A monotonic deadline outside that thread refuses late results under the
smaller detector/layer budget. Cooperative calls are also cancelled internally.
A blocked call may continue until completion or worker-process exit; while its
single slot is occupied, subsequent submissions HOLD/SCAN_TIMEOUT rather than
spawning more threads. This bounds concurrent calls and refuses late approval,
but is not process/resource isolation or termination of arbitrary code. Real
adapters require separate isolation/cancellation review before adoption.

The gateway enforces a total body receive deadline using http_seconds, including
chunked requests. Duplicate Idempotency-Key headers are rejected. Interactive
docs/OpenAPI routes are disabled. A per-launch nonsecret health nonce identifies
the API before the launcher/demo sends credentials, mitigating the port rebind
race. A foreign service causes startup failure. Privileged local process/OS
access is outside this boundary.

Escalated authors see HELD/UNDER_REVIEW and cannot download media; operator
metadata/audit retain ESCALATED. Normal reviewer routes cannot access escalation. Dedicated
POSIX data directories are restricted to 0700 and DB/existing journals to 0600;
Windows uses OS account ACLs, with no claimed POSIX-mode equivalence. Do not point
AIRLOCK_DATA_DIR at a shared user directory: startup rejects unsafe roots,
reparse paths and unrelated entries before creating files/restricting permissions.

Leases use persisted epoch time for process/restart coordination. Clock jumps
may cause early HOLD or delayed recovery; token/state/decision guards still
refuse stale publication. This is an availability limitation of the local demo.
Phase 2 now uses immutable decision_history with guarded effective and
published decision references. Automatic completion/recovery, author status and
publication all use that history. Ordinary uncertainty review adds one human
record without replacing the automatic HOLD; claim/task/command/audit/state
writes commit together. Current moderation schema is 5; saved schemas 1–4 require
explicit stopped-service private backup/migration before startup and are never
silently upgraded. The separate labeling-practice DB is not a moderation store.

The local reviewer feature is disabled by default. Separate synthetic reviewer
credentials, person-link checks, expiring digest-only capabilities, strict
idempotent commands and server-generated fixture-only PNG previews/reveal are
implemented. The same-origin static inspector has no credential persistence.
PHASE2_RUNBOOK.md and results/phase2_completion.* describe current coverage.
The historical schema-3 stage added immutable per-decision scan evidence, retained
by current schema 5. Explicit stopped-service
maintenance implements validated registration, status, policy refresh, exact-file
reset and managed backup/adoption/verification/cleanup. It does not rewrite
content history or automatically delete persistent data.

Opt-in video admits only registered generated color fixtures. Hash-pinned local
FFmpeg/ffprobe probe and decode bounded FFV1 input/proxy, with first/last frame
sampling, capped normal/extended plans and aggregate simulated features. Source,
proxy, configuration, frame timestamps/scores and unsampled intervals persist
atomically with automatic decisions. Publication rechecks complete evidence.
Frame selection/reveal uses the same expiring assignment boundary as image review.
Regenerated video proxies must match the scored proxy hash before a frame is
rendered. Successful-rendition audits commit only after rendering and a fresh
claim/policy check; they do not assert client receipt. Previews deduplicate by
frame/claim generation. Notes reject format/bidi controls. Crash-left maintenance
guards have explicit hash/instance-bound recovery with conservative owner-PID
checks. Nonempty guard metadata must contain a valid PID, finite nonnegative
numeric timestamp and generated-format nonce; malformed guards are preserved
for diagnosis. Empty legacy guards retain explicit hash-bound recovery.
--offline remains an explicit caller assertion, not process discovery.
A busy timed-out preprocessing or mock-detector thread slot pauses new job
claims; subsequent jobs stay pending until the slot clears. A permanently stuck
thread requires a worker restart. Managed backup and adoption preflight every
destination ancestor, including the instance directory, before creating paths;
symlink/junction/reparse destinations are refused and rechecked after creation.
These checks assume OS-owner custody and do not provide race-proof filesystem
traversal against a concurrent local path replacement.
The inspector adds a sampled-frame timeline and visible unsampled intervals.
The descriptive E4 compares simulated plans and decoded marker clips with finite
and continuous sampling formulas; it makes no classifier claim.

The earlier native Computer Use attempt remains unverified. Subsequent isolated
headless Chromium fixture checks passed; see the dated browser/self-audit records.
Independent review remains partial. The owner accepted the local Level 3 Phase 2
exit with the documented limits on 2026-11-23; see
results/phase2_scoped_acceptance_2026-11-23.json. Phase 3 work is described in
PHASE3_PLAN.md. Local appeals were introduced under schema 4 and are retained
under current schema 5; production
deployment remains future work. The existing experimental local detector remains
score-only HOLD and is not validated automatic routing.

The historical schema-4 migration rebuilt review task/command tables transactionally to add the appeal
kind while preserving existing records/FKs. The immutable appeals table binds
one author request per submission to its rejected decision and initial task.
The request leaves the effective rejection unchanged, increments revision and
transitions to APPEALED. The appeal-specific history guard accepts a new human
decision only against the matching task/base/reviewer/policy binding.
Application claims also enforce expiry, generation, ownership and distinct-person
eligibility. Source-kind eligibility remains separate from ordinary uncertainty
HOLDs, failures and escalation. Earliest scan evidence supplies appeal renditions.
See LOCAL_APPEALS_RUNBOOK.md for migration, retry and publication boundaries.

### Current operator, replay, secondary decisions and reporting

The owner authorized finishing the remaining local Level 3 framework on
2026-11-24. Phase 3 has an explicit local progression disposition, while actual
study readiness remains BLOCKED_FOR_REAL_STUDY. Final Phase 4/5 local verification and
exit evidence are recorded in
[the completion report](../results/framework_completion_2026-11-24.md) and
checks (private record), including commands, source
identities, failures/skips and scoped completion. PRD/ROADMAP/LEVEL3_SCOPE define the applicable
local narrowing; the full scientific architecture below remains a future design.

`airlock.replay` and `scripts.policy_replay` read bounded mock metadata packets,
validate canonical fixture/split/dependence identity, reproduce saved decisions
under original routing, and evaluate a proposed policy without writing serving
state. CLI inventory validation precedes opening saved score/policy files;
locked/held-source misuse refuses. Missing required features yield rescoring
required rather than guessed outcomes. Original model identity is declared, not
independently verified by replay. Error deltas exist only for explicitly synthetic
labels and are arithmetic demonstrations, not accuracy estimates. Replay has no
real scoring, annotation, confirmatory or automatic configuration-selection mode.

Schema 5 adds immutable `view_events`, `layer2_decisions`, `layer2_commands` and a
nullable Layer 2 reference on audit rows. A configured operator in mock mode can
act only on a PUBLISHED exact admitted fixture with a matching original approval
and current revision. Each secondary decision stores its own sequence/parent,
mock outcome, original publication/media binding, component/routing config hashes,
actor/time and committed demo-event count. Transactions serialize views/rescans;
same-key retries return their original result, conflicting reuse/stale bindings
refuse. A nonapproval removes conservatively through PUBLISHED → REMOVED while
preserving primary history and the published approving reference. REMOVED is
terminal and public media returns 404. Real/local-model-origin and personal-image
rescans are refused. SQL guards and maintenance validation preserve the secondary
chain, publication provenance and removal count. See LOCAL_LAYER2_RUNBOOK.md.

Exposure means explicit synthetic demo events committed before removal. It does
not mean HTTP delivery, distinct viewers, actual human reach or production
analytics; GETs do not create events. New events refuse after removal. Operator
statistics read a consistent local workflow snapshot, with explicit denominators,
null unknowns and bounded recorded latency samples; they are not population
workload, classifier error rates or comparative cost/latency evidence.

The operator page has no credential persistence. Authenticated operator/mock-only
boundaries protect replay and destructive mock controls. Bounded sampling
enumerates discrete marker positions and shows the continuous reference only
where applicable. Failure exercises create isolated disposable fixture stores;
the restart panel simulates lease expiry with a private clock, not a process
kill. It neither changes the source store nor runs a real detector. See
OPERATOR_RUNBOOK.md. All real detector results remain HOLD; real thresholds stay
null and automatic rejection is disabled.

`scripts.framework_report` regenerates deterministic readable Markdown/JSON from
an explicit manifest of bounded saved local metadata under `results/`. It
validates input hashes and supported typed declarations before exclusive new
output creation, rejects malformed/duplicate/nonfinite/locked/study input, and
records input/tool/output hashes. It reads no media, live DB, scores for inference
or arbitrary source paths and executes no saved commands. Overlapping records
are not summed into invented totals; missing status/denominators remain unknown.
Provenance declarations are distinguished from independently verified identity.
Reproduction is not another experiment or selection opportunity. See
FRAMEWORK_REPORT_RUNBOOK.md.

These components do not supply study admission, real blind labels, owner
attestations, instruction/gate freeze, training/calibration, the full confirmatory
validator or E5/E7/E9 evidence. All ML gates remain Untested: "No suitable
confirmatory evaluation was run." Earlier external model review remains partial;
same-team review is self-review. Tests use disposable harmless stores/fresh
headless contexts, not the user's saved stores/browser. Local filesystem custody
and prototype availability limits remain. Project license is TBD; distribution
and production deployment are deferred.

`configs/framework.yaml` is the versioned mock runtime; credentials come from the
environment. Each submission retains the policy/model/config snapshot used when
queued. A worker using a different config holds that job instead of reinterpreting
it. `python -m airlock serve` starts the two local processes; `demo` exercises and
stops them using ephemeral credentials and data. See `PHASE1_RUNBOOK.md`.

An explicit ui-demo launcher now supports manual acceptance with a bundled-image
upload page and a reviewer demo-session button. It uses a fresh ephemeral store
and generated credentials. The convenience API and mock worker now run as tasks
in one process and initialize storage once; ordinary serve retains separate
processes. A reserved loopback socket avoids bind races and falls back to a free
port if the default is occupied. Schema version and table-presence reads share
a consistent read transaction, preventing mixed observations during concurrent
normal-process initialization. Only this mode exposes role
bootstrap; ordinary servers have no such endpoints. Bootstrap validates loopback
Host/custom header/Origin/fetch-site and returns no-store JSON. The current demo
exposes synthetic author, reviewer and operator bootstrap roles to the solo
local user; no independent identity/oversight claim. Normal authenticated /v1
role and publication checks remain. Browser credentials are memory-only, and
Ctrl+C cleans only owned temporary tasks/data. Isolated headless acceptance of
the author/reviewer/operator convenience flow passed; see
results/framework_workspace-browser_2026-11-24.json. The user's browser/profile
was not used; native/other-browser coverage and independent certification are
not claimed.

The original PostgreSQL/Redis/MinIO topology below is unimplemented integration
work. Docker is unavailable on the execution machine. This slice makes no claim
of production storage isolation, real detector performance or a completed
distributed deployment. Reviewer assignments are local fixture workflow only. Host-level DB administrators remain trusted.

---

## 1. Overview

Airlock sits between "user taps Post" and "post goes public".

```
User taps Post
   |
   v
[Upload API] --> private storage (quarantine, author-only visibility)
   |
   v
[Preprocess]  proxy copy, frame sampling, OCR (P1)
   |
   v
[Layer 1 scan]  detectors per frame --> aggregate --> stacked model S1 --> calibrated p1
   |                                                   |
   |                      p1 between thresholds? --> LLM vision check (P1) --> S2 --> p2
   v
 APPROVE --> publish          REJECT --> blocked + reason + appeal          HOLD --> human review queue
   |
   v
[Layer 2]  post-publish deeper rescan --> can pull the post (P1)
```

The base design is **Pipeline A**: scan first, then finish processing and publish. **Pipeline C** (scan and transcode in parallel, cancel transcode on flag) is a P2 stretch goal and is adopted only if measurements show a worthwhile gain (see `EVALUATION_PLAN.md`, experiment E6).

---

## 2. Components

| Component | Responsibility | Suggested technology |
|---|---|---|
| API service | Upload, status, appeals, review actions, stats | Python 3.11+, FastAPI |
| Object storage | Quarantined and published media, proxies | MinIO (S3-compatible) |
| Database | Submissions, scans, results, decisions, audit log | PostgreSQL |
| Job queue | Scan jobs, retries, timeouts | Redis with RQ or Arq |
| Worker | Preprocess, run detectors, aggregate, decide | Python |
| Media tooling | Probing, decoding, frame extraction, proxy creation | ffmpeg |
| Detectors | Per-frame scoring behind a common interface | NudeNet (local), OpenAI Moderation (hosted), LLM vision (P1) |
| OCR (P1) | Extract in-image text | Tesseract or EasyOCR |
| Stacker | Combine signals into a calibrated score | scikit-learn or LightGBM |
| Reviewer UI (decision inspector) | Queue, blurred frames, detector outputs and disagreements, score timeline for video, thresholds, reasons, history, decisions, appeals | Minimal web UI |
| Policy replay tool (P1) | Recompute verdicts from saved scores under a proposed policy, on development or validation data only | Python module plus a small UI view |
| Evaluation harness (offline) | Baselines, ablations, workload frontier, gate enforcement, results ledger | Python, reads `configs/evidence_gates.yaml` |
| Demo app (P1) | Fake social feed to show end-to-end behavior | Small React or server-rendered app |

All suggestions are swappable. **Dependency licenses and provider terms must be verified first** (PRD OQ-6, OQ-7).

---

## 3. Submission state machine

States: `RECEIVED`, `QUARANTINED`, `SCANNING`, `APPROVED`, `PUBLISHED`, `REJECTED`, `HELD`, `APPEALED`, `ESCALATED`, `REMOVED`.

| From | To | Trigger |
|---|---|---|
| (new) | RECEIVED | Upload accepted |
| RECEIVED | QUARANTINED | Stored privately, passed size and duration checks |
| RECEIVED | REJECTED | Future general-ingestion path. The current fixture API refuses invalid uploads before persistence; no RECEIVED/REJECTED audit is created for them. |
| QUARANTINED | SCANNING | Worker picks up job |
| SCANNING | APPROVED | `p <= t_approve` |
| SCANNING | REJECTED | `p >= t_reject` |
| SCANNING | HELD | Between thresholds, timeout, or detector error (default fail-closed) |
| SCANNING | ESCALATED | Severe-category flag |
| APPROVED | PUBLISHED | Publish step completes |
| HELD | APPROVED or REJECTED | Human decision |
| REJECTED | APPEALED | User files appeal (P1) |
| APPEALED | APPROVED or REJECTED | Human decision (final) |
| PUBLISHED | REMOVED | Layer 2 flag or later human action |

Rules:
- `PUBLISHED` is reachable **only** through `APPROVED`.
- A submission never becomes public while in any other state.
- Every transition is written to the audit log with policy version, model version, and reason codes.

---

## 4. Data model (logical)

The original SQLite migration, effective-decision pointer, task transactions,
role matrix and inspector access rules are specified in
[PHASE2_REVIEW_SPEC.md](PHASE2_REVIEW_SPEC.md). The first local history/reviewer implementation now follows this contract;
PHASE2_RUNBOOK.md distinguishes implemented behavior from remaining work.

The table below is the broader logical product model, not the exact current
SQLite schema. Current local schema 5 retains `decision_history`, `scan_evidence`,
review/appeal/command tables and adds the separate secondary/view/command records
described above; `decisions` below is not a replacement for immutable history.


| Table | Key fields |
|---|---|
| `accounts` | `id`, `created_at`, `strike_count`, `risk_notes` |
| `submissions` | `id`, `account_id`, `media_type`, `duration_s`, `file_size_bytes`, `state`, `created_at`, `published_at` |
| `scans` | `id`, `submission_id`, `layer` (1 or 2), `sampling_config`, `status`, `started_at`, `finished_at`, `job_key` (idempotency) |
| `frame_results` | `scan_id`, `frame_index`, `timestamp_s`, `detector_id`, `scores` (JSON), `latency_ms`, `error` |
| `decisions` | `id`, `submission_id`, `verdict`, `calibrated_score`, `reason_codes`, `policy_version`, `model_version`, `decided_by` (system or human), `created_at` |
| `review_tasks` | `id`, `submission_id`, `kind` (hold or appeal), `status`, `assigned_to`, `created_at` |
| `appeals` | `id`, `submission_id`, `user_note`, `status`, `created_at` |
| `audit_log` | `id`, `submission_id`, `event`, `from_state`, `to_state`, `payload`, `created_at` (append-only) |
| `view_events` (demo) | `submission_id`, `viewed_at` (used to compute exposure) |

---

## 5. Detector interface

The synchronous code sketch below describes future image adapters. Current
mocks use async score(frame: bytes) with the same result fields. The bounded-thread
deadline above covers factory/call execution even if the async implementation
blocks. Errors cause HOLD; process death leaves a lease that recovers to HOLD.

```python
class DetectorResult(TypedDict):
    detector_id: str          # e.g. "nudenet", "openai_moderation"
    scores: dict[str, float]  # per-category scores in [0, 1]
    latency_ms: float
    error: str | None         # None when successful

class Detector(Protocol):
    id: str
    def score(self, frame: Image) -> DetectorResult: ...
```

Rules:
- A detector must never raise to the caller. Errors are returned in `error`.
- Each call has a timeout (`detector_timeout_seconds`).
- Hosted detectors must be explicitly enabled in config, because they send media to a third party.

---

## 6. Scoring pipeline

1. **Frame scores.** Each sampled frame is scored by each enabled detector.
2. **Aggregation to video features.** For each detector and category: maximum, top-k mean, count above a reference threshold, and fraction above a reference threshold. Images use a single frame.
3. **Media-derived context features.** OCR link and phone flags from the media (P1), media type, duration, sampling rate. Account features are **not** inputs to the rejection scorer. The core candidate freezes its exact media-feature list, including whether OCR is present.
4. **Stage 1 stacked model (S1).** Inputs: aggregated detector features and media-derived context features only. Output: calibrated probability `p1`. Candidate models: logistic regression and gradient boosting. Calibration: Platt scaling or isotonic regression, fitted on a calibration split separate from training and test.
5. **Stage 2 (P1).** For items with `t_approve < p1 < t_reject`, an LLM vision check receives selected frames (those with the highest stage-1 scores) and returns a structured verdict with a confidence. S2 combines `p1` and the LLM output into `p2`. S2 may begin as a simple rule and become a small model if data allows.
6. **Decision.** Apply thresholds to the final score. Anything still between thresholds becomes HOLD.
7. **Account signals are routing-only and never enter the rejection scorer.** Account risk may only increase sampling density, widen the HOLD band, or request review. Required property test: with the media-derived content scores held constant, changing account metadata alone must never turn APPROVE or HOLD into REJECT. It may turn APPROVE into HOLD. New sampled content evidence from denser sampling may legitimately change the decision. A4 tests routing on real histories; broader rejection scoring would need a separate predefined design and fresh confirmation.

Data splits: train, validation (threshold and hyperparameter selection), calibration, and a locked test set (see `EVALUATION_PLAN.md`).

---

## 7. Configuration (example)

```yaml
policy_version: "0.1.0"
limits:
  max_duration_seconds: 180        # [Initial default]
  max_file_size_mb: 200            # [Initial default]
  normal_path_max_seconds: 60      # [Initial default]
sampling:
  normal_fps: 1.0                  # [Initial default]
  risky_account_fps: 2.0           # [Initial default]
  risky_account_hold_band_widen: null   # owner sets; widens the HOLD band for risky accounts. Never lowers t_reject.
  extended_fps: 0.5                # [Initial default]
  max_frames: 200                  # [Initial default]
  always_include_first_last: true
  scene_change_frames: false       # P2
timeouts:
  layer1_budget_seconds: 30        # [Initial default]
  detector_timeout_seconds: 10     # [Initial default]
  on_timeout: HOLD                 # only permitted action; no fail-open configuration
thresholds:
  t_approve: null                  # set from validation split
  t_reject: null                   # set from validation split
  target_recall_for_flagging: 0.95         # [Initial default]
  target_precision_auto_reject: 0.98       # [Initial default]
detectors:
  nudenet: { enabled: true }
  openai_moderation: { enabled: true, hosted: true }
  llm_vision: { enabled: false, hosted: true }   # P1
review:
  blur_previews_by_default: true
retention:
  rejected_media_days: 30          # [Initial default]
  published_media: "per app policy"
```

Thresholds start as `null` on purpose. The system must refuse to run in production-like mode until they are set from validation data.

---

## 8. API sketch

All endpoints are versioned under `/v1`.

The table is a full-product sketch. Implemented local additions are
`GET /v1/stats`, `GET /v1/operator/options`,
`POST /v1/operator/sampling`, `POST /v1/operator/failure-demo`,
`GET /v1/operator/replay-fixture`, `POST /v1/policy/replay`,
`GET /v1/operator/layer2/{id}`, `POST /v1/operator/views/{id}` and
`POST /v1/operator/rescan/{id}`. Actual author appeals use
`POST /v1/submissions/{id}/appeals`. See the runbooks/API code for exact current
contracts rather than treating the sketch as an implemented endpoint list.

| Method and path | Purpose |
|---|---|
| `POST /v1/submissions` | Multipart upload. Returns `{ "id", "state" }`. |
| `GET /v1/submissions/{id}` | Current state, verdict, reason codes (user-safe). |
| `POST /v1/submissions/{id}/appeal` | File an appeal (P1). |
| `GET /v1/review/queue` | List held items and appeals (reviewer role). |
| `GET /v1/review/{task_id}/inspection` | Decision inspector data: frame references (blurred by default), per-detector scores, disagreements, thresholds, reason codes, timeline data for video, history (reviewer role). |
| `POST /v1/policy/replay` | Recompute verdicts from saved development or validation scores under a proposed policy (P1, operator role). Refuses the locked test set. |
| `POST /v1/review/{task_id}/decision` | Reviewer decision with optional note. |
| `GET /v1/stats` | Aggregate statistics (P1). |

Example status response:

```json
{
  "id": "sub_123",
  "state": "HELD",
  "verdict": "HOLD",
  "reason_codes": ["EXPLICIT_CONTENT_UNCERTAIN"],
  "message": "Your post is under review."
}
```

Ordinary fixture user-facing responses do not expose raw scores or detector
names. The separately authorized opt-in real-score demo deliberately displays
experimental local scores to the owner with HOLD-only/unvalidated wording; it
is separate from score-free annotation/practice and supplies no valid labels.

---

## 9. Jobs, idempotency, and timeouts

- Each scan job has a `job_key = submission_id + layer + sampling_config_hash`. A job with an existing completed key is a no-op.
- Publishing is a separate step guarded by a state check: the submission must be in `APPROVED`.
- Layer 1 has an overall budget (`layer1_budget_seconds`) and a per-detector timeout. Exceeding either triggers `on_timeout`.
- Workers must be safe to kill and restart at any time.

---

## 10. Failure modes

| Failure | Behavior |
|---|---|
| Detector down or error | Item goes to HOLD with `DETECTOR_ERROR` (fail-closed). |
| Layer 1 budget exceeded | HOLD with `SCAN_TIMEOUT`. |
| Queue backlog | Wait grows. Report p95 decision time. No unscanned publishes. |
| Worker crash mid-job | Job retried. Idempotency key prevents double publish. |
| Database unavailable | Uploads rejected with a retryable error. No state is assumed. |
| Hosted API refuses or rate-limits | Treated as detector error. Local detector remains. |
| Storage unavailable | Uploads rejected with a retryable error. |

---

## 11. Observability

- Structured logs with submission ID and state, never raw media.
- Metrics: verdict counts, hold rate, queue depth, latency percentiles per length bucket, detector error rate, appeal and overturn rates.
- Audit log is the source of truth for reconstructing any decision.

---

## 12. Security and privacy notes

- Media in quarantine is accessible only to the author, the processing system, and authorized reviewers for assigned review tasks.
- Reviewer access is role-based. Escalated items are hidden from the normal queue.
- No raw media in logs. Retention is configurable.
- Hosted detectors receive media only when explicitly enabled. In development, only safe test media may be sent to hosted services.
- Secrets live in environment variables, never in the repo.

---

## 13. Pipeline design A versus C (P2 experiment)

| | A: scan, then process | C: scan and process in parallel, cancel on flag |
|---|---|---|
| Wait for a clean post | scan time plus process time | the longer of the two |
| Compute on flagged posts | none wasted | some wasted because cancellation is not instant |
| Complexity | low | higher (two jobs, cancel, synchronization) |
| Extra risks | none | race conditions, retries, load-dependent advantage |

Design C must wait for both jobs before publishing. Whether C is worth its complexity is decided by experiment E6, not by assumption.

---

## 14. Evidence harness (offline)

The evaluation harness is separate from the serving path and reads `configs/evidence_gates.yaml`.

- **Enforcement.** A confirmatory run is refused unless `status: frozen`, the git tag and file hash are recorded, no required field is null (conditional fields apply only when their `enabled` condition is true), values are inside their declared ranges, the test sample was not touched for selection, the comparator is frozen, and every tested configuration is declared and hashed. Resolve the tag in the canonical repository and record its commit SHA and the gate-file SHA256 in an external manifest/run ledger, avoiding self-referential fields. This validator is a requirement and does not exist yet.
- **Same structure for every system.** Each operational detector, ensemble baseline, and Airlock gets the same two-threshold APPROVE/HOLD/REJECT structure, with thresholds selected on the validation split in the same way. Diagnostic controls B0 and S are exempt.
- **Metrics.** Flagging recall and flagging FPR (a flag is REJECT or HOLD), wrongful auto-rejection rate, missed-violation rate, auto-reject precision, hold rate at the assumed prevalence, per-slice results, calibration error.
- **Uncertainty.** Paired cluster bootstrap that resamples dependence clusters (items sharing an origin group, near-duplicate group, or video) and never falls back to a finer unit. If there are too few dependence clusters the highest allowed state is Inconclusive. Strata are cluster composition so both classes stay in every replicate. Undefined or degenerate intervals force Inconclusive. Without source-level resampling the interval describes only the evaluated source(s).
- **Planning.** Discordance and power are estimated from out-of-fold development predictions or pilot data, never from the locked test set.
- **Output.** Each run writes to `results/` with date, git commit, gate-file tag, config hash, policy version, model version, dataset versions, seeds, claim level, and result state.

## 15. Decision inspector data requirements

For every decision the system stores enough to rebuild the inspector view: per-frame detector scores (`frame_results`), aggregated features, the stage-1 and stage-2 scores, the thresholds and policy version in force, reason codes, the sampling config, and the list of unsampled intervals. The inspector shows scores as inputs to the decision and does not present them as proof of a model's reasoning. Frames are blurred by default.

## 16. Policy replay

Replay recomputes verdicts from stored scores under a proposed policy. It reports which decisions would change, the change in measured errors, and the expected review volume. If a proposed change needs features or detector calls that were not stored, the tool says rescoring is required and does not guess. Replay uses development or validation data only. It never reads the locked test set.

That paragraph specifies the broader future evaluation capability. Current
Level 3 replay implements the bounded mock metadata-only contract above;
synthetic error arithmetic and observed mock HOLD fractions are not measured
real detector errors or expected population review volume.



## Owner-authorized ephemeral JPG/PNG intake — 2026-11-22

Only ui-demo enables configs/images.yaml through its private runtime copy. An
authenticated raw-body endpoint avoids multipart disk spooling for original
images. A single bounded decoder subprocess with a minimal credential-free
environment verifies static JPEG/PNG, input/pixel/dimension/text limits and
normalizes via stdin/stdout into fresh metadata-free resized RGB PNG. Timeout or
cancellation kills and waits for the owned decoder. This is not an OS sandbox.

Successful canonical PNG hashes are registered only in the running Store instance;
no permanent fixture allowlist or schema is changed. Transactional submission and
session quotas preserve existing idempotency/history/publication checks. Worker,
reviewer/rendering and public media use the same session admission and SHA256.
Reopening a leftover DB does not recreate that registry and cannot implicitly
approve/serve its personal images. The single-process demo is essential; ordinary
separate-process servers remain fixture-only and expose no personal-image route.
Rendering decodes only admitted normalized PNGs under the explicit image bound;
previews remain blurred, reveal explicit and claim/policy checks unchanged.

Personal input is not training/evaluation data or a safety classification. The
mock scenario determines the result; default uncertainty HOLD is reviewable, but
errors/timeouts/escalation remain private and ineligible for ordinary approval.
Source bytes, filenames, EXIF and personal media are not logged/committed/bundled;
normal shutdown cleans the temporary session. Rights/content are owner-selected,
not independently classifier-verified. See results/datasets.md and the dated
intake design for exact admitted scope, default bounds and limitations.


Windows temporary-path correction (2026-11-22): the demo checks the original
created path for reparse ancestors, then expands benign 8.3 aliases to a canonical
long directory before passing paths into strict storage/marker checks. Ordinary
configured storage and maintenance remain strict; no broad symlink allowance or
root/delete guard relaxation is introduced. Only allowlisted literal setup errors
are exposed as safe notes by the demo launcher. See the dated path-fix evidence.


## 2026-11-22 — Opt-in local real scores, HOLD-only

The owner-approved PRD amendment adds `ui-demo --detector local` solely to the
explicit temporary image demo. The default API/worker and persistent schema
remain mock/fixture-only. Private demo configuration enables the pinned local
model and a distinct review policy; mode is `experimental_local`, simulation is
false, model identity includes its weight hash, and detector configuration hash
is included in runtime provenance. No migration of existing owner stores occurs.

After bounded image normalization/admission, Worker delegates to LocalDetector.
One credential-minimized subprocess per scan verifies exact runtime versions,
model size/SHA and preprocessing SHA, uses CPU ONNX Runtime with RGB 224x224
bilinear /255 mean/std .5 input, validates logits, and returns two softmax scores.
The parent validates finite normalized label scores, exact provenance, media hash
and bounded output. It imposes the predeclared deadline and kills/waits on timeout
or cancellation; no mock fallback exists. Process isolation is not an OS memory
sandbox. Bounds/source choices were recorded before use in the dated design and
dependency records. Model acquisition is a separate explicit setup command.

Every successful result is HELD/LOCAL_SCORES_UNVALIDATED, with simulated_score
NULL. Real outputs go into immutable scan_evidence, including model, processor,
media, revision and runtime provenance; history/audit hold runtime config hashes.
Failure/error/timeout HOLDs have no eligible review task. Only successful scans
can be claimed under local-review-score-hold-v1; human approval/rejection appends
a separate decision. The newly created disposable database's history-chain
guard substitutes successful local-score eligibility plus evidence presence for
mock eligibility. Persistent schema-3 guards and migration paths stay unchanged.
Publication additionally requires human approval, the successful base decision,
validated pinned evidence and current media admission. Copying this database for
persistent use is unsupported; personal-media admission remains process-local.

API status exposes only score summary/provenance to its authorized author; the
review inspector shows full immutable evidence and no simulated cutoffs. Mode
labels and hidden scenario controls distinguish real scoring from mocks. Blurred
previews, explicit reveal, claims, retries and role restrictions remain in force.
No thresholds, calibration, full content-policy implementation, age/violence/CSAM
detection, accuracy claim or evidence-gate advancement is supplied by this model.
See results/local_detector_integration_2026-11-22.md for checks and limitations.

The temporary loopback exposure demo uses `local-exposure-demo-v4` to approve
images with no detected exposure and reject detections outside the breast area.
Breast exposure alone remains held for review because the detector cannot identify
breastfeeding. The reviewer can record `BREASTFEEDING_EXCEPTION` as the approval
reason. The demo keeps approved media private. The general local detector retains
the score-only workflow above.


## 2026-11-22 — Offline validation preparation, not a study runner

`scripts.validation_prep` is separate from serving/worker code. It reads bounded
strict score-free JSON and reuses Phase 0 development-only/complete-inventory
source and dependence checks before any export or synthetic join. Empty pass
files contain IDs/null labels only; hashes/limits and no-authorization flags stay
in separate metadata. A synthetic helper requires exact outcome coverage,
refuses automatic REJECT and emits point calculations without confidence/gate
support. The CLI exposes no real score/label import or threshold selection.

Outputs use exclusive directories/files and a final artifact-hash manifest;
reparse paths and replacement are refused. Interrupted writes may leave owned
partial metadata, never accepted without a final manifest; no automatic deletion.
No images, runtime DB, server credentials, providers or models are accessed.
Completeness/opacity/rights/blindness/coverage remain outside these metadata
checks. See VALIDATION_PREPARATION_RUNBOOK.md for scope, tests and prerequisites.

## Local research artifacts

The development requirements include the pinned CPU inference dependencies
because the scene tests import NumPy and ONNX Runtime. These tests use synthetic
inputs and run without model downloads.

The fixture workflow runs from the checkout. Local scene-preview verification
reports and the sealed infant-care manifest stay in ignored files under
`results/`. The preview verifies the manifest before startup and rejects reserved
images and derivatives it can identify by their recorded hashes. Model weights
and the separate review packet stay under local `storage/`.
