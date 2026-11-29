# Validation preparation tooling

Prepared 2026-11-22 after the owner asked to continue without Claude. This is a
metadata/template and synthetic-math rehearsal, **not a real validation runner**.
Controlled-local approval-plus-HOLD candidate remains the chosen scope; runtime
still HOLDs every real result and automatic rejection stays disabled.

## One safe command

From the project root:

```powershell
& .\.venv\Scripts\python.exe -m scripts.validation_prep rehearse
```

The command creates a new ignored `storage/validation-prep-...` directory. It
uses only the bundled harmless fixture **metadata**, not uploaded photos, model
inference, approved positive data or human labels. It writes blank pass templates
and a synthetic report; mock VIOLATION entries are arithmetic scenarios, not a
claim that a color image is violating content. No browser/server is required.

| Output | Meaning |
|---|---|
| blank-pass-1.json / blank-pass-2.json | Item IDs and empty labels only; separate deterministic orders, no prior labels, expected outcomes, scores, source paths or captions. |
| preparation.json | Metadata/config hashes, source-opacity/completeness limitations and explicit no-annotation/no-confirmation authorization. |
| synthetic-report.json | Mock ALLOW/VIOLATION/unresolved outcomes, retained unknowns and census point calculations. No confidence intervals, real gate result or threshold selection. |
| packet-manifest.json | Final list of artifact hashes; a partially written directory without the final manifest is not an accepted packet. |

The combined rehearsal directory is **not a blind human-labeling workspace**;
its synthetic report is visible and intended only for tooling checks. Actual
annotation still requires policy/guide freeze, admission, independent assignments,
secure media access, separate pass custody and an exposure ledger. Separate
orders alone do not prove independence or the solo time gap.

## Empty development-only template export

The original templates predate the guide's new ambiguity field. They remain
preparation-only empty exports, not a conforming real annotation submission schema.
Do not import them as completed pass records.

For an already prepared score-free metadata inventory and its complete metadata
inventory, the command can create empty templates only:

```powershell
& .\.venv\Scripts\python.exe -m scripts.validation_prep blank-packet PATH_TO_DEV_METADATA.json --complete-inventory PATH_TO_COMPLETE_METADATA.json --output storage\NEW_UNUSED_DIRECTORY
```

This command grants **no dataset or labeling approval** and opens no media. The
inventory schema is the existing Phase 0 schema; unexpected score/label/description
columns are refused. Complete metadata may describe locked/held-out membership
for isolation checks, but exported rows must contain only permitted development
splits. The complete inventory must match the subset exactly and preserve whole
source/origin/duplicate/video groups. Omitted inventory or dishonest provenance
cannot be discovered automatically; custodian assurance remains necessary.

Never use this command to export actual locked-test annotation work; a separate
approved custody/annotation design is still needed. No locked content is loaded,
scored or filtered into the outputs. Supplied media hashes are metadata identities,
not verification of media bytes or safety approval.

## Bounds and safeguards

`configs/validation_prep.yaml` records the predeclared engineering defaults:
seed 42, metadata input cap 65536 bytes and 256 rows. They are preparation limits,
not study-size or accuracy targets. JSON duplicate keys, nonfinite numbers,
unknown fields, unknown splits, split leakage and held-source inconsistencies
refuse. There is no confirmatory-mode switch or real-score import/threshold search.
The synthetic helper accepts APPROVE/HOLD outcomes only and requires exactly one
mock record per metadata item; unknown outcomes are retained rather than dropped.
Undefined denominators/missing classes cannot be represented as a passing study.

Outputs are created exclusively; an existing directory is never overwritten or
removed. Symlink/junction/reparse ancestors are refused. Internal filenames and
values are checked before directory creation. A write/I/O failure may leave its
new partial directory, which lacks a final manifest; the command never deletes
or repairs owner files automatically. Input and output locations must be chosen
by the operator; do not aim at a running application data directory.

## Synthetic seal and custody rehearsal — 2026-11-23

Run from the project root in PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m scripts.labeling_rehearsal rehearse
```

The output prints a new ignored storage directory. Verify that exact directory:

```powershell
& .\.venv\Scripts\python.exe -m scripts.labeling_rehearsal verify 'PATH_PRINTED_BY_REHEARSAL'
```

Only bundled harmless color-fixture metadata is read, with existing development/
whole-group/held-source checks. No media, detector weights, user answers or actual
study data are opened. Actor is `synthetic-rehearsal-agent`; the UTC timeline is
explicitly simulated in the year 2000. It exercises the 14-day arithmetic without
claiming that real time passed or that a human completed any pass. Defaults and
pre-implementation scope are recorded in
the design record (private record).

Outputs include separate deterministic pass orders, synthetic records distinguishing
labels/ambiguity/skips, blank pass-2 records with no prior answers, a fixed ID
inventory, instruction/config hashes, per-pass/final seal manifests, a hash-chained
event snapshot, a limitations report and the final packet completion manifest.
Every file is created exclusively and made read-only. The verifier checks exact
bytes/hashes, canonical bounded JSON, completion, expected file membership,
current instruction/config/fixture context, all seal links and the event sequence.
It refuses early second-pass starts, backwards clocks, pass-1 supersession,
score-access events before the final seal, and any altered synthetic packet.
Effective-status helper tests distinguish early exposure from intended late
score access; invalid/missing decisions remain null rather than agreement.

This is a **combined developer rehearsal directory, not a human blind workspace**.
Its first-pass synthetic answers are accessible. The separate blank packet proves
only its field contents, not confidentiality or independent custody. No live
append API, recovery service, actual access log, human adjudication interface,
real media intake or study evaluator is implemented here. Supersession is refused
entirely in this bounded rehearsal; it does not implement a live correction flow.

Verification is deliberately restricted to the deterministic current bundled
rehearsal. A changed instruction/config/fixture revision refuses verification;
use the matching recorded source revision to inspect historical artifacts. It
does not validate arbitrary human labels or certify a historical instruction
freeze. A valid hash does not prove honest custody, source rights, blindness,
clock accuracy, real elapsed days or an unmodified tool. Read-only permissions
and local chains can be reset/rewritten by the owner; no external anchor exists.
Concurrent mutation by a local adversary is outside this rehearsal's guarantees.

Existing directories/reparse paths are refused. No owner files are overwritten,
deleted or repaired. An I/O/chmod failure may leave a new partial directory;
verification refuses incomplete/writable packets. There is no real-annotation
mode or CLI for importing human records or model scores. All actual labeling,
data, numerical-design, confirmation and freeze prerequisites remain open.

## Preparation regression checks

```powershell
& .\.venv\Scripts\python.exe -m unittest tests.test_validation_prep -v
```

Regression tests cover blind fields, exact subset identity, held/locked refusal,
cluster leakage, mock-only outcomes, unresolved cases, exhaustive small synthetic
label assignments, strict JSON/limits, reparse/no-overwrite behavior and actual
CLI runs. Full current checks and provenance are in
validation_preparation_checks_2026-11-22.json (private record).
Engineering defaults were recorded before implementation/tests in
the design record (private record).

This is not the final Gate 0/confirmation validator or a statistically valid
weighted/cluster evaluator. It does not verify source rights, safety assurance,
semantic opacity, actual inventory completeness, human independence, target-mix
transport, calibration, rare-event coverage or statistical power. It cannot run
real validation, select real operating thresholds, publish items or enable an
automatic decision. Missing policy/data/human/risk prerequisites remain explicit.
All ML gates remain Untested: No suitable confirmatory evaluation was run.
