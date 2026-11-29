# Phase 1 local image workflow

Owner approved the local SQLite Level 3 Phase 1 deliverable on 2026-11-21.
Scoped exit verification is recorded in results/phase1_local_exit.md. Distributed
deployment and real model baselines are deferred. No ML benefit is claimed.

## Run the complete local demonstration

For **Command Prompt (CMD)**, from the repository root:

```cmd
.venv\Scripts\python.exe -m airlock demo
```

The leading `&` in the PowerShell examples below is PowerShell-specific; omit it
in CMD.

From the canonical project root, with the existing project-local environment:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
& .\.venv\Scripts\python.exe -m airlock demo
```

On another machine, create/activate a Python 3.11+ virtual environment, install
`requirements-dev.txt`, then use `python -m airlock demo`. No hosted credentials,
model download, Docker, or data acquisition is needed. Dependencies and their
resolved versions are pinned; the local verification ran on Python 3.12.

The demo starts a real loopback API and a separate worker process, uploads an
approved harmless fixture for each simulated scenario, checks idempotency,
verifies public access agrees with state, prints a summary, and shuts both
processes down. It uses a temporary private database and ephemeral credentials
kept in memory/child environments. It does not print or save those credentials.

Optional evidence output is exclusive, so choose a new report path each time:

```powershell
& .\.venv\Scripts\python.exe -m airlock demo --report results/my_workflow_check.json
```

## Run a persistent local API and worker

Generate credentials in your own terminal and start both services:

```powershell
$env:AIRLOCK_AUTHOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:AIRLOCK_OPERATOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
& .\.venv\Scripts\python.exe -m airlock serve --port 8000
```

The launcher binds the API to `127.0.0.1`. Stop it with Ctrl+C. The private
database stays under ignored `storage/local/airlock.sqlite3`, including its
SQLite journal files. `AIRLOCK_DATA_DIR` may name a dedicated private location.
Use a dedicated directory. POSIX startup restricts it to 0700 and the database/
existing journals to 0600. Windows uses OS account ACLs; POSIX mode bits do not
verify ACL privacy. Protect this location with your OS account controls; this demo is not a tenant
isolation boundary against a privileged local filesystem/database administrator.

`AIRLOCK_SECOND_AUTHOR_TOKEN` optionally enables a second synthetic author.
Tokens must be distinct and at least 32 ASCII characters. They are never stored
in the database. `.env.example` lists names only; it is not automatically loaded.
Individual process commands are `python -m airlock api --port 8000` and
`python -m airlock worker`, using the same environment/configuration.

Upload from a second terminal that has the author token:

```powershell
curl.exe -H "Authorization: Bearer $env:AIRLOCK_AUTHOR_TOKEN" -H "Idempotency-Key: demo-hold-1" -F "scenario=hold" -F "file=@tests/fixtures/phase0_colors/color-blue.ppm" http://127.0.0.1:8000/v1/submissions
```

The file bytes must match the approved fixture inventory. Client filenames,
claimed MIME types and account fields do not grant admission or ownership.
Unknown media is refused with `FIXTURE_NOT_APPROVED`; this slice is not a general
image decoder and does not implement broad image/video admission.

## API and roles

| Method and path | Access and behavior |
|---|---|
| GET `/health` | Public loopback health and explicit framework_mock mode. |
| POST `/v1/submissions` | Author token, multipart `file` and `scenario`, required `Idempotency-Key`. Stores approved bytes privately and queues a durable job. |
| GET `/v1/submissions/{id}` | Owning author, or operator for metadata. Authors see ESCALATED as HELD/UNDER_REVIEW; operators retain internal metadata. State, user-safe reason codes, verdict and simulation label; no scores or detector names. |
| GET `/v1/submissions/{id}/media` | Owning author only; ESCALATED returns 404. Explicit raw-fixture download; not a reviewer preview or a static directory mount. |
| POST `/v1/submissions/{id}/publish` | Owning author; requires APPROVED plus a committed approving decision. Repeated publication is a no-op. The worker normally publishes automatically. |
| GET `/v1/published/{id}/media` | Public only while state is PUBLISHED; every other state returns 404. |
| GET `/v1/submissions/{id}/audit` | Operator only. Ordered transitions, reasons, actors and immutable submission policy/model/config versions. No media or credentials. |

The supported scenario values are `approve`, `hold`, `reject`, `error`, `timeout`
and `escalate`. Synthetic authors select these demonstration scenarios,
not classifications of the uploaded content. Startup requires framework_mock
mode and explicit mock_scenarios: true; other modes refuse scenario selection.
The operator reads metadata/audit and cannot upload. Public here means a loopback HTTP
route, not an authorized internet deployment. No reviewer queue/UI is implemented.

## Decisions and failure handling

`configs/framework.yaml` contains initial demo limits, time budgets and synthetic
cutoffs. These are design defaults, not measured performance targets or learned
moderation thresholds. `mock-routing-v1` is a synthetic routing policy, not the
frozen content policy. Real thresholds and evidence gates remain unset/draft.
Non-framework modes, unknown settings, malformed budgets and duplicate YAML keys
are refused. The request-size ceiling keeps multipart parsing in memory. http_seconds bounds
total body receive time; slow bodies get 408. Duplicate idempotency headers get
400. /docs, /redoc and /openapi.json are disabled. The launcher checks a per-run
health nonce before accepting its API as ready and sending demo credentials.

The worker leases one job transactionally, verifies the media is still an
approved fixture and runs a mock in one daemon-thread slot. An external monotonic
deadline rejects late results even if the call blocks. Cooperative calls are
cancelled internally; a stalled call can continue until completion/process exit,
and subsequent jobs HOLD/SCAN_TIMEOUT until that slot is free. This is not
process isolation; real adapters need separate review. Adapter
errors, bad outputs, invalid values and timeouts cause HOLD. A different runtime
config hash also causes HOLD instead of silently reinterpreting queued work.
Escalation is a mocked flag only and remains unpublished. Authors see generic
HELD/UNDER_REVIEW and cannot download its media; operators retain metadata/audit.

State changes and audit entries commit together. Decisions and job completion
commit together. Publication happens separately and is guarded in both the
application and SQLite. Audit rows cannot be updated/deleted through ordinary
SQL operations, including INSERT OR REPLACE and conflicting upserts; a privileged DB administrator is outside this local-demo boundary.

If a worker dies during a scan, its expired lease is recovered to HOLD with
`WORKER_INTERRUPTED`. A late worker result cannot commit after lease expiration
or recovery. If it dies after a valid approval was committed but before publish,
the next worker publishes that already-approved decision once. SQLite write
transactions serialize concurrent claims and duplicate uploads. An API/database
error never assumes that an approval or publication succeeded.

## Checks and evidence

```powershell
& .\.venv\Scripts\python.exe -m ruff check airlock scripts tests
& .\.venv\Scripts\python.exe -m ruff format --check airlock scripts tests
& .\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
& .\.venv\Scripts\python.exe -m tests.service_smoke
& .\.venv\Scripts\python.exe -m tests.http_smoke
```

The explicit service smoke check force-kills a real worker during a mock scan,
starts a replacement, verifies the item reaches HOLD, and checks that publication
and public media access remain blocked. It binds a temporary loopback port and
uses only the same approved fixture. `--report PATH` saves exclusive JSON output.
Unit tests also cover leases, rollback, stale results, publication guards,
authentication, concurrent idempotency, config changes and private storage.

Current evidence: results/phase1_local_exit.md, .json and .txt. Earlier
phase1_verification, permission_followup and smoke records are historical
snapshots. No mock output is accuracy, latency, calibration or benefit evidence.
The pinned Starlette/HTTPX deprecation warning is retained; no warning suppressed.

## Diagnose a local permission error

If CMD reports a permission error, run:

```cmd
.venv\Scripts\python.exe -m airlock demo --diagnose
```

Errors now identify the operation, Windows/OS error number and affected path when
available. Diagnostic mode additionally prints interpreter paths and a standard
traceback without local-variable dumps. It does not dump environment variables or
credentials. Send the diagnostic error output to identify whether denial happened
while creating/cleaning storage, reserving a port, starting a process or writing
a report. A successful agent run does not establish why another CMD session fails.

If the diagnostic identifies the OS temporary location, a dedicated writable
parent can be selected explicitly without changing global TEMP settings:

```cmd
.venv\Scripts\python.exe -m airlock demo --temp-dir storage\demo-temp --diagnose
```

This is an optional location override, not proof that a particular permission
error is fixed. It does not request elevation, change ACLs, disable security
software or ignore cleanup failures. Temporary demo contents are removed normally;
the selected parent directory is retained.

## Remaining work

The original PostgreSQL/Redis/MinIO Docker stack is not wired up, and no Compose
runtime has been tested. Its components need exact version/license choices before
integration. The local SQLite backend is an explicit first implementation choice,
not evidence that the distributed deployment works. Real detector adapters,
trained/calibrated scoring and model baselines remain outside the current Level 3
deliverable. Video, human-review queue/inspector and appeals follow their roadmap
phases. Policy definitions and freeze are still required before real labeling.

Before reviewer/appeal writes, migrate the single-scan decision table to immutable
history and test effective-decision publication guards. Persisted epoch leases
can recover early/late on clock jumps, with stale results refused. Linux/Python
3.11 CI remains future work; Claude's Linux run was of the earlier snapshot.
