# Phase 3 readiness report

This first Phase 3 tool reports metadata evidence and missing prerequisites.
It is not a study runner, full gate validator, data admission decision or owner
attestation. Its result is deliberately **BLOCKED_FOR_REAL_STUDY**: it has no
authorization path, including if every listed file exists and hashes match.

## Run without a browser

In PowerShell, from the project directory:

```powershell
& .\.venv\Scripts\python.exe -m scripts.phase3_readiness
```

This prints JSON and writes no report file. To save a new report:

```powershell
& .\.venv\Scripts\python.exe -m scripts.phase3_readiness --report results\my-readiness-report.json
```

Choose an unused filename directly inside the existing `results` directory.
Existing files are never overwritten. Other output locations, non-JSON output
and reparse paths are refused. The tool does not create directories or delete
anything. A write failure can leave its new partial output; a complete report
must decode as JSON and have the expected schema. Exit 0 means reporting
succeeded, not that a study can begin. Invalid output/configuration or unsupported
modes exit 2. `--mode study` and `--mode confirmation` refuse before artifact
reads or output creation.

For an existing Stage A record, pass its last activity time as
`--last-activity-utc YYYY-MM-DDTHH:MM:SSZ` and optionally its recorded closure as
`--closure-utc YYYY-MM-DDTHH:MM:SSZ`. The result applies the Stage A defaults of
30 idle days and 90 retention days. It uses the earlier of recorded closure or
the idle deadline as the retention anchor. The dates describe the supplied
records and do not write a closure event or delete files.
[Retention design and defaults](LOCAL_DETECTOR_VALIDATION_PLAN.md#stage-a-amendment-sa-process-2--image-handling-and-custody-rehearsal)

## What the report means

| Field | Meaning |
|---|---|
| `artifacts` | Present/missing/invalid for a fixed allowlist of instruction/config/decision/register/fixture-metadata files. Present files have their byte count and SHA-256; their content is not copied into the report. |
| Binding observations | Exact known target/path/hash checks for the policy acceptance record, instruction candidate and Phase 2 protected-file bindings. `hashes_match_not_attestation` establishes byte agreement only. Unknown/duplicate reference paths are not followed. |
| Fixture inventory observation | Existing development/split/group/metadata checks on the bundled harmless inventory. Media hashes are supplied metadata, not opened/verified image bytes, study labels or real dataset approval. Invalid/locked inputs are refused whole, not filtered. |
| `stage_a` | Preparation status and the count of metadata leads whose IDs, flags, counts and admission/acquisition/enrollment statuses match the pending worksheet. Missing worksheets, duplicate IDs or conflicting checked fields leave the count unavailable. The report carries the pending entry checks and opens no linked pages or images. |
| Gate declarations | Canonical primary/ablation gate names and declared enabled flags; all receive Untested with the exact no-evaluation wording. The ablation template string is descriptive, not a gate. No statistical validity or frozen-tag provenance is established. |
| `blockers` | Human process, instruction freeze, admission, blind labels/custody, outstanding design choices and operating validation. These remain unverified by this tool; file presence cannot resolve them. |
| `authorization` | Annotation, inference, confirmation and automatic routing are always false. |

The current project output includes the Stage A worksheet check.
Readiness report (private record)
Implementation/check provenance:
check record (private record).

The instruction candidate currently binds the policy correctly but contains an
older guide byte count/hash. This is a preparation mismatch, not a failed image
scan or a completed freeze. Keep the historical candidate; finalize instructions
and real owner/process requirements before creating a new freeze candidate.
Do not change the guide or attest completion merely to obtain matching hashes.

## Boundaries and next work

The catalog is explicit in `scripts/phase3_readiness.py`; it does not crawl folders,
follow arbitrary record references or discover study exports. Updating the catalog
for future evidence requires a reviewed code change. JSON uses the shared strict
decoder: duplicate keys, nonfinite values and malformed input refuse. YAML uses
the existing strict loader. The existing `validation_prep.yaml` metadata-byte and
row budgets are engineering caps, not study sizes. Reparse/nonregular metadata
paths are refused. These checks assume OS-owner custody and are not race-proof
file traversal against a concurrent local attacker.

No image/video/model files, scores, user credentials, live stores or network
endpoints are opened. Fixed source-code files are hashed for tool provenance.
The declared policy version/commit come from records and are explicitly not
independent content/Git validation. Runtime routing is observed in configuration,
not changed or used to infer permission to serve.

Next packages remain as listed in PHASE3_PLAN.md. Owner understanding/process
completion, admitted item-level data/rights, real-study custody/backup, blind
labels and required design decisions remain outstanding. Solo/free-only status
and policy acceptance are already recorded. No responses are supplied on the
owner's behalf and the saved practice store/wait period is not touched.

Real detector results remain HOLD, thresholds remain null and automatic rejection
stays disabled. All ML gates remain **Untested**:
**No suitable confirmatory evaluation was run.**
