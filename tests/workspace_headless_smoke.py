"""Disposable live-browser checks for UI demo and score-free fixture practice."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import shutil
import sqlite3
import subprocess
import uuid
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

import uvicorn
from PIL import Image

from airlock.__main__ import demo_storage
from airlock.browser_demo import demo_environment, demo_socket, run_server
from airlock.config import ROOT, load_settings
from airlock.labeling import LabelStore
from airlock.labeling_app import create_labeling_app


async def run_node(mode, url, output, module, browser, extra=None):
    case_dir = output / mode
    case_dir.mkdir()
    manifest = case_dir / "input.json"
    manifest.write_text(json.dumps({"mode": mode, "url": url, **(extra or {})}), encoding="utf8")
    command = [
        "node",
        "tests/workspace_browser_check.js",
        str(manifest),
        str(module),
        str(browser),
        str(case_dir),
    ]
    result = await asyncio.to_thread(
        subprocess.run,
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf8",
        timeout=120,
    )
    (case_dir / "stdout.txt").write_text(result.stdout, encoding="utf8")
    (case_dir / "stderr.txt").write_text(result.stderr, encoding="utf8")
    if result.returncode:
        raise RuntimeError(result.stderr[-3000:])
    return json.loads(result.stdout)


async def check(output, module, browser):
    results = []
    with demo_socket(0) as listener:
        port = listener.getsockname()[1]
        with demo_environment(port) as env:
            settings = load_settings(env=env)
            # Re-encode the admitted blue fixture for decoder/UI testing, not new study data.
            fixture = (ROOT / "tests/fixtures/phase0_colors/color-blue.ppm").read_bytes()
            with Image.open(io.BytesIO(fixture)) as image:
                jpg, png = output / "fixture-blue.jpg", output / "fixture-blue.png"
                image.convert("RGB").save(jpg, format="JPEG")
                image.convert("RGB").save(png, format="PNG")

            async def ready(server, url):
                try:
                    result = await run_node(
                        "demo",
                        url,
                        output,
                        module,
                        browser,
                        {"fixture_jpg": str(jpg), "fixture_png": str(png)},
                    )
                    result["private_mock_states"] = []
                    with closing(
                        sqlite3.connect(settings.data_dir / "airlock.sqlite3")
                    ) as connection:
                        for item in result["incident_submissions"]:
                            private_state = connection.execute(
                                "SELECT state FROM submissions WHERE id=?", (item["id"],)
                            ).fetchone()[0]
                            assert private_state == (
                                "ESCALATED" if item["scenario"] == "escalate" else "HELD"
                            )
                            result["private_mock_states"].append(
                                {"scenario": item["scenario"], "state": private_state}
                            )
                    results.append(result)
                    results.append(await run_node("operator", url, output, module, browser))
                finally:
                    server.should_exit = True

            await run_server(settings, port, listener, open_browser=False, on_ready=ready)
    with demo_storage(
        prefix="airlock-label-browser-", cleanup_seconds=5, poll_seconds=0.1
    ) as directory:
        store = LabelStore(Path(directory) / "practice")
        with demo_socket(0) as listener:
            port = listener.getsockname()[1]
            server = uvicorn.Server(
                uvicorn.Config(
                    create_labeling_app(store, port),
                    host="127.0.0.1",
                    port=port,
                    access_log=False,
                    log_level="warning",
                )
            )
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Practice server stopped before readiness")
                    await asyncio.sleep(0.05)
                results.append(
                    await run_node("labeling", f"http://127.0.0.1:{port}/", output, module, browser)
                )
            finally:
                server.should_exit = True
                await task
    return results


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def check_local_classification(output, module, browser, *, exposure=False):
    with demo_socket(0) as listener:
        port = listener.getsockname()[1]
        with demo_environment(port, detector="exposure" if exposure else "local") as env:
            settings = load_settings(env=env)
            fixture = ROOT / "tests/fixtures/phase0_colors/color-blue.ppm"
            jpg, png = output / "fixture-blue.jpg", output / "fixture-blue.png"
            with Image.open(fixture) as image:
                image.save(jpg, format="JPEG")
                image.save(png, format="PNG")
            cases = []

            async def ready(server, url):
                try:
                    result = await run_node(
                        "local-exposure" if exposure else "local-classification",
                        url,
                        output,
                        module,
                        browser,
                        {"fixture_jpg": str(jpg), "fixture_png": str(png)},
                    )
                    result["config_sha256"] = settings.config_sha256
                    result["model_version"] = settings.model_version
                    result["policy_version"] = settings.policy_version
                    cases.append(result)
                finally:
                    server.should_exit = True

            await run_server(settings, port, listener, open_browser=False, on_ready=ready)
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--playwright-module", type=Path, required=True)
    parser.add_argument("--browser", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--record-date", type=date.fromisoformat)
    detectors = parser.add_mutually_exclusive_group()
    detectors.add_argument(
        "--local-classification",
        action="store_true",
        help="Use the optional pinned local detector on color fixtures",
    )
    detectors.add_argument(
        "--exposure-classification",
        action="store_true",
        help="Run local visible exposure detection on harmless color fixtures",
    )
    args = parser.parse_args()
    assert not args.report.exists()
    output = ROOT / "output" / ("workspace-headless-" + uuid.uuid4().hex)
    output.mkdir(parents=True)
    revision = (
        subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
        if shutil.which("git")
        else None
    )
    record = {
        "date": (args.record_date or datetime.now(timezone.utc).date()).isoformat(),
        "date_basis": "explicit caller record date" if args.record_date else "execution UTC date",
        "scope": "isolated real headless browser fixture UI checks, no study labeling",
        "output": str(output.relative_to(ROOT)),
        "base_commit": revision.stdout.strip()
        if revision is not None and revision.returncode == 0
        else None,
        "git_provenance_available": revision is not None and revision.returncode == 0,
        "policy_versions": ["mock-review-v1", "0.2 practice instructions"],
        "model_version": "mock-detector-v1/not_used",
        "seed": 42,
        "user_browser_used": False,
        "user_labeling_store_used": False,
        "independent_review_completed": False,
    }
    try:
        if args.local_classification or args.exposure_classification:
            record["cases"] = asyncio.run(
                check_local_classification(
                    output,
                    args.playwright_module,
                    args.browser,
                    exposure=args.exposure_classification,
                )
            )
            model_case = record["cases"][0]
            record.update(
                scope="isolated headless browser with pinned local inference on harmless color fixtures",
                model_version=model_case["model_version"],
                policy_versions=[model_case["policy_version"]],
                dataset_versions=["airlock-harmless-colors:v1"],
                seed=None,
            )
        else:
            record["cases"] = asyncio.run(check(output, args.playwright_module, args.browser))
        record["status"] = "PASSED"
    except Exception as error:
        record.update(status="FAILED", error=str(error))
    record["artifact_sha256"] = {
        str(p.relative_to(ROOT)): sha(p) for p in output.rglob("*") if p.is_file()
    }
    record["source_sha256"] = {
        name: sha(ROOT / name)
        for name in (
            "tests/workspace_browser_check.js",
            "tests/workspace_headless_smoke.py",
            "airlock/web/demo.js",
            "airlock/web/label.js",
            "airlock/local_detector.py",
            "airlock/exposure.py",
        )
    }
    record.update(
        ml_result_state="Untested", ml_wording="No suitable confirmatory evaluation was run."
    )
    with args.report.open("x", encoding="utf8", newline="\n") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")
    print(
        json.dumps(
            {"status": record["status"], "report": str(args.report), "error": record.get("error")}
        ),
        flush=True,
    )
    if record["status"] != "PASSED":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
