# Phase 3 custody and development diagnostic contract

Prepared 2026-11-23. This completes an independent technical preparation step:
the custody/recovery design and a disposable fixture recovery demonstration.
**Real-study custody implementation/acceptance and the diagnostic runner remain
pending.** No data, human attestation, canonical instruction/gate freeze or
automatic operating decision is produced here. Independent review is still partial.

The owner asked to defer the understanding exercise and continue technical work.
The draft conversation response to the flowers prompt is not a completed exercise,
instruction confirmation, study label or blindness attestation. Its assistance
history remains in the conversation; the canonical exercise stays pending.

## 1. Existing foundations and missing study controls

Reuse the policy/guide's rule order, solo process, retained-unknown/exposure
rules and exact seal mechanics. Existing practice is isolated from moderation,
checks instruction/config/fixture context on access, and provides append-only
events, sealed passes and actual-clock gap enforcement. It has no real-study
import/authorization or general backup API. Metadata rehearsals and the new
recovery drill demonstrate mechanics only.

Before a real-study implementation can be used, it must verify actual source/item
admission, fixed enrollment and dependence/split membership, the committed and
owner-confirmed frozen instructions, applicable pre-label design choices, the
real blind-custody arrangement and an accepted backup/retention/restore procedure.
Missing requirements are blockers, not defaults to fill from model scores.

## 2. Storage and access separation

Use separate locations for source/admission records, blind annotation, sealed
records/backups and later score/evaluation output. Locations, actual permissions,
backup destination and retention/deletion schedule remain TBD before real data;
the admission worksheet must bind the decisions. No new study directories or
permissions are created by this specification.

The annotation process must not import a detector or have a route exposing scores,
source titles, selection hints or prior-pass answers. Pass 2 gets its separate
fixed order and no earlier labels/notes/order. Only the later adjudication view
may show both human responses. Backups contain prior answers and are protected
custody artifacts, never pass-2 annotation inputs. No hosted upload is permitted.

Solo custody remains within-person repeated labeling. The owner can access
their own files, remember content, change clocks or rewrite local evidence.
Directory separation and checks do not certify independent blindness or timing.
Actual OS permissions and restore access must be checked on the chosen machine;
POSIX mode bits do not establish Windows ACL behavior. No key-management or
encryption implementation is claimed by this design.

## 3. Backup protocol to implement for real study

1. Stop annotation writers and retain the source unchanged. An offline flag is
   a caller assertion, not proof that every process stopped. Refuse new writes
   through the application for the maintenance window.
2. Validate the source ledger/context and bind its inventory, current ledger
   head, sequence count, pass/final seals and exposure history. A backup is not
   merely a final-label table; pending responses and invalidations matter too.
3. Take a consistent SQLite snapshot using SQLite's backup API. Never copy only
   the main file of a live WAL database; committed events may still be in WAL.
   Revalidate the source/snapshot binding and refuse raced writers.
4. Create a new dedicated backup ID exclusively. The manifest binds exact file
   byte counts/SHA-256, schema/tool/code identities, instruction/config/inventory
   context, captured ledger head and actual backup actor/time. Hash exact manifest
   bytes separately; do not embed a self-referential digest. Do not invent a
   reviewer, time receipt or commit from filenames.
5. Validate the standalone copy by integrity/replay/context checks in an isolated
   environment. Retain immutable earlier backups and record verification results.
   A successful backup is not an admitted dataset or a completed annotation pass.

Backups and manifests require the same confidentiality/retention handling as the
source records. Store only admitted sensitive material in approved locations;
the current fixture drill stores no study material and removes its temporary DBs.
Unknown retention dates and storage decisions are not silently chosen here.

## 4. Restore protocol and rollback limits

Restore into a new dedicated path. Refuse existing targets, reparse/shared paths,
unknown entries, missing/extra files, wrong sizes/hashes, malformed manifests,
context mismatch and integrity/replay failures. Preserve the failed copy for
diagnosis under the retention rules; never silently repair or overwrite the
authoritative store. Use the matching reviewed code/instruction revision for
recovery; do not edit old context identities to make current code accept them.

Before reconnecting, compare recovered sequence/head/seals, inventory and exposure
history with the last known trusted custody record. Restoring an older internally
valid snapshot can lose later responses or exposure invalidations. If latestness
cannot be established, retain history but block study eligibility/score joins
until an explicit reconciliation; do not call the older labels current.

A local owner can rewrite both snapshot and manifest or present an older head.
Without a separately trusted receipt, independent rollback/latestness/timing
cannot be certified. A locally stored matching hash proves byte agreement only.
The current drill does not implement external receipts, live-writer discovery,
adversarial path-race protection, secure deletion or production backup recovery.

## 5. Interruption, seals, exposure and timing

Response/reveal, seal and exposure writes must be transactional with their events.
Interrupted uncommitted work rolls back; committed work must survive recovery.
Lost-response retries retain their original identity rather than appending a
different answer. Recovery never changes a sealed payload or fabricates a record.

Preserve the whole enrolled denominator, skips, disagreements, unresolved records
and process exposure. A late-discovered earlier exposure appends invalidation;
the effective label becomes null under the guide while original seals remain.
No exposed solo labeler is silently relabeled as unexposed. No model result is
used to resolve content ambiguity or select which human answers to retain.

The second pass still waits the guide's actual minimum gap from the completed
first-pass seal. Recovery is not a clock bypass. The test drill's private year-2000
clock and agent-generated color responses are explicitly synthetic, and are not
elapsed-time evidence or the owner's answers. The user's saved practice store
and its actual unlock time are untouched.

## 6. Recovery demonstration

Run the disposable drill from the project directory:

```powershell
& .\.venv\Scripts\python.exe -m tests.labeling_recovery_smoke --report results\NEW_RECOVERY_REPORT.json
```

No source/workspace argument exists. It constructs only a new fixture store under
the project's ignored tmp directory, takes snapshots there, injects failures and
removes the owned temporary directory afterward. Optional reports are exclusive
new JSON files directly in results. It cannot restore the user's saved store
through its CLI. Partial failed drill outputs do not authorize anything.

The saved report (private record) covers
committed WAL capture/replay, overwrite refusal, early-pass/export refusal,
transaction rollback, damaged/context-mismatched snapshot refusal, rehashed DBs
with missing ledger guards, hidden prior labels, final seals/export preservation,
and retained exposure invalidation/denominator after restore. The source is a
test harness, not the future real-study backup/import implementation.

## 7. Contract for the later development diagnostic runner

Do not implement/run real diagnostics until packages B/C and the plan's input
requirements are satisfied. The runner must bind the admitted inventory and
original/normalized media identities, permitted development split/groups, frozen
instruction and final label/seal identities, exposure validity, model/processor/
preprocessing/runtime identity and its explicit configuration. Supplied metadata
hashes alone do not establish rights, provenance or admission.

Validate whole inventory membership before any scoring. Refuse locked/held-out
misuse, missing or changed identities and incomplete blind seals. Keep invalid,
skipped and unresolved items in accounting under the guide and validation plan;
do not silently drop them or give them synthetic truth labels. Denominator and
eligibility records must be available even when a metric is undefined.

Only a separate post-seal evaluation workspace may join scores. Produce
descriptive development observations with provenance, exclusions and explicit
population limits. No threshold search, learned model fitting, workload or
calibration claim is included in this package. Requested inference beyond its
predeclared method must refuse; uncertainty must not become a passing gate by
omission. A later authorized threshold-selection/calibration design is separate.

Fixture preflight verification, 2026-11-24. The new test replays a disposable
practice ledger and checks its current context, final seal, ledger head and
enrolled items before an inert callback representing the start of scoring.
Incomplete, stale, exposure-invalid and excess-null-label cases refuse. One
case records prior exposure after sealing and checks that an intact seal cannot
override current invalidation. The fixture store rehashes bundled color images
for identity checks. The callback receives no media or labels and invokes no
model. The test uses a simulated clock and sequential access to its own store.
The real-study runner still needs this check at its scoring entry point and must
verify current custody evidence before accessing study media or loading a model.
See the check record (private record).

The recovery follow-up uses SQLite snapshots of a sealed fixture ledger before
and after a late report of pre-seal score exposure. With the current ledger head
supplied separately from the backup, the older copy fails the current binding
check. The recovered current copy preserves enrollment and the original seal,
while the exposure still blocks the callback. This proof assumes the custodian
has the current head. A backup and its own manifest alone cannot prove latestness.
Recovery follow-up (private record)

The existing single detector cannot establish G-PRIMARY stack/comparator benefit.
Allowed-only data cannot validate missed violations or a safe approval threshold.
The specific rare-event/cluster/weight/inference method and its coverage/power
checks remain conditional on actual development data and the outstanding design
decisions. No statistically valid intervals or final method are invented here.

## 8. Current completion boundary

Completed independently: readiness tooling, unapproved admission worksheets,
this custody/diagnostics contract and a fixture recovery drill. Existing practice
and metadata rehearsals remain usable for technical checks. Package C's technical
preparation has progressed; real-study custody implementation/acceptance has not.
Actual admission, owner confirmation, real blind labels, final statistical design,
full confirmatory validator, diagnostic runner, training/calibration and
automatic enablement remain incomplete or deferred as recorded in PHASE3_PLAN.md.

2026-11-24 functional follow-up: local author appeals are implemented separately
under schema 4; see LOCAL_APPEALS_RUNBOOK.md. That addition does not complete
the real-study custody/diagnostic requirements in this contract.

Do not mark Phase 3 or the whole project complete from these preparations.
No personal attestation is needed to run this fixture drill. Real detector outputs
remain HOLD, thresholds remain null and automatic rejection remains disabled.
All ML gates remain **Untested**: **No suitable confirmatory evaluation was run.**
