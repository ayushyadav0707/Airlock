# Detector score adapters

Implemented 2026-11-24. Both adapters are **disabled by default** and are not
connected to runtime verdict selection. They return common `DetectorResult`
fields only. All real runtime results still route to HOLD; score availability
does not establish calibration, policy equivalence or evidence-gate support.

## Interface and configuration

`load_detector_config(path)` loads bounded strict YAML, rejects duplicate keys,
validates engineering limits and snapshots the configuration. Constructors
`NudeNetAdapter(config)` and `OpenAIModerationAdapter(config, env=...)` expose
`async score(frame: bytes)`. Frames must satisfy the existing bounded
metadata-free canonical PNG structure; no media URL, file path or raw decoder
log is accepted as an input. Preprocessing/admission must occur before adapters.

Successful results contain category scores, detector identity and observed call
latency. Errors return empty scores and fixed error codes, including disabled,
busy, timeout, unavailable credential and unauthorized hosted-media cases.
Provider bodies, decoder text, model paths, credentials and raw frames are not
copied into results. These are score adapters, never automatic serving commands.

`configs/detectors.yaml` versions the engineering timeout/byte/detection/dimension
bounds. Model/risk thresholds remain outside these adapters. No package or
weight is installed/downloaded by loading or calling the adapter.

## Local NudeNet

The isolated worker imports the optional package only when explicitly enabled.
It requires an exact installed package version, explicit absolute model path,
model size and SHA256, inference resolution and a dated component-license
review. Model ancestors cannot be symlinks/junctions/reparse paths. The worker
uses explicit model bytes rather than the package's implicit default weights.
Image bytes cross stdin; no image temporary file is created. Only a minimal
process environment is inherited, excluding hosted and Airlock credentials.
The parent deadline kills/reaps an unfinished child and refuses late output.
One call per adapter instance is allowed; overlapping calls report busy.

Each known retained detection category is reduced to its maximum box score.
An absent retained category is encoded as zero; that is not a calibrated
probability that the category is absent. Body-part detection does not implement
the project's explicit-act/context exception policy. No class creates an
escalation or rejection decision here. Native model/runtime resource isolation
beyond the killable subprocess still requires host-specific review.

An explicitly injected async `inference` callback exists for mocked tests. It
does not verify a real model or its pins and must not be mistaken for a real
NudeNet run.

## Hosted OpenAI moderation

Enablement requires all of: `enabled`, `allow_hosted`, dated terms and content-
permission review fields, a dated model snapshot ID, and explicit permitted
canonical-frame SHA256 values. The separate input hash allowlist defaults empty.
It is a caller-supplied permission boundary, not proof of dataset admission or
content safety. Dataset and provider checks still apply before any real use.
The API key is read only from the `OPENAI_API_KEY` environment entry, never a
config/argument. No key is included in output.

Requests use only `https://api.openai.com/v1/moderations`, with inline canonical
PNG bytes, no endpoint override, environment proxy trust or redirects. Total
call time and streamed response bytes are bounded. A successful response must
match the requested model identity and supply each configured image-supported
category with finite scores and `image` applicability. Unsupported text-only
categories are never interpreted as negative image evidence. Returned flags
do not override the project's policy. Server-side retention/terms are provider
properties and require review; the client cannot promise erasure or secrecy
outside the local boundary.

No external request was performed during this implementation. Hosted tests use
`httpx.MockTransport` and benign generated color PNGs only; local tests use
mocked category boxes, kill/timeout boundaries and a deliberately unavailable
model path. No real NudeNet weight was opened and no model was downloaded.

## Primary-source observations, 2026-11-24

The [upstream NudeNet README](https://raw.githubusercontent.com/notAI-tech/NudeNet/v3/README.md)
documents `NudeDetector`, explicit model paths and image-byte input, plus retained
box/class/score outputs. The [upstream implementation](https://raw.githubusercontent.com/notAI-tech/NudeNet/v3/nudenet/nudenet.py)
confirms byte decoding and explicit ONNX model loading. The currently observed
[repository license](https://raw.githubusercontent.com/notAI-tech/NudeNet/v3/LICENSE)
is AGPL version 3. This observation does not establish weight provenance or
compatibility with the project's unselected license. Actual package, dependency,
weight, distribution and intended-use decisions remain due before use.

The [OpenAI moderation guide](https://developers.openai.com/api/docs/guides/moderation.md)
documents image input, category scores and applied input types. It distinguishes
unsupported text-only categories and warns that model changes can require
recalibration. The [model page](https://developers.openai.com/api/docs/models/omni-moderation-latest.md)
currently lists the dated snapshot `omni-moderation-2024-09-26`; the default
disabled config names it rather than relying on the moving latest alias.
Availability and exact returned model identity must still be checked for a real
authorized account before scientific use.

The [Services Agreement](https://openai.com/policies/services-agreement/) places
input-rights and output-suitability obligations on the customer. The
[API data-control page](https://developers.openai.com/api/docs/guides/your-data.md)
currently lists `/v1/moderations` without application-state or abuse-log retention,
subject to that page's image/file and policy exceptions. This is a dated
observation, not approval for sensitive media or a blanket legal determination.
Review the full applicable terms and account controls before use. Known or
suspected prohibited material must never be acquired or submitted for this
project. No separate child-safety classifier is integrated or authorized.

All ML gates remain **Untested: No suitable confirmatory evaluation was run.**
