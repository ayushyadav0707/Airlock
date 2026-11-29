# Run the completed local framework

This guide covers the authorized Level 3 local framework, completed against the
dated check record (private record) and
[completion report](../results/framework_completion_2026-11-24.md). It does not
authorize real automatic moderation or public deployment.

## Start the browser demo

In PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m airlock ui-demo
```

Keep that terminal running. Use the printed local address; the launcher chooses
a free port if the default is busy. Start with the bundled harmless image and
the simulated scenarios. The author, reviewer and operator demo roles are
available locally without copying credentials. Ctrl+C stops and removes this
temporary demo's data. Normal configured stores and the separate saved labeling
practice workspace are not this temporary store.

## Exercise the workflow

1. Submit the bundled image with **Hold for reviewer**. Check its status, open
   the reviewer and choose **Start demo review**. Claim the task, reveal the
   blurred preview deliberately, then approve or reject it. Publication follows
   a committed approval only. See [reviewer details](PHASE2_RUNBOOK.md).
2. A rejected item can request one appeal through the author demo. The rejection
   stays in history; an eligible reviewer resolves the distinct appeal task.
   See [appeals](LOCAL_APPEALS_RUNBOOK.md).
3. Open **Open operator tools** and click **Start demo operator**. Inspect the
   counts and their denominators, move the sampling marker, and run the isolated
   error/timeout/restart/duplicate exercises. The restart panel simulates lease
   expiry; it does not claim an actual process crash. See [operator tools](OPERATOR_RUNBOOK.md).
4. Load the fixture replay packet and compare a proposed mock policy. Original
   reproduction and hypothetical changes are shown; the active policy and posts
   remain unchanged. See [policy replay](POLICY_REPLAY_RUNBOOK.md).
5. Submit the **bundled fixture** in mock approve mode. Copy its submission ID
   into the operator rescan panel and load its history. Record simulated views,
   retain it with mock approve, then remove it with a flagged mock rescan. The
   view total counts explicit demo events, not actual people or media requests.
   The original publication approval remains in history. Personal images and
   real detector mode cannot use these mock rescan controls.
   See [post-publication checks](LOCAL_LAYER2_RUNBOOK.md).

Mock decisions are selected simulations. Your benign JPG/PNG can exercise upload
and human review locally; they are not admitted evaluation data. The opt-in
`ui-demo --detector local` shows real uncalibrated scores, but **every automatic
result stays HOLD**, both real thresholds remain null and automatic real
rejection stays disabled. Human review is a separate workflow action. No new
model download or inference is needed to test the framework.

For a noninteractive six-scenario local API/worker demonstration:

```powershell
& .\.venv\Scripts\python.exe -m airlock demo
```

## Saved evidence and existing stores

[Saved-report reproduction](FRAMEWORK_REPORT_RUNBOOK.md) regenerates selected
saved summaries without rerunning experiments. The final input manifest is
`results/framework_report_manifest_2026-11-24.json`; use a fresh output folder:

```powershell
& .\.venv\Scripts\python.exe -m scripts.framework_report results\framework_report_manifest_2026-11-24.json --output output\my-framework-report
```

Current moderation stores use **schema 5**. A fresh temporary demo handles this
automatically. A saved schema-1/2/3/4 moderation store needs an explicit stopped-
service backup/migration using the maintenance runbook before normal startup.
Do not point moderation migration at the separate labeling practice database.
No saved owner store was migrated during development. See
[schema and maintenance](LOCAL_LAYER2_RUNBOOK.md#schema-5-and-maintenance).

The framework was verified on the recorded Windows/Python/headless Chromium
environment. Independent review remains partial; the local self-review is not
independent certification. OS-owner custody, local clocks and configured actors
are trusted. This is not a production service, real-traffic analytics, a latency
or cost benchmark, a full confirmatory validator, or a finished ML study.
The project license remains TBD before distribution.

All ML gates are **Untested**: **No suitable confirmatory evaluation was run.**
**No ML benefit claim. Pipeline and measurement framework only.**
