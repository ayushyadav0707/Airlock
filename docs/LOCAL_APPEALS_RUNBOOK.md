# Local appeals flow

Implemented 2026-11-24 under PRD FR-26 and the owner's instruction to build/test
with harmless fixtures. This extends the local reviewer workflow; it does not
validate a detector, implement a production appeals service or change automatic
real routing. Real detector results remain HOLD, thresholds null and automatic
rejection disabled. Mock scenarios and human decisions remain separate.

## Try it in the local demo

Start a fresh temporary demo from the project directory in PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m airlock ui-demo
```

1. Leave the file empty to use the admitted blue fixture. Select **Reject
   automatically** in the mock scenario selector, then upload.
2. Click **Check status** after processing. The item is REJECTED and its public
   media returns 404. Click **Appeal rejection** once.
3. The item becomes APPEALED/HOLD and remains private. Open the reviewer, start
   demo review and refresh its queue. Claim the APPEAL_REQUESTED task.
4. The inspector displays the original rejection in immutable history and uses
   the existing server-blurred preview and explicit reveal controls. Approve or
   reject through the normal claim-bound decision controls.
5. Approval reaches APPROVED first; the separate worker/publication guard then
   permits PUBLISHED. Upholding rejection remains private. Check status again.
   A second appeal is unavailable in either case.

One appeal per submission is the local contract from FR-26, not a calibrated
rate/quota or statistical limit. If a human made the rejection, the same person
cannot claim the appeal using another configured role alias. A different
configured reviewer/person is required. The single-reviewer convenience demo
can therefore review a mock automatic rejection but cannot self-review its own
human rejection. This is an eligibility control, not independent human evidence;
the demo's roles remain synthetic.

The one-command demo uses a fresh temporary schema-5 store and never migrates
or deletes a saved store. Review remains disabled by default outside explicitly
enabled local configurations. The user's labeling practice store is separate
and untouched. See [the local Layer 2 runbook](LOCAL_LAYER2_RUNBOOK.md) and
[the current framework report](../results/framework_completion_2026-11-24.md)
for the later mock rescan/view-event extension and its evidence limits.

## HTTP contract

GET `/v1/submissions/{id}` remains owner/operator restricted and now includes
`appeal.available`, `requested`, `base_decision_id` and `revision`. APPEALED has
verdict HOLD and reason APPEAL_PENDING; the rejected decision remains effective
until an assigned reviewer appends a new human decision.

POST `/v1/submissions/{id}/appeals` accepts only the authenticated owning author:

```json
{"base_decision_id":"REJECTED_DECISION_ID_FROM_STATUS","revision":1}
```

Use the actual current status values, not this illustrative revision. Supply an
`Idempotency-Key` header. The body has no actor, policy, media path, reviewer or
free-text appeal authority. Duplicate fields, extra fields, wrong types, stale
decision/revision and non-rejected states refuse. Unknown/other-owned identifiers
are opaque 404 responses. Operator/reviewer roles cannot request appeals.

The transaction binds the rejection, increments the revision, creates one appeal
task, appends audit events and stores the immutable retry result together. A
failure rolls back all those writes. The original history and scan job remain.
Exact same key/body retries recover the original response even after resolution;
that response is the recorded request result, not current submission status.
Reuse with a conflicting body refuses. A different key after any appeal refuses
APPEAL_ALREADY_REQUESTED. There is no automatic retry loop or repeat appeal.

The author UI retains an unknown request's exact key/body in memory and offers
Retry appeal after response loss. Reload/page exit clears that memory and list,
as in the existing demo; it does not provide durable cross-reload command resume.
No tokens/appeal commands are placed in browser storage. Reviewer logout still
clears client state rather than revoking captured credentials.

## Reviewer and publication guarantees

Appeals reuse queue pagination, exclusive claims, generation/revision checks,
expiry, release, capability binding, body limits, policy verification and private
renditions. Authors, operators, the submission's own person and the original
human rejecting person cannot review that appeal. Escalated items and operational
failure HOLDs cannot be appealed through this rejected-item endpoint.

Release leaves APPEALED, with its original rejection and appeal request preserved.
Restart retains the task; expired claims can be reclaimed. Policy drift fails
closed. Offline policy refresh can replace an appeal task, preserving the kind
and original request while invalidating its old capability/revision. The request
record retains the original task ID as history; the queue supplies its replacement.

Deciding appends HUMAN_APPEAL_DECISION with the reviewer/policy identity and
optional note. It never rewrites the original rejection or invents a model score.
Approving cannot skip APPROVED or the existing publication evidence/media checks.
Video appeals reuse the earliest immutable scan evidence and proxy identity,
including when the rejection was a later human decision. Appeals do not authorize
escalation media access or approve detector-error/timeout HOLDs.

## Current schema 5 and existing moderation stores

Schema 4 introduced immutable appeals and expanded task kinds to hold/appeal.
Schema 5 retains those records and adds immutable mock post-publication decisions
and explicit demo view events. Migration preserves task/command/history/audit
IDs, rows and FK relationships. Schema 1/2/3/4 stores refuse normal startup;
startup never migrates them. Explicit offline migration to schema 5 requires
stopped API/worker processes and an unused backup filename outside the data
directory:

```powershell
& .\.venv\Scripts\python.exe -m airlock migrate --backup 'storage\backups\before-schema5.sqlite3'
```

Use the existing configuration/environment pointing to the intended dedicated
moderation store. Do not point migration at labels.sqlite3 or a user photo folder.
The source must contain only admitted fixture media for this migration/maintenance
path. No live/personal-image store migration is claimed. No saved owner store was
migrated during development. Backup remains in its source schema, and rollback
preserves source state plus the backup on migration failure. Existing schema-3
managed backups remain historical; older schema-1/2/3/4 snapshots can be validated
through an isolated migrate/restore copy without rewriting the originals.

Raw migration destinations remain operator-supplied and subject to the project's
existing local custody assumptions. Managed backup/adoption still applies its
reparse-path restrictions. `--offline` is not global process discovery; local
owner tampering, external latestness/timing and hostile path races remain outside
the prototype guarantees. No distributed/multiworker deployment is certified.

## Evidence

Dated checks and limitations (private record) distinguish
unit/API, live workflow and isolated headless browser results. Tests use only
admitted harmless colors/videos and disposable stores. The user's browser/profile
and saved practice store are not used. All ML gates remain **Untested**:
**No suitable confirmatory evaluation was run.**
