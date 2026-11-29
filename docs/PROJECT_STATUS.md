# Full project status

**The full original project is unfinished.** The six historical scoped phase
exits apply to the local Level 3 framework, not to the original ML/production
deliverable. Deployment is not the only remaining task. This ledger links to
the canonical PRD rather than replacing its requirements or evidence gates.

## Image-only v1 — 2026-11-26

The persistent, review-first image pilot is implemented. Its loopback smoke ran
real local ONNX inference on generated JPEG and PNG uploads, exercised separate
author and reviewer access, recorded both review decisions, refused publication,
and verified persistence after restart. Video and deployment are deferred. The pilot
requires a human decision after a successful scan. Its media remains private.
[Run the pilot](../deploy/IMAGE_PILOT.md) · Smoke evidence (private record)

The optional experimental three-way policy automatically approves scans with
no exposure finding or an isolated non-breast finding below the review threshold.
It rejects qualifying independent exposure and routes other findings to review.
The pilot keeps approvals private and records each submission under its original
routing policy.
[Local routing setup](../deploy/IMAGE_PILOT.md#three-way-routing)

Public release still needs a target host and access, target runtime verification,
HTTPS and user identity, production retention and storage controls, monitored
recovery/load acceptance, and a distribution/license decision. Real-image
accuracy and automatic breastfeeding approval still need an admitted labeled
cohort and untouched evaluation of the exact candidate. These checks require the
actual host, approved data and labels. Current evidence covers the engineering
workflow, and the ML gates remain Untested.

## Original scope

Updated 2026-11-24 after the owner requested the remaining independent engineering.
Current additions include [private service controls](PRIVATE_SERVICE_RUNBOOK.md)
and executable [offline detector/model/evaluation code](OFFLINE_ML_RUNBOOK.md).
Real model/data evidence and hosting remain incomplete; PRD NG8 remains a non-goal.

The temporary Windows upload demo also runs a local exposure detector. The
workflow can approve when it finds no exposure and reject independently
detected genital, anal or buttock exposure. Breast-only findings stay in
review, and semantic breastfeeding approval remains disabled following the
local diagnostic results. This demo has a narrower scope than the original
automated moderation requirements. [Demo workflow](PHASE2_RUNBOOK.md#automatic-local-visible-exposure-check)

| Requirement area | Implemented and locally testable | Remaining for the original deliverable |
|---|---|---|
| FR-1–9 ingestion/preprocessing | Admitted harmless fixtures; bounded local image/video paths and publication guards | Arbitrary-media service acceptance and target-host binary/resource validation |
| FR-11–15 detectors/stack | Disabled NudeNet/OpenAI adapters, score-only detector/model integration; deterministic logistic stacking and separate isotonic calibration code with split/provenance guards | Actual optional package/weight/provider acceptance, eligible real data, fitted real artifacts and scientific validation |
| FR-19–22 decisions | Mock serving and fail-closed guards; common validation-only threshold-development code, conservative cluster evidence and frozen-threshold validation | Select thresholds on eligible real validation data and confirm an exact operating candidate; real serving stays HOLD |
| FR-24–27, FR-30, FR-37–42 review/audit/demo | Local review/appeals, blur/reveal, immutable history, escalation stub, video timeline and demo | Host/identity acceptance; no real severe-category detection or reporting product |
| FR-28–29 deeper scans | Operator mock retain/remove and explicit simulated events | Real deeper detector/scheduler and real exposure integration |
| FR-31 operations | Existing stats UI plus operator readiness/aggregates, live credential revocation, supervised service and disposable load/recovery checks | Real identity/tenant boundaries where needed, target-host monitoring/alerts/recovery objectives, incident ownership and capacity acceptance |
| FR-32–34, FR-44–46 evaluation | Frozen-score runner/validator, once-only reservation/outcome ledger, baseline development, cluster intervals, power simulation, label/slice sensitivity and predeclared operating-point scenarios | Actual rights-reviewed/blind-labeled data, frozen real artifacts, adequate power, fresh confirmation and real execution/custody acceptance |
| FR-49 blind study labels | Score-free fixture practice and custody rehearsals | Admitted data, owner process confirmations, instruction freeze, actual blind labels/adjudication and scientific custody |
| FR-16–18, FR-23, FR-35 optional components | Guardrails plus harmless hash-admitted evasion transform code; source/B0 diagnostic code separate from operating models | Contextual LLM/OCR/account candidate implementation and empirical evasion/component evidence; no enabling without support |
| FR-36, FR-43, FR-47–48 | Fixture sampling, guarded mock replay and failure demonstrations | Real-score replay/evasion/error measurement where applicable after data/scorer readiness |
| P2 stretch items | Deferred | Remain lower priority until applicable P0/P1 work is complete |
| Distribution/review | Local Git checkpoint and partial earlier external review | Project-license decision, component/model compatibility and separate independent review completion |
| Hosting | Private loopback launcher and unexecuted systemd templates | Target/account access, installation, TLS/network/identity design and actual host acceptance |

## What can proceed independently versus what needs inputs

Local service controls and offline detector/model/evaluation implementations
are now present and tested with mock-score metadata. This closes the code gaps
identified in the previous report; it does not supply empirical training,
calibration, data admission or scientific confirmation.

Real-data admission, personal process confirmations and blind labels cannot be
substituted by agent-generated records. Target-host validation needs an actual
runtime/access. Production identity choices, recovery objectives and real traffic
assumptions must be tied to the intended deployment rather than invented.
The new generic frozen-score engine must be accepted against actual finalized
study contracts and real detector/provider/preprocessing execution. It does not
certify acquisition, OOF origin, permission truthfulness or independent custody.
Optional contextual/account candidates and whole-video scientific acceptance
remain future work; unsupported contracts/candidates refuse rather than being
silently treated as implemented. No confirmatory data may be used for design.

All ML gates remain **Untested: No suitable confirmatory evaluation was run.**
Claim: **No ML benefit claim. Pipeline and measurement framework only.**
