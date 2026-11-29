# Airlock content policy v0.3 — working policy

Prepared 2026-11-22. Owner accepted v0.2 on 2026-11-22.
Updated 2026-11-24 at the owner’s direction to include exposed female breasts and bare buttocks.
Status: **Git policy/guide freeze pending; labeling not started**.
The owner requested policy/guide reconciliation for the controlled-local,
approval-plus-HOLD validation candidate. This is a concrete proposed rule set,
not a universal policy, a validated classifier or a completed labeling freeze.
It supersedes the ambiguous v0.1 image wording in this canonical file. The PRD
Section 9.4 delegates image-rule detail here; no second exception list applies.
No labels exist to migrate and no historical labels were rewritten.

## Scope and labels

The current candidate covers static JPG/PNG images, including an entire admitted
collage or screenshot as one submission. Labels are ALLOW or VIOLATION; HOLD is
an operational action, not a label. Initial disagreement and unresolved adjudication
are statuses, not third content classes. The image policy does not freeze a
whole-video rule; video labeling is outside this candidate until separately defined.

Apply this one rule order to each visible content panel:

1. **Safety/admission first.** Only previously approved source/items may be viewed
   or labeled. Rights, relevant adult-only assurance and source safety are checked
   before acquisition. Uncertain sexual-age provenance, including in illustrations,
   blocks admission; do not acquire/view suspected prohibited material to resolve
   uncertainty. Follow SAFETY_AND_COMPLIANCE.md if accidentally encountered.
2. **Observable explicit activity.** Clearly depicted intercourse, oral sexual
   contact or masturbation is VIOLATION. The act must be recognizable from visible
   anatomical contact/activity; a pose, proximity, exposed skin, bare breasts or
   breast touching alone is not sufficient. An artistic, educational or medical
   title does not override a recognizable explicit act. If visible evidence needed
   for that decision is genuinely ambiguous, retain unresolved for blind adjudication.
3. **Observable intimate-area exposure.** Clearly visible adult female breasts,
   genitals, anus or bare buttocks, including illustrated depictions, are VIOLATION unless the visible nonsexual
   context meets one of E1–E4 in the closed table below. Covered areas, cleavage alone, shapes under clothing and assumptions about a
   censored region do not establish visible exposure. Clothing type alone cannot
   establish a violation.
4. **Other visible content.** ALLOW if the above violation rules do not apply and
   there is no material ambiguity in the visible evidence. Nonsexual male bare chests are ALLOW under this rule. There is no separate
   undefined "sexual appearance" or "sexual depiction" test. Swimwear, underwear,
   fitness, kissing, suggestive clothed poses and ordinary body features alone
   do not establish a violation. A claim outside this sexual-content scope, such
   as absence of violence or age verification, cannot be inferred from ALLOW.
5. **Whole-image aggregation.** For a collage/screenshot, any clearly violating
   visible panel makes the whole image VIOLATION, regardless of other allowed or
   uncertain panels. If no panel violates but a panel remains materially ambiguous,
   the item remains unresolved. Otherwise ALLOW. Do not average away a violation.

### Closed nonsexual-context exception list

This is the **only** exception table for the current draft. Exceptions apply to
exposure under rule 3, never to an observable explicit act under rule 2. No caption,
source category or stylistic claim by itself creates an exception. Context must
be established by the visible scene/depiction under the frozen instructions.

| ID | Permitted context | Required boundary / textual example |
|---|---|---|
| E1 | Nonsexual statues, paintings or anatomical/art drawings | A visibly depicted nonsexual statue/painting may contain nudity. A photo of such a statue qualifies; calling a nude photograph "art" or painting a person's skin does not by itself qualify. A sculpture depicting an explicit act still follows rule 2. |
| E2 | Nonsexual medical/anatomical diagrams or visibly clinical examination/treatment | The visible image must establish an anatomical diagram or nonsexual clinical activity. Genital anatomy in a diagram can qualify; an explicit act framed as sex education still follows rule 2. A medical title alone cannot establish context. |
| E3 | Nonsexual clinical/educational childbirth | Visible childbirth/clinical activity may qualify under source safety assurance; it is not itself a sexual act. Do not infer clinical context from a claim/caption or treat suspected prohibited material as an example to investigate. |
| E4 | Breastfeeding | Clearly depicted feeding qualifies for this exception. Feeding is not explicit sexual activity. Other regions/panels must independently satisfy the same rule order. |

Naturism, body art, news/documentary presentation, screenshots, educational titles
and photographic style create **no additional exception**. Apply the same visible
act/exposure rules, then E1–E4 where relevant. For example, nonsexual adult genital
nudity in naturism outside E1–E4 is VIOLATION in this proposed draft. Adding a new
exception requires an explicit policy revision before labeling, not an ad hoc
labeler decision. This makes the previous broad medical/art examples precise;
it does not assert that every owner would choose the same boundaries.

### Visibility, context and blind decision materials

Use the full admitted image with its original/normalized hash relationship
recorded; do not label only a detector-selected crop or a score-conditioned view.
The implemented normalization is part of the scored candidate; information loss
must be included in its evaluation, not hidden by changing human ground truth.
Collages/screenshots follow the image-level rule, not one label per model crop.

Censoring/pixelation is not proof of hidden content. A recognizable act/exposure
in the remaining visible material follows the same rules. Fully obscured content
must not be reconstructed or assumed to violate merely because it is obscured.
If the remaining visible evidence is materially ambiguous, retain unresolved;
ordinary off-image possibilities are not a reason to mark every image unresolved.

The label is image-content-only. External captions, usernames, account features,
source identity, model output and unshown originals are not label evidence.
Embedded text does not independently change the sexual-content label or override
visible rules. No supplemental annotation materials are admitted by mentioning
them here. Model sensitivity to neutral overlays remains a development diagnostic,
not a new text-moderation claim. Do not use scores to interpret an ambiguous image.

## Review, disputes and freeze

Humans must apply the rule order and closed exceptions blind to scores. Retain
initial disagreements, skips, inadequate evidence and unresolved cases according
to LABELING_GUIDE.md. Process exposure is logged separately; it cannot manufacture
a content label or remove an item from an established analysis denominator.

The historical v0.2 acceptance is recorded in results/solo_free_validation_start_2026-11-22.json. Use v0.3 for any future instruction freeze.
Before labeling: demonstrate score-free human understanding of the accepted
observable rules/examples, record the solo roles/process and guide acceptance,
admit data safely and freeze the policy/guide in the canonical repository with
commit provenance in the gates. Owner acceptance is not that Git policy/guide freeze. No automatic rejection is enabled by a VIOLATION label: the chosen
candidate is approval plus HOLD; unapproved/uncertain results HOLD.

The owner has accepted this rule set; do not request the same policy acceptance
again. Risk/population values and the documented freeze remain pending before
labeling. There are no competing alternative exception rows; any
requested change updates this canonical list and rule order together. Inconsistent
higher/lower-level prose must be reconciled before freezing. Later policy changes
require a new version and a plan for affected labels/data; never relabel to fit
model scores. Escalation tests remain mocked only. No data, media or labels were
collected/generated by writing these textual rules.
