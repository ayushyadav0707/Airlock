"""Read-only checkout preflight, not a deployment or study authorization.

JSON on stdout. Default --target production always exits 2 (blocked).
--target local exits 0 when bounded metadata checks pass, 1 otherwise.
No Store/settings construction, database connection, inference, network, or writes.
Database header inspection is not integrity validation or worker readiness.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Mapping

import yaml

from airlock.config import ROOT, StrictLoader
from airlock.schema import CURRENT_SCHEMA
from airlock.storage_paths import validate_data_directory

LIMIT = 262144
CONFIGS = {
    "framework": ("AIRLOCK_CONFIG", "framework.yaml"),
    "detector": ("AIRLOCK_DETECTOR_CONFIG", "local_detector.yaml"),
    "review": ("AIRLOCK_REVIEW_CONFIG", "review.yaml"),
    "images": ("AIRLOCK_IMAGE_CONFIG", "images.yaml"),
    "video": ("AIRLOCK_VIDEO_CONFIG", "video.yaml"),
}
BLOCKERS = [
    "PUBLIC_DEPLOYMENT_NOT_IMPLEMENTED_OR_AUTHORIZED",
    "PRODUCTION_IDENTITY_REVOCATION_AND_TENANT_ISOLATION_UNVALIDATED",
    "TLS_REVERSE_PROXY_AND_NETWORK_POLICY_UNVALIDATED",
    "PRODUCTION_BACKUP_RESTORE_MONITORING_AND_LOAD_CHECKS_PENDING",
    "DATA_ADMISSION_LABELS_CALIBRATION_AND_CONFIRMATION_PENDING",
    "FULL_CONFIRMATORY_VALIDATOR_AND_INDEPENDENT_REVIEW_PENDING",
    "PROJECT_LICENSE_UNSELECTED",
]


def regular(path: Path) -> None:
    for candidate in (path, *path.parents):
        info = candidate.lstat()
        if candidate.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
        ):
            raise ValueError("Unsafe path")
    if not path.is_file():
        raise ValueError("Not a regular file")


def bounded(path: Path) -> bytes:
    regular(path)
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Metadata too large")
    return raw


def preflight(root: Path = ROOT, env: Mapping[str, str] | None = None) -> dict:
    """Return only fixed codes, dependency identities and metadata hashes.

    Paths, token values and exception strings are never included in the report.
    Local readiness is limited to these metadata checks; no service is contacted.
    """
    environment = os.environ if env is None else env
    checks: list[dict] = []

    def check(name: str, passed: bool, **details) -> None:
        checks.append({"check": name, "passed": bool(passed), **details})

    check("python", sys.version_info >= (3, 11))
    dependencies = []
    try:
        raw = bounded(root / "requirements.txt")
        pins = []
        for line in raw.decode("utf8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+!-]+)", line)
            if not match:
                raise ValueError("Unpinned dependency")
            pins.append(match.groups())
        if not pins:
            raise ValueError("Empty dependencies")
        for name, expected in pins:
            try:
                observed = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:
                observed = None
            dependencies.append(
                {
                    "name": name,
                    "pinned": expected,
                    "installed": observed,
                    "matches": observed == expected,
                }
            )
        check("base_dependency_pins", all(item["matches"] for item in dependencies))
    except (OSError, ValueError, UnicodeError):
        check("base_dependency_pins", False)

    values = {}
    for name, (variable, filename) in CONFIGS.items():
        try:
            path = Path(environment.get(variable) or root / "configs" / filename).absolute()
            raw = bounded(path)
            value = yaml.load(raw, Loader=StrictLoader)
            if not isinstance(value, dict):
                raise ValueError("Invalid configuration")
            values[name] = value
            check(name + "_metadata", True, sha256=hashlib.sha256(raw).hexdigest())
        except (OSError, ValueError, UnicodeError, yaml.YAMLError):
            check(name + "_metadata", False)
    framework = values.get("framework", {})
    detector = values.get("detector", {})
    check(
        "mock_framework_boundary",
        framework.get("mode") == "framework_mock" and framework.get("mock_scenarios") is True,
    )
    check(
        "real_detector_hold_boundary",
        detector.get("routing") == "hold_all"
        and detector.get("approve_threshold", "missing") is None
        and detector.get("reject_threshold", "missing") is None,
    )
    # Enabling inference needs separate model/runtime checks; never open weights here.
    check("local_detector_disabled", detector.get("enabled") is False)
    required = ["AIRLOCK_AUTHOR_TOKEN", "AIRLOCK_OPERATOR_TOKEN"]
    optional = ["AIRLOCK_SECOND_AUTHOR_TOKEN"]
    if values.get("review", {}).get("enabled") is True:
        required.append("AIRLOCK_REVIEWER_ONE_TOKEN")
        optional.append("AIRLOCK_REVIEWER_TWO_TOKEN")
    tokens = [environment.get(key, "") for key in required]
    tokens.extend(environment[key] for key in optional if environment.get(key))
    check(
        "explicit_distinct_credentials",
        all(
            len(token) >= 32 and token.isascii() and not any(c.isspace() for c in token)
            for token in tokens
        )
        and len(set(tokens)) == len(tokens),
    )

    # Inspect only the SQLite header, never connect (even ro connections may touch WAL state).
    database = (
        Path(environment.get("AIRLOCK_DATA_DIR") or root / "storage/local") / "airlock.sqlite3"
    )
    database_state = "NOT_PRESENT"
    try:
        validate_data_directory(database.parent)
        regular(database.absolute())
        with database.open("rb") as stream:
            header = stream.read(100)
        if len(header) != 100 or header[:16] != b"SQLite format 3\x00":
            database_state = "INVALID_HEADER"
        elif int.from_bytes(header[60:64], "big") != CURRENT_SCHEMA:
            database_state = "SCHEMA_MISMATCH"
        else:
            database_state = "CURRENT_HEADER_ONLY"
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        database_state = "UNREADABLE_OR_UNSAFE"
    check(
        "database_header",
        database_state in ("NOT_PRESENT", "CURRENT_HEADER_ONLY"),
        state=database_state,
    )
    return {
        "schema_version": 1,
        "scope": "read-only checkout metadata preflight",
        "local_metadata_status": "PASSED" if all(c["passed"] for c in checks) else "BLOCKED",
        "production_status": "BLOCKED",
        "production_blockers": BLOCKERS.copy(),
        "checks": checks,
        "dependencies": dependencies,
        "worker_readiness": "NOT_CHECKED_NO_LIVENESS_OR_HEARTBEAT_PROOF",
        "database_integrity": "NOT_CHECKED",
        "configuration_validation": "PARTIAL_METADATA_ONLY_NOT_RUNTIME_LOAD_SETTINGS",
        "optional_detector_dependencies": "NOT_CHECKED_INFERENCE_DISABLED_REQUIRED",
        "real_automatic_routing": "HOLD_REQUIRED_NO_ENABLEMENT_AUTHORIZED",
        "ml_result_state": "Untested: No suitable confirmatory evaluation was run.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("production", "local"), default="production")
    args = parser.parse_args(argv)
    result = preflight()
    print(json.dumps(result, sort_keys=True, indent=2))
    return 2 if args.target == "production" else int(result["local_metadata_status"] != "PASSED")


if __name__ == "__main__":
    raise SystemExit(main())
