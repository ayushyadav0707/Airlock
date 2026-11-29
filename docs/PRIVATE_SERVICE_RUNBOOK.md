# Private single-host service

This implements a persistent **fixture-only** service with live credential
revocation, authenticated operational signals, bounded request concurrency and
managed API/worker lifecycle. It remains bound to 127.0.0.1. It is not public
production, a tenant identity platform or a validated real moderation system.

## Start locally

Use a new dedicated runtime folder, separate from all saved owner stores. From
the canonical repository in PowerShell, provision credentials without printing
them to the console or putting values in arguments:

```powershell
New-Item -ItemType Directory -Path storage/staging-runtime | Out-Null
$runtimePath = (Resolve-Path storage/staging-runtime).Path
$env:AIRLOCK_DATA_DIR = Join-Path $runtimePath data
$env:AIRLOCK_REVOCATIONS_FILE = Join-Path $runtimePath revocations.json
$env:AIRLOCK_HEARTBEAT_FILE = Join-Path $runtimePath worker.json
$env:AIRLOCK_AUTHOR_TOKEN = & .\.venv\Scripts\python.exe -c 'import secrets; print(secrets.token_urlsafe(32))'
$env:AIRLOCK_OPERATOR_TOKEN = & .\.venv\Scripts\python.exe -c 'import secrets; print(secrets.token_urlsafe(32))'
& .\.venv\Scripts\python.exe -m scripts.manage_credentials init --file $env:AIRLOCK_REVOCATIONS_FILE
& .\.venv\Scripts\python.exe -m scripts.staging_service --port 8000
```

The example refuses reuse at registry initialization. Preserve an existing
registry; do not recreate it to bypass revocations. Windows privacy depends on
the account's actual ACLs and must be checked by the operator. On POSIX the
registry/runtime parent and files must exclude group/other access; use a private
directory owned by the service account. The application does not claim Windows
ACL equivalence from mode-bit tests.

The launcher requires explicit data, registry and heartbeat paths and valid
active credentials before creating a store. Registry and heartbeat cannot be
inside the moderation directory or overlap. Arbitrary-image/video intake,
real detector mode and demo credential bootstrap are refused by this launcher.
Normal author/reviewer roles still use their configured tokens; it adds no
signup, password flow or browser credential bootstrap. Existing review must be
explicitly enabled separately if needed. Use admitted PPM fixtures with the
normal `/v1/submissions` API for this profile.

`configs/staging.yaml` versions startup/monitor bounds, unhealthy-check allowance
and API concurrency. Uvicorn receives the concurrency bound and does not trust
proxy headers. These are initial engineering bounds, not measured capacity or
availability targets. Ctrl+C/SIGTERM stop the owned processes. Unexpected child
exit or repeated readiness loss stops the group. A host process-group manager
is required to clean up after an uncatchable supervisor kill.

The exclusive supervisor lock lives beside the heartbeat. Crash-left locks are
preserved; after verifying all associated processes are stopped, an operator
must inspect and remove that exact lock before restart. No automatic stale-PID
guessing or recursive cleanup is provided. Same-user privileged local access
remains trusted. Never run multiple independent workers against one heartbeat.

## Revoke or rotate a credential

In an operator shell with the original token in its environment:

```powershell
& .\.venv\Scripts\python.exe -m scripts.manage_credentials revoke --file $env:AIRLOCK_REVOCATIONS_FILE --token-env AIRLOCK_AUTHOR_TOKEN
```

Only the digest is stored. Subsequent authenticated requests reload the bounded
strict registry; invalid/missing/unreadable configured files deny authentication.
Other credentials remain active. No token, digest or private path appears in
command output. Atomic updates use an exclusive sibling lock, which is also
preserved after a crash. In-flight authorized work is not canceled by revocation.
Revoking the operator used for supervision makes its readiness requests fail,
so supervision shuts down after the configured unhealthy allowance.

To rotate, revoke the old token, stop the service, provision a new distinct
environment token for the same actor and restart. Existing ownership remains
bound to the same actor ID. The denylist is not an identity provider, tenant
registry or independent tamper-proof record. It must stay outside moderation
storage. No credentials are persisted by the Python launcher.

## Readiness and monitoring

`GET /health` remains public liveness only. Operator bearer authentication is
required for these routes:

| Route | Result |
|---|---|
| `/v1/operator/readiness` | 200 with `ready: true` only when DB queries succeed and a recent matching worker iteration is recorded; otherwise 503 |
| `/v1/operator/metrics` | Fixed aggregate submission/job counts; 200 when DB queryable, even if worker unhealthy; otherwise 503 |

The worker signal binds the data directory, config and per-launch nonce through
digests; previous-launch/stale/future/invalid/degraded signals cannot establish
readiness. Signal files are atomically replaced after successful iterations or
with a blocked/storage-error state. Configurable freshness and bounded read-only
queries live in `configs/observability.yaml`. Monitoring creates no directories
and performs no schema migration. Missing data/integrity/worker identity cannot
be inferred from a valid SQLite header or a heartbeat alone.

Metrics expose no IDs, media, credentials or paths. Counts are local observations,
not accuracy, population prevalence, unique viewers or capacity. External alert
delivery, dashboards and incident ownership remain deployment work. The config
and source identities are not independent attestation against an OS owner.

## Repeat acceptance

```powershell
& .\.venv\Scripts\python.exe -m tests.staging_smoke --report output\new-staging-check.json
& .\.venv\Scripts\python.exe -m scripts.load_acceptance --report output\new-load-check.json
& .\.venv\Scripts\python.exe -m scripts.check_project --node --integration --output output\new-full-checks
```

These always create disposable local stores, use in-memory random credentials
and harmless color fixtures, and cannot target an existing URL/store. The load
check runs the versioned bounded concurrent workload with live revocation,
heartbeat monitoring and the configured API bound enabled. It measures upload
request latency separately from queue drainage and checks idempotency,
author isolation and unapproved-publication refusal. Its finite local sample
establishes neither production capacity nor a moderation latency SLO.

## Future host installation

`deploy/systemd/airlock-staging.service` and `deploy/staging.env.example` are
prepared templates only. No service was installed or enabled on this Windows
machine. A target operator must provision the unprivileged service account,
exact checkout/virtualenv, private environment/registry/state/runtime paths and
apply/review host ACLs. The systemd unit restricts writable paths and privileges,
uses a process control group and sets illustrative resource bounds. These
directives follow [systemd's execution configuration](https://raw.githubusercontent.com/systemd/systemd/main/man/systemd.exec.xml);
actual host support and `systemd-analyze verify`/restart/resource behavior still
need acceptance on that host. Process management and network proxy choices
depend on the deployment target, as described in [Uvicorn's deployment guide](https://uvicorn.dev/deployment/).

Access should remain private (for example through an authenticated SSH tunnel)
until a separately reviewed public identity/TLS/network design and host tests
exist. No cloud account, paid service, external message, push, public listener,
new model or evaluation dataset is used by these changes.
