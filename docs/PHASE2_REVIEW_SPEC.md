# Phase 2 decision history and reviewer permissions

Date: 2026-11-21 (Asia/Calcutta). Status: **implementation started by owner
instruction "then start"** after approval of the design recommendations and
technical selections. The local history/reviewer, maintenance and admitted color-video implementation
is complete; [PHASE2_RUNBOOK.md](PHASE2_RUNBOOK.md) records implemented behavior,
commands and gaps. The owner subsequently accepted the local Level 3 Phase 2
exit on 2026-11-23; see results/phase2_scoped_acceptance_2026-11-23.json.
Independent review of post-review fixes remains partial. The dated milestones
below retain their original narrower status; they are not the current exit record.

The contract below preserves automated/human decision history, restricts private
inspection to assigned reviewers and publishes only against the effective
approval under the Level 3 harmless-fixture scope. Sections not covered by the
runbook remain requirements, not claims of existing functionality. Acceptance
scenarios are future/implemented requirements as identified by the saved check
evidence, not blanket assertions that every scenario has passed.

## Scope and governing requirements

This specification expands PRD FR-2, FR-5, FR-21, FR-24-27, FR-30, FR-37-39 and
FR-41, and Architecture sections 3, 4, 8 and 12. Those documents and the safety
rules retain precedence. Phase 1 originally had one automatic decision per submission and no review
tasks or reviewer UI. The new history schema replaces that limitation and the
local uncertainty-review API/client is implemented; detailed coverage is in
the runbook. Video and maintenance coverage is now recorded there; appeals remain later work.

The first review slice is specified to cover immutable decision history, effective
decision selection, held-task assignment, reviewer permissions, blurred fixture
inspection and resolution. It does not replace the full Phase 2 roadmap exit:
video processing, the inspector timeline and the sampling experiment keep their
existing roadmap requirements. Appeals remain in their later phase; their
history requirements are described here only to avoid another schema dead end.
Real detectors, general media admission, hosted calls, public deployment and
real-media labeling remain outside this deliverable.

## Decision history and provenance

An automated HOLD followed by human APPROVE must remain two separate records.
The human record supersedes the automatic decision for serving without deleting,
editing or relabeling the original. Human approval is a workflow action, never a
new model score or evidence that the detector approved the content.

| Proposed record | Required fields and purpose |
|---|---|
| `decision_history` | Unique `decision_id`, `submission_id`, per-submission `sequence`, `parent_decision_id`, `source` (automatic or human), `target_state`, controlled `reason_codes`, `actor_id`, server timestamp, and `simulation` label. Sequence is unique per submission; the parent must be its previous effective decision. |
| Decision evidence | Submission media SHA256, scan/job reference for automatic decisions or review-task/command reference for human decisions, the exact policy/model/config identifiers used, and `simulated_score` only for automatic mock results. Human scores are null. |
| Policy provenance | Preserve original submission/scan policy, model and config identifiers. Record the reviewing policy version and its artifact hash separately; never overwrite old provenance when policy changes. A human decision references the original evidence rather than claiming to rerun its model. |
| `submissions` additions | `effective_decision_id`, monotonically increasing `revision`, and `published_decision_id` when publication commits. The effective pointer is a guarded projection of history, not a replacement for history. |
| `review_tasks` | Unique task ID, submission ID, kind, status, base decision ID, expected submission revision, assignee, assignment generation, claim expiry and creation/completion timestamps. Pinned review policy version/hash are stored per task. Claim secrets are stored as digests, never in audit or response history. |
| `review_commands` | Command kind, actor/task-scoped idempotency-key digest, canonical request fingerprint and committed result: decision ID/revision for resolution, or assignment metadata for claim/release. Non-decision commands have no decision ID. This identifies a retry without recording bearer tokens or raw media. |

Decision history and committed command records reject UPDATE, DELETE, replacement
and conflicting upsert through application paths and SQL guards. The audit log
retains its append-only guards. A trusted local DB administrator can remove
guards; this remains outside the local-demo boundary.

An optional reviewer note is bounded by versioned configuration, rendered as
plain text and available only in authorized task inspection. Operators retain
actor/reason/decision references through audit without note contents in this
slice. Notes are never required to describe content, sent to authors, or
copied into ordinary logs. Do not accept arbitrary HTML, media attachments or
client-supplied actor/time/provenance fields as authoritative.

### Selecting the effective decision

The effective decision is the submission's guarded pointer to its committed
history chain. Ordering uses the per-submission sequence and revision; client
timestamps, wall-clock ordering, and an arbitrary historical APPROVED row cannot
select the winner. A normal review command must reference the current effective
decision and expected revision. Stale, missing, cross-submission or branching
references fail closed.

The first automatic decision becomes effective when scan completion commits.
A valid reviewer resolution appends the next record and advances the pointer
once. It preserves the automatic HOLD and its audit events. Missing or
inconsistent pointers block decisions/publication; they never fall back to the
most favorable historical result.

## Review tasks and permitted transitions

A task is a workflow record, distinct from a content decision. Claiming,
releasing, expiring or skipping it does not change the content verdict.

| Submission condition | Required task behavior | Allowed content transition |
|---|---|---|
| HELD after mock uncertainty | Create one ordinary hold task atomically with scan completion. | Assigned reviewer may resolve HELD to APPROVED or REJECTED. |
| HELD after timeout, detector error, interruption, config or storage-integrity failure | Show a restricted failure category to operators; do not create an ordinary approvable task. | No automatic or ordinary-review approval in this slice. A separate recovery/rescan flow must be defined before changing this rule; never override media integrity failure. |
| ESCALATED | No normal queue/task access, preview, reveal or normal reviewer action. | No new transition; retain the existing terminal escalation stub. |
| APPROVED or PUBLISHED | Not a held-task candidate. | Existing publication path only; review cannot rewrite a completed outcome. |
| REJECTED or APPEALED | Reserved for the later appeals feature; no appeal routes added by this slice. | Later appeal resolution must append history using REJECTED to APPEALED to APPROVED/REJECTED. |
| REMOVED | Not an ordinary review candidate. | No republishing through the hold workflow. |

Task states are `OPEN`, `CLAIMED`, `COMPLETED` and `CANCELLED`. Only one active
ordinary task may exist for the same submission and base decision. Claiming
atomically selects an eligible open task for the authenticated reviewer and
binds a new assignment generation to the client's expiring claim capability.
Queue summaries expose only task ID/generation, broad reason category and
scheduling metadata; claiming does not require prior raw-media or full-evidence
access. A configured per-reviewer active-claim cap limits concurrent assignments.

Release/skip or claim expiry reopens a still-eligible task and invalidates its old
capability. It does not create a HOLD decision or discard the existing one.
Completion closes the task; a replay cannot reopen it. If eligibility disappears,
cancel the task and invalidate access. Reassignment, revocation, expiry and
resolution are checked on every inspection/action request, not only when the
task is initially claimed. Persisted expiry has the same clock-jump availability
limitations as Phase 1; assignment generation and revision checks remain required.

## Role and resource permissions

Credentials resolve to server-controlled identities and roles. Reviewer identity
is never taken from a form field, URL owner, note or client header. Reviewer
credentials are distinct from author and operator credentials; duplicate or
ambiguous credentials fail startup. No existing token silently gains a role.

| Action | Author | Assigned reviewer with live claim | Other reviewer | Operator | Processing worker |
|---|---|---|---|---|---|
| Upload approved fixtures | Own submission | Deny | Deny | Deny | No HTTP role |
| Read author status | Own, with existing redaction | Deny through author route | Deny | Metadata as currently permitted | Internal processing only |
| Download author private media | Own, except ESCALATED | Deny through author route | Deny | Deny | Internal media verification only |
| List normal queue summaries or claim eligible task | Deny | Allow | Allow with reviewer role | Deny by default | Create eligible task atomically |
| Read full inspection and decision history | Deny | Assigned task only | Deny | Metadata/audit only; no preview or reveal | Needed scan evidence only |
| Fetch blurred preview or explicitly reveal | Deny through review route | Assigned task only, with separate reveal action | Deny | Deny | Generate safe preview when implemented |
| Resolve held task | Deny | APPROVE/REJECT for eligible task | Deny | Deny | Cannot impersonate human reviewer |
| Read audit records | Deny | Task-scoped decision history, not global audit | Deny | Existing operator audit access | Append workflow events |
| Publish | Existing owner route, gated | Deny through publish route | Deny | Deny | Guarded publication after committed approval |
| Inspect escalated media | Deny | Deny | Deny | Deny; identifiers/state audit only | Existing mocked processing only |

There is no escalation-media role or operator override in this draft. A separate
restricted role/process would need explicit scope and safety review before any
such access exists. An authenticated request without the route's role receives
403. A reviewer with the route's role but without current resource access gets
404, including expired/reassigned/escalated task IDs. Missing/invalid credentials
get 401. An authorized holder submitting a stale revision or conflicting action
gets 409. These responses must not reveal another task's owner, state or contents.

Self-review must be denied using stable person identity when author and reviewer
identities are linked. Approved local design: separate synthetic personas and
credentials. Stable identity mappings, when present, must enforce this restriction. A solo operator may hold both demo
credentials but must not present that setup as independent human oversight.

## Inspector and preview access

The default inspector shows server-generated blurred reduced-resolution fixture
previews, the original simulated evidence, applicable policy/cutoffs, decision
history and current task status. Missing evidence is shown as unavailable; do
not invent detector disagreements, frames, calibration or scores. Operational
inspection is separate from blind dataset labeling and grants no access to
locked evaluation data or labeling tools.

Blur must happen before bytes reach the client. CSS blur, hidden raw image URLs,
prefetched originals and a raw-media response labeled as blurred do not qualify.
Until the selected renderer is verified and integrated, show a placeholder
with no original bytes. An explicit authorized reveal may return
only an admitted harmless fixture. This interim placeholder does not satisfy
the blurred-preview requirement or complete the inspector; genuine server-side
blurred previews are required before claiming that requirement complete. Reveal requires an explicit user action
and a fresh server permission/claim check; authorize only the requested frame or
fixture as an unblurred PNG rendition, never a directory or all submissions. Record actor/task/media identifiers
and the action, not raw media or claim secrets.

Inspection, preview, reveal and decision responses use `Cache-Control: no-store`;
the UI does not persist originals, bearer credentials or claim secrets in browser
storage or a service worker. Revoke access on task loss and clear displayed
originals on navigation, release, completion, expiry or logout. Already received
bytes cannot be recalled; the UI must not promise retrospective revocation. Queue pages contain
no raw thumbnails, notes or original-media URLs. Any eventual browser session
mechanism must address request forgery and credential storage before adoption;
this draft does not introduce cookie sessions or a frontend dependency.

## Proposed API contract

Paths extend the architecture's review API sketch. All review routes authenticate
before parsing bodies, enforce configured request size/time limits, and reject
duplicate authorization/idempotency headers as applicable. Write commands accept
only defined fields, and all identities/authorization remain server-derived.

| Route | Request and response contract |
|---|---|
| `GET /v1/review/queue` | Reviewer-only bounded pagination of eligible task ID/generation summaries. No ESCALATED records or counts, full history, notes or media links. |
| `POST /v1/review/{task_id}/claim` | Idempotency key, expected task generation and a client-generated random capability in a dedicated header; atomic claim by authenticated reviewer. Return task generation, expiry, base decision ID and submission revision. Another reviewer cannot take a live claim. |
| `GET /v1/review/{task_id}/inspection` | Live claim capability required in a dedicated header, not a URL. Return task-scoped evidence/history and references to authorized blurred previews; never raw bytes/URLs by default. |
| `GET /v1/review/{task_id}/preview/{frame_id}` | Recheck assignment, state and media identity. Return only server-blurred preview bytes; frame belongs to this task's submission. |
| `POST /v1/review/{task_id}/reveal` | Live claim, explicit frame/fixture reference and idempotency key. Return only the explicitly requested unblurred PNG rendition after authorization, with identifier-only access audit. Do not issue a reusable public-media URL. |
| `POST /v1/review/{task_id}/release` | Live claim, generation, expected revision and idempotency key. Release/skip task and revoke capability; leave content HELD. |
| `POST /v1/review/{task_id}/decision` | Live claim, generation, base decision ID, expected revision, APPROVE/REJECT, controlled reason and optional bounded plain-text note; required idempotency key. Return committed decision ID, new revision and current review result. |

The client generates a credential-strength capability using cryptographic
randomness before claiming and keeps it only in session memory. The server
validates its configured shape/size and stores only its digest. Bind that digest,
reviewer, task and expected generation into the claim command fingerprint.
After response loss an exact authenticated retry using the same capability/key
returns the same still-live assignment metadata without issuing a second claim
or needing plaintext secret recovery. An expired/reassigned claim cannot be
revived by retry. Header values must be redacted from request/error/access logs.
Compare capability digests in constant time. Capability possession alone never
replaces current role and assignee checks. Sensitive reads must commit their
identifier-only access audit before sending bytes; an audit failure returns a
retryable error without media. This is an authorization snapshot at request
time, not a promise to recall bytes already delivered.

Renewal is deferred: a reviewer whose claim expires must reclaim with a fresh
capability and refresh inspection before acting. Durations, capability strength,
page/body/note bounds and preview parameters must be versioned configuration with
the selected initial defaults below when implementation is authorized; no
performance numbers are asserted.

## Atomic resolution and publication

Resolve under a single SQLite write transaction:

1. Authenticate current reviewer and validate task access. Look up the
   actor/task-scoped idempotency key. An exact committed retry may
   return its recorded outcome after its own claim expires/completes, provided
   the actor still has reviewer access to that retained completed assignment.
   Revoked roles or reassigned resources do not receive an old response. A
   different fingerprint under the same key returns 409. A new command never
   uses the retry exception to bypass a live-claim check.
2. For a new command, check current claim digest/generation/expiry, eligibility,
   base decision ID, expected submission revision, reviewer policy identity and
   original media hash. Verify fixture bytes remain admitted and unchanged. The
   fingerprint binds actor, task, generation, base decision, expected revision,
   verdict, reasons, note and capability digest; raw secrets are never persisted.
3. Append the human decision with its parent, next sequence, server actor/time,
   policy identity, reason and optional note. Advance the effective pointer and
   revision; transition HELD to APPROVED/REJECTED; complete the task and revoke
   the claim. Append decision/state/task audit events and the committed command
   result in the same transaction. No partial state may commit.
4. Return the committed result. Publication is a subsequent guarded transaction;
   a decision response means review committed, not that publication succeeded.

Two concurrent reviewers, simultaneous reclaims, repeated clicks and competing
keys must produce at most one resolution for a task/base revision. Failure or
process death before commit leaves the previous HELD/history/task state intact;
death after commit permits an exact retry without another decision. A failed
audit/history write rolls back resolution. Raw notes/media/secrets are excluded
from operational error logs.

Publication must check APPROVED, a current effective decision belonging to the
same submission with target APPROVED, a valid history chain, and matching media
identity. It must never use `EXISTS(any historical APPROVED)` as authorization.
The publication transaction records that exact decision ID and audit event with
the state change. Invalid provenance or unresolved operational integrity failure
blocks publication; there is no fallback approval. Restart after human approval
but before publication may publish that same effective approval once. A late
automatic scan result cannot replace a completed human resolution.

Public downloads continue to require PUBLISHED and unchanged admitted bytes;
their recorded publication decision must remain consistent with this submission's
effective approval. Review routes cannot turn private preview/reveal responses
into public assets. Conflicting pointers or missing history fail closed.

For an eventual appeal, preserve the rejection as history and keep APPEALED
private until its new effective human approval passes the same publish guard.
This is a future compatibility requirement, not authorization to add appeals.

## Migration from the Phase 1 database

Migration must precede reviewer writes and update all automatic completion,
recovery, status/history and publication queries/triggers together. Merely
adding a history table beside the old `decisions` lookup is insufficient.

- Stop API and worker writers and make a private SQLite-consistent backup; do
  not copy a live database file without its transactional state. Keep backup
  media outside the repository/review ZIP and under the same storage protections.
- Run explicit transactional schema migration with a new schema version. Reject
  unsupported versions and make old binaries refuse the new schema. Preserve
  the old data until the migration's verification and restart checks pass.
- Backfill each existing decision into its first history record with original
  values/timestamps and deterministic, repeatable migration identity. Preserve
  original audit rows unchanged. Mark newly reconstructed links as migration
  provenance; never fabricate original reviewer, model or config evidence.
- Validate decision/state consistency, foreign keys and fixture media hashes.
  APPROVED/PUBLISHED require matching approving history; HELD/REJECTED/ESCALATED
  require corresponding decisions. Pre-decision states may have no pointer;
  REMOVED may retain its historic approval but cannot publish. Malformed stores
  abort migration and stay offline for explicit repair, without forced approval.
- Set effective pointers and published-decision references only from validated
  records. Create eligible ordinary tasks for held uncertainty only. An existing
  PUBLISHED item stays published without a second publication/audit event;
  escalated author redaction survives migration.
- Validate counts, preserved hashes/audit bytes and history/sequence constraints.
  Test injected failures and successful reruns. On failure roll back; after new
  writes, do not downgrade or replay an old backup automatically. Restoration
  requires stopped writers and an explicit recovery procedure acknowledging
  loss of post-backup changes.

## Acceptance scenarios for later implementation

These are required future tests, not newly executed checks. Use approved harmless
fixtures, synthetic identities and mocked escalation only.

| ID | Scenario and required outcome |
|---|---|
| DH-A | Mock HOLD then assigned human APPROVE: retain both immutable records and original provenance, advance the pointer, complete task, publish only via APPROVED against the human decision. |
| DH-B | Mock HOLD then human REJECT: retain both records, keep private and refuse publication despite any unrelated/historical approval. |
| DH-C | UPDATE/DELETE/REPLACE/conflicting upsert of history or committed command rejected; attempts to select another submission's decision or a stale approving record cannot publish. |
| DH-D | Failure injected between each resolution write rolls back all new decision/state/task/audit/command changes. Lost response and crash-after-commit retry return the same decision ID. |
| DH-E | Concurrent claims, stale generation/revision, reassignment, revoked reviewer and lease expiry cannot resolve or inspect using old authority; competing decisions commit at most once and the per-reviewer claim cap is enforced atomically. |
| DH-F | Same key and fingerprint replay creates no new history; changed payload under that key returns 409. Retry exception cannot bypass revoked roles or disclose another assignment. |
| DH-G | Author/operator/unassigned reviewer cannot claim with the wrong role, view task evidence/media, submit a decision or impersonate reviewer via request fields. Linked self-review is refused. |
| DH-H | ESCALATED absent from normal queue, counts, history, preview/reveal and review actions; guessed IDs fail, author retains generic held status and operator sees identifier-only metadata/audit. |
| DH-I | Default inspection/network responses contain server-blurred previews, or a placeholder with no original bytes while preview tooling is pending. No raw prefetch, URL, CSS-only blur or cached original. Reveal requires explicit action plus a fresh claim/media check. Placeholder-only operation cannot pass the inspector blurred-preview requirement. |
| DH-J | Release/skip/expiry leaves HELD, revokes old access and permits a fresh eligible claim. Completed/cancelled tasks cannot receive a new resolution. |
| DH-K | Worker death after human approval but before publish recovers once; stale scan results and pointer/media corruption cannot publish or overwrite human history. |
| DH-L | Migrate valid Phase 1 states, including existing published, escalation and recovered HOLD. Audit/original decisions preserved, repeated migration safe, invalid stores/unknown schema/fault injection fail without partial upgrade. |
| DH-M | Notes are bounded/plain text and absent from author responses/logs. All task writes and sensitive reads produce appropriate identifier-only audit; audit failure prevents sensitive read/mutation. |
| DH-N | Timeout/config/interruption/integrity HOLD cannot be manually approved under the approved no-override rule. Missing/revised policy or media hash mismatch refuses resolution and keeps private. |
| DH-O | Proposed reviewer configuration rejects ambiguous credentials and unsafe/missing required bounds. Authentication, total body deadlines and duplicate-header protections apply to every new route. |

The future slice acceptance gate additionally requires the Phase 1 regressions,
live restart checks and new migration/reviewer end-to-end checks to pass with
captured versions, source/config hashes and skips. It cannot alone satisfy the
full Phase 2 video/inspector/sampling exit or any ML gate.

## Approved design choices

Owner approval recorded 2026-11-21: "Yes, go with these recommendations and
update the Phase 2 specification." This approves the following choices for the
first local review slice; it does not authorize implementation or expand media,
model, deployment or full Phase 2 scope.

| Choice | Approved decision |
|---|---|
| Operational-failure HOLD | Ordinary review handles uncertainty only. Timeout, detector error, interruption, configuration and integrity failures stay private. Define recovery/rescan separately; no scan-failure override in this slice and never override media-integrity failure. |
| Reviewer identity and assignment | Separate synthetic author, reviewer and operator credentials. Atomic reviewer self-claim with a versioned active-task cap. No operator override. Deny linked self-review and make no claim of independent oversight from a solo demo. |
| Policy changes during review | Pin each task to a mock policy version and artifact hash. Refuse resolution when it changes or is unavailable until the task is explicitly refreshed under a separately defined workflow. Preserve original scan provenance. |
| Claim credentials | Client generates a random capability and retains it only in session memory; server stores its digest. Every request checks reviewer identity, assignment generation and expiry. Capability possession alone grants no access. |
| Preview and limits | Require genuine server-generated blurred previews before declaring the inspector complete. Until the selected renderer is verified/integrated, use a placeholder and an explicit authorized reveal limited to admitted harmless fixtures. Request, note, pagination, active-claim, expiry and preview limits belong in versioned configuration. |
| Retention | Keep fixture-only decision history and optional minimal notes with the private database until an explicit demo reset. Remove temporary migration backups only after migration validation through an explicit cleanup step. Define a separate retention policy before any real-user data. |

Appeals, escalation-media access and operator overrides are excluded from the
first review slice. The history design accommodates later appeals without
implementing them. Complete the ordinary uncertainty HOLD to human decision to
guarded publication workflow first.

## Local retention and reset boundary

History and committed commands stay immutable during normal operation. An
explicit demo reset discards the dedicated fixture-only database as a whole;
it is not a route for editing decisions or deleting selected audit rows.
The reset must identify the exact dedicated demo storage, stop its writers and
make the loss of local history clear. It must not remove unrelated user files,
retained backups or other environments. No reset is executed by this task.

Notes remain optional, bounded and minimal, with the same private database
lifetime. Temporary migration backups remain protected until migration checks
and restart validation succeed, then require an explicit cleanup step targeting
only those temporary backups. On failed migration, preserve the recovery backup.
Do not silently delete backups at startup or infer approval to discard unrelated
backups. No production retention period or real-user storage is authorized.

## Finalized technical selections

The owner requested finalization without implementation on 2026-11-21.
[The design decision record](../results/phase2_design_selections.md) contains
chosen default values, rationale, primary sources and the canonical future mock
policy content/hash. These are design selections; dependency installation,
artifact verification and acceptance execution remain future engineering work.
No unresolved owner policy choice blocks drafting the first review slice.

### Preview renderer and fixed media scope

Select Pillow==13.0.0 without extras for the future server renderer. Release
metadata and the version-tagged MIT-CMU license were checked through primary
sources in the decision record. Preserve relevant notices; the Windows project-local wheel was verified and installed during this
implementation. See results/phase2_dependency_review.json for its hash, notice
review and advisory limits. Other platform artifacts/distribution require their
own checks; this is not a blanket compatibility or redistribution approval.

Only after exact fixture admission and hash verification, open bytes in memory
with the PPM format allowlist, load under the configured pixel ceiling, convert
to RGB, and thumbnail with LANCZOS within the configured maximum edge without
upscaling. Apply GaussianBlur to the rendition. Save through a fresh RGB image
as PNG without copying input metadata; return image/png, no-store and nosniff.
The explicit reveal endpoint uses the same verified source/PNG conversion without
blur. It never falls back to the author's raw-media endpoint or broad decoder.
Warnings for decompression limits, corrupt data, generation errors, deadline or
output-limit failure return no media. No cached public rendition URLs are issued.

Use a single bounded rendering slot per API process. A timed-out native call
retains that slot until it actually finishes; reject busy requests with a
retryable error instead of accumulating background calls. Refuse late output.
This bounds concurrent work without claiming arbitrary native-code termination.
Until the selected renderer passes its checks, retain the approved placeholder.
The current solid-color fixtures cannot demonstrate visual concealment: require
a safe nonuniform in-memory renderer test in addition to HTTP fixture checks,
without admitting new upload bytes. No general redaction effectiveness is claimed.

### Configuration contract and initial limits

configs/review.yaml now carries the selected initial defaults and keeps review
disabled unless explicitly enabled. Values and rationale
are recorded in results/phase2_design_selections.md and are not measurements.

| Future review setting | Selected default |
|---|---|
| enabled | false; explicit enablement requires reviewer credentials and valid policy artifact |
| max_request_bytes / body_receive_seconds | Reuse framework limits: 8192 bytes / 5 seconds |
| max_note_utf8_bytes | 1024 |
| queue_default_page / queue_max_page | 20 / 50 |
| max_active_claims_per_reviewer | 1 |
| claim_seconds | 300; no automatic renewal |
| capability_random_bytes / encoding | 32 / lowercase hexadecimal, exactly 64 characters |
| max_idempotency_key_characters | 128 ASCII characters, as in Phase 1 |
| preview_max_edge / max_decoded_pixels | 256 pixels without upscaling / 65536 pixels |
| preview_blur_radius | 8 pixels on the rendition |
| max_rendition_bytes | 65536 for preview and reveal PNG responses |
| rendition_seconds / concurrent_renders | 5 seconds / 1 per API process |

Limits are validated at startup and remain finite/positive. Reject booleans as
numbers, overflow/non-finite values, wrong types and invalid default/max pairs.
These values are fixed ceilings for the first local slice; a proposed increase
requires a documented design revision. Clients cannot override them. Trim no
excess content silently: normalize note line endings, enforce the UTF-8 byte
limit, reject control characters except LF/tab and render using textContent.
An independent body-size check still applies to JSON escaping overhead.

Queue pagination uses a bounded cursor over server ordering (creation time, task
ID). A decoded cursor is only a position hint, never authorization; every page
reapplies role/eligibility filters. Malformed cursors or out-of-range page sizes
fail validation. Claims may race with listing and return 409; the UI refreshes
rather than assuming a listed task is still claimable.

### Synthetic identities and browser integration

Use fixed server principals with role separation:

| Environment credential | Principal | Role and synthetic person |
|---|---|---|
| AIRLOCK_AUTHOR_TOKEN | author | author / demo-author |
| AIRLOCK_SECOND_AUTHOR_TOKEN | second-author | author / demo-second-author, optional as in Phase 1 |
| AIRLOCK_OPERATOR_TOKEN | operator | operator / demo-operator |
| AIRLOCK_REVIEWER_ONE_TOKEN | reviewer-one | reviewer / demo-reviewer-one, required when review enabled |
| AIRLOCK_REVIEWER_TWO_TOKEN | reviewer-two | reviewer / demo-reviewer-two, optional second reviewer |

Keep Phase 1's distinct ASCII credential requirements. All active credentials
must be pairwise distinct. Person links are server-controlled configuration;
when an author and reviewer share a person ID, exclude that submission from
queue/claim and reject all review access, including guessed IDs. Synthetic person
IDs describe the demo, not identity verification of real people. Disable review
routes when review is disabled. Do not grant reviewers access by reusing existing
author/operator tokens.

Choose same-origin static HTML and vanilla JavaScript served by the loopback API;
no frontend framework, CDN assets or new template dependency. Enter the reviewer
bearer credential into a password input for the local session, clear that input,
and retain the credential only in JS memory. No cookies, localStorage,
sessionStorage, IndexedDB, URL credentials or service-worker caching. Clear
credentials, capabilities and displayed images on logout/reload; clear task
capabilities/images on loss of assignment or completion. The browser cannot
promise secure memory erasure or recall of bytes already displayed.

Generate claim bytes with crypto.getRandomValues; send the hex capability in
X-Airlock-Review-Claim, never in a URL. Store only its SHA256 digest server-side
and compare digests in constant time. Redact both that header and Authorization
from logs. Use bearer headers on authenticated requests, bounded request bodies,
textContent for untrusted text and no permissive cross-origin configuration.
No cookie authentication or wildcard CORS is introduced. Rotate/revoke identities
through stopped services and environment/configuration changes followed by
restart; hot credential reload and operator user-management APIs are out of scope.
All requests validate the currently active identity, assignment and generation.

### Mock policy identity and explicit task refresh

configs/mock_review_policy.yaml now contains the selected mock-review-v1
artifact. Its canonical content and SHA256 match the design record. Startup with review enabled
requires the strict, duplicate-key-rejecting artifact and its declared hash.
Tasks pin version/hash at creation. Before new review actions, verify the current
artifact bytes and pin; policy drift or absence blocks resolution. No automatic
refresh occurs on startup, and no change rewrites original scan provenance.

Task refresh is an explicit local maintenance operation with API/worker writers
stopped, never an operator HTTP override or a content decision. Its transaction
validates the current HELD/uncertainty decision, expected submission revision,
old task generation and both old/new policy identities. Cancel the old task,
invalidate its capability, increment submission revision, append identifier-only
refresh audit, and create one OPEN replacement pinned to the new policy and same
effective decision. Leave history/content state unchanged. Use an idempotent
maintenance command ID; repeat returns the same replacement, while conflicting
reuse fails. Reviewers must claim and inspect afresh. Never refresh escalation,
operational-failure HOLD, completed content or unknown media into eligibility.
The offline refresh implementation and refusal checks are recorded in the current completion evidence; drift blocks actions until explicit refresh.

### Dedicated storage reset and migration backup cleanup

Use an explicit storage marker .airlock-demo.json containing a generated instance
ID and local-fixture-only designation, alongside the database in the dedicated
data directory. Register a Phase 1 directory only through explicit migration
validation; never label an arbitrary populated folder as disposable automatically.
The marker is an accidental-deletion guard, not protection against trusted OS
administrators. Markers are created only by explicit validated registration.

The implemented explicit reset procedure requires the resolved absolute data path,
expected instance ID, stopped writers and a preview of the exact files affected.
Reject filesystem roots, home/project roots, symlinks/junctions/reparse points,
instance mismatch and unexpected directory entries. Remove only the named demo
DB, its verified SQLite journal siblings and that marker; leave the directory
and all other storage/backup paths alone. No recursive deletion or glob-based
cleanup. Reset destroys all of this demo's local history and must say so; an
explicit reset command targeting that instance is required, with no startup or
elapsed-time deletion. Unknown files cause refusal rather than broader cleanup.

Select storage/backups/<instance-id>/<migration-id>/ for private migration
backups outside the data directory. A manifest records only safe identifiers,
source/backup schema and DB hash, migration ID and validation state; the backup
contains fixture media and remains excluded from repository/review packets.
The explicit cleanup operation requires the exact migration ID, matching instance,
successful schema/history checks plus restarted-service verification and the
manifest/DB hashes. After path/reparse/unknown-entry checks, remove only that
migration's named backup file and manifest. Preserve failed/incomplete migration
backups and unrelated backups; no automatic cleanup or retention clock. Windows
account ACL protections and POSIX private modes must cover backup paths too.
No reset or cleanup operation is executed by finalizing this design.

### Additional acceptance requirements

In addition to DH-A through DH-O, future tests must cover exact default validation,
role-disabled behavior, both synthetic reviewers and linked self-review, the
in-memory capability lifecycle, rendering busy/deadline behavior, PNG metadata
removal and deterministic Gaussian blur on a nonuniform input. Test policy refresh atomically,
including response loss, stale capabilities and unchanged decision history.
Test reset/cleanup refusal for wrong instance, traversal/reparse paths, unknown
files and incomplete backup validation, using isolated disposable fixture paths.
The saved verification record identifies implemented test coverage; maintenance-specific acceptance checks are recorded in phase2_completion_checks.*. This contract does not label all
scenarios as passed.

Implementation sequence (now authorized): verify selected dependency
artifacts; implement/test migration and effective-decision guards; add task,
permission and idempotency transactions; add configured rendering and the static
inspector; then capture acceptance evidence. Refresh/reset/cleanup are explicit
maintenance operations with their own refusal tests before use. The choices are finalized for this local slice and implementation is now
authorized. Current coverage/gaps are in PHASE2_RUNBOOK.md; no full Phase 2 exit
is claimed. Maintenance is implemented and checked only on disposable fixture stores.


## Independent-review corrections, 2026-11-21

The owner authorized fixing applicable Claude findings and rerunning Windows
checks. Video renditions must verify the regenerated proxy hash against scored
immutable evidence. Preview/reveal success audits follow rendering plus a fresh
claim/policy check and mean authorized generation, not client delivery; repeated
previews deduplicate by frame/generation and exact reveal retries by command.
Notes reject Cf format/bidi characters as well as forbidden Cc controls.

Crash-left guards record PID/time/nonce and have explicit dry-run/hash/instance-
bound recovery; live or ambiguous owners refuse. Legacy empty guards require an
explicit stopped-service assertion, never time-based auto-removal. Startup refuses
unsafe/shared/reparse data directories before creating files/changing modes.
--offline is a caller assertion rather than global service detection. A still-busy
preprocessing slot leaves new jobs pending. Failure HOLD recovery remains outside
ordinary reviewer authority. See PHASE2_RUNBOOK.md and
results/phase2_post_review_disposition.md for exact boundaries and evidence.
