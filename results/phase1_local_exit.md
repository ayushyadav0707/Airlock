# Phase 1 local SQLite scoped exit

Date: 2026-11-21 (Asia/Calcutta). **PASS for the owner-approved local Level 3
framework.** The owner explicitly authorized this scope and the independent-review
fixes. The applicable per-row exit is defined in docs/ROADMAP.md and the narrowing
is recorded in docs/PRD.md and docs/LEVEL3_SCOPE.md. This is not full-product or
production completion, a confirmatory freeze, or an ML result.

## Verification

- 77 tests ran: 76 passed, 1 skipped (POSIX mode bits are inapplicable on Windows).
- Ruff lint and formatting passed; pinned dependencies match and pip check passed.
- Real loopback API/worker demo passed all six scripted scenarios and duplicate-upload/publication checks.
- Real worker force-kill/restart recovered to HELD/WORKER_INTERRUPTED; public 404, publication 409.
- Live HTTP slow chunked body returned 408; valid chunked fixture upload returned 202.
- No dependency changes. The known Starlette/HTTPX compatibility warning remains visible.

Platform: Windows, Python 3.12.14, SQLite 3.53.1.
Base commit: `1c7e4b37128a1538082ea886604ba811377195c0`; changes are local/uncommitted.
Config SHA256: `eed4fc9efee34a443a58fbeaae7cb2383bd84d8fce4dae57689066ab1511b2e3`.
Policy/model: mock-routing-v1 / mock-detector-v1. Dataset: harmless solid-color
fixtures v1. No ML seeds or measurements; ephemeral credentials/IDs are securely
random and excluded from logs. Full commands, outputs, versions, actual skips and
SHA256 identities of selected current source/spec/config files are in
phase1_local_exit.json and phase1_local_exit.txt. Historical records describe
their own earlier revisions and are not overwritten.

## Independent review disposition

See phase1_review_disposition.md for all 14 Claude findings. Applicable fixes
cover escalation privacy, blocking-call deadlines, explicit mock selection,
audit replacement, numeric overflow, POSIX private storage setup, queue resilience,
disabled interactive docs, duplicate headers, body receive deadlines and server
identity before credential use. Original roadmap rows now have explicit local
replacement/deferment. The daemon thread is bounded to one in-flight call per
worker and late results are refused; it is not killable process isolation.

## Remaining work and boundaries

Real adapters need separate isolation/resource/terms review. Before reviewer or
appeal writes, migrate to immutable decision history and test effective-decision
publication guards. The current schema intentionally supports one automatic scan
decision. Video and blurred reviewer tooling follow their roadmap phases.
Linux/Python 3.11 CI and the current POSIX permission regression remain unverified
here. Windows storage privacy relies on OS account ACLs, not chmod guarantees.
Clock jumps can delay recovery or cause early HOLD; stale results remain refused.
Distributed services and real detectors/model baselines are explicitly deferred;
project license/component decisions remain due before integration/distribution.
No public deployment or real-media labeling is authorized. The original CMD
PermissionError root cause is still unknown. No Windows ACL/security changes made.

ML gates remain **Untested**: "No suitable confirmatory evaluation was run."
Claim: **No ML benefit claim. Pipeline and measurement framework only.**
This records only the Phase 1 local exit; no Phase 2 implementation is started.
