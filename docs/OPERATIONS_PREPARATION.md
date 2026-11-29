# Independent operations preparation

The owner requested completion of work that can proceed without personal input
on 2026-11-24. This adds local verification, prepared CI, HTTP response hardening,
a read-only metadata preflight and a disposable restore drill. Scientific exits
are unchanged; public production remains blocked.

Subsequent engineering adds live credential revocation, actual worker signals,
authenticated readiness/metrics, managed private service and concurrent load
acceptance. See [the service runbook](PRIVATE_SERVICE_RUNBOOK.md) and
[full requirement status](PROJECT_STATUS.md). The historical table below describes
the first operations packet; it does not mean all independent engineering or
the original project was complete at that point. `/health` is still liveness,
while the new operator readiness route provides the bounded worker/DB check.

## Verify a checkout

From the canonical inner repository:

```powershell
& .\.venv\Scripts\python.exe -m scripts.check_project --node --integration --output output\operations-checks
```

Use a new or empty canonical output directory outside the source inventory.
The runner executes lint,
formatting, pip consistency and unit tests; `--node` adds the existing DOM
harnesses. `--integration` adds actual loopback API/worker demos, bounded HTTP,
reviewer requests, worker force-kill/restart, framework operations and restore.
Unit skips remain visible. Source files must stay unchanged during checks.
`--timeout-seconds` controls each command's deadline. Failures/timeouts retain
their logs. Personal Airlock configuration and credential environment entries
are removed before executing harmless-fixture checks.

Logs redact inherited secret values and Bearer credentials. This is defense in
depth, not a guarantee arbitrary third-party output is secret-free. Review logs
before sharing. `checks.json` records hashes, source/config identity and platform.
DOM harnesses are not browser acceptance; these checks establish no detector
benefit or production capacity.

The prepared GitHub Actions workflow runs the same command on Ubuntu with
immutable action revisions, read-only permission and no persisted checkout
credentials. Actual execution downloads pinned Python dependencies, with no
model/evaluation data. No push or remote workflow execution occurred here.
FFmpeg tests may skip when reviewed binary hashes do not match; inspect skips
instead of claiming Linux video coverage. Browser acceptance is separate.

## Inspect prerequisites without starting services

```powershell
& .\.venv\Scripts\python.exe -m scripts.deployment_preflight
& .\.venv\Scripts\python.exe -m scripts.deployment_preflight --target local
```

The default production target always exits 2 (BLOCKED). The local target exits
0 for bounded metadata checks passing, 1 otherwise. Configured author/operator
tokens must already exist in environment variables; never paste them into logs
or command arguments. `.env` is not loaded automatically; `.env.example` is
documentation only.

Preflight checks installed base pins, bounded strict config metadata and hashes,
active credential formats and distinctness, HOLD/null-threshold safeguards,
the safety of the configured data directory and the schema in an existing
SQLite header. It never constructs a Store, connects to a database,
opens model/media bytes, writes directories, starts services or uses the network.
A missing database is acceptable before initialization. A matching header is not
integrity validation; a metadata pass is not complete runtime config validation
or worker readiness. `/health` also remains liveness only.

## Demonstrate a disposable restore

```powershell
& .\.venv\Scripts\python.exe -m scripts.recovery_drill --report output\recovery-drill.json
```

The report parent must exist and its filename must be new. No input-store
argument exists. The drill seeds isolated color fixtures, creates/validates a
managed backup, restores into a fresh directory, compares complete logical
snapshots and audit history, then starts separate API/worker processes on that
copy. Approved media must work; held/rejected publication must refuse; a new
upload must process. Source/backup logical content must remain unchanged.
Temporary stores are removed. No owner's saved store is used. This measures no
disaster recovery objective, offsite safety, production identity or capacity.
Existing-store maintenance commands remain in their runbooks; this command
cannot restore over live data.
Migration backups and managed backup or adoption output belong outside the
active data directory. An invalid destination is refused before creating
its directories or files.

## Remaining dependencies

| Area | Current disposition | Still required |
|---|---|---|
| Local checkpoint | Prepared after checks; no push/freeze tag | Review before external publication |
| CI | Workflow and local equivalent prepared | Remote execution and platform-result review |
| Runtime deployment | Source checkout; loopback only; Docker unavailable here | Deployment target and build/runtime access, implementation and acceptance there |
| Identity/network | Synthetic local actors | Identity provider, revocation/tenant design, TLS/network design and credentials |
| Operations | Disposable restore/restart checks | Storage topology, recovery objectives, traffic assumptions, monitoring and host/load acceptance |
| Real moderation | Real detector decisions are confined to the temporary exposure demo. ML gates remain Untested. | Approved data, owner process confirmations, blind labels, calibration, enforcing validator and frozen fresh confirmation |
| Distribution | Deferred | Owner's project-license choice and component/model compatibility review |
| Independent review | Earlier partial review | Separate reviewer and disposition of findings |

These remain unresolved prerequisites and engineering tasks, not passed phases.
A local checkpoint does not freeze scientific instructions or support an ML
claim. No owner attestation or numerical operating value is inferred.
