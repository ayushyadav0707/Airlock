# Score-free labeling workspace: fixture practice

Prepared 2026-11-23. This workspace implements the live access/response/seal flow
on existing admitted harmless color fixtures. It is deliberately separate from
the score-visible moderation/reviewer demo. It does not admit images, authorize
study annotation or certify human blindness, independent custody or elapsed time.

## Start and resume

In PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m airlock label-demo
```

The launcher binds loopback port 8002 (or a free loopback port if occupied), prints
the exact URL and opens it in the browser. No token copying is needed. Click
**Open practice session**, then **Start pass**. It creates/resumes the dedicated
`storage/labeling-workspace` database. Ctrl+C stops the server; running the same
command resumes saved progress. Credentials are process-local, in an HttpOnly
SameSite cookie and memory-only CSRF header; reopening establishes a fresh session.
Multiple local tabs share the practice store; this is not a multi-user service.

For a separate practice run, choose a new unused directory:

```powershell
& .\.venv\Scripts\python.exe -m airlock label-demo --workspace storage\my-new-label-practice
```

`--no-browser`, `--port PORT` and `--diagnose` are available. Existing unrelated
directories, reparse paths, unknown schemas or inconsistent event/context history
are refused. Do not point this command at the moderation application's data.
There is no reset, upload, arbitrary-file, model-score or study-mode endpoint.

## Practice flow

1. Each current item initially receives a server-rendered blurred/dimmed PNG.
   **Reveal this image** is an explicit logged POST. Unblurred media is never a
   GET route. Confirm whole-image viewing yourself; this checkbox is self-report.
2. Select ALLOW/VIOLATION and applicable canonical rule references, or Ambiguous
   after completed viewing, or Skip without a content label. Saving is append-only:
   no edit/back/retry queue. A lost response can be retried with the same command
   ID; conflicting reuse refuses. Refresh safely reloads the current queue.
3. Seal only when every fixed inventory ID has a pass record. A skip stays in
   the inventory. Pass-2 start is refused until 14 complete days after the actual
   pass-1 seal, measured by the server UTC clock. There is no CLI/browser bypass.
   The private test clock used by automated tests does not attest real elapsed days.
4. Pass 2 has a separate deterministic order and exposes no earlier labels/notes
   or earlier order through its routes. Only the current item can be revealed,
   including on retries. Two passes by one person remain repeated labeling.
5. Once both passes are sealed, adjudication may show both human pass responses.
   Each final decision is explicit and score-free. Matching completed labels
   must be retained; conflicts/ambiguity can be resolved blindly or retained null.
   A skipped/incomplete pass cannot be invented by adjudication. Non-null final
   decisions require explicit reveal, completed viewing and policy references.
6. Seal the final records. Only then can the authenticated session download a
   JSON practice export with original seal payloads/manifests, effective labels,
   fixed denominator, event history and hash-chain head. It is not a public URL.
   No model join, statistical result, moderation action or publication occurs.

The exposure form records the selected opaque item ID and the actual earlier UTC
time entered by the operator. Its default is current server time; change it only
to report the actual event. Future incident times refuse. Early exposure forces
null valid labels; subsequent pass responses must skip rather than pretend
unexposed labeling. An incident at the same recorded instant as the final seal
is conservatively not proven later. Intended post-final-seal score access does
not invalidate labels. Late discovery of earlier exposure appends an effective
invalidation; old sealed history stays unchanged and denominators stay fixed.
There is no unexposed-human remediation workflow in this solo practice slice.

## Persistence, controls and recovery

The workspace has its own `labels.sqlite3`. Exact canonical event bytes are
SHA256-linked, and SQLite triggers reject event update/delete. A response/reveal,
exposure or seal and its event are committed together under BEGIN IMMEDIATE.
Pass/final seals bind exact payload byte counts/hashes, manifest identity and
instruction/config/inventory context. Replay validates state transitions,
membership, timestamps, command identity and seal links on each access/restart.
Interrupted uncommitted transactions roll back. An invalid/partial initial store
or corrupted committed history refuses startup; there is no silent repair or
automatic deletion. Preserve it for inspection and choose a new practice directory.

This live store has immutable seal payloads in its append-only event history;
it does not mark the active SQLite file read-only, which would prevent new custody
events. Downloaded copies are exports, not a second authoritative working store.
Before any real-data use, a backup/retention/restore procedure and stronger human
custody design remain required. This is not the application's separate maintenance
backup format, and no general backup import endpoint exists.

A separate disposable fixture-only recovery drill now demonstrates SQLite WAL
snapshot/replay, interruption rollback and seal/exposure preservation. See
PHASE3_CUSTODY_AND_DIAGNOSTICS_SPEC.md. It uses a new temporary store and private
synthetic timeline, never this saved practice store. It is a technical rehearsal,
not the real-study backup/import feature or human timing/custody evidence.

The current instruction/config/fixture identities are checked on each operation.
Changing them refuses further operations, including after restart. Preserve the
matching source revision and existing store; use a fresh practice directory for
changed instructions. No instruction commit/freeze is fabricated from a hash.
The actor is `local-fixture-practice`, not an attestation by `owner-solo`.

Host/Origin, session, CSRF, no-store, restrictive CSP and bounded JSON checks guard
the HTTP boundary. Routes cannot open the main application store, prior-pass
history, arbitrary images or detector scores. The server never imports a detector
or calls hosted inference. Source fixture bytes are checked against their metadata
hashes before rendering. The dimensions/limits are bounded engineering settings in
`configs/labeling_workspace.yaml`, not measured throughput or scientific targets.

These controls do not prevent the local owner reading/editing files or code,
changing permissions or advancing the system clock. Hash chains can be rewritten
by that owner; truncation to an earlier consistent head cannot be independently
detected without an external receipt. Backwards clock movement is refused, but
forward-clock honesty and blindness remain self-attested. Browser caching is
disabled; a person can still remember or screenshot content. Blur does not hide
all scene information, especially constant-color fixtures. There is no independent
labeler, external timestamp anchor, production authentication or real-study gate.

## Checks and readiness

Backend regression: `python -m unittest tests.test_labeling_workspace -v`.
Frontend logic: `node tests/label_ui_check.js`.
The backend tests use disjoint temporary fixture stores and a private simulated
clock for the complete two-pass flow; production launch has no clock override.
Native UI/manual acceptance and actual real-time waiting must be reported
separately from test-client/DOM checks. See the dated workspace completion/check
records for the checks actually performed.

2026-11-23 follow-up: isolated headless Chromium exercised three fixture responses,
explicit reveal/rule selection, first-pass sealing, blocked early pass 2/export,
reload/reconnect and logout at desktop/mobile widths. See
results/workspace_headless_browser_checks_2026-11-23_v5.json and
results/phase2_headless_browser_acceptance_2026-11-23.md. The test used a new
temporary practice store, not the owner's saved pass, and did not advance time
or exercise a second pass in the browser. Native user Chrome/independent custody
and the actual elapsed gap remain unverified.

Real study data remains unavailable. Applicable policy clarifications, population/
weights/minimum/unresolved-risk choices, source admission, owner comprehension and
process confirmation, canonical instruction provenance/freeze, and statistical
validation remain pending. Automatic approval and rejection remain disabled.
