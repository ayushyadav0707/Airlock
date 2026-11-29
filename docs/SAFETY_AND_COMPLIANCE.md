# Airlock — Safety, Data, and Compliance Rules

Version 1.2 (draft), 2026-11-19. These rules are binding for everyone working on the project, including AI coding agents. They are not legal advice. If a rule here conflicts with convenience, the rule wins.

---

## 1. Hard rules (never break)

1. **No sexual content involving minors, ever.** It must never be collected, generated, stored, transmitted, labeled, or used for testing, including as a "test" or "synthetic" example. If any such content is encountered by accident, stop work, do not copy, forward, or keep viewing it, and report it through the appropriate legal channel for your jurisdiction. Handling and preservation rules vary, so seek qualified legal guidance rather than improvising.
2. **No scraping or generation of explicit material** to build a dataset.
3. **No raw explicit media in the repository**, in commit history, in issues, or in logs. The repo stores only IDs, hashes, labels, and scores.
4. **No fabricated metrics.** Every reported number comes from a file in `results/` or from `REFERENCES.md`.
5. **No claims about what a specific platform does or does not do** beyond what its own public documents say.
6. **No hosted-API calls with sensitive test media** unless the provider's terms have been checked and recorded.
7. **Escalation is tested only with mocked detector outputs**, never with real or synthetic content.

---

## 2. Data sourcing protocol

Before any dataset is used:

1. Record its name, source, license, access conditions, and intended use in `results/datasets.md`.
2. Confirm that its license permits research and evaluation use of this kind.
3. Confirm that the dataset does not contain minors in sexual contexts. If this cannot be confirmed, do not use it.
4. Confirm that access was obtained through the dataset owner's official process (for example, a request form), not through a mirror or scrape.
5. Store explicit media only in an access-controlled location outside the repository, with the minimum retention needed.
6. Keep a hash manifest so results can be reproduced without redistributing media.

**Easy, safe data:** edge-case negatives such as statues, paintings, medical diagrams, swimwear, fitness, and anime that are openly licensed. **Hard data:** labeled positives. If safe positives are insufficient, say so in the results (see `EVALUATION_PLAN.md` Section 3.5).

**Marker clips for sampling tests** use harmless visuals only.

---

## 3. Severe-category escalation (stub)

- A severe-category flag from a detector moves the submission to `ESCALATED`.
- Escalated items are hidden from the normal reviewer queue and restricted to an authorized role.
- The event is logged with identifiers only.
- **This project does not implement legal reporting or hash-matching of known abuse material.** Real platforms use specialized hash-matching technologies and legal reporting channels. For example, Meta states that its child-safety systems use PhotoDNA and other image- and video-matching technologies, and that in India it reports child-safety cases to the National Cyber Crime Reporting Portal operated by I4C. [R-9]
- Any real deployment must be operated by a party that handles legal reporting duties.

---

## 4. Privacy

- Retain uploads only as long as needed. Retention periods are configurable (`ARCHITECTURE.md` Section 7).
- Never write raw media or full-resolution frames to application logs.
- Restrict quarantined media to the author, the processing system, and authorized reviewers for assigned review tasks. Escalated items remain excluded from the normal queue.
- Hosted detectors and hosted LLM vision services receive media only when explicitly enabled in config. For any real user media, evaluate data-protection obligations and provider data-handling terms first. For development, use only safe test media with hosted services.
- The demo app uses synthetic accounts and safe media. Synthetic account metadata may test routing code only. It cannot establish that account signals predict violations.

---

## 5. Third-party provider checks (before use)

For every hosted provider (moderation API, LLM vision):

- Confirm the terms permit moderation of user-generated content.
- Confirm the terms permit submitting the kinds of images being checked, including sexual or nude content, and what happens when such content is sent. Providers may refuse, filter, or restrict such requests.
- Record data retention and training-use terms.
- Record the date checked. Terms change.

Keep a local detector available for an explicitly configured local-only mode. Failure of an enabled required hosted detector still causes HOLD; do not silently approve using an incomplete detector set.

---

## 6. Reviewer and labeler wellbeing

- Previews and decision-inspector frames are blurred by default, with an explicit action to reveal.
- Labelers work in short sessions, can skip any item, and are never required to describe explicit content in writing.
- Blind labeling means labelers do not see model scores. It does not mean they must view more content than needed.
- Show reduced resolution where possible.
- Provide queue limits and the ability to skip an item.
- Do not require reviewers to write descriptions of content.

---

## 7. Fairness and bias

- Detectors can behave differently across skin tones, body types, clothing styles, and cultural contexts. This is a **risk to measure**, not a solved problem.
- The skin-tone slice (P2) requires a documented annotation protocol and stated limits.
- When a slice is too small to support a claim, label it exploratory.
- Policy settings are versioned and visible to operators, so that moderation behavior is not hidden.

---

## 8. Regulatory context (informational)

- India's IT Rules 2021 require large platforms to publish monthly transparency reports, which Meta states it does. [R-8] Airlock is a component and not a platform, but its stats page is inspired by this practice.
- Laws and platform duties differ by country and change over time. Any real deployment needs qualified legal review.

---

## 9. Misuse and limits

- Automated moderation can wrongly block lawful expression. Airlock therefore prefers HOLD over REJECT for unclear cases and provides appeals.
- Moderation systems can be repurposed to censor lawful content. Policy files, thresholds, and decisions are logged so changes are visible.
- The system is a decision aid with human review, not an authority.

---

## 10. Checklist before any release or demo

- [ ] No explicit media in repo or history.
- [ ] `results/datasets.md` complete with licenses.
- [ ] Provider terms checked and dated.
- [ ] Dependency licenses checked.
- [ ] Escalation tested with mock only.
- [ ] Gate 0 completed and the gate file frozen and tagged before any confirmatory run.
- [ ] Labeling was blind to model scores, and disputed items were retained.
- [ ] Every pitch number traces to `results/`.
- [ ] Limits section included in README and pitch.
