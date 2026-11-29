# Mock post-publication rescan and recorded demo exposure

Implemented for the local Level 3 framework, 2026-11-24. This is an explicit
operator-triggered demonstration on admitted harmless fixture bytes. It does not
run a real detector, denser real scan, LLM, production scheduler or hosted call.
`configs/layer2.yaml` declares the mock-only component; simulated scores/cutoffs
come from the existing framework configuration and are recorded with the decision.

## Operator contract

The configured operator may inspect Layer 2 history, record a demo view event,
or run one of the six mocked scenarios against a PUBLISHED fixture. The owning
author, reviewer and unconfigured identities cannot invoke these operations.
Real detector mode, a source marked with a local-model version, altered/unadmitted
media and personal-image intake are refused. Real detector outputs remain HOLD;
this component cannot add automatic real approval/rejection.

The methods used by the operator HTTP layer are:

```python
layer2.history(operator, submission_id)
layer2.record_view(operator, submission_id, idempotency_key,
                  published_decision_id=approval_id, revision=current_revision)
layer2.rescan(operator, submission_id, "reject", idempotency_key,
              published_decision_id=approval_id, revision=current_revision)
```

Read the actual binding from history, rather than supplying a guessed revision.
Requests bind to the original publication approval and current revision. A view
does not bump revision; a completed mock rescan does. Conflicting key reuse and
stale bindings refuse. Exact retries return the original recorded result, even
after removal; they do not cause another view, decision, removal or publication.
One key namespace per operator/submission covers both command types, so reusing a
view key for a rescan also refuses.

## Outcomes and publication history

| Mock scenario | Result |
|---|---|
| approve | Retain PUBLISHED; append mock approval decision/audit. |
| hold / reject | Remove conservatively; record mocked verdict and reason. |
| error / timeout / escalation | Mock HOLD and conservative removal; no operational failure publishes content. Escalation uses mocked output only. |

These are declared local demonstration rules, not validated operating limits.
An invalid/unauthorized/stale request is refused before any mock scan decision;
it is not a completed rescan outcome. Storage/transaction failures roll back
the operation. Source media serving continues to enforce its integrity guard.

The immutable `layer2_decisions` chain is separate from primary decision history.
The original effective/published APPROVED reference and its history remain intact.
A removal uses the existing PUBLISHED → REMOVED transition; it cannot republish
a removed item. Each secondary decision records its parent/sequence, mock scenario,
verdict/action, original publication/media identity, component and routing config
hashes, actor/time and observed event count. Audit rows explicitly bind the
secondary decision and use its applied policy/model/config provenance, while
retaining the original publication decision reference.

Author status for REMOVED is generic POST_PUBLICATION_REMOVAL/HOLD. The operator
history contains the detailed simulated reason; this is not a human rejection,
approved study label, appeal decision or real detector finding. No normal review
task or appeal is manufactured from a removed item.

## Exposure semantics

Exposure here means the **number of explicit recorded demo view events** committed
before removal. It is not unique viewers, delivered media, actual human reach or
production analytics. Status/media GETs do not silently add views. Operator actions
with distinct idempotency keys add individual events; repeated delivery of the
same action counts once. The snapshot count is fixed in the removal decision.
After removal, new view events and new rescans refuse. Concurrent transactions
serialize view/rescan ordering, preserving the observed count.

## Schema 5 and maintenance

Schema 5 adds immutable `view_events`, `layer2_decisions`, `layer2_commands` and a
nullable Layer 2 decision reference on audit rows. SQL guards reject secondary
decisions without a published approval, invalid chains/counts and updates,
deletes or replacement of committed secondary/view/command records. Main history
and appeal tables are retained. The maintenance validator checks secondary chains,
publication identity, recorded counts and linked applied-policy audit provenance.

Fresh stores initialize at 5. Saved schema-1/2/3/4 moderation stores require
stopped-service, explicit backup/migration before startup. The migration preserves
the source-schema backup and rolls back failed upgrades. Older managed backups
are checked through isolated copies; original backups and live stores are not
silently rewritten. Do not run moderation migration on the separate labeling
practice database. No owner's saved store was migrated during implementation.

## Verification and limits

`tests/test_layer2.py` covers retain/remove, all mocked flags/failures, exact
synthetic exposure, same-key concurrency, stale/conflicting bindings, operator and
real-mode/source restrictions, media integrity, transaction rollback, immutable
records, restart/maintenance, and genuine schema-4 to schema-5 migration/rollback.
The full framework check record distinguishes these from HTTP/browser coverage.
All automatic test media are admitted color fixtures; no real photos are acquired.

As elsewhere in the prototype, actors/configuration, local clock and OS-owner
custody are trusted. Hash chains/SQL guards do not defeat an owner rewriting code
or the database. Offline maintenance is a caller assertion, not process discovery.
No independent timing, production load, distributed safety or ML benefit is
certified. All ML gates remain **Untested**:
**No suitable confirmatory evaluation was run.**
