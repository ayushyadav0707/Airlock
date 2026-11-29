# Reproduce a saved local framework report

`scripts.framework_report` renders selected **saved** local check records into
deterministic Markdown and JSON. It does not rerun tests, detectors or scientific
experiments, choose a policy, freeze a configuration or enable automatic routing.
This implements the local Level 3 saved-report reproduction part of PRD SC-2.

## Command

From the repository root, use a prepared input manifest and a new output folder:

```powershell
& .\.venv\Scripts\python.exe -m scripts.framework_report results\YOUR_MANIFEST.json --output output\new-framework-report
```

Replace the manifest name with the actual saved manifest. The input manifest and
selected records must be direct JSON files inside the canonical `results` folder.
Output must be a new direct child folder of `output` or `results`, with an existing
canonical parent. Existing folders/files are never overwritten or removed.

A runnable saved-evidence example is
`results/framework_report_smoke_manifest_2026-11-24.json`, which selects the
historical local appeals check record. It is not a claim that current code still
matches that earlier snapshot. The CLI reproduced byte-identical output twice;
the smoke record (private record) records exact
commands and output hashes. Twelve focused tests passed for the renderer.

The completed current framework uses
`results/framework_report_manifest_2026-11-24.json`. Its two actual CLI
reproductions, exact output identities and seven selected saved records are in
the final reproduction record (private record).
The [readable output](../output/framework-report-final-a-2026-11-24/report.md)
preserves the real-study BLOCKED status and Untested wording alongside local
check results; it does not merge their test/case totals.

The command validates every selected record before creating output. It then writes:

- `report.json`: exact source identities, typed saved summaries and limitations.
- `report.md`: human-readable version, with per-record counts and source links.
- `REPORT_MANIFEST.json`: byte counts/hashes of those two files, written last.

The completion marker has no self-referential hash. If a write fails, the new
partial folder remains for diagnosis, without a completed marker. Choose a fresh
folder on retry. A same-input reproduction into another fresh folder produces
the same bytes; output location and current clock are not report inputs.

## Explicit input manifest

The strict JSON schema is:

```json
{
  "schema_version": 1,
  "kind": "local_framework_saved_report",
  "claim_level": 3,
  "ml_result_state": "Untested",
  "ml_wording": "No suitable confirmatory evaluation was run.",
  "provenance": {
    "date": "2026-11-24",
    "base_commit": null,
    "policy_version": "mock-routing-v1",
    "model_version": "mock-detector-v1",
    "dataset_versions": ["airlock-harmless-colors:v1"],
    "seed": 42
  },
  "records": [
    {
      "id": "checks",
      "path": "results/ACTUAL_LOWERCASE_FILENAME.json",
      "sha256": "EXACT_64_LOWERCASE_HEXADECIMAL_SHA256"
    }
  ]
}
```

The uppercase placeholders illustrate required replacements; they are not valid
paths/hashes. Each record has exactly `id`, `path`, `sha256`. IDs are unique
lowercase tokens; record paths are unique, canonical lowercase paths matching
`results/<name>.json`, without subdirectories, traversal, drive prefixes or links.
The manifest cannot include itself. Unknown manifest/provenance/descriptor fields
refuse. `base_commit` is null or a lowercase 40-character Git identity; other
versions are bounded safe tokens. These are **declared provenance**, not an
independently verified commit, freeze or human attestation. Use actual source
metadata rather than the illustrative values above.

Existing `configs/validation_prep.yaml` limits bound metadata bytes and record/check
rows. They are engineering bounds, not a sample-size recommendation. The strict
shared JSON parser refuses duplicate keys, nonfinite numbers and malformed input.
Symlink/reparse/nonregular files and unsafe output locations refuse. Local
OS-owner custody remains assumed; these checks are not race-proof traversal
against a concurrent attacker replacing paths.

## Supported saved summaries

| Saved field | Report behavior |
|---|---|
| `status` | Recognized saved status displayed as a declaration. Missing status is UNDECLARED; no pass is inferred. |
| `date` | A supplied canonical ISO date is retained. It is not replaced by the current clock. |
| `unit_summary` | Requires nonnegative integer run/passed/failed/skipped counts that add up. Other unit-summary free text is not copied. |
| `checks` list | Counts listed entries and those with typed integer exit codes; exit 0 is recorded as passed, nonzero as failed. Missing exit codes are not assumed successful. |
| `cases` | Lists yield a listed-case count only. Boolean dictionaries yield listed/passed/failed boolean-case counts. Arbitrary nested records/free text are not rendered. |

A saved PASSED status with failed unit counts, nonzero command exit codes or
failed boolean cases refuses as inconsistent. A hash mismatch, missing file,
duplicate identity or malformed metadata refuses the whole input; records are
not silently filtered to improve the report. Root locked-test/study flags,
unsupported claim levels or an ML state other than Untested refuse. `--mode study`
and `--mode confirmation` refuse before any source read/output generation.

**Counts are never summed across records.** Multiple records can describe the
same tests, scenarios or reruns. The report provides per-record provenance, not
a fabricated aggregate sample size. Unsupported/missing count fields remain
unavailable rather than being inferred from filenames, prose or logs.

The renderer copies no arbitrary record commands, source free text, scores,
media paths or private fields, and never follows those embedded references. It
opens only the explicit results JSON inventory and fixed local code/config files
for parsing/provenance. No media files, live databases, model weights, browser,
network endpoint or hosted provider is used.

## Meaning and remaining limits

Report generation success means selected metadata hashes agree and supported
saved fields are internally coherent. It does not establish their authenticity,
admission, statistical validity, independent review or current serving safety.
No Git freeze or new result state follows from a matching hash. Preserve the
saved original records and their original failed/partial attempts.

All generated reports retain Level 3 and the exact ML wording:
**Untested. No suitable confirmatory evaluation was run.** Real detector outputs
remain HOLD through the existing runtime. This renderer does not change them.
