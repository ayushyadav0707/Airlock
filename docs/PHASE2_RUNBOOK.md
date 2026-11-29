# Phase 2 local review runbook

Current runtime follow-up (2026-11-24): fresh moderation stores use schema 5,
including local appeals and mock post-publication rescans. Saved schema 1/2/3/4
moderation stores require explicit stopped-service backup/migration; normal
startup never migrates them. The separate labeling practice database is untouched.
See [local appeals](LOCAL_APPEALS_RUNBOOK.md),
[local Layer 2](LOCAL_LAYER2_RUNBOOK.md) and
[the current framework report](../results/framework_completion_2026-11-24.md).
The dated schema-3 results below remain historical and are not silently rewritten.

Status: remaining local Level 3 implementation completed, 2026-11-21. Schema 3,
reviewer history/permissions, offline maintenance, admitted color-video processing,
frame inspection and descriptive E4 are implemented. Current checks are recorded
in results/phase2_browser_demo_checks.*; results/phase2_post_review_checks.*
retains the pre-convenience fix record. See results/phase2_completion.md. Earlier
phase2_verification.* records describe the first milestone and remain historical.
The earlier native-browser attempt remains NOT VERIFIED; subsequent isolated
headless Chromium fixture checks passed. Local audit fixes and native Windows
junction checks passed. The owner accepted the local Level 3 Phase 2 exit on
2026-11-23 with documented limits and independent review still partial; see
the acceptance record (private record).
No ML benefit or production-readiness claim is made. The next planning scope is
in [PHASE3_PLAN.md](PHASE3_PLAN.md); this does not start its implementation.

## Automatic local visible exposure check

Run the temporary visible-exposure demo on this Windows workspace with:

```powershell
& .\.venv\Scripts\python.exe -m airlock ui-demo --detector local
```

The author page polls automatically after a supported JPG/PNG upload. The pinned
NudeNet 320n supplies localized detections for exposed female breasts, genitals,
anus and bare buttocks.
Each result shows a plain-language reason for the recorded workflow status.
The prediction comes from the original scan. The reason reflects the current
decision, including a later review or appeal.
A covered signal containing the center of the corresponding exposed box makes
that region uncertain. Independent exposure detections are evaluated separately.
Only existing model filtering is used. Scores have no calibrated interpretation.
The output describes one exposure check. Explicit activity and contextual policy
exceptions need separate assessment. This temporary demo automatically records
APPROVED for no exposure detected and REJECTED for detected genital, anal, or
buttock exposure. Breast exposure alone, uncertain scans, and failed scans stay
HELD. For clearly depicted breastfeeding, choose **Approve as breastfeeding** in
the reviewer. **Check status** on the upload page then shows **Approved:
breastfeeding**. Approved demo images remain private. Start a fresh demo session
to use this routing. The legacy general detector still uses HOLD.

For a fresh Windows x64 setup, install the optional runtime and verified wheels:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-detector.txt
& .\.venv\Scripts\python.exe -m pip --isolated --disable-pip-version-check install --no-index --no-deps --only-binary=:all: --require-hashes -r requirements-exposure.txt
& .\.venv\Scripts\python.exe -m scripts.setup_exposure_detector
```

The setup verifies the wheel identity and staged model hash. The optional model
remains in ignored storage. PyPI metadata lists MIT, while the wheel bundles an
AGPLv3 license matching the upstream v3 branch. Review these terms before any
distribution. Local setup used the [pinned PyPI release](https://pypi.org/project/nudenet/3.4.2/)
and [upstream license](https://raw.githubusercontent.com/notAI-tech/NudeNet/v3/LICENSE).

## Experimental local image scores

Owner choice, 2026-11-22: show real scores, HOLD everything until validation.
The existing environment already has the optional runtime and pinned model.

```powershell
& .\.venv\Scripts\python.exe -m airlock ui-demo --detector general
```

Use the printed loopback address. Select a supported JPG/PNG you have permission
to process and click **Upload image**. The page polls automatically and displays
the top model class and its uncalibrated score. Equal scores show Uncertain. If
the scan fails, the prediction is unavailable. You can check status manually if
processing outlasts the automatic polling window. The API returns
`detector_prediction` alongside `detector_scores` when valid evidence exists.
All successful scans enter HELD/LOCAL_SCORES_UNVALIDATED. Local mode hides mock
scenario selection and rejects non-HOLD scenarios from API callers.
Open reviewer → **Start demo review** → claim → inspect blurred preview and score
summary → explicitly reveal if needed → human approve/reject. Only a separate
human approval can publish. Scanning errors/timeouts remain private HOLD and do
not enter ordinary review. Scores shown to reviewers must not become blind
research labels. Thresholds remain null; no automatic approval/rejection exists.

On a fresh Windows Python 3.12 environment, perform setup explicitly once:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-detector.txt
& .\.venv\Scripts\python.exe -m scripts.setup_local_detector
```

Setup downloads only pinned public weights/configuration; runtime never fetches
weights or transmits images. Existing mismatched cache bytes are preserved and
rejected. Keep weights out of review ZIPs. Model/runtime provenance and license
caveats are in results/local_detector_dependency_review_2026-11-22.json.
The optional runtime is scoped/tested on Windows Python 3.12; the default mock
framework remains Python 3.11+. No full license clearance for redistribution is
asserted. The upstream model card declares Apache 2.0; the converted repository
lacks its own license declaration/file and training data is unavailable.

The image/session limits below still apply. Real scoring uses one killable CPU
subprocess per image, a 15-second total inference budget, a 30-second job lease,
and 2 intra-op/1 inter-op threads. Missing runtime/model, corrupt artifacts or
malformed outputs produce private HOLD rather than a mock fallback. No hard OS
memory sandbox is claimed. This mode is restricted to its explicit temporary
single-process demo; do not copy its SQLite database into a persistent store.
Ctrl+C requests cleanup; abrupt termination may leave temporary files.

Explicit checks (real check requires the optional setup):

```powershell
& .\.venv\Scripts\python.exe -m unittest tests.test_local_detector -q
& .\.venv\Scripts\python.exe -m tests.local_detector_smoke
```

See results/local_detector_integration_2026-11-22.md for exact verification and
pending GUI/independent review. The next section retains the default mock mode.

## Simple browser demo — recommended for manual testing

From PowerShell in the project root:

```powershell
& .\.venv\Scripts\python.exe -m airlock ui-demo
```

This convenience demo initializes storage once and runs the API and mock worker
as tasks in one process. Ordinary serve retains separate processes. It prefers
http://127.0.0.1:8001/; if that port is occupied, it reserves a free loopback port
and prints/opens that address without stopping the existing listener. The manual
server on port 8000 remains separate.

No copied tokens, second terminal or YAML editing is required. If browser launch
is unavailable, open the printed address. --no-browser suppresses opening it;
--port requests another loopback port. Ctrl+C requests task shutdown and removal
of this explicit session's temporary fixture store; ordinary stores are unaffected.
The automated real-CLI fault test uses forced termination of its own child and
then cleans its owned temporary parent; it is not native Ctrl+C acceptance.

1. Choose a benign JPG/PNG you own (or leave the file empty for the bundled blue
   image). Keep “Hold for reviewer” selected and click **Upload image**.
2. Click **Open reviewer** and then **Start demo review** in the new tab.
3. Claim the held task. Inspect the server-blurred fixture and simulated history;
   reveal explicitly if desired, then approve, reject or release.
4. Return to the upload tab and click **Check status**. Approved items reach
   PUBLISHED/public HTTP 200; rejected items stay private/public HTTP 404.
5. Try a fresh upload for rejection, and logout/reload checks. A pending failed
   upload retries the same idempotency key; the client does not silently change
   its simulated scenario while that outcome is unknown.

This is an explicitly enabled solo convenience demo. Its same-origin bootstrap
makes both synthetic author and reviewer roles available to the local user;
it is not independent human oversight or identity verification. It does not
expose the operator credential. Credentials stay in browser memory, not storage,
cookies, URLs, HTML source or logs. The role-bearing /v1 APIs still authenticate
and enforce their existing roles, fixture checks and publication guards.
Bootstrap/fixture/home routes are absent on ordinary servers. The dedicated mode
requires its launcher-created ephemeral directory/marker, validates Host, requires
a custom header for credential bootstrap, and refuses foreign Origin/fetch-site.
No CORS permission is introduced. Other local OS clients can use the demo roles;
this is not a remotely hosted or production authentication design.

Personal JPG/PNG intake is now enabled in this temporary demo only. Limits from
configs/images.yaml: input 8 MiB / 16 megapixels, maximum dimension 8192; static
JPEG/PNG only. A short-lived local subprocess verifies decoding, applies EXIF
orientation, composites transparency on white, resizes to maximum edge 1024 and
writes a fresh metadata-free RGB PNG. ICC profiles are stripped rather than
color-managed. Unsupported, corrupt, animated, oversized or excessively annotated
files refuse; one decoder at a time and a configured deadline bound the operation.
Input bytes are passed in memory via stdin, not saved as source files or uploaded
to hosted services. These are bounds, not a production OS sandbox/memory-limit
claim. Session limits are 32 personal-image submissions / 64 MiB normalized media.

The single-process Store admits only successfully normalized canonical hashes
into its bounded session registry; normal fixtures remain pinned unchanged. The
worker, review and publication paths require matching current bytes/admission.
The registry is not persisted or reconstructed on restart; this is not a general
persistent-media migration feature. Offline fixture maintenance/migration tools
must not be used to adopt personal-image demo stores. Normal configured servers
and /v1/submissions remain fixture-oriented; the explicit demo's authenticated
raw-body /v1/images/submissions path handles selected files. New image config
bytes are included in the runtime hash only when enabled.

Photos must be benign and yours/authorized for processing. This app does not
classify their content: the selected mock scenario still determines the automated
verdict, default HOLD. Blur is generated on the server and reveal is explicit.
The normalized copy remains in private temporary SQLite until approval permits
loopback publication; rejected/error items stay private. Normal shutdown removes
the temporary session data. Forced termination can leave private temporary files;
no secure deletion/recall of browser-displayed bytes is claimed. Personal media,
filenames and EXIF do not enter source, logs, review packets or model evaluation.
Credentials/list and file selection clear on pagehide/reload. No actual-browser
QA is inferred from HTTP or DOM checks. Current personal-image evidence is
results/personal_image_checks_2026-11-22_final.json/.txt; earlier startup evidence remains
historical in phase2_startup_fix_checks.*.
The previously delivered review ZIPs predate this addition.

## Automated safe checks

From CMD in the repository root:

```cmd
.venv\Scripts\python.exe -m tests.review_smoke
.venv\Scripts\python.exe -m tests.video_smoke
.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
node tests/review_ui_check.js
```

The live review smoke uses a temporary database, random ephemeral credentials,
separate API/worker processes and admitted color fixtures. It checks held review,
server PNG preview/reveal, approval/publication, rejection/private access and
idempotent retry. It does not exercise the GUI in a real browser. The Node check
executes the shipped client in a DOM/transport harness to check session clearing,
explicit reveal and recovery from lost claim/decision responses. Python tests
cover migration, rollback, concurrency, expiry, isolation and Gaussian blur on a nonuniform input.
These are workflow checks, never moderation-accuracy or calibrated-model results.

## Start a dedicated reviewer demo

Review is disabled by default in configs/review.yaml. In PowerShell, create a
private local copy of that configuration and explicitly enable its review flag.
Do not change the canonical fixtures or real evidence gates.

```powershell
New-Item -ItemType Directory -Path storage -Force | Out-Null
Copy-Item configs/review.yaml storage/review-enabled.yaml
```

Edit storage/review-enabled.yaml: set `enabled: true`. Keep the selected limits,
person mapping and policy hash. Then, in the same PowerShell terminal:

```powershell
$env:AIRLOCK_REVIEW_CONFIG = (Resolve-Path storage/review-enabled.yaml).Path
$env:AIRLOCK_DATA_DIR = Join-Path (Get-Location) 'storage/reviewer-demo'
$env:AIRLOCK_AUTHOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:AIRLOCK_OPERATOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:AIRLOCK_REVIEWER_ONE_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
& .\.venv\Scripts\python.exe -m airlock serve --port 8000
```

Use a fresh dedicated data directory. Stop with Ctrl+C. Windows storage privacy
relies on OS account ACLs; no ACL change or verification is performed by this
implementation. Optionally configure AIRLOCK_REVIEWER_TWO_TOKEN for another
synthetic reviewer. Active credentials must all be distinct and satisfy the
existing ASCII/minimum-length checks. Person links in review configuration deny
linked self-review. A solo demo does not establish independent human oversight.

Open http://127.0.0.1:8000/review and enter the reviewer token you generated.
Credentials/capabilities stay in session memory; reload/logout clears them.
Logout is a client-memory clear, not server-side credential or claim revocation.
A previously captured live bearer token and claim capability can still authorize
requests until claim expiry, release or completion (default claim TTL: 300 seconds).
Use **Skip and release** before logging out to invalidate the current claim
capability promptly. That does not revoke the bearer credential itself. This is
a documented local-demo limitation, not production logout/session revocation.
Upload a held fixture from another terminal with the author token:

```powershell
curl.exe -H "Authorization: Bearer $env:AIRLOCK_AUTHOR_TOKEN" -H "Idempotency-Key: held-demo-1" -F "scenario=hold" -F "file=@tests/fixtures/phase0_colors/color-blue.ppm" http://127.0.0.1:8000/v1/submissions
```

Environment variables must also be available in that second terminal; use the
same author credential, not a newly generated one. Refresh the reviewer queue,
claim a task, inspect the server-blurred preview and simulated history, then
approve/reject or skip/release. Reveal is an explicit action for the current
admitted fixture. Uniform color fixtures look unchanged by blur and do not prove
concealment; Gaussian blur on a nonuniform pattern is verified by a safe in-memory unit test.
If a response is lost, retry that same action. Do not substitute rejection for
an approval whose outcome is unknown. The client retains the original command
and key until it can recover the result. A claim expires under the configured
limit and must be freshly claimed/inspected. Closing a tab leaves a claim to
expire; it does not pretend to revoke bytes already received.

Only uncertainty HOLD is reviewable. Detector/timeout/config/interruption and
integrity HOLD remain private and cannot be approved by ordinary review.
ESCALATED is excluded from the queue, history/preview/reveal and decision actions;
authors keep generic HELD/UNDER_REVIEW. Operators have audit metadata, no media
or reviewer override. Ordinary APIs remain loopback-only and fixture-oriented; the explicit temporary
personal-image path above is the owner-authorized exception.

## Explicit migration of an existing store

Normal startup refuses schema 1/2/3/4 and never migrates saved stores. Stop API
and worker, retain the same
AIRLOCK_DATA_DIR and choose a new private backup file outside that directory:

```cmd
.venv\Scripts\python.exe -m airlock migrate --backup storage\backups\before-schema5.sqlite3
```

Migration supports schema 1/2/3/4 to 5, never overwrites a backup, verifies the
snapshot under an exclusive transaction, validates fixture/history/provenance
and upgrades atomically. Existing automatic/human history is preserved; legacy
audit references remain null rather than fabricated. Schema 3 introduced immutable
scan evidence, schema 4 introduced appeals, and schema 5 adds immutable mock
post-publication decisions and explicit demo view events. Repeating reports
already migrated. Keep the source-schema backup; do not run old binaries on
schema 5. No destructive restore/downgrade is automated. This work migrated only
disposable test stores, not the owner's persistent database. Never run moderation
migration on the separate labeling practice database or a personal-image demo
store.

## Offline maintenance

Stop API and worker and use the same data/configuration/credential environment.
Every command requires --offline; this is an explicit stopped-service assertion,
not a promise that arbitrary external processes have been killed. Maintenance
also takes a filesystem guard and exclusive database transaction. Application
connections refuse that guard. Unknown files, unsafe roots, reparse paths,
invalid history and mismatched instance IDs cause refusal.

```cmd
.venv\Scripts\python.exe -m airlock maintenance register --offline
.venv\Scripts\python.exe -m airlock maintenance status --offline
.venv\Scripts\python.exe -m airlock maintenance reset --offline --instance INSTANCE_ID
```

Register validates a dedicated fixture-only schema-5 store and explicitly writes
its random instance marker; startup never labels arbitrary folders disposable.
Status supplies identifiers and task revision/generation/policy hash for a refresh.
Reset defaults to a preview of the absolute directory and exact files. Only after
checking that output, repeat with --apply to destroy that instance's fixture DB,
journals and marker, including all history. It leaves the directory and other
backups alone; no recursive deletion or elapsed-time cleanup exists.

```cmd
.venv\Scripts\python.exe -m airlock maintenance backup --offline
.venv\Scripts\python.exe -m airlock maintenance verify-backup --offline --instance INSTANCE_ID --directory EXACT_BACKUP_DIRECTORY
.venv\Scripts\python.exe -m airlock maintenance cleanup-backup --offline --instance INSTANCE_ID --directory EXACT_BACKUP_DIRECTORY
```

Backup creates a private managed DB/manifest under
storage/backups/INSTANCE_ID/MIGRATION_ID. Keep it until successful verification.
Verify-backup validates snapshot/schema/history and starts/stops an owned API-only
loopback service against the current source store to check restart health; it
requires the same environment. A manifest flag alone is insufficient through the
CLI. Cleanup defaults to an exact-file preview and requires verified backup,
matching instance, healthy source and manifest/DB hash checks. Repeat with --apply
only for the chosen copy. No automatic backup retention/deletion is performed.

For a legacy standalone migration backup, use:

```cmd
.venv\Scripts\python.exe -m airlock maintenance adopt-backup --offline --instance INSTANCE_ID --backup ORIGINAL_BACKUP_FILE
```

Adoption validates an admitted fixture snapshot and matching source identities,
then copies it into the managed layout. Legacy schema restoration/migration is
checked on a temporary copy. The original file is never deleted by managed
cleanup. Local markers/manifests guard accidental deletion, not a trusted OS
administrator. Windows privacy relies on account ACLs; no ACL hardening is claimed.

Policy drift blocks review until explicit stopped-service refresh. Point the
review configuration to the new pinned policy, then obtain old task identifiers
with status and run:

```cmd
.venv\Scripts\python.exe -m airlock maintenance refresh --offline --task TASK_ID --revision EXPECTED_REVISION --generation EXPECTED_GENERATION --old-policy-sha256 OLD_HASH --command-id UNIQUE_COMMAND_ID
```

Refresh is idempotent and only replaces an eligible uncertainty task. It cancels
old access, increments revision, pins the new policy and preserves effective
content decision/history. Failures, escalation and completed content cannot be
made reviewable by refresh. Reviewers must claim and inspect again.

## Recover a crash-left maintenance guard

Stop the API, worker and maintenance processes first. --offline is a caller
assertion, not service discovery; SQLite locking and the guard are additional
checks, not proof that every external process has stopped. Do not kill unrelated
processes or delete the guard manually just because it is old.

New guards record owner PID, creation time and random nonce. A live/inaccessible
owner (including a reused PID) blocks recovery conservatively. For an absent
owner, preview the exact directory, instance and lock SHA256:

```cmd
.venv\Scripts\python.exe -m airlock maintenance recover-lock --offline
.venv\Scripts\python.exe -m airlock maintenance recover-lock --offline --instance INSTANCE_ID --lock-sha256 OBSERVED_HASH --apply
```

For an unregistered store with no instance marker, omit --instance. Apply requires
the exact observed hash and, if registered, the matching instance. Empty legacy
guards can be recovered only by this explicit stopped-service procedure; malformed
nonempty guards are preserved for manual diagnosis. Recovery validates the fixture
store/history under an exclusive transaction and removes only the unchanged guard.
It does not reset data or approve/retry scans. Existing running jobs remain intact;
normal lease recovery after restart holds an interrupted scan. Never auto-unlock
on elapsed time. Normal startup also refuses unsafe roots, reparse paths and
shared directories with unrelated entries before creating files/changing modes.

### Rendition integrity, audit and notes

Video preview/reveal regenerates the bounded proxy and compares its SHA256 with
the scored decision's immutable evidence before serving a frame. A mismatch or
missing hash fails closed. After rendering, the API rechecks the current claim,
policy and media; only then does it commit REVIEW_PREVIEW/REVIEW_REVEAL. These
events mean successful generation authorized for return, not confirmed delivery
or viewing. Failed/busy/timed-out renders do not write success events. A repeated
preview logs once per frame/claim generation, and an exact reveal retry does not
add a duplicate event. Rendering retains one bounded slot; no general per-user
HTTP rate limiter or production audit-retention claim is introduced.

Reviewer notes reject Unicode format characters (including bidi controls) as
well as forbidden control characters; newline/tab remain allowed. This simple
local text policy also rejects format-based joining characters. Ordinary
multilingual text remains supported. The client still uses textContent.

When a timed-out video preprocessing thread still owns its slot, the worker
leaves subsequent jobs pending until it finishes, rather than claiming and
permanently holding them just for contention. The timed-out job itself remains
HELD without an ordinary review task. Restart/lease recovery and future explicit
failure-recovery design remain separate; no automatic approval or unsafe retry.

## Admitted color-video demonstration

Video is disabled by default. Copy configs/video.yaml into private storage,
set enabled: true there and set AIRLOCK_VIDEO_CONFIG to its absolute path.
Enable review separately as above. Use a fresh dedicated store or explicitly
migrate an old one. Both API and worker need identical environment/configuration.
The existing external FFmpeg/ffprobe binaries must match the pinned hashes;
results/phase2_ffmpeg_review.json records their identities/license review.
Executables are not redistributed. Other platforms/builds require a separate
review and explicit configuration; do not bypass a hash mismatch.

Only the exact locally generated colors-2s.mkv and colors-62s.mkv bytes in
 tests/fixtures/phase2_video are admitted. Dataset approval/inventory is in
results/datasets.md and that fixture directory. No arbitrary video is accepted.
From a terminal sharing the running service's author credential:

```powershell
curl.exe -H "Authorization: Bearer $env:AIRLOCK_AUTHOR_TOKEN" -H "Idempotency-Key: video-held-1" -F "scenario=hold" -F "file=@tests/fixtures/phase2_video/colors-2s.mkv" http://127.0.0.1:8000/v1/video/submissions
```

Versioned initial limits/rates are in configs/video.yaml. The normal path uses
1 fps; videos over 60 seconds use 0.5 fps. First/last frames are retained within
the configured cap. A bounded FFV1 proxy is actually decoded for sampling. Scan
evidence records source/proxy hashes, sampled times, processed scores, maximum,
top-k mean, count/fraction and unsampled intervals. Changes to enabled video
configuration change the framework configuration hash; mismatched queued work
holds. Errors/incomplete evidence/timeouts cannot approve.

The inspector shows simulated scores/reasons/history, a timeline with marked
unsampled gaps and frame selectors. Selecting a frame returns a server-blurred
PNG; reveal is explicit for that selected frame and freshly checks the claim.
Uniform colors alone do not demonstrate concealment; Gaussian blur on a nonuniform input is checked
in unit tests. The Node harness verifies client logic, not browser rendering.

## Descriptive E4

results/phase2_sampling_e4.md explains the saved results and limitations. The
predeclared seed/configuration lives in configs/sampling_experiment.yaml.
To reproduce into a new file (existing reports are never overwritten):

```cmd
.venv\Scripts\python.exe -m scripts.sampling_experiment --report results\YOUR_NEW_E4_REPORT.json
```

There are 45000 simulated frame-plan trials across 45 cells, separately from 15
encoded/decoded representative harmless marker clips checked at three rates.
Finite-grid enumeration, an independent periodic formula and the uncapped
continuous approximation are compared. Capped plans are explicitly separate;
the uncapped formula does not predict a capped plan. This measures temporal
sampling coverage only, never classifier recall or ML benefit.

## Coverage limits and scoped exit

Actual browser visual/interaction checks passed on isolated headless Chromium
2026-11-23: image/video inspector, timelines/gaps, selected reveal, retries,
approve/reject/release, expiry, logout/reload, mobile layout and the one-command
upload/reviewer bootstrap. See
the browser acceptance report (private record).
Screenshots were inspected; these are real browser tests, distinct from the older
Node DOM harness. The user's browser/profile was not used. Native Chrome/Edge,
other engines and assistive technologies remain outside the tested coverage.
Independent review remains partial. The owner accepted progression within the
documented local Level 3 scope; broader certification is not claimed. Appeals,
escalation-media access, validated real detector routing,
general media admission and public deployment remain outside this phase's local
scope. All ML gates remain Untested. No replacement review ZIP was requested or created
for these fixes; the earlier delivered ZIP is a historical pre-fix snapshot.


Historical browser attempt before 2026-11-23: Computer Use could not confidently verify Chrome's current
URL on Windows and stopped before interaction. No further UI actions were attempted.
The owned server stopped cleanly via its local test stop file and removed its data.
See results/phase2_browser_qa_startup_followup.json. That earlier attempt remains
NOT VERIFIED; the new isolated-browser evidence is separate and does not rewrite it.
HTTP/DOM tests alone still cannot substitute for actual-browser acceptance.

## Reproducing the isolated browser checks

Local self-audit follow-up (2026-11-23): see
the findings and check record (private record).
Timed-out mock-detector threads now defer new claims until their slot clears;
restart the worker if a detector thread never returns. Managed backup/adoption
checks destination ancestors before directory creation, including the instance
folder. Malformed nonempty maintenance guards are refused and preserved; only
an empty legacy guard uses the legacy recovery path. Do not manually replace
malformed metadata to make recovery succeed. Keep the original for diagnosis.
The existing review ZIP predates these changes. Independent review remains
partial; the later owner acceptance closes the local Level 3 scope only.

Native Windows path follow-up: four real junction refusal cases passed for
managed backup/adoption; see
the current exit checklist (private record).
Reproduce on Windows with junction-creation rights, using an unused report path:

```powershell
& .\.venv\Scripts\python.exe -m tests.maintenance_junction_smoke --report results\NEW_JUNCTION_CHECK.json
```

The check creates only disposable directories/junctions below the project's
`tmp` directory, checks each target, removes junctions nonrecursively, and then
cleans up its owned directories. It never uses the owner's saved data. A sandbox
or Windows permission refusal is not a passed native junction test. The recorded
successful run used an approved execution outside the sandbox after its initial
sandbox attempt refused junction creation. This does not require broader
permissions for the application or change its path policy.

Use an installed `playwright-core` package directory and a headless Chromium
executable. They are test dependencies, not application dependencies. No browser
download/installation or connection to an existing browser/profile is performed.
The recorded run used bundled Playwright 1.62.1 and explicit installed Chromium
148.0.7778.96, rather than Playwright's default managed browser revision.

```powershell
& .\.venv\Scripts\python.exe -m tests.phase2_headless_smoke --playwright-module 'PATH_TO_PLAYWRIGHT_CORE' --browser 'PATH_TO_HEADLESS_CHROMIUM_EXE' --report results\NEW_BROWSER_REPORT.json
& .\.venv\Scripts\python.exe -m tests.workspace_headless_smoke --playwright-module 'PATH_TO_PLAYWRIGHT_CORE' --browser 'PATH_TO_HEADLESS_CHROMIUM_EXE' --report results\NEW_WORKSPACE_BROWSER_REPORT.json
```

Run from the repository root. Each report path must be unused. API/worker and
browser are created in the same test execution environment; connecting a browser
from a separate sandbox to an existing localhost server may time out. Page
requests are restricted to that owned local origin, and contexts/profiles are
fresh. The separate expiry case uses a configured 5-second TTL without changing
the default 300 seconds. No clock is advanced. Screenshots/inputs/logs go under a
new ignored output directory, never an owner media directory. Test servers/stores
are disposable, and reports preserve actual scope/errors. The workspace test
does not bypass the labeling practice's second-pass waiting period.


## Windows short-name temporary paths — corrected 2026-11-22

ui-demo now expands the created temporary directory to its canonical long name
before storing any data/configuration paths. The original path is first checked
for symlink/junction/reparse ancestors; normal storage and maintenance guards are
not relaxed. This handles Windows 8.3 TEMP spellings such as AYUSHY~1 that previously
triggered a ValueError despite referring to the same directory. Known literal
setup failures now show a safe explanatory note without requiring --diagnose;
arbitrary exception text/credentials remain suppressed. The real CLI test forces
a short-name TEMP/TMP parent and checks cleanup plus JPEG/PNG review end to end.
Current evidence: results/ui_demo_temp_path_checks_2026-11-22.* and
results/ui_demo_temp_path_fix_2026-11-22.md. Actual-browser acceptance is separate.
