# Phase 2 technical design selections

Date: 2026-11-21 (Asia/Calcutta). Type: design decision record, not experimental
results. The owner requested that the remaining technical selections be finalized
without starting implementation. The choices and initial defaults here supply
the design-value provenance for PHASE2_REVIEW_SPEC.md. They are not measured
capacity, latency, privacy effectiveness, security certification or ML results.
The local Phase 1 implementation, fixtures and pinned environment are unchanged.

## Preview selection and source review

Select Pillow==13.0.0 for the future fixture-only preview renderer, with no extras.
The official release metadata identifies Python >=3.11 and MIT-CMU licensing;
the version-tagged LICENSE requires preserving its notices. The Image API
supports restricting input formats and thumbnail operations; ImageFilter
provides GaussianBlur. These facts justify the API choice, not a claim that a
particular binary is tested, vulnerability-free or approved for redistribution.

Sources checked on 2026-11-21:

- [Exact release metadata](https://pypi.org/project/pillow/13.0.0/).
- [Version-tagged license](https://raw.githubusercontent.com/python-pillow/Pillow/13.0.0/LICENSE).
- [Image API](https://pillow.readthedocs.io/en/stable/reference/Image.html).
- [GaussianBlur API](https://pillow.readthedocs.io/en/stable/reference/ImageFilter.html#PIL.ImageFilter.GaussianBlur).
- [Browser cryptographic randomness API](https://www.w3.org/TR/webcrypto/#Crypto-method-getRandomValues).

Before an authorized implementation installs Pillow, record exact platform-wheel
filenames/hashes and their bundled notices, check applicable release advisories,
and verify the existing interpreter/platform pins. No package download,
installation, import test or binary-license audit was performed for this record.
If that verification fails, stop the integration and report the specific issue;
do not silently substitute a different version.

The current inventory admits three 23-byte, 2 by 2 solid-color PPM fixtures.
This was read directly from tests/fixtures/phase0_colors/*.ppm. Such fixtures
cannot visually demonstrate concealment by blur. Future renderer tests must
include a harmless, nonuniform in-memory pattern and verify the transformation;
that test does not grant HTTP admission to new media or modify the inventory.
No general-purpose image-upload scope is introduced by selecting Pillow.

## Initial design defaults and rationale

All new values below are chosen starting limits, not measurements. Reused
limits cite configs/framework.yaml or the current Phase 1 API/store contract.
They belong in future versioned configuration, not in runtime changes today.

| Setting | Initial value | Rationale |
|---|---|---|
| Review request body | 8192 bytes | Reuse current max_request_bytes; bounded JSON including escaped notes must fit this independent ceiling. |
| Total request-body receive deadline | 5 seconds | Reuse current http_seconds. |
| Note maximum | 1024 UTF-8 bytes | Keep optional notes short and comfortably below the request ceiling; reject excess, never silently truncate. |
| Queue default / maximum page | 20 / 50 tasks | Small local-review pages with a finite upper bound. |
| Active claims per reviewer | 1 | Limit accidental task hoarding and simplify the first UI. |
| Claim lifetime | 300 seconds | Initial five-minute local review session; no automatic renewal. Reclaim and re-inspect after expiry. |
| Claim capability | 32 random bytes, encoded as 64 lowercase hex characters | Client CSPRNG output; server SHA256 digest only. Length/encoding validation cannot prove randomness. |
| Idempotency key maximum | 128 ASCII characters | Reuse current upload-key contract; reject duplicate headers. |
| Preview maximum edge | 256 pixels, never upscale | Bound rendition dimensions while retaining the existing tiny fixture sizes. |
| Decoded image pixel ceiling | 65536 pixels | Finite defensive ceiling; exact admitted fixture identity remains the stricter prerequisite. |
| Blur radius | 8 pixels on the rendition | Initial GaussianBlur setting for the harmless-demo transform, not a general redaction guarantee. |
| Encoded preview/reveal ceiling | 65536 bytes | Bound in-memory PNG responses; fail closed if output exceeds the ceiling. |
| Concurrent renderer slots per API process | 1 | Bound background work even after a deadline; refuse busy requests until the actual call ends. |
| Preview generation budget | 5 seconds | Reuse the existing local HTTP budget as the initial rendition deadline; late output is refused. |

Reject non-finite/nonpositive values, booleans used as numeric limits, malformed
integers, default pages above maximum, and weakening of these fixed local-slice
ceilings. Changing a ceiling requires an explicit documented design revision.
The note byte bound applies after line-ending normalization; reject disallowed
control characters, allow line feed/tab, and render text through textContent.
Queue query parameters outside the configured bounds return a validation error.

## Exact future mock review policy content

The selected future path is configs/mock_review_policy.yaml. It is not created
by this documentation task. Its canonical bytes are UTF-8 without BOM, LF only,
with the final newline shown below. This hash is a design content identity, not
an ML freeze, tag or claim of an installed runtime policy.

```yaml
policy_version: mock-review-v1
mode: framework_mock
eligible_reason: MOCK_UNCERTAIN
allowed_verdicts:
  - APPROVE
  - REJECT
allow_failure_override: false
allow_escalation_review: false
```

SHA256: `e35984720b59b95c665e43f6a8d68263ad604c1094775eedf47569a19361062f`.

The artifact contains controlled eligibility/decision rules only. Original scan
policy/model/config provenance remains separate. Future review commands use
mock-review-v1 plus this file hash. Behavior-changing policy edits require a new
version/hash and explicit task refresh; missing/mismatched policy blocks action.
