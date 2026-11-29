# Phase 0 execution and owner handoff

Updated 2026-11-20. Run all commands from the Airlock repository root. Keep project commits and study freeze tags in this repository.

## Tooling that can run now

Use Python 3.11+; this session used the app's existing bundled Python 3.12.14.
The Windows `python` and `py` aliases are not usable here. A project-local `.venv`
now contains pinned PyYAML and Ruff; no global installation was changed. Use an
actual Python interpreter to create a local environment, then install
`requirements-dev.txt` before running these commands with that environment:

```powershell
python -m pip install -r requirements-dev.txt
python -m ruff check scripts tests
python -m ruff format --check scripts tests
python -m unittest discover -s tests -t . -v
python scripts/phase0.py check tests/fixtures/phase0_colors/inventory.json --development-only
python scripts/phase0.py fixtures tmp/phase0-colors-new
```

The generator refuses an existing destination. It writes only deterministic
solid-color PPM images, a hash inventory, connected components and a blind packet
with item IDs only. The fixture dataset is approved for these tooling tests in
`results/datasets.md`. All fixtures share an origin and stay together in train;
they are not independent evidence and are not a real four-way evaluation split.

The metadata checker detects transitive group leakage and exact duplicate files
by declared hash, rejects unknown fields (including scores/labels), and requires
lowercase identifiers without surrounding whitespace. Group IDs must already be
globally namespaced and canonical; the tool does not infer that different IDs
represent the same creator. `fixture_path` is a filename, never a directory path.
IDs can still encode scores or labels: syntax checks do not establish opacity.

The CLI reads held-out source IDs from `data.held_out_source.source_ids` in the
canonical gate file (or an explicit `--gate-file`). A supplied `--held-out-source`
is an assertion that must match those IDs exactly. Complete inventory checks
require every declared source to appear. A `--development-only` subset may
legitimately omit those sources but refuses rows from them, and refuses any
locked-test row. When any held-out source is declared, a development-subset check
now requires `--complete-inventory PATH`: the complete inventory must pass cluster
isolation and contain all declared sources, and selected development records must
match it exactly. This prevents an omitted held-out row from hiding a shared origin,
video, duplicate group or exact file hash. Inventory completeness and identity
metadata still require custodian assurance; the checker cannot discover omitted
real-world items or undeclared aliases.

Duplicate YAML keys and duplicate source IDs are refused. Declared IDs are enforced
even if `available: false`; that flag never disables isolation. The parser reads
source declarations only, not the complete confirmation contract. Passing is not
proof of true source provenance or final gate validity. PyYAML is loaded only
for gate checks; harmless fixture generation can run without site packages.

JSON is emitted with deterministic LF bytes; `.gitattributes` preserves LF for
source and manifest text and marks media binary. Handled generation failures
clean up only files that invocation attempted to create. Existing destinations
remain protected. Newly created parent directories can remain; arbitrary process
termination/programming exceptions are not covered by this handled-error cleanup.
If cleanup encounters a foreign file, it preserves that file and reports the
incomplete cleanup. To discover tests from another working directory, use
`python -m unittest discover -s ABSOLUTE_REPO/tests -t ABSOLUTE_REPO -v`.

The tool does not inspect media, approve datasets, discover
near duplicates, verify an external file against its declared hash, assign real
splits, validate human labels, enforce access controls, or implement the final
confirmatory gate validator. Do not infer those capabilities from passing tests.

## What is needed from the owner

Update after owner decision on 2026-11-20: Level 3 for now is accepted and recorded
in `LEVEL3_SCOPE.md`. The checklist below is retained for any later scope expansion;
none of it authorizes real labeling or an ML experiment. Current scoped exit is
recorded in `results/phase0_exit.md`. Policy definitions remain due before labeling,
license/component choices before their integration, and ML values before ML work.

1. **Deliverable direction:** accept a Level 3 workflow/framework deliverable for
   now, or pursue an ML comparison requiring trustworthy adult-only positive
   data. Level 3 avoids unsupported claims, not the Phase 0 process requirements.
   If pursuing a comparison, supply official dataset/access-page links or names
   for any data you already have rights to use, plus license and adult-only
   assurance documentation. Do not send raw sensitive media. If you have none,
   say so; approval and acquisition remain open rather than inventing positives.
2. **Policy and roles:** review `CONTENT_POLICY.md` and `LABELING_GUIDE.md`; accept
   them or specify changes. Confirm whether you are the sole human labeler and
   adjudicator (IDs `owner-labeler` / `owner-adjudicator`), or provide pseudonymous
   IDs for two independent labelers and the adjudicator. Under the solo default,
   the independent passes require at least 14 days between them. Actual labeling
   is human work and cannot be replaced by detector-generated ground truth.
3. **License direction:** say whether copyleft dependencies are acceptable, and
   choose a project license or request a documented comparison before choosing.
   Current NudeNet/MinIO license evidence and remaining checks are in
   `results/third_party_review.md`. We have not selected a license on your behalf.
4. **Preliminary operating intent, if pursuing ML:** specify acceptable missed
   violations, acceptable recall loss versus a detector, smallest useful false
   flag reduction, review capacity, assumed upload prevalence, and desired power;
   or explicitly ask for development-backed proposals when data exists. These
   map to recall floor, delta, m, review cap, prevalence, target power. Values
   remain TBD until you choose them with rationale. A2 additionally needs an ECE
   benefit margin and bins if enabled; final values/artifacts freeze in Phase 3.

No credentials, paid baseline, LLM provider decision, or real account histories
are needed to finish a narrowed Phase 0. A4 remains Untested without real histories.

## After those answers

Resolve the project/workspace root without deleting Codex snapshot history;
record the canonical repository identity. Commit and record the accepted policy
and guide hashes before human labeling. Admit only approved data, build real
score-free inventory and source/dependence manifests, perform blind passes and
adjudication, and document feasibility on development data. For Level 3, record
that mock/tooling results cannot establish ML benefit; for an ML track, estimate
discordance and power from development predictions when detector tooling exists.
Final candidate/comparator/model/threshold hashes belong to Phase 3, not this
preliminary exit. Do not mark Phase 0 complete until its actual exit conditions
or an explicit narrowed deliverable are recorded.
