# Source-aware split protocol

Prepared 2026-11-20. Status: real-data design only; no real split manifest exists.
Harmless fixture inventory/cluster manifests exist under
`tests/fixtures/phase0_colors/`; all fixtures share an origin and remain in train.
`scripts/phase0.py` checks metadata leakage; it does not implement real-data
approval, near-duplicate discovery, access control, or the final gate validator.
See the evaluation plan Sections 3 and 8 and the draft evidence gates.

## Admission and inventory

Only approved dataset items enter the inventory. Record opaque `item_id`,
`dataset_id`, `dataset_version`, `source_id`, `media_sha256`, `origin_group`,
`near_duplicate_group`, `video_id`, and provenance for each group assignment.
Unknown groups are null, not a shared placeholder such as `unknown`. Missing
origin information is a limitation to report, not proof of independence.
Namespace group IDs consistently across sources; known shared origins and
duplicates must connect even when the datasets differ.

The metadata checker now requires lowercase identifier tokens without surrounding
whitespace. Missing group IDs are null; placeholder tokens are refused. It does
not resolve aliases, discover creators, or infer equivalence from spelling. The
custodian must canonicalize and namespace identities consistently before using
these checks; syntax validation alone cannot establish independent clusters.

## Cluster construction and assignment

Construct connected components over submissions sharing an origin group,
near-duplicate group, or video ID. Identical file hashes must be reconciled into
the same duplicate group before assignment. Transitive connections count:
if A shares an origin with B and B shares a video with C, all stay together.
Unknown IDs never connect unrelated items. Freeze the group-discovery method,
including any near-duplicate procedure, on development evidence before test
access. A split custodian can handle score-free inventory metadata without
using locked labels or content for selection.

Assign whole components to train, validation, calibration, or `test_locked`.
Record the seed and assignment procedure before assignment; no split ratios or
seed are chosen here without an admitted inventory. Never search seeds using
locked outcomes. Components spanning an intended held-out source and development
must stay wholly on the test side or be resolved before freeze without tuning on
them. Document any resulting change to the held-out design.

- Level 1: reserve an entire independent source and every connected component
  touching it; never use it for development or planning.
- Level 2: sources may cross splits, but dependence components may not. Wording:
  "within the evaluated source(s) only"; adequate power and trustworthy labels
  remain prerequisites.
- Level 3: framework only; no confirmatory ML evaluation. Safe fixture splits
  test tooling and do not establish real-world evidence.

## Artifacts and access

With declared held-out sources, a development-subset check must receive the
complete metadata inventory and validate its whole-cluster isolation first.
Selected records must match that inventory exactly. Validating a dev-only table
without the omitted held-out rows cannot establish cross-source dependence
isolation. Completeness and canonical identities still need custodian assurance;
the checker cannot discover unknown omitted data from metadata alone.

The split manifest records item ID, source ID, dependence cluster ID, split,
dataset version, and file hash. The cluster manifest records component membership
and supporting group identifiers. Hash the exact saved artifacts; record the
hashes in the gate file only after they exist. Keep raw paths and sensitive
metadata outside the public repository. A custodian records locked sample ID,
creation date, access policy, and every access in an append-only ledger.

Development consumers accept train/validation/calibration only. They must refuse
`test_locked`, held-out-source membership, unapproved data, and unknown split
values. Power planning and comparator selection use development predictions
only. Reusing locked data after selection makes it development data permanently;
a subsequent confirmation needs a fresh untouched sample.

Before final freeze, validate unique item IDs, file identity, complete inventory
coverage, no cluster crossing splits, Level 1 source isolation, access history,
and manifest hashes. Statistical resampling uses these dependence components;
too few components forces Inconclusive after a run, never finer resampling.
