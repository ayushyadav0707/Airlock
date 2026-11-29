# Private image pilot

The pilot persists JPEG and PNG submissions and decisions. It runs the pinned
local NudeNet model. In the default profile, successful scans enter review.
Failed scans stay held. Reviewer
decisions and reasons are recorded. The pilot keeps media private and disables
publishing, video, mock submissions, and automatic breastfeeding approval.

## Start on the supported local Windows setup

Install the pinned [base and exposure runtime](../docs/PHASE2_RUNBOOK.md#automatic-local-visible-exposure-check)
first. Use a private runtime folder with verified ACLs and a separate store for
this profile. From the repository in a fresh PowerShell session, provision new
credentials and an empty registry without printing token values.

```powershell
$pilotPython = (Resolve-Path .venv/Scripts/python.exe).Path
New-Item -ItemType Directory -Path storage/image-pilot-runtime -ErrorAction Stop | Out-Null
$pilotRuntime = (Resolve-Path storage/image-pilot-runtime).Path
$env:AIRLOCK_DATA_DIR = Join-Path $pilotRuntime data
$env:AIRLOCK_REVOCATIONS_FILE = Join-Path $pilotRuntime revocations.json
$env:AIRLOCK_HEARTBEAT_FILE = Join-Path $pilotRuntime worker.json
$env:AIRLOCK_AUTHOR_TOKEN = & $pilotPython -c 'import secrets; print(secrets.token_urlsafe(32))'
$env:AIRLOCK_REVIEWER_ONE_TOKEN = & $pilotPython -c 'import secrets; print(secrets.token_urlsafe(32))'
$env:AIRLOCK_OPERATOR_TOKEN = & $pilotPython -c 'import secrets; print(secrets.token_urlsafe(32))'
& $pilotPython -m scripts.manage_credentials init --file $env:AIRLOCK_REVOCATIONS_FILE
if ($LASTEXITCODE -ne 0) { throw 'Could not initialize the revocation registry' }
& $pilotPython -m scripts.staging_service --image-pilot --local-author --port 8000
```

For subsequent starts, provision the existing paths and credentials and run the
launcher again. Preserve the existing revocation registry. The launcher checks
the image detector on an in-memory color PNG, then starts the API and worker and
waits for authenticated readiness. It listens on `127.0.0.1`. Ctrl+C stops the
processes and preserves the store. Open `http://127.0.0.1:8000/` to upload. The
`--local-author` option is for solo computer use and accepts same-origin
loopback browser requests as the primary author, including lookup of that
author's existing submission IDs. Keep the configured credentials on the
server. The reviewer page still asks for its own credential. Omit
`--local-author` to require the author credential as well. Use that profile
when connecting through a tunnel or reverse proxy.

## Try the development scene classifier

Open `http://127.0.0.1:8003/` on the same PC. Choose a JPG or PNG and click
**Check image**. The preview runs the local exposure check first. It reports
**Possible intimate-area exposure** or **Needs review** when that check needs
human attention. A confident infant-care or sculpture estimate can appear
alongside the exposure flag. It processes the photo in memory and keeps no upload history.
It runs separately from the moderation pilot.

The preview requires the local encoder and weights under `storage/models/`,
plus the matching verification reports and private reserve manifest under
`results/`. Keep these files in the local workspace. The preview checks
the manifest hash before serving and excludes the reserved images.

If the preview is closed, double-click `Start-Airlock-Scene-Preview.cmd` in
this folder or start it from the repository:

```powershell
& .\.venv\Scripts\python.exe -m scripts.scene_preview_site
```

Keep the preview on loopback. Use the separate review page for the reserved
infant-care packet. The preview can apply a reviewed false-positive correction
for the same normalized image and exact region. It stores an image fingerprint
and review record, and continues to flag other findings.

## Three-way routing

Add `--auto-exposure` to the private pilot launcher to enable experimental
local routing. A scan approves when it finds no exposure or returns a single
uncontradicted genital, anal, or buttock signal below the review threshold. An
independent finding at or above the rejection threshold rejects. Other findings
and unsuccessful scans go to review. Both thresholds use raw detector scores.
New uploads use the [current routing configuration](../configs/image_pilot_triage_v4.yaml).
Saved scans retain the configuration in use when they were submitted. These
rules have workflow tests with generated inputs and mocked findings. Accuracy
on real images is unmeasured.

When enabling the option on an existing pilot, finish pending scans and stop
the previous launcher. The new launcher saves a verified private snapshot next
to the data directory before upgrading the decision schema. It applies the
new policy to new uploads and preserves prior decisions and exposure evidence.
The snapshot contains submitted media and follows the same private storage rules.

```powershell
& $pilotPython -m scripts.staging_service --image-pilot --local-author --auto-exposure --port 8000
```

## Check operation

- In the browser, upload a JPG or PNG. Use **Check status** to refresh its
  decision. Expand **Find a previous submission** to recover it by ID.
  In the reviewer page, start a session,
  claim an image, and select **Reveal image** before recording a decision.
  After revealing the image, select an optional **Training label** before saving
  the verdict. Use **Unclear** if the scene cannot be determined. The label and
  verdict are separate, and the label is saved with the decision in the private
  SQLite store. These are development examples. Use a fresh, separately labeled
  set to evaluate any second model.
- In direct local author mode, **Label image** on an automatic approval opens
  the reviewer page with that upload selected. Sign in to reveal and label it.
  To open an automatically approved upload manually, copy its
  submission ID. In the reviewer page, open **Label an approved image**, enter
  the ID, reveal the image, and save the scene label. The image stays approved
  and the label is recorded in the private audit log.
- Check `GET /health` for API liveness and `GET /v1/operator/readiness` with the
  operator bearer credential for database and worker readiness. Set up host
  alerts for readiness loss before accepting real workloads.
- Use a harmless JPEG or PNG for the first upload. The role-protected API
  accepts the raw image at `POST /v1/images/submissions` with an author bearer
  credential, `Idempotency-Key`, and `Content-Type: image/jpeg` or `image/png`.
  Poll `GET /v1/submissions/{id}` as the same author. Check that the result
  reflects the profile you started and that review updates appear for held cases.
- Exercise credential rotation, child process restart, and recovery on a
  disposable copy. Readiness does not measure storage integrity or recovery
  time. See the [private service runbook](../docs/PRIVATE_SERVICE_RUNBOOK.md).
- Admission stops at the image count or normalized image byte limit in
  [`configs/image_pilot_storage.yaml`](../configs/image_pilot_storage.yaml).
  To set a different capacity, point `AIRLOCK_IMAGE_PILOT_STORAGE_CONFIG` to a
  YAML file with the same keys and restart the launcher. Use the same capacity
  for backup and restore, or one large enough for the stored images. Check
  available space for SQLite and its backups before increasing the limits.

## Back up and restore

Let the worker finish active scans and stop the launcher. With the same pilot
environment, run the snapshot command against a fresh filename in an existing
private backup folder outside the active store. The backup includes uploaded
images. Restrict access and retain the SHA-256 printed by the command with the
backup record. Keep the revocation registry and credential provisioning in the
separate private operational backup. They are outside the database snapshot.

```powershell
& $pilotPython -m scripts.image_pilot_backup backup --file $snapshotFile
```

For a restore drill, set `AIRLOCK_DATA_DIR` to an unused path in a private
runtime folder and `AIRLOCK_HEARTBEAT_FILE` to an unused heartbeat path. Use the
same pilot configuration, registry, and author and reviewer identities. Pass
the recorded digest rather than recalculating it from an untrusted copy.

```powershell
& $pilotPython -m scripts.image_pilot_backup restore --file $snapshotFile --sha256 $snapshotSha256
& $pilotPython -m scripts.staging_service --image-pilot --port 8000
```

Restore verifies the bytes, SQLite integrity, media and decision bindings, and
pilot configuration before creating the new store. It refuses an existing
target directory. On the restored service, verify a known submission and a new
upload before using the restored store.

## Target-host acceptance

Use an authenticated private connection for a remote pilot. The existing
`airlock-staging.service` systemd file is for mock fixtures. The detector lock
currently pins a Windows OpenCV wheel. A Linux pilot needs target-compatible,
verified runtime packages and a smoke test there before host acceptance.

Before public use, verify identity isolation, HTTPS and network controls,
storage permissions and retention, monitoring, load, and backup restoration on
the actual host. Review the pinned model and project license for the intended
distribution. Automatic moderation requires held-out evaluation of the exact
release configuration. See the [project status](../docs/PROJECT_STATUS.md).
