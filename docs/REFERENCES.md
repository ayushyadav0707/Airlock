# Airlock — References

Version 1.2 (draft), 2026-11-19. All entries were retrieved during the planning session on 2026-11-19. Prices, limits, and platform policies change often, so **re-verify any item before citing it in a pitch or paper**. Source summaries below are paraphrased. Where a source is a vendor or marketing page, treat its figures as vendor-claimed.

| ID | Source | URL | What it supports | Caveats |
|---|---|---|---|---|
| R-1 | TechCrunch, "Meta rolls out new AI tools to detect ads that secretly lead to child sexual abuse material" (7 Oct 2026). Corroborated by India.com and The Tribune reports of the same announcement. | https://techcrunch.com/?p=3175177 and https://www.india.com/technology/meta-deploys-new-ai-safeguards-against-online-child-exploitation-on-facebook-and-instagram-8533827/ | Meta reported actioning 33.2 million pieces of child sexual exploitation content on Facebook and Instagram in H1 2026, with more than 97% found before a user report. | Child exploitation category only, not adult nudity. Company-reported, not independently audited. |
| R-2 | Meta Transparency Center, "Proactive rate" (updated Feb 2023). | https://transparency.meta.com/policies/improving/proactive-rate-metric | Definition of proactive rate. States that the metric does not reflect how long detection takes, how many views occurred before detection, or violations never detected. | Metric definition, not a statement about when scanning happens. |
| R-3 | Meta Transparency Center, "Integrity Reports, H2 2026" (updated 27 Aug 2026). | https://transparency.meta.com/reports/integrity-reports-h2-2026/ | Facebook prevalence of adult nudity and sexual activity decreased from 0.10–0.11% in Q4 2025 to 0.07–0.08% in Q2 2026. Meta also states it deployed LLMs to close enforcement gaps and that its automated systems focus more on illegal and high-severity violations. | Prevalence is a share of views, not uploads. Facebook figure, not Instagram. Company-reported. |
| R-4 | Eden AI, "Content Moderation APIs in 2026: Text, Image and Video Compared". | https://www.edenai.co/post/content-moderation-apis-text-image-and-video-compared | Overview of providers (OpenAI Moderation, Hive, AWS Rekognition, Azure AI Content Safety, Google Perspective, Sightengine) with approximate prices. | Secondary comparison site. Prices are vendor-claimed and may be outdated. |
| R-5 | aireiter, "NSFW detection API vs LLM vision: I tested the traps" (updated 21 Jul 2026). | https://aireiter.com/ja/blog/nsfw-detection-api | Dedicated detectors are fast. Open-source local options (NudeNet, Falconsai/nsfw_image_detection) exist. OpenAI Moderation (omni-moderation-latest) is free and accepts images. An informal test found a cheap detector flagged a marble statue as nude while stronger LLM vision models passed it. Also lists approximate prices as of July 2026. | Informal single-author test, **not a benchmark**. Prices vendor-claimed. Same article exists in several languages. |
| R-6 | Sources on maximum Reel length (conflicting): Buffer (last reviewed Nov 2026) states 20 minutes. Lilach Bullock pages state 3 minutes in one place and 15 minutes in another. Ordinal states 20 minutes. | https://buffer.com/resources/instagram-reels-length ; https://www.lilachbullock.com/how-long-can-an-instagram-reel-actually-be/ ; https://www.lilachbullock.com/instagram-reels-time-limit/ ; https://www.tryordinal.com/blog/how-long-can-an-instagram-reel-be | Evidence that platform maximum length is long and reported inconsistently. Ordinal also reports TikTok at 10 minutes in-app and YouTube Shorts at 3 minutes. | Third-party blogs, not Instagram's own documentation. Sources conflict, so the project treats maximum length as a config value. |
| R-7 | Questera, "Short-form video specs: TikTok, Instagram Reels and YouTube Shorts" (updated 30 Jul 2026). | https://viberoll.questera.ai/learn/short-form-video-specs/ | YouTube Shorts allow up to 3 minutes. Independent analysis cited there reports 30–60 seconds performing best on average. States that most short-form videos run under a minute. | "Performs best" is not the same as "average upload length". Third-party marketing source. No source found for true average length. |
| R-8 | Meta, "Our work to fight child exploitation on our apps" (July 2026). | https://about.fb.com/news/2026/07/our-work-to-fight-child-exploitation-on-our-apps/amp/ | Meta states it publishes monthly transparency reports required under India's IT Rules 2021 and a global enforcement report. | Company statement. |
| R-9 | India TV News, "Meta rolls out new AI tools to detect child sexual exploitation content on Facebook, Instagram" (7 Oct 2026). | https://www.indiatvnews.com/technology/news/meta-rolls-out-new-ai-tools-to-detect-child-sexual-exploitation-content-on-facebook-instagram-latest-updates-2026-10-07-1056353 | Meta states its child-safety systems use PhotoDNA and other matching technologies, and that in India it will report child-safety cases to the National Cyber Crime Reporting Portal operated by I4C. | News report of a company statement. |

## Methodological references supplied by an external review

These links were supplied during planning. The initial author did not open them; the subsequent Codex review on 2026-11-19 opened all three and checked the narrow purposes listed below. This does not verify the other references, provider terms, or the full statistical design.

| ID | Source | URL | Cited for |
|---|---|---|---|
| R-10 | scikit-learn, "Common pitfalls and recommended practices" | https://scikit-learn.org/stable/common_pitfalls | Keeping test data out of model-selection decisions (data leakage). |
| R-11 | statsmodels, `mcnemar` documentation | https://www.statsmodels.org/stable/generated/statsmodels.stats.contingency_tables.mcnemar.html | Scope of McNemar's test for paired binary outcomes. |
| R-12 | NIST AI Risk Management Framework Playbook, "Measure" | https://airc.nist.gov/airmf-resources/playbook/measure/ | General guidance on regular evaluation, monitoring, and testing of AI systems. |

## Phase 0 primary-source checks (2026-11-20)

These narrow checks support the Phase 0 sourcing/review registers. They are not
dataset admission, provider authorization, or dependency compatibility approval.

| ID | Source | Supports | Remaining caveat |
|---|---|---|---|
| R-13 | [Met image and data resources](https://www.metmuseum.org/policies/image-resources) | Open Access public-domain image policy and separate metadata access. | Confirm each selected object's designation and linked terms; no collection-wide safety assurance. |
| R-14 | [NudeNet official v3 license](https://raw.githubusercontent.com/notAI-tech/NudeNet/v3/LICENSE) | Branch license is GNU AGPL version 3. | Mutable branch; pin package/commit and inspect weight/transitive terms before adoption. |
| R-15 | [OpenAI Moderation guide](https://developers.openai.com/api/docs/guides/moderation) | Official moderation interface documentation. | Does not by itself authorize any particular sensitive input. |
| R-16 | [OpenAI API data controls](https://developers.openai.com/api/docs/guides/your-data) | Endpoint-specific training/retention table, including moderations. | Check input exceptions and organization configuration before use. |
| R-17 | [OpenAI usage policies](https://openai.com/policies/usage-policies/) | Current usage-policy page consulted during preliminary provider review. | Service terms and exact input permission review still outstanding. |
| R-18 | [Python license](https://docs.python.org/3/license.html), [FastAPI license](https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE), [PostgreSQL license](https://www.postgresql.org/about/licence/) | Official license-family checks for planned dependencies and the existing Python tooling runtime. | Exact release/transitive notices and distribution arrangements need review. |
| R-19 | [Redis licenses](https://redis.io/legal/licenses/), [MinIO license](https://raw.githubusercontent.com/minio/minio/master/LICENSE), [ffmpeg license notes](https://ffmpeg.org/legal.html) | Version-sensitive Redis terms, MinIO AGPL branch license, and ffmpeg build-dependent terms. | Pin exact versions/builds and chosen license options before integration. |
| R-20 | [scikit-learn license](https://raw.githubusercontent.com/scikit-learn/scikit-learn/main/COPYING), [Tesseract license](https://raw.githubusercontent.com/tesseract-ocr/tesseract/main/LICENSE) | Official source license families for candidate stacker/OCR components. | Mutable branches; trained-data/transitive checks outstanding. |
| R-21 | [OpenAI Services Agreement](https://openai.com/policies/services-agreement/), [Service Terms](https://openai.com/policies/service-terms/) | Additional developer/API terms consulted on 2026-11-20. | No account inspection or blanket sensitive-input authorization inferred. |

## Phase 0 review follow-up tooling sources

Checked 2026-11-20:
[Ruff configuration](https://docs.astral.sh/ruff/configuration/),
[Ruff 0.14.6](https://pypi.org/project/ruff/0.14.6/),
[Ruff license](https://raw.githubusercontent.com/astral-sh/ruff/main/LICENSE),
[PyYAML 6.0.3](https://pypi.org/project/PyYAML/6.0.3/), and
[PyYAML release license](https://raw.githubusercontent.com/yaml/pyyaml/6.0.3/LICENSE).
Installed wheel metadata and notice hashes are recorded in the fresh follow-up
verification record. These checks authorize local tooling only, not detector
weights or provider calls.

## Phase 1 local runtime sources

Sources checked 2026-11-20 are recorded with exact release
and artifact identities in `results/phase1_dependency_review.json`. They include
[FastAPI file handling](https://fastapi.tiangolo.com/tutorial/request-files/),
[HTTPX documentation](https://www.python-httpx.org/),
[SQLite copyright](https://sqlite.org/copyright.html), and official PyPI release
metadata for every package in `requirements.txt`. These support local runtime
choices only, not model accuracy or provider permission. Installed notices were
inspected separately; distribution obligations remain a later review.

## Items not sourced (do not present as facts)

- That fake or throwaway accounts are a major source of explicit uploads (project owner's observation).
- That account signals predict violations (untested without real account histories).
- That smaller apps typically lack moderation infrastructure.
- Any average or typical length of explicit videos.
- Per-frame detector latency (a planning figure of about 0.1 s only).
- When, relative to publication, any specific platform performs its scans.

## Items to verify before use

- Licenses of NudeNet, Falconsai/nsfw_image_detection, OCR libraries, and any dataset.
- Terms of any hosted moderation or LLM vision provider.
- Current vendor prices and rate limits.
- Current maximum video length of any platform being referenced.

## Phase 2 preview and client design sources checked 2026-11-21

- [Pillow 13.0.0 metadata](https://pypi.org/project/pillow/13.0.0/): release identity,
  Python >=3.11 and license expression. Design selection only, not installed.
- [Tagged Pillow license](https://raw.githubusercontent.com/python-pillow/Pillow/13.0.0/LICENSE):
  MIT-CMU terms and notice requirements; binary/bundled-notice review still due
  before the selected artifact is installed or distributed.
- [Image API](https://pillow.readthedocs.io/en/stable/reference/Image.html) and
  [GaussianBlur API](https://pillow.readthedocs.io/en/stable/reference/ImageFilter.html#PIL.ImageFilter.GaussianBlur):
  allowed-format opening, rendition operations and blur interface. No claim of
  validated concealment, general-media safety or current project compatibility.
- [W3C browser randomness API](https://www.w3.org/TR/webcrypto/#Crypto-method-getRandomValues):
  selected client capability generation API; actual browser integration untested.

Chosen local-demo numbers and their rationale are recorded as initial design
defaults in results/phase2_design_selections.md, not performance measurements.

## Study-design proposal sources rechecked 2026-11-24

- [NIST exact binomial interval discussion](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm):
  supports the proposal's independent-binomial scale illustrations only. It does
  not establish clustered rare-event coverage, power or a project sample size.
- [The Met image/data policy](https://www.metmuseum.org/policies/image-resources):
  official item-specific Open Access route, subject to its stated scope/terms;
  not blanket image safety, provenance, consent or dataset admission.
- [The Met official API documentation](https://metmuseum.github.io/): current
  metadata access documentation includes paginated v1.1 search. This is a text
  documentation check, not a successful new API retrieval or image acquisition.

Web text views were inspected; raw response-byte hashes were not captured.
New recommendations and conditional arithmetic are recorded in
`results/study_design_proposal_numbers_2026-11-24.json`, with standalone stdlib
reproduction code alongside it. These are proposed defaults, not owner-accepted
limits, measured detector performance or approval of any source/item.

## Bounded positive-source feasibility check — 2026-11-24

- [NPDI author request repository](https://github.com/sandraavila/pornographydatabase):
  agreement-based research access with restrictions/disclaimers; no blanket media
  permission or adult-only assurance inferred from repository licensing.
- [RECOD lab Code & Data](https://recodpub.wordpress.com/code-data/): request-based
  scientific-community access; this solo project's eligibility and required
  rights/safety assurances remain unestablished.

Only public text was inspected, without media or provider contact. Scope and
limits are in `results/positive_source_feasibility_2026-11-24.md`. No dataset is
admitted by this research, and universal absence of a free source is not claimed.
