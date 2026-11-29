"""Deterministically render selected saved framework evidence; never rerun a study."""

from __future__ import annotations

import argparse
import hashlib
import re
import stat
from datetime import date
from pathlib import Path

from scripts.labeling_rehearsal import safe_path
from scripts.validation_prep import ROOT, configuration, encoded, parse_json

KIND = "local_framework_saved_report"
WORDING = "No suitable confirmatory evaluation was run."
STATUSES = {
    "PASSED",
    "FAILED",
    "SKIPPED",
    "BLOCKED_FOR_REAL_STUDY",
    "LOCAL_EVIDENCE_CHECKED",
    "PREPARATION_ONLY",
    "PREPARATION_ONLY_NO_ADMISSION",
    "UNTESTED",
    "Untested",
}
PROVENANCE = {"date", "base_commit", "policy_version", "model_version", "dataset_versions", "seed"}


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def metadata_path(name: str, root: Path) -> Path:
    """The explicit manifest allowlist may name only direct results JSON files."""
    if not isinstance(name, str) or not re.fullmatch(
        r"results/[a-z0-9][a-z0-9_.-]{0,159}\.json", name
    ):
        raise ValueError("Evidence must be a canonical results JSON path")
    path = root / name
    safe_path(path)
    if path.absolute().resolve() != path.absolute() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("Evidence must be an existing ordinary canonical file")
    return path


def read_metadata(path: Path, maximum: int) -> tuple[dict, bytes]:
    safe_path(path)
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("Metadata must be a regular file")
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Metadata byte limit exceeded")
    value = parse_json(raw)
    if not isinstance(value, dict):
        raise ValueError("Evidence must contain a JSON object")
    return value, raw


def nonnegative(value: object) -> bool:
    return type(value) is int and value >= 0


def summary(value: dict, maximum: int) -> dict:
    """Extract only typed saved check metadata; never copy arbitrary record content."""
    for key in ("split", "dataset_split", "partition"):
        if value.get(key) in ("test_locked", "locked", "held_out_test"):
            raise ValueError("Locked-test evidence is outside framework reporting")
    for key in ("locked_test_used", "test_sample_accessed", "confirmatory_run"):
        if value.get(key) is True:
            raise ValueError("Study/locked-test evidence is outside this renderer")
    if "claim_level" in value and (
        type(value["claim_level"]) is not int or value["claim_level"] != 3
    ):
        raise ValueError("Only Level 3 framework evidence is supported")
    if (
        value.get("ml_result_state", "Untested") != "Untested"
        or value.get("ml_wording", WORDING) != WORDING
    ):
        raise ValueError("This renderer cannot adopt ML findings")
    status = value.get("status", "UNDECLARED")
    if not isinstance(status, str) or (status != "UNDECLARED" and status not in STATUSES):
        raise ValueError("Unsupported saved status")
    result = {"saved_status": status}
    if "date" in value:
        if (
            not isinstance(value["date"], str)
            or date.fromisoformat(value["date"]).isoformat() != value["date"]
        ):
            raise ValueError("Invalid saved record date")
        result["saved_date"] = value["date"]
    unit = value.get("unit_summary")
    if unit is not None:
        fields = ("run", "passed", "failed", "skipped")
        if not isinstance(unit, dict) or any(not nonnegative(unit.get(k)) for k in fields):
            raise ValueError("Invalid saved unit counts")
        if unit["passed"] + unit["failed"] + unit["skipped"] != unit["run"]:
            raise ValueError("Inconsistent saved unit counts")
        if status == "PASSED" and unit["failed"]:
            raise ValueError("Saved status contradicts its failed tests")
        result["unit_summary"] = {k: unit[k] for k in fields}
    checks = value.get("checks")
    if isinstance(checks, list):
        if len(checks) > maximum:
            raise ValueError("Saved check list exceeds preparation row limit")
        exits = [
            row["exit_code"]
            for row in checks
            if isinstance(row, dict) and type(row.get("exit_code")) is int
        ]
        if status == "PASSED" and any(exits):
            raise ValueError("Saved status contradicts a failed command")
        result["checks"] = {
            "listed": len(checks),
            "with_exit_status": len(exits),
            "passed": sum(code == 0 for code in exits),
            "failed": sum(code != 0 for code in exits),
        }
    cases = value.get("cases")
    if isinstance(cases, list):
        if len(cases) > maximum:
            raise ValueError("Saved case list exceeds preparation row limit")
        result["listed_cases"] = len(cases)
    elif isinstance(cases, dict):
        if len(cases) > maximum or any(type(v) is not bool for v in cases.values()):
            raise ValueError("Invalid saved boolean case results")
        result["boolean_cases"] = {
            "listed": len(cases),
            "passed": sum(cases.values()),
            "failed": sum(not v for v in cases.values()),
        }
        if status == "PASSED" and not all(cases.values()):
            raise ValueError("Saved status contradicts a failed case")
    return result


def validate_provenance(value: object, maximum: int) -> dict:
    if not isinstance(value, dict) or set(value) != PROVENANCE:
        raise ValueError("Manifest requires explicit provenance fields")
    if (
        not isinstance(value["date"], str)
        or date.fromisoformat(value["date"]).isoformat() != value["date"]
    ):
        raise ValueError("Invalid provenance date")
    if value["base_commit"] is not None and (
        not isinstance(value["base_commit"], str)
        or not re.fullmatch(r"[a-f0-9]{40}", value["base_commit"])
    ):
        raise ValueError("Invalid declared base commit")
    for key in ("policy_version", "model_version"):
        if not isinstance(value[key], str) or not re.fullmatch(
            r"[A-Za-z0-9_.:/+-]{1,128}", value[key]
        ):
            raise ValueError("Invalid version token")
    versions = value["dataset_versions"]
    if not isinstance(versions, list) or not 1 <= len(versions) <= maximum:
        raise ValueError("Invalid dataset version list")
    if any(
        not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_.:/+-]{1,128}", x) for x in versions
    ):
        raise ValueError("Invalid dataset version token")
    if len(set(versions)) != len(versions):
        raise ValueError("Duplicate dataset version declaration")
    if value["seed"] is not None and not nonnegative(value["seed"]):
        raise ValueError("Invalid declared seed")
    return value


def build(manifest: Path, root: Path = ROOT) -> dict:
    config = configuration()  # Existing engineering caps; not evidence thresholds.
    root = root.absolute()
    safe_path(root)
    manifest = manifest if manifest.is_absolute() else root / manifest
    try:
        relative = manifest.absolute().relative_to(root).as_posix()
    except ValueError:
        raise ValueError("Manifest must be a direct results JSON file") from None
    path = metadata_path(relative, root)
    value, raw = read_metadata(path, config["max_metadata_bytes"])
    if set(value) != {
        "schema_version",
        "kind",
        "claim_level",
        "ml_result_state",
        "ml_wording",
        "provenance",
        "records",
    }:
        raise ValueError("Unknown or missing report-manifest fields")
    if (
        type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or value["kind"] != KIND
    ):
        raise ValueError("Unsupported report manifest")
    if (
        type(value["claim_level"]) is not int
        or value["claim_level"] != 3
        or value["ml_result_state"] != "Untested"
        or value["ml_wording"] != WORDING
    ):
        raise ValueError("Only Level 3 Untested reporting is available")
    provenance = validate_provenance(value["provenance"], config["max_rows"])
    rows = value["records"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= config["max_rows"]:
        raise ValueError("Invalid saved-evidence inventory")
    selected = []
    ids, paths = set(), set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "path", "sha256"}:
            raise ValueError("Invalid saved-record descriptor")
        if (
            not isinstance(row["id"], str)
            or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", row["id"])
            or row["id"] in ids
        ):
            raise ValueError("Invalid or duplicate saved-record ID")
        record_path = metadata_path(row["path"], root)
        if row["path"] in paths or record_path == path:
            raise ValueError("Duplicate or self-referencing evidence path")
        if not isinstance(row["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"]):
            raise ValueError("Invalid SHA-256 identity")
        record, content = read_metadata(record_path, config["max_metadata_bytes"])
        if sha(content) != row["sha256"]:
            raise ValueError("Saved evidence changed; no report generated")
        selected.append(
            {**row, "bytes": len(content), "summary": summary(record, config["max_rows"])}
        )
        ids.add(row["id"])
        paths.add(row["path"])
    return {
        "schema_version": 1,
        "kind": KIND,
        "manifest": {"path": relative, "bytes": len(raw), "sha256": sha(raw)},
        "provenance_declarations": provenance,
        "provenance_independently_verified": False,
        "records": selected,
        "claim_level": 3,
        "ml_result_state": "Untested",
        "ml_wording": WORDING,
        "configuration_sha256": config["configuration_sha256"],
        "tool_sha256": {
            name: sha((ROOT / name).read_bytes())
            for name in (
                "scripts/framework_report.py",
                "scripts/validation_prep.py",
                "scripts/labeling_rehearsal.py",
            )
        },
        "limitations": [
            "Selected saved local framework records only; no current-world or independent certification.",
            "Saved statuses and counts are recorded declarations, not newly executed checks.",
            "Counts are never summed across records because runs and cases can overlap.",
            "Unknown fields, free text, scores, personal data and record commands are not copied or executed.",
            "Hash agreement establishes bytes, not authenticity, source admission, human completion or a Git freeze.",
            "No media, database, detector, network, scientific run or configuration selection is performed.",
        ],
    }


def markdown(report: dict) -> bytes:
    lines = [
        "# Saved local framework report",
        "",
        "Level 3 — no ML benefit claim.",
        "",
        "**Untested. " + WORDING + "**",
        "",
        "## Declared provenance",
        "",
        "```json",
        encoded(report["provenance_declarations"]).decode("utf8").rstrip(),
        "```",
        "",
        "These declarations are not independently verified Git/freeze or human evidence.",
        "",
        "## Selected saved records",
        "",
        "| Record | Saved status | Recorded unit counts | Recorded command checks |",
        "|---|---|---|---|",
    ]
    for row in report["records"]:
        result = row["summary"]
        unit = result.get("unit_summary")
        counts = (
            f"{unit['run']} run; {unit['passed']} passed; {unit['failed']} failed; {unit['skipped']} skipped"
            if unit
            else "Not provided in supported saved summary"
        )
        checks = result.get("checks")
        commands = (
            f"{checks['with_exit_status']} with exit status; {checks['passed']} passed; {checks['failed']} failed"
            if checks
            else "Not provided in supported saved summary"
        )
        lines.append(
            f"| [{row['id']}](../../{row['path']}) | {result['saved_status']} | {counts} | {commands} |"
        )
    lines += [
        "",
        "No test or case totals are aggregated across records.",
        "",
        "## Exact input identities",
        "",
    ]
    for row in report["records"]:
        lines.append(f"- `{row['path']}` — {row['bytes']} bytes; SHA-256 `{row['sha256']}`.")
    lines += ["", "## Limits", ""]
    lines += ["- " + text for text in report["limitations"]]
    return ("\n".join(lines) + "\n").encode("utf8")


def write(report: dict, target: Path, root: Path = ROOT) -> None:
    target = target.absolute() if target.is_absolute() else (root / target).absolute()
    safe_path(target)
    if target.parent not in {
        (root / "results").absolute(),
        (root / "output").absolute(),
    } or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", target.name):
        raise ValueError("Output must be a new direct results/output directory")
    if target.resolve() != target or not target.parent.is_dir():
        raise ValueError("Output needs an existing canonical parent")
    target.mkdir(mode=0o700)
    files = {"report.json": encoded(report), "report.md": markdown(report)}
    completion = {
        "schema_version": 1,
        "kind": KIND,
        "files": {name: {"bytes": len(raw), "sha256": sha(raw)} for name, raw in files.items()},
    }
    for name, raw in files.items():
        with (target / name).open("xb") as handle:
            handle.write(raw)
    # This completion marker is deliberately last and has no self-referential hash.
    with (target / "REPORT_MANIFEST.json").open("xb") as handle:
        handle.write(encoded(completion))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("report", "study", "confirmation"), default="report")
    args = parser.parse_args()
    if args.mode != "report":
        parser.error(
            "Study/confirmation are unsupported; only saved report reproduction is available"
        )
    try:
        report = build(args.manifest)
        write(report, args.output)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        parser.exit(2, "Saved report refused: invalid/missing/stale evidence or unsafe output.\n")
    print("Saved deterministic framework report; ML remains Untested.")


if __name__ == "__main__":
    main()
