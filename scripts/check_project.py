"""Run local framework checks without data/model downloads or serving changes."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET = re.compile(r"TOKEN|SECRET|PASSWORD|CREDENTIAL|API_KEY|PRIVATE_KEY", re.I)
DOM_CHECKS = ("review", "demo", "label", "operator")
SOURCE_DIRECTORIES = (
    "airlock",
    "scripts",
    "tests",
    "configs",
    "docs",
    "deploy",
    ".github/workflows",
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def isolated_environment(environment: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Do not pass personal Airlock settings or credentials into fixture checks."""
    private = sorted(
        {value for key, value in environment.items() if SECRET.search(key) and len(value) >= 4},
        key=len,
        reverse=True,
    )
    clean = {
        key: value
        for key, value in environment.items()
        if not key.upper().startswith("AIRLOCK_") and not SECRET.search(key)
    }
    clean.update(PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8", PIP_DISABLE_PIP_VERSION_CHECK="1")
    return clean, private


def redact(value: str, secrets: list[str]) -> str:
    for secret in secrets:
        value = value.replace(secret, "[REDACTED]")
    return re.sub(r"(?i)Bearer\s+[A-Za-z0-9._~+/-]+=*", "Bearer [REDACTED]", value)


def inventory(root: Path) -> dict[str, str]:
    files = []
    for directory in SOURCE_DIRECTORIES:
        base = root / directory
        if base.exists():
            files.extend(
                path
                for path in base.rglob("*")
                if path.is_file() and "__pycache__" not in path.parts
            )
    files.extend(root.glob("requirements*.txt"))
    files.extend(
        path
        for path in (root / "pyproject.toml", root / "README.md", root / "AGENTS.md")
        if path.is_file()
    )
    result = {}
    for path in sorted(set(files)):
        if path.is_symlink() or path.resolve() != path.absolute():
            raise ValueError("Source inventory must not contain linked paths")
        result[path.relative_to(root).as_posix()] = sha(path.read_bytes())
    return result


def prepare_output(path: Path) -> Path:
    """Refuse linked paths and existing entries; never overwrite an earlier run."""
    absolute = path.absolute()
    if absolute.resolve() != absolute:
        raise ValueError("Output path must be canonical and contain no links")
    if any(absolute.is_relative_to(ROOT / directory) for directory in SOURCE_DIRECTORIES):
        raise ValueError("Output directory must be outside the source inventory")
    for item in (absolute, *absolute.parents):
        if item.exists() and (item.is_symlink() or getattr(item, "is_junction", lambda: False)()):
            raise ValueError("Output path must not contain links or junctions")
    absolute.mkdir(parents=True, exist_ok=True)
    if any(absolute.iterdir()):
        raise ValueError("Output directory must be empty")
    return absolute


def commands(python: str, node: str | None) -> list[tuple[str, list[str]]]:
    checks = [
        ("lint", [python, "-m", "ruff", "check", "."]),
        ("format", [python, "-m", "ruff", "format", "--check", "."]),
        ("dependencies", [python, "-m", "pip", "check"]),
        ("unit", [python, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ]
    if node:
        checks.extend((name + "_dom", [node, f"tests/{name}_ui_check.js"]) for name in DOM_CHECKS)
    return checks


def run_check(
    name: str,
    command: list[str],
    output: Path,
    environment: dict[str, str],
    secrets: list[str],
    timeout: float,
) -> dict:
    start = time.monotonic()
    status = "PASSED"
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
        raw = completed.stdout
        code = completed.returncode
        if code:
            status = "FAILED"
    except subprocess.TimeoutExpired as error:
        raw = (error.stdout or b"") + b"\nCheck exceeded its configured timeout.\n"
        code, status = None, "TIMED_OUT"
    except OSError as error:
        raw = f"Check could not start: {type(error).__name__}\n".encode()
        code, status = None, "FAILED_TO_START"
    log = redact(raw.decode("utf-8", errors="replace"), secrets).encode("utf-8")
    filename = name + ".txt"
    (output / filename).write_bytes(log)
    result = {
        "name": name,
        "command": command,
        "status": status,
        "exit_code": code,
        "seconds": round(time.monotonic() - start, 6),
        "log": filename,
        "log_sha256": sha(log),
    }
    if name == "unit":
        text = log.decode("utf-8")
        count = re.search(r"Ran (\d+) tests? in", text)
        skipped = re.search(r"skipped=(\d+)", text)
        result["observed_run_count"] = int(count[1]) if count else None
        result["observed_skip_count"] = int(skipped[1]) if skipped else 0
        result["skip_details"] = [line for line in text.splitlines() if " ... skipped " in line]
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New or empty report directory")
    parser.add_argument("--node", action="store_true", help="Require and run Node DOM harnesses")
    parser.add_argument(
        "--integration",
        action="store_true",
        help="Run disposable loopback API/worker/recovery drills",
    )
    parser.add_argument("--timeout-seconds", type=float, default=600, help="Per-command deadline")
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout_seconds) or args.timeout_seconds <= 0:
        parser.error("timeout must be finite and positive")
    node = shutil.which("node") if args.node else None
    if args.node and not node:
        parser.error("--node requires Node.js on PATH")
    output = prepare_output(args.output)
    environment, secrets = isolated_environment(dict(os.environ))
    before = inventory(ROOT)
    git = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        timeout=10,
        check=False,
    )
    commit = git.stdout.decode("ascii", errors="replace").strip() if git.returncode == 0 else None
    working_tree = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        timeout=10,
        check=False,
    )
    checks = []
    selected = commands(sys.executable, node)
    if args.integration:
        selected.extend(
            [
                ("api_worker_demo", [sys.executable, "-m", "airlock", "demo"]),
                ("http_bounds", [sys.executable, "-m", "tests.http_smoke"]),
                ("review_http", [sys.executable, "-m", "tests.review_smoke"]),
                ("worker_restart", [sys.executable, "-m", "tests.service_smoke"]),
                (
                    "framework_http",
                    [
                        sys.executable,
                        "-c",
                        # Keep the importable check's JSON in the hashed log.
                        # Its standalone writer only accepts direct results files.
                        "import asyncio, json; from tests.framework_smoke import check; "
                        "print(json.dumps(asyncio.run(check()), indent=2))",
                    ],
                ),
                (
                    "backup_restore",
                    [
                        sys.executable,
                        "-m",
                        "scripts.recovery_drill",
                        "--report",
                        str(output / "recovery.json"),
                    ],
                ),
                (
                    "private_service",
                    [
                        sys.executable,
                        "-m",
                        "tests.staging_smoke",
                        "--report",
                        str(output / "staging.json"),
                    ],
                ),
                (
                    "concurrent_load",
                    [
                        sys.executable,
                        "-m",
                        "scripts.load_acceptance",
                        "--report",
                        str(output / "load.json"),
                    ],
                ),
                (
                    "model_development_rehearsal",
                    [
                        sys.executable,
                        "-m",
                        "scripts.model_workflow",
                        "--rehearsal",
                        "--report",
                        str(output / "model-rehearsal.json"),
                    ],
                ),
            ]
        )
    for name, command in selected:
        print("Checking " + name, flush=True)
        checks.append(run_check(name, command, output, environment, secrets, args.timeout_seconds))
        print(name + ": " + checks[-1]["status"], flush=True)
    unchanged = before == inventory(ROOT)
    passed = unchanged and all(check["status"] == "PASSED" for check in checks)
    report = {
        "schema_version": 1,
        "kind": "local_framework_project_checks",
        "date": datetime.now(timezone.utc).date().isoformat(),
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "base_commit": commit,
        "working_tree_clean_at_start": (
            not bool(working_tree.stdout) if working_tree.returncode == 0 else None
        ),
        "status": "PASSED" if passed else "FAILED",
        "scope": "Local harmless-fixture engineering checks; not production or ML validation",
        "python": sys.version,
        "platform": platform.platform(),
        "policy_version": "mock-routing-v1",
        "model_version": "mock-detector-v1",
        "dataset_versions": ["airlock-harmless-colors:v1", "phase2_color_video:v1"],
        "seed": 42,
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
        "source_inventory_sha256": sha(json.dumps(before, sort_keys=True).encode()),
        "source_inventory": before,
        "source_unchanged_during_checks": unchanged,
        "node_harnesses_requested": args.node,
        "integration_drills_requested": args.integration,
        "browser_acceptance_run": False,
        "checks": checks,
    }
    (output / "checks.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Project checks: " + report["status"], flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
