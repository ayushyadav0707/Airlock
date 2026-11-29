"""Isolated real-browser reviewer acceptance. Never uses a user profile or window."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import time
import uuid
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import yaml

from airlock.__main__ import demo_storage, services, wait_for_api
from airlock.config import ROOT, load_settings


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def session(mode: str, module: Path, browser: Path, output: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIRLOCK_")}
    # Public synthetic credentials only, never user accounts or saved browser credentials.
    env.update(
        AIRLOCK_AUTHOR_TOKEN="a" * 32,
        AIRLOCK_OPERATOR_TOKEN="c" * 32,
        AIRLOCK_REVIEWER_ONE_TOKEN="r" * 32,
    )
    initial = load_settings(env=env)
    with demo_storage(
        prefix="airlock-headless-qa-",
        cleanup_seconds=initial.shutdown_seconds,
        poll_seconds=initial.poll_seconds,
    ) as directory:
        base = Path(directory)
        for kind in ("review", "video"):
            data = yaml.safe_load((ROOT / f"configs/{kind}.yaml").read_bytes())
            data["enabled"] = kind == "review" or mode == "full"
            if kind == "review" and mode == "expiry":
                data["limits"]["claim_seconds"] = 5
            path = base / (kind + ".yaml")
            path.write_text(yaml.safe_dump(data), encoding="utf8")
            env["AIRLOCK_" + kind.upper() + "_CONFIG"] = str(path)
        env["AIRLOCK_DATA_DIR"] = str(base / "data")
        settings = load_settings(env=env)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with services(port, env) as processes:
            url = f"http://127.0.0.1:{port}"
            with httpx.Client(
                base_url=url, timeout=settings.http_seconds, trust_env=False
            ) as client:
                wait_for_api(client, processes, settings)
                author = {"Authorization": "Bearer " + "a" * 32}
                reviewer = {"Authorization": "Bearer " + "r" * 32}
                media = [
                    (
                        "image",
                        next(
                            v
                            for k, v in settings.approved_fixtures.items()
                            if k not in settings.video.fixtures
                        ),
                    )
                ]
                if mode == "full":
                    media += [
                        (
                            "extended_video" if entry["duration"] > 60 else "short_video",
                            settings.approved_fixtures[key],
                        )
                        for key, entry in settings.video.fixtures.items()
                    ]
                cases = []
                for name, content in media:
                    endpoint = "/v1/submissions" if name == "image" else "/v1/video/submissions"
                    response = client.post(
                        endpoint,
                        headers={**author, "Idempotency-Key": name},
                        files={
                            "file": ("fixture.ppm" if name == "image" else "fixture.mkv", content)
                        },
                        data={"scenario": "hold"},
                    )
                    response.raise_for_status()
                    identifier = response.json()["id"]
                    deadline = time.monotonic() + settings.startup_seconds + 30
                    while time.monotonic() < deadline:
                        status = client.get("/v1/submissions/" + identifier, headers=author)
                        status.raise_for_status()
                        if status.json()["state"] == "HELD":
                            break
                        time.sleep(settings.poll_seconds)
                    else:
                        raise RuntimeError("Held fixture deadline")
                    client.get("/v1/review/queue", headers=reviewer).raise_for_status()
                    with closing(
                        sqlite3.connect(settings.data_dir / "airlock.sqlite3")
                    ) as connection:
                        task_id = connection.execute(
                            "SELECT id FROM review_tasks WHERE submission_id=?", (identifier,)
                        ).fetchone()[0]
                    cases.append({"name": name, "submission_id": identifier, "task_id": task_id})
                case_dir = output / mode
                case_dir.mkdir()
                manifest = case_dir / "input.json"
                manifest.write_text(
                    json.dumps({"url": url + "/review", "mode": mode, "cases": cases}),
                    encoding="utf8",
                )
                command = [
                    "node",
                    "tests/phase2_browser_check.js",
                    str(manifest),
                    str(module),
                    str(browser),
                    str(case_dir),
                ]
                result = subprocess.run(
                    command, cwd=ROOT, capture_output=True, text=True, encoding="utf8", timeout=150
                )
                (case_dir / "stdout.txt").write_text(result.stdout, encoding="utf8")
                (case_dir / "stderr.txt").write_text(result.stderr, encoding="utf8")
                if result.returncode:
                    raise RuntimeError(f"Headless {mode} failed: {result.stderr[-3000:]}")
                browser_result = json.loads(result.stdout)
                browser_result["runtime_config_sha256"] = settings.config_sha256
                browser_result["review_claim_seconds"] = settings.review.limits["claim_seconds"]
                browser_result["final_states"] = []
                for case in cases:
                    response = client.get(
                        "/v1/submissions/" + case["submission_id"], headers=author
                    )
                    response.raise_for_status()
                    browser_result["final_states"].append(
                        {
                            "case": case["name"],
                            "state": response.json()["state"],
                            "public_status": client.get(
                                "/v1/published/" + case["submission_id"] + "/media"
                            ).status_code,
                        }
                    )
        browser_result["owned_services_stopped"] = all(p.poll() is not None for p in processes)
    browser_result["temporary_store_removed"] = not base.exists()
    return browser_result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--playwright-module", type=Path, required=True)
    parser.add_argument("--browser", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--record-date", type=date.fromisoformat)
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Existing report is never overwritten")
    output = ROOT / "output" / ("phase2-headless-" + uuid.uuid4().hex)
    output.mkdir(parents=True)
    protected = {
        p: sha(ROOT / p)
        for p in (
            "docs/CONTENT_POLICY.md",
            "configs/evidence_gates.yaml",
            "configs/local_detector.yaml",
        )
    }
    revision = (
        subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
        if shutil.which("git")
        else None
    )
    record = {
        "date": (args.record_date or datetime.now(timezone.utc).date()).isoformat(),
        "date_basis": "explicit caller record date" if args.record_date else "execution UTC date",
        "timezone": "Asia/Calcutta",
        "scope": "isolated headless Chromium fixture browser acceptance; no user browser/profile",
        "base_commit": revision.stdout.strip()
        if revision is not None and revision.returncode == 0
        else None,
        "git_provenance_available": revision is not None and revision.returncode == 0,
        "working_tree": "local uncommitted source",
        "output_directory": str(output.relative_to(ROOT)),
        "policy_version": "mock-review-v1",
        "model_version": "mock-detector-v1",
        "seed": 42,
        "dataset_versions": ["airlock-harmless-colors:v1", "phase2_color_video:v1"],
        "browser_executable_sha256": sha(args.browser),
        "playwright_package": str(args.playwright_module),
        "playwright_version": json.loads(
            (args.playwright_module / "package.json").read_text(encoding="utf8")
        )["version"],
        "protected_sha256": protected,
        "cases": [],
        "native_user_browser_used": False,
        "independent_review_completed": False,
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }
    try:
        for mode in ("full", "expiry"):
            print("Running isolated browser case: " + mode, flush=True)
            record["cases"].append(session(mode, args.playwright_module, args.browser, output))
        assert protected == {p: sha(ROOT / p) for p in protected}
        record["status"] = "PASSED"
    except Exception as error:
        record.update(status="FAILED", error=str(error))
    record["artifact_sha256"] = {
        str(p.relative_to(ROOT)): sha(p) for p in output.rglob("*") if p.is_file()
    }
    record["source_sha256"] = {
        p: sha(ROOT / p)
        for p in (
            "tests/phase2_headless_smoke.py",
            "tests/phase2_browser_check.js",
            "airlock/web/review.html",
            "airlock/web/review.js",
            "airlock/web/review.css",
        )
    }
    with args.report.open("x", encoding="utf8", newline="\n") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")
    print(
        json.dumps(
            {
                "status": record["status"],
                "report": str(args.report),
                "output": str(output),
                "error": record.get("error"),
            }
        ),
        flush=True,
    )
    if record["status"] != "PASSED":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
