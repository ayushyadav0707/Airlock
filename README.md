# Airlock

**A moderation checkpoint between upload and publication.**

Airlock is a local research prototype for moderating images and short videos in social apps. It keeps uploads private while they are checked, gives uncertain cases to a reviewer, and records the evidence and reasons behind each decision.

Visual moderation is hard because an image can contain exposed skin, a bathing suit, a sculpture, or an ordinary infant-care scene. A detector can flag a region while still missing the context. Airlock makes the finding, the uncertainty, and the final decision visible so developers can measure where automation helps and where a human still needs to decide.

[Quick start](#quick-start) · [How it works](#how-it-works) · [Model and evaluation](#model-and-evaluation) · [Repository guide](#repository-guide)

## What you can run

| Mode | What you can try | What it uses |
| --- | --- | --- |
| **Workflow demo** | Follow an upload through approval, rejection, review, or a simulated failure. Explore the author, reviewer, and operator views. | Bundled harmless fixtures, simulated scores, and temporary local storage. No model downloads are needed. |
| **Private image pilot** | Upload a JPEG or PNG, inspect a local exposure finding, and record a review decision. Submissions and decisions persist across restarts. | A pinned CPU-based NudeNet detector, a SQLite store, and separate author, reviewer, and operator access. Approved images stay private. |
| **Scene preview** | Check a JPEG or PNG for an experimental scene estimate, such as holding a baby, bottle-feeding, or sculpture. The UI can show a separate exposure review flag. | A local SigLIP-based classifier and exposure check. Uploaded photos are processed in memory. This mode issues no moderation verdicts. |

## Quick start

From the root of a fresh checkout, use **Python 3.12** to launch the fixture demo. It needs no model weights, API keys, or external services at runtime.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m airlock ui-demo
```

**Linux or macOS shell**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m airlock ui-demo
```

1. Open the local address printed in the terminal. Keep that terminal running.
2. Submit the **bundled fixture** with **Hold for reviewer**.
3. Open the reviewer view and choose **Start demo review**. Claim the submission, deliberately reveal the blurred image, and record a decision.
4. Return to the author view to see the result. Use **Ctrl+C** to stop the demo and clear its temporary data.

For the same workflow in your terminal, run `python -m airlock demo` with the virtual environment's Python. It prints a JSON walkthrough of the bundled scenarios. [Full demo guide](docs/FRAMEWORK_RUNBOOK.md)

### Run the image pilot or scene preview

- **Private image pilot.** Use the documented Windows setup to install the optional exposure runtime, create local credentials, and launch the service and worker. The default policy sends successful scans to human review. An opt-in three-way exposure policy is also available for local experiments. [Pilot setup and operation](deploy/IMAGE_PILOT.md)
- **Scene preview.** With the compatible local exposure and scene model artifacts installed, run `python -m scripts.scene_preview_site` with the virtual environment's Python. Open `http://127.0.0.1:8003/`, choose a JPEG or PNG up to 8 MiB, and select **Check image**. If the port is busy, pass `--port 8004` and use that address. The preview requires local model files, verification reports, and the private reserve manifest. Use the workflow demo to try Airlock from a fresh checkout. [Preview setup](deploy/IMAGE_PILOT.md#try-the-development-scene-classifier) · [Model runbook](docs/OFFLINE_ML_RUNBOOK.md)

## How it works

The default private image pilot follows this path. The separate fixture demo also exercises the publication gate with bundled test media.

![Private image pilot workflow. Airlock validates an uploaded image, stores it privately, and runs a local exposure scan. Completed scans go to an assigned reviewer for approval or rejection. Failed or timed-out scans stay on hold. Approved pilot images remain private.](docs/assets/airlock-workflow.svg)

- **API and worker.** The FastAPI gateway handles uploads, access, and status. A separate worker claims persisted jobs, runs the checks, and saves results. Job leases and idempotent requests keep repeated uploads and late worker responses from creating conflicting decisions.
- **Review and audit.** Assigned reviewers start with a blurred preview and explicitly reveal the image when needed. The store keeps scan findings, reason codes, review decisions, and policy and model versions. Reviewers can record an optional scene label alongside a verdict.
- **Beyond the image pilot.** The fixture framework demonstrates guarded publication, appeals, short-video frame sampling, policy replay, and simulated post-publication rescans. These paths are exercised with bundled fixtures and simulated outputs. [Architecture](docs/ARCHITECTURE.md) · [Content policy](docs/CONTENT_POLICY.md)

In the broader design, a calibrated score combines detector findings to propose **APPROVE**, **REJECT**, or **HOLD**. The publication gate requires a recorded approval. Account signals can request additional review. The content rejection score uses media-derived evidence.

## Model and evaluation

The **exposure detector** flags regions for review. The **scene classifier** estimates what the image depicts using whole-image and crop embeddings. A scene estimate and an exposure flag can appear together. Low-confidence or conflicting results can go to review. Reviewer scene labels can feed a separate, offline supervised retraining run.

The research question is whether combining signals can reduce wrongful flags while preserving detection of policy violations and keeping the review queue manageable. The evaluation harness supports detector baselines, held-out sources, grouped splits for related images, and paired metrics for recall, false positives, and review workload. [Evaluation design](docs/EVALUATION_PLAN.md) · [Data sourcing register](results/datasets.md)

## Repository guide

| Path | What lives there |
| --- | --- |
| [`airlock/`](airlock/) | API, worker, SQLite workflows, detectors, and browser interfaces |
| [`configs/`](configs/) | Versioned policy, detector, media, model, and evaluation settings |
| [`scripts/`](scripts/) | Local launchers, maintenance tools, training, and evaluation commands |
| [`tests/`](tests/) | Unit and integration checks, local smoke tests, and harmless fixtures |
| [`results/`](results/) | Selected framework evidence and the dataset sourcing policy |
| [`docs/`](docs/) · [`deploy/`](deploy/) | Project requirements, design, status, and operational runbooks |

### Run the checks

With the virtual environment active, install the development dependencies and run the same checker used by CI. Node.js is required for the DOM checks enabled by `--node`.

```bash
python -m pip install -r requirements-dev.txt
python -m scripts.check_project --node --integration --output output/local-checks
```

The checker runs lint, formatting, Python tests, and the selected integration checks. Choose a fresh output directory for each run. [CI workflow](.github/workflows/check.yml)

## Project status and distribution

Airlock has a working local framework and a persistent, review-first image pilot. Validated automatic image and video moderation and production deployment are still open. A target deployment needs its own identity, HTTPS, storage, retention, and recovery verification. [Project status](docs/PROJECT_STATUS.md) · [Safety and compliance](docs/SAFETY_AND_COMPLIANCE.md)

The project license is pending. Model and dataset terms are separate. Runtime weights, private stores, and raw local uploads are kept outside the tracked checkout. [Distribution status](docs/PROJECT_STATUS.md#original-scope) · [Data sourcing register](results/datasets.md)
