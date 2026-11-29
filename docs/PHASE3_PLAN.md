# Phase 3 plan: validation readiness and development diagnostics

Subsequent 2026-11-24 implementation supersedes the historical not-implemented
validator statements below: [offline model/evaluation code](OFFLINE_ML_RUNBOOK.md)
now exists. This plan's original readiness-only packages did not implement it;
current study/data/custody readiness and actual confirmation remain blocked.


The owner delegated the remaining technical choices with “whatever is correct as
you feel , go on that.” Stage A preparation now uses the SA-PROCESS-2 amendment
in the validation plan. The rehearsal covers image handling and custody, with
optional descriptive observations after final sealing. Its items and connected
provenance groups are development-only and excluded from locked confirmation.
The amendment defines the applicable pre-label design choices for this limited
stage. Stage B's numerical risk targets, evaluation design and admission remain
pending. [Validation plan](LOCAL_DETECTOR_VALIDATION_PLAN.md)

Following the owner's further delegation, current Stage A work uses harmless
fixtures and metadata. The real-image rehearsal is deferred until the owner wants
to pursue it and the entry requirements can be met. The selected scope and
retention defaults are available for that later decision. The fixture work can
proceed without a personal labeling commitment or actual study storage.
[Owner inputs for a future rehearsal](STUDY_OWNER_DECISIONS.md)

The [v2 proposal](DETECTOR_STUDY_DESIGN_PROPOSAL.md),
advisory disposition (private record)
and fixture preflight (private record)
record earlier preparation. Real admission, storage verification, personal
confirmation, committed instructions
and freeze precede real labeling. A suitable positive route for Stage B has yet
to be established. Source feasibility check (private record)

Current local-scope disposition, 2026-11-24: the owner's instruction to finish
the remaining framework authorizes the narrowed Phase 3/4/5 deliverable recorded
in PRD.md and ROADMAP.md. The framework completion record is
`results/framework_completion_2026-11-24.md`; its checks govern local closure.
Appeals are implemented and current moderation schema is 5. The earlier appeals-
only step below did not declare Phase 3 exit; that dated statement is superseded
for the authorized local framework by the canonical disposition, not for the
blocked real-study path. Real admission/custody, human attestations, instruction
and gate freezes, training/calibration, the full confirmatory validator and ML
confirmation remain deferred or blocked. Every ML gate remains Untested; real
detector outputs remain HOLD. No pending personal response is supplied by closure.

Prepared 2026-11-23. Status: **package A readiness reporting implemented;
package B admission worksheet and package C technical custody/recovery preparation
completed; actual admission, real-study custody and other packages remain
blocked on prerequisites or planned**.
Entry: the owner accepted Phase 2's documented local Level 3 exit with independent
review still partial. See
the acceptance record (private record).

2026-11-24 extension: the owner authorized local appeals implementation and
harmless-fixture tests. That functional slice of package F is implemented under
schema 4; see LOCAL_APPEALS_RUNBOOK.md. This does not unblock data-dependent work
or declare Phase 3 exit. Earlier dated planning/check records retain their scope.

The next useful result is a reproducible account of what is ready, what is
missing, and which development observations can be made safely. We currently
have an experimental local image detector, not evidence for automatic routing.
Real results remain HOLD. The selected later candidate is approval plus HOLD;
automatic rejection remains disabled and both real thresholds remain null.

## Scope and governing documents

Reuse the accepted content policy, solo/free-only resource decision,
[starter scope](SOLO_FREE_STARTER_PLAN.md) and
[validation plan](LOCAL_DETECTOR_VALIDATION_PLAN.md). This document sequences
engineering work; it does not replace their policy, identification bounds,
prevalence/weight choices, inference requirements or owner decisions.
G-PRIMARY concerns a calibrated stack against a comparator; it cannot certify
the existing single detector by renaming its results.

The starter scope remains development-only, nonsexual no-person artwork/object
candidate metadata. Its adopted cohort cap is an engineering workload budget,
not a powered validation sample. There is no admitted study dataset or approved
positive source. Free source leads remain unapproved and their terms/item
eligibility must be checked before acquisition. Do not scrape/generate explicit
material, request sensitive images in chat or send them to hosted services.
Unknown daily volume/capacity and population prevalence remain unknown.

## Ordered work packages

| Package | Deliverable and implementation boundary | Completion evidence |
|---|---|---|
| A — Read-only readiness report | Implemented in `scripts/phase3_readiness.py`: fixed-catalog metadata inventory and available binding checks, reusing strict preparation parsers and bounds. No owner completion, data approval, freeze or scientific pass is inferred from file presence. No media, scores, credentials, network requests or writes to live stores. | See PHASE3_READINESS_RUNBOOK.md and results/phase3_readiness_checks_2026-11-23.json for malformed/missing/stale/refusal tests and the current blocked report. All authorizations remain false; the full confirmatory validator is not implemented. |
| B — Admission preparation | Existing leads reconciled into an unapproved item-level worksheet; see PHASE3_ADMISSION_PACKET.md. Official page/terms text was rechecked, while visual safety, item/use rights decision, storage/retention, acquisition and enrollment remain pending. No acquisition from generic titles or NSFW tags; no widening to people/body imagery. | Dated worksheet/source/check records with explicit missing evidence. No actual permitted cohort or completed admission exit is claimed. |
| C — Real annotation/custody design | Technical contract and fixture recovery drill prepared in PHASE3_CUSTODY_AND_DIAGNOSTICS_SPEC.md. Real-study implementation, owner process confirmation/understanding, canonical instruction freeze, admission and applicable pre-label decisions remain pending before importing study images. No import endpoint is added to label-demo. | Fixture restore/refusal, rollback, seals and exposure preservation demonstrated. This is not real-study custody acceptance or human timing evidence. Required human attestations stay pending. |
| D — Development diagnostic runner | Only after admission and blind final label sealing: bind item/media/model/processor/label/config identities and inspect the existing detector on permitted development data. Keep detector scores out of annotation access. Store scores separately; outputs are descriptive diagnostics with denominators, exclusions and unresolved counts. No threshold search or automatic action in this package. | A reproducible development-only report; locked/held-out misuse, changed identities, missing seals and exposure-invalid labels are refused or retained under the existing validity rules. No confidence/coverage or accuracy claim without a suitable predefined method. |
| E — Conditional statistical/ML design | When suitable data and remaining decisions exist, specify the intended single-detector operating gate or full stack/comparator design, calibration/splits, rare-event inference, cluster/weight handling and power simulation. Preserve the validation plan's worst-case unresolved bounds. | A reviewed design and enforcing validator before any confirmation. Training, calibration and development threshold selection become separately implementable only with their required data; no positive-class evidence is synthesized from color fixtures or allowed-only images. |
| F — Phase disposition and functional work | Readiness records canonical gate states as Untested. Local author appeals are implemented with immutable history, existing reviewer boundaries and explicit schema-4 migration; see LOCAL_APPEALS_RUNBOOK.md. | Dated appeal unit/API/live/browser coverage in results/local_appeals_2026-11-24.md. Gate states or one functional addition do not declare Phase 3 exit. |

Package A is the first implemented Phase 3 code work. B/C require the missing
owner/data prerequisites and must not be fabricated to keep the schedule moving.
D waits for those prerequisites; E is conditional future work. Completing A
does not implement or complete the other packages or declare Phase 3 exit.

## Reuse instead of rebuilding

| Existing component | Reuse and limit |
|---|---|
| `scripts/phase0.py` | Metadata inventory, development-only and dependence/source isolation checks; not admission or confirmation authorization. |
| `scripts/validation_prep.py` | Blank development templates and synthetic arithmetic; not conforming completed annotation records or a real validation runner. |
| `scripts/labeling_rehearsal.py` | Synthetic seal/custody verification; simulated time is not real elapsed-time or owner evidence. |
| `airlock/labeling.py` / `label-demo` | Fixture-only score-free practice; no study upload mode. Preserve the user's saved store and actual second-pass unlock. |
| `airlock/local_detector.py` / `local_inference.py` | Existing pinned local CPU inference and provenance checks; successful output stays uncalibrated and HOLD-only. |
| Canonical evidence gates | Read their declarations; do not edit, freeze, enable or fill unknown fields as part of readiness reporting. The current full confirmatory validator is not implemented. |

## Disposition of canonical Phase 3 tasks

| Roadmap task | Current disposition |
|---|---|
| Stack training and comparator development | Deferred pending appropriate admitted data and development design. A single available detector does not demonstrate stacking benefit. |
| Calibration and threshold selection | Deferred. No approved operating thresholds; raw scores are not calibrated policy probabilities. |
| Workload frontier/prevalence reweighting | Design and population choices pending; do not derive population workload from starter curation quotas. |
| Ablations/configuration selection | Development-only when data exists; never use locked results for selection. |
| Gate 0, candidate declaration and freeze | Incomplete. Readiness reporting is not a freeze/tag, final Gate 0 pass or implementing the full statistical validator. |
| Optional OCR/context/LLM/account experiments | Deferred; no hosted-sensitive-media calls or new default enablement. Synthetic account metadata cannot establish predictive value. |
| Appeals | Local functional implementation added 2026-11-24; broader deployment remains outside scope. |
| Confirmatory runs and shipped-configuration support | No run authorized. Level 3 keeps ML gates Untested; any later candidate/claim needs the applicable design, data, freeze and untouched-sample safeguards. |

These are dispositions, not completed scientific tasks. No scope or policy rule
is relaxed to make a row appear done. Phase 3 exit must be assessed against the
roadmap and the actual agreed Level 3 deliverable after implementation; it is
not declared by this plan.

## What we can do and what the owner supplies

We can implement readiness/refusal/provenance tooling, prepare admission forms,
review permitted metadata, design custody/restore mechanics and test with harmless
fixtures. No paid services, new purchases, browser access or sensitive downloads
are needed for package A. Further source acquisition requires actual admission.

If real-image work resumes, the owner supplies the actual storage/access facts
they know, confirms their availability, and supplies their own understanding-check
answers and process attestations before real annotation. They participate in item
admission and blind labeling when a permitted cohort exists. Stage B still needs
operational risk and coverage limits, prevalence, weight meaning and population
scope. Solo status, free-only budget, policy acceptance and Stage A design defaults
are already recorded. [Owner inputs for a future rehearsal](STUDY_OWNER_DECISIONS.md)

Until suitable violating data and the remaining safeguards exist, an allowed-only
diagnostic cannot establish safe auto-approval. Automatic rejection requires a
new separately authorized candidate and evidence; it is outside this plan.

## Checks for implementation and later enablement

Meaningful implementation checks must cover missing/stale/duplicate artifacts,
path/refusal bounds, retained unknowns, exposure validity, split/group isolation,
score-free annotation, and no serving/publication side effects. Reuse pinned
dependencies. Any browser testing must use isolated headless contexts, never
the user's browser/profile. Run relevant tests for changed behavior and the
appropriate regression checks; do not treat repeated green runs as new evidence.

No real labels, scores, interval claims, measured sample sizes, new thresholds,
commits/tags or validation outcomes are produced by this plan. All ML gates remain
**Untested**: **No suitable confirmatory evaluation was run.**
