# Local operator workspace

The operator page combines observed workflow statistics, a finite-grid sampling
demonstration, isolated failure exercises, read-only mock policy replay and
explicit post-publication fixture actions. These are local framework tools, not
detector validation or production monitoring. Real detector outputs remain HOLD.

## Open the page

Start the temporary local demo using the project command, then open its operator
link or `/operator?demo=1` on that exact local origin. Click **Start demo operator**.
The demo supplies its process-local operator credential without copying tokens.
Outside the convenience demo, `/operator` accepts the configured operator bearer
credential. An author/reviewer credential cannot read statistics or run actions.

Credentials, replay packets and pending actions stay only in page memory.
Logout/page exit/reload clear them; no browser local/session storage is used.
A late bootstrap response cannot reopen a session after logout. As with the
existing local reviewer, clearing a client is not server revocation of a bearer
credential. Do not expose this loopback prototype as a public service.

## Statistics and their denominators

GET `/v1/stats` returns a consistent SQLite read snapshot, with no raw media,
notes, individual score outputs or credentials. The page shows the counts and
denominators behind every displayed rate:

| Aggregate | Definition |
|---|---|
| State counts | All submissions grouped by their current state. |
| Workflow verdict counts | APPROVE = APPROVED/PUBLISHED; REJECT = REJECTED; HOLD = HELD/APPEALED/ESCALATED. REMOVED and unfinished PENDING are reported separately. These are current lifecycle dispositions, not detector error rates. |
| Hold rate | Current HELD/APPEALED/ESCALATED submissions divided by all submissions, including pending. |
| Appeal rate | Appealed submissions divided by distinct submissions ever receiving an initial/human REJECTED decision. |
| Reviewer overturn rate | Approved human appeal decisions divided by all completed human appeal decisions. It does not model general reviewer reliability. |
| Scan turnaround | Submission timestamp to its first automatic decision. |
| Review turnaround | Task creation to its human decision, including waiting time. |

Empty denominators and missing latency samples are null/“Not available”, not a
passing zero. Percentiles use nearest rank on observed timestamp differences.
Missing, nonfinite, negative or overflowed differences are excluded with a count.
Latency calculations are bounded to the most recent records under the declared
operator configuration, reporting selected/available counts and truncation.
They are not end-to-end service benchmarks, independent samples, classifier
accuracy, population prevalence, cost estimates or statistical confidence bounds.

## Sampling demonstration

POST `/v1/operator/sampling` accepts strict bounded numeric fields:
`frame_count`, `source_fps`, `sample_fps`, `sample_cap`, `marker_frames`.
Limits/defaults live in `configs/operator.yaml`; they are engineering bounds,
not operating thresholds or measured performance. The page loads those defaults
from authenticated GET `/v1/operator/options`.

The backend uses the existing first/last-frame/capped sampling plan and enumerates
every start at which the whole synthetic marker fits inside the finite clip.
The returned missed fraction is exact for that declared grid. Moving the marker
slider shows whether a selected frame intersects that window. No encoded videos,
representational images, detector calls, human labels or random trials are used.

The continuous uncapped reference assumes uniform phase and lacks the finite
boundary/quantization effects. A capped plan reports no such reference rather
than pretending the uncapped formula predicts it. This is temporal coverage only,
never classifier recall or moderation accuracy.

## Failure and recovery panel

POST `/v1/operator/failure-demo` accepts only `case` = error, timeout, restart or
duplicate. Each operation creates a separate disposable store containing the
registered blue fixture. Main submissions, audit history and statistics remain
unchanged. A single asynchronous slot refuses competing demonstrations instead
of accumulating detector work. Error/timeout use the actual mock worker boundary;
its thread is joined before cleanup.

The restart case claims a job, advances a private test clock past its lease,
recovers it to HOLD and refuses the stale approving result. It is a simulated
lease-interruption exercise, not a claim that the server was actually killed or
the wall clock waited. Duplicate upload uses the same key/content and preserves
one job/submission. These cases remain HELD with public media unavailable.
Temporary stores are removed, with the outcome reported explicitly.

## Policy replay and post-publication actions

The replay panel loads `/v1/operator/replay-fixture` and sends its packet plus the
proposed policy to `/v1/policy/replay`. It displays original reproduction, changes,
synthetic-only errors/review volume and rescoring requirements. When rescoring is
required, proposed outcomes remain unavailable; the client never reports “no
changes” by treating a missing result as zero. Replay does not change the active
configuration or publish/remove submissions. Locked inputs remain refused by
the replay implementation.

For Layer 2, load an actual published fixture ID via
GET `/v1/operator/layer2/{id}`. View/rescan actions send the returned
`published_decision_id` and `revision`, plus a stable idempotency key; rescan adds
the selected mock scenario. Record view calls `/v1/operator/views/{id}` and
rescan calls `/v1/operator/rescan/{id}`. Recorded views are explicit synthetic
demo events, not media GETs, unique viewers or human exposure measurements.

An unknown write result retains its exact key/body in memory. A conflicting
action or changed submission is blocked until that original action is recovered.
Reload does not supply durable retry recovery. After a flag/removal, controls
disable further published-item writes. Server state/authority checks remain
authoritative regardless of UI state. Source approval and immutable rescan history
are owned by the Layer 2 implementation, not by the client.

## Real mode and verification

Observed statistics can be read in experimental real-detector mode. All mock
action buttons disable there. Sampling/failure endpoints refuse real mode, and
the replay/Layer 2 endpoint boundaries enforce their own mock-only restriction.
No real automatic approval/rejection is enabled by this operator page.

`tests/test_operator.py` checks authority, no-store assets, empty denominators,
observed rates, bounded percentiles, invalid timestamps, finite-grid calculations,
request bounds, failure privacy/isolation/serialization and real-mode refusal.
`tests/operator_ui_check.js` checks client transport, memory clearing, safe
rescoring display, stable Layer 2 retries and late-bootstrap suppression. It is a
DOM harness, distinct from the parent's actual isolated browser checks. Browser
testing uses fresh headless contexts, never the owner's browser/profile.

All ML gates remain **Untested**: **No suitable confirmatory evaluation was run.**
