# Offline detector, model and evaluation implementation

Historical entries identify some local records by name. Per-image inventories,
raw review exports, and model verification reports are kept in the private workspace.

## Image scene classifier development run — 2026-11-27

The image scene runner fits a class-balanced linear classifier on the existing
local SigLIP vision embeddings. It checks the confirmed manifest and excludes
review-only items. Creator and source links keep related images in the same
development fold. The final weights use all fitting images. The report records
development cross-validation and leaves operating thresholds unset.

```powershell
& .\.venv\Scripts\python.exe -m scripts.train_image_scene `
  --manifest storage/image-training-development-2026-11-27/manifest-confirmed.json `
  --reserved-manifest results/breastfeeding_matched_first_pass_clear_contact_2026-11-27.json `
  --encoder storage/models/siglip-e4-research/model_quantized.onnx `
  --artifact storage/models/airlock-image-scene-development-v1/weights.json `
  --report results/image_scene_training_2026-11-27.json
```

Choose new output paths for a rerun. The reserve argument supplies inventory
hashes only. Keep the matched infant-care images in their separate score-blind
review workflow. To replay the weights offline, use the recorded image decoder
limits and the pinned encoder to generate a normalized embedding. Multiply the
embedding by the saved weight matrix and add the saved bias. The largest logit
indexes the saved label list. The development labels do not cover visible
intimate-area exposure. Keep the classifier offline pending independent data
and validation. Training report (private record)

### Refresh labels from the private pilot

Run this after saving scene-label feedback in Airlock. Use distinct output paths
for each run.

```powershell
$pilotDb = Join-Path $env:LOCALAPPDATA 'Airlock\ImagePilotRuntime\data\airlock.sqlite3'
& .\.venv\Scripts\python.exe -m scripts.retrain_image_scene `
  --manifest storage/image-training-development-2026-11-27/manifest-confirmed.json `
  --pilot-db $pilotDb `
  --encoder storage/models/siglip-e4-research/model_quantized.onnx `
  --artifact storage/models/airlock-image-scene-feedback-v1/weights.json `
  --report results/image_scene_feedback_retraining_2026-11-27.json
```

The command reads a consistent, read-only pilot snapshot. It uses the latest
scene label per reviewer and submission from review decisions and approved-image
annotations. It matches feedback by the digest of the normalized image against
the supplied rights-admitted manifest. To include a newly admitted image, add
its verified file, rights, source grouping, and label to an updated development
manifest. Conflicting or unclear feedback stays out of fitting, and older pilot
events preserve later owner confirmations. Review verdicts remain moderation
records. The command reads no submission media from the pilot database.

The private feedback manifest sits next to the input manifest so it can resolve
the same images. It records label provenance and exclusions. The aggregate
report is suitable for comparing development runs. The fixed 24-image second-pass
packet supplies exclusion hashes, and its files and responses stay outside the
runner. The output weights are for offline development.
Feedback retraining report (private record)

### Run the mirrored-view development variant

Use the existing `scripts.train_image_scene` command with a private feedback
manifest and add `--mirror-views`. Choose a fresh artifact and report path. The
runner fits on the original and horizontally mirrored view of each fitting
image. Both views stay in the same fold. For an artifact whose `image_views.score`
is `mean_original_and_horizontal_mirror`, average the two normalized SigLIP
embeddings before applying the saved head. Compare development metrics on the
same manifest and folds. Mirrored-view report (private record)

### Compare an expanded fitting cohort

The expanded package adds previously reviewed infant-care fitting examples.
Pass its private manifest to `--manifest` and the original feedback snapshot to
`--comparison-manifest`. The comparison manifest fixes the scored images and
their original folds. Each fold excludes all fitting images linked by source or
creator to any image it scores. The final fit uses the full expanded cohort.

```powershell
& .\.venv\Scripts\python.exe -m scripts.train_image_scene `
  --manifest storage/image-training-expanded-2026-11-27/manifest.json `
  --comparison-manifest storage/image-training-development-2026-11-27/manifest-feedback-aed8daddc8bd.json `
  --reserved-manifest results/breastfeeding_matched_first_pass_clear_contact_2026-11-27.json `
  --encoder storage/models/siglip-e4-research/model_quantized.onnx `
  --artifact storage/models/airlock-image-scene-expanded-mirror-v1/weights.json `
  --report results/image_scene_expanded_training_2026-11-27.json `
  --mirror-views
```

The added examples and hashes are recorded in the expansion inventory (private record).
The 24-image second-pass packet is excluded from both fitting and scoring.
To replay the original-view variant, omit `--mirror-views` and choose new
artifact and report paths. Original-view report (private record)

### Compare sources and fitting weights

Add `--balance-sources` to give each source group equal fitting weight within
its class. The group weight is shared across its images and any mirrored views.
Keep the original comparison manifest for paired development results.
Source-weighting report (private record)

To replay the source-diversity run, use
`storage/image-training-source-diverse-2026-11-27/manifest.json` as `--manifest`
and the same original `--comparison-manifest`. That run uses the original image
view and class-balanced fitting weights. Choose a fresh artifact and report path.
Source-diversity report (private record)

### Compare the tighter center crop

Use the same source-diverse and comparison manifests with `--center-crop
--center-trim-divisor 5`. Each side loses one fifth of its width or height
before encoding. The original full-image head supplies context for the review
response. Choose new output paths and record the run date with `--run-date`.
The feedback retrainer accepts the crop option and divisor, and
`scripts.preview_image_scene` uses the crop settings recorded in the saved
artifact. Tighter crop report (private record)

To compare training after verified label corrections, use a corrected
development manifest and corrected `--comparison-manifest`. Pass the original
comparison manifest as `--fold-reference-manifest` to preserve its folds.
The runner checks exact image hashes and grouping before reuse. It uses
corrected labels for fitting and scoring.

When a previously scored image is marked Unclear, retain its exact image
identity and grouping in both new manifests as `review_only`. The original
comparison manifest still defines fold membership for the images with current
labels. The unclear image is excluded from the fit and accuracy denominator.

### Add scene descriptions in an offline run

Use `--scene-descriptions` with `--center-crop`. The runner uses the pinned
local SigLIP tokenizer from the encoder directory. If the tokenizer package
is in the existing local asset folder, set
`$env:PYTHONPATH = (Resolve-Path 'storage/models/siglip-e4-research/python').Path`
before training. The descriptions and their weight are recorded in
`configs/image_scene_descriptions.yaml`.

The runner adds the full-image match to each written description to the
trained crop scores. In cross-validation, it standardizes those similarities
using only each fold's fitting images. The saved weights include the
description calculation, so the offline preview needs only the image
encoder. The full-image classifier still supplies the second opinion for
review.

Add `--feeding-pair` to fit a focused full-image head for holding and
breastfeeding. It is consulted only when those are the two scene alternatives.
The report counts resolved cases separately from the main head's top-label
accuracy.

With `--infant-care-context`, the runner can train a three-class classifier
on full-image and center-crop features for holding, breastfeeding and
skin-to-skin contact. It applies to unresolved comparisons within those
classes after any feeding-pair check. The report records its resolved cases.

Use `--illustrations` to add the local breastfeeding illustration check.
Its prompt sets and comparison margins are recorded in
`configs/image_scene_illustrations.yaml`. It uses the existing encoder and
applies only to unresolved infant-care comparisons that include breastfeeding.

Add `--artwork-illustrations` to check whether an image with a sculpture
estimate or alternative is flat artwork. When both views support flat
artwork, the preview can suggest breastfeeding or holding a baby. It asks
for review when there is insufficient evidence for either scene.
`configs/image_scene_artwork.yaml` records the descriptions and margins.
Artwork version 3 checks up to five overlapping detail crops when that
artwork review would otherwise be shown. It requires breastfeeding to lead
the other scene descriptions in at least two distinct crop views. A strong
holding cue in the full view stops the crop check. The preview checks the
detail hashes against the reserve before embedding them. Fold metrics cover
the original two-view path. The crop check has its own paired preview report.
Artwork version 4 compares painted surfaces with physically raised relief
when the existing artwork check favors flat artwork in both views but
misses its confidence margin. The painted surface must lead in both views
before the existing scene checks run. The material descriptions and margin
live in `configs/image_scene_artwork.yaml`.
Artwork version 5 applies a feeding-versus-holding check when both views
strongly support a painted surface and the preview already has one of
those two estimates. It can corroborate a depicted latch in two overlapping
upper-center views or require holding evidence in several close views.
The existing estimate survives when the new evidence is insufficient.
The preview checks every crop hash against the second-pass inventory
before encoding it. Contact-crop results come from paired preview checks
outside the two-view training-fold metrics.
Artwork version 6 rechecks unresolved painted infant-care scenes for
holding. It requires a painted surface, a holding subject in the full
view, and supporting contact cues in the wide and close views. Exposure
review remains a separate preview result.

For the supervised print correction, pass
`--artwork-print-reference results/image_scene_artwork_print_development_2026-11-29.json`
and `--artwork-print-images <directory-of-exact-admitted-copies>` with the
artwork training flags. Name the files `<id>.img` as recorded in the
manifest. The script verifies the raw hashes and reserve separation,
fits a regularized binary head on the two-view embeddings, and records
a reference-only leave-one-out check. The preview uses this head to
reconsider holding only when both views support print style and feeding.

Artwork version 7 reuses the version 6 weights. Build the local artifact
with `python -m scripts.refine_artwork_holding`, supplying the existing
`--base-artifact` and `--base-report` and new `--artifact`, `--report`
and `--run-date` values. The script binds
`configs/image_scene_artwork_holding.yaml` and the base artifact digest to
the new report. The preview can resolve an illustration review when
either wide view supports the subject and the wide and close views agree
on holding. Replacing a breastfeeding estimate requires stronger agreement.
The paired preview check measures the new rule separately from base folds.

For version 8, use the same builder with the version 7 artifact and report
and add `--drawing-encoder` pointing to the existing local SigLIP encoder.
The builder encodes the surface descriptions and binds the drawing
configuration digest to the new artifact. The drawing check revisits a
sculpture estimate only when both wide views support paper marks and
the full view and a detail crop support breastfeeding. The holding review
margin is recorded in `configs/image_scene_artwork_drawing.yaml`.

For version 9, run `python -m scripts.refine_artwork_pose` with the version
8 `--base-artifact` and `--base-report`, the recorded development
`--manifest`, the approved `--copies` directory, and new `--artifact`
and `--report` paths. Name each temporary copy `<sha256>.dev` using
the recorded hash. The builder checks the reserve hashes before
embedding each full image and crop. The fitted head can resolve a scene
review or revisit a holding or breastfeeding estimate when both views
support flat artwork, the subject and the same pose.

For version 10, pass the version 9 artifact and report to the same
builder and add `--use-details`. Both wide features are combined with
the same two detail crops, selected for infant-care content. The version
10 configuration sets the detail weight and regularization. The builder
also checks the detail crops against the reserve before embedding.
To try this candidate alongside the default preview, run
`.venv/Scripts/python.exe -m scripts.scene_preview_site --artwork-detail --port 8004`.

Use `python -m scripts.refine_artwork_context` with the version 9
`--base-artifact` and `--base-report` and new `--artifact` and `--report`
paths to build the artwork context candidate. The context margin lives in
`configs/image_scene_artwork_context.yaml`.

To run a paired web check, use `python -m scripts.evaluate_scene_coverage`
with `--baseline`, `--candidate`, `--model-report`, `--manifest`, `--copies`,
and `--report`. Fix the reference labels and hashes before scoring. Name
each temporary copy `<sha256>.img`. The evaluator rejects reserve matches
and reports labels and scene-review counts per cohort. Store licenses,
credits, and copy hashes with the manifest and remove temporary media
after the run.

For the contact refinement, use `python -m scripts.refine_artwork_context`
with the version 11 artifact and report and add `--contact-encoder`
pointing to the local SigLIP ONNX export. The builder derives description
vectors from `configs/image_scene_contact.yaml` and records the new
configuration and base artifact hashes. The scene preview reuses its
reserve-checked crops for this refinement.

For the museum vessel refinement, give the version 12 artifact and report
to the same builder and use `--vessel-encoder` with the local SigLIP ONNX
export. The builder records the source model and the hash of
`configs/image_scene_museum_vessel.yaml`. The preview compares a confident
sculpture estimate with vessel, sculpture, flat-art and unrelated-object
descriptions in the full view and center crop.

For the figural vessel and strainer check, use the version 13 artifact
and report and pass `--vessel-forms-encoder` to the same builder. It
encodes `configs/image_scene_vessel_forms.yaml` and keeps the earlier
general vessel comparison for confident sculpture estimates. The added
comparison checks the full image and center crop for vessel shape and
also compares an isolated object with active feeding.

For version 15, give the version 14 artifact and report to the same
builder and use `--feeding-objects-encoder` with the local SigLIP ONNX
export. The new descriptions and margins are recorded in
`configs/image_scene_feeding_objects.yaml`. The preview may resolve an
eligible feeding or review result to a standalone vessel when both wide
views favor an object. For a skin-to-skin versus bottle-feeding review,
both wide views and a detail view must favor active bottle contact.

For the bottle-contact refinement, pass the version 15 artifact and
report to the same builder and use `--bottle-contact-encoder` with the
local SigLIP ONNX export. It binds
`configs/image_scene_bottle_contact.yaml` to the artifact. The preview
reuses the existing detail crops to distinguish a bottle at the mouth
from a wrapped infant being held. The metal-vessel check uses the full
image and center crop.

For version 17, run `scripts.refine_artwork_pose --photo-pose` with
the version 16 artifact and report and
`results/image_scene_photo_pose_development_2026-11-29.json`.
Supply the verified source copies as `<sha256>.dev` files in
`--copies` and give the builder new output paths. The head combines
whole-photo and crop embeddings using `configs/image_scene_photo_pose.yaml`.
The local preview requires agreement from both wide views before changing
an eligible scene result. Keep the fresh evaluation references and the
24 second-pass images out of the fit.

For version 18, use `--holding-photos` with the version 17 artifact and
report and `results/image_scene_holding_photo_development_2026-11-29.json`.
The builder fits the holding comparison using
`configs/image_scene_holding_photo.yaml`. Score both artifacts with
`scripts.evaluate_scene_coverage` and the holding-photo reference manifest
before comparing outputs. The fresh examples were kept out of the fit.

For version 19, use `--group-holding-photos` with the version 18
artifact and report and
`results/image_scene_group_holding_photo_development_2026-11-29.json`.
The configuration is `configs/image_scene_group_holding_photo.yaml`.
The preview can revisit a garment review when holding already appears
among the alternatives. Both views must favor holding and pass the
stricter review margin. The fresh labels and view hashes are recorded
in the group holding photo reference manifest.

For version 20, use `--holding-context-photos` with the version 19
artifact and report and
`results/image_scene_holding_context_development_2026-11-29.json`.
The configuration is `configs/image_scene_holding_context_photo.yaml`.
This comparison uses more weight on close views and class-specific
margins for changing bottle-feeding, skin-to-skin, or garment reviews.
The report compares both model versions on the same fresh references.

For version 21, use `--holding-crop-photos` with the version 20
artifact and report and
`results/image_scene_holding_crop_development_2026-11-29.json`.
The configuration is `configs/image_scene_holding_crop_photo.yaml`.
The learned comparison weights all detail views by infant-scene
relevance. Marginal photo-style estimates require support from at
least two detail crops. A holding-versus-sculpture review requires
photo evidence from both wide views and a higher holding margin.

Version 22 uses the same fit inputs and builder command with
`--crop-config configs/image_scene_holding_crop_guarded.yaml`.
Its additional photograph-style check applies to a bottle-feeding
review where wide views disagree and holding is absent from the
alternatives. Use the guarded reference manifest to reproduce the
follow-up on separately sourced photos.

For version 23, use `--contact-crop-photos` with the version 22
artifact and report and
`results/image_scene_contact_crop_development_2026-11-29.json`.
The configuration is `configs/image_scene_contact_crop_photo.yaml`.
The comparison combines whole and close views with their relative
scores for feeding, holding, skin-to-skin and breastfeeding cues.
It considers bottle-feeding only when an eligible review already
includes that scene among its alternatives.

## Detector stack and evaluation — 2026-11-24

Implemented 2026-11-24 after the owner's continuation. This is executable code
verified with synthetic/mock tests, not trained real-world operating models or
completed scientific evidence. Canonical gates remain draft/Untested and real
runtime routing remains HOLD.

## Reproduce safely

```powershell
& .\.venv\Scripts\python.exe -m scripts.model_workflow --rehearsal --report output\new-model-rehearsal.json
& .\.venv\Scripts\python.exe -m scripts.check_project --node --integration --output output\new-ml-checks
```

The rehearsal generates fictional score metadata only. Versioned toy targets
are not the owner's risk decisions. It fits a logistic stack, uses separate
calibration, selects development thresholds/OOF comparator and computes paired
cluster intervals. Actual artifacts and arithmetic are saved without media,
real labels, model downloads, provider calls, confirmation or serving enablement.

## Implemented components

| Module | Behavior |
|---|---|
| `airlock.detectors` | Disabled NudeNet and OpenAI score adapters; bounded canonical PNGs, pinned optional weights/package or dated hosted model, fixed errors and external deadlines. See [adapter requirements](DETECTOR_ADAPTERS.md). |
| `airlock.scoring` | Exact artifact/feature binding, category mapping, bounded frame aggregation and adapter slots. Success and failure always HOLD; failed input never becomes a fabricated probability. |
| `airlock.modeling` | Deterministic train-only logistic stack, separate isotonic calibration, validation-only thresholds, single/max/mean/stack baselines, explicit OOF comparator selection, split/dependence/held-source safeguards and hashed semantic artifacts. |
| `airlock.evaluation` | Three-way metrics, PR-AUC, frozen-bin ECE, prevalence scenarios, paired composition-stratified whole-cluster bootstrap, optional nested sources, strict/lenient unresolved labels, slice intervals and exact gate rules. Slice intervals keep full-sample cluster membership, including links through items outside the slice. |
| `airlock.power` | Explicit OOF scenario arrays/cluster grid and selected readiness pair; all-criteria support probability, Monte Carlo bounds, discordance, conditional design diagnostics and supplied-grid MDE. No test planning, hidden effect perturbation or cherry-picked readiness cell. |
| `airlock.diagnostics` | B0, train/OOF source-prior diagnostic, and bounded blur/crop/flip/overlay/compression of hash-admitted decoded uniform-color fixtures only. Source scores never become operating features; no evasion accuracy claim. |
| `airlock.confirmation`, `airlock.study_runner` | Frozen provenance/artifact admission before score access, fixed-model evaluation, append-only once-per-sample reservation/outcomes and saved results. |

Development APIs accept explicit targets and score metadata joined to the
authoritative inventory. Item/source IDs, splits, dependence identities and
declared OOF origin are required; software does not independently attest that
the supplied predictions are genuinely out of fold. The feature whitelist
excludes account/source/identity features. All systems share threshold selection.
Insufficient/degenerate cluster evidence disables approval/rejection rather than
asserting targets. Adaptive development bounds have no simultaneous-selection
or confirmatory coverage guarantee. Artifacts always deny serving authorization.

Pure `score_rows`/`score_features` inference does not fit or inspect labels;
callers must satisfy locked-data guards before opening such inputs. Native
resource isolation and stuck-thread restart remain host responsibilities.

## Guarded score-artifact evaluation

```powershell
& .\.venv\Scripts\python.exe -m scripts.evaluate_study --freeze-manifest ..\study-metadata\freeze.json --ledger ..\study-metadata\runs.sqlite3 --report results\new-study-result.json
```

**Current canonical draft gates refuse this command before opening the external
manifest or locked packet.** This is not an instruction to invent owner answers,
freeze gates or acquire data. Future use needs actual admission, blind labels,
study choices, adequate development power and the required custody process.

The guard verifies a clean canonical repository/tag/HEAD, instruction bytes and
commits, mandatory/ranged/conditional fields, enabled references, whole-group
splits, development power and Gate 0 evidence. Changed unsupported statistical
or criterion semantics refuse. Frozen bin/slice assignments are explicit.

Each candidate config is a canonical JSON artifact containing `schema_version`,
`system_id`, `feature_provenance_sha256`. Current candidates share one model
development bundle and feature manifest; core/uncalibrated weights must match.
Threshold artifacts equal validation-selected thresholds, and fit/OOF IDs and
known dependence groups must match canonical inventory. Context/account scorers
are not silently substituted with the core scorer.

The feature manifest binds policy version, exact detector mapping, model pins,
local weight hashes or dated hosted snapshots, canonical preprocessing/sampling/
configuration hashes and scope-matched review declarations. JSON bytes use
`scripts.validation_prep.encoded`. These validate declared provenance, not proof
that a real detector computed a supplied score or independent proof of rights.
Synthetic declarations are explicit and cannot produce a real Supported result.
No actual permission record is supplied by the synthetic tests.

The external freeze manifest supplies `artifact_paths` (SHA256 to committed JSON
path), `analysis_plan_sha256`, complete `gate0_checks`, repository/tag/commit/gate
identities and fixed external packet/ledger paths. The analysis artifact freezes
bin edges, slice names/assignments and optional diagnostic controls. Power must
match frozen criteria/design, selected Monte Carlo bound and clean development
membership. Resource limits are separate from operating risk values.

Locked packets contain `schema_version`, `test_sample_id` and exact rows with
`item_id`, `features`, `initial_labels`, `initial_disagreement`,
`adjudicated_label`, `adjudication_status`. Rows exactly cover locked membership.
Invalid/missing features/labels fail the attempt; nothing is silently dropped.
Only fixed frozen models score these rows. No test-side fitting, configuration
choice, comparator choice or threshold sweep occurs.

A private external SQLite ledger reserves the sample ID and exact locked media
digests **before opening** the packet. Failed attempts consume the same
reservation. Renaming a sample does not free its reserved media. The runtime
checks schema, ownership, integrity, context and immutable guards, then appends
completed or failed outcomes with canonical hashes. Ledger schema 2 records exact
media membership. Schema-1 ledgers lack that record and require a custody review
before further runs. Preserve the original ledger and its outcomes.

The freeze name must resolve to a Git tag. New reports go directly under
canonical `results/`. If the CLI reports `COMPLETED_REPORT_EXPORT_FAILED`,
recover the recorded outcome from the shared ledger. Reuse saved outputs for
report reproduction. OS-owner custody remains part of the integrity model.

The development threshold selector checks the maximum resampled rows across
composition strata before allocating bootstrap draws. A larger component can
be drawn repeatedly in its stratum.

## Still required

Actual optional package/model execution and license compatibility, admitted data,
personal confirmations and blind labels, real trained/calibrated artifacts,
adequate power and fresh frozen confirmation remain open. Exact shipped serving
configuration acceptance is separate; no code here enables automatic decisions.
Optional contextual LLM/OCR/account candidates, whole-video scientific acceptance,
hosted production acceptance and separate independent review remain unfinished.
