"""Guarded offline evaluation. Current draft/Level 3 gates refuse before test access."""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
from pathlib import Path

import yaml

from airlock.config import ROOT
from airlock.confirmation import ConfirmationRefused
from airlock.study_runner import run_confirmatory, save_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-manifest", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.report.exists() or args.report.parent.resolve() != ROOT / "results":
            raise ValueError("Report must be new directly in canonical results")
        report = run_confirmatory(
            ROOT / "configs/evidence_gates.yaml", args.freeze_manifest, args.ledger, repository=ROOT
        )
    except (
        ValueError,
        TypeError,
        OSError,
        sqlite3.Error,
        subprocess.SubprocessError,
        yaml.YAMLError,
    ) as error:
        # No raw exception body: it may contain private metadata or a path.
        print(
            json.dumps(
                {
                    "status": "REFUSED",
                    "result_state": "Untested",
                    "reason": str(error)
                    if isinstance(error, ConfirmationRefused)
                    else "STUDY_ADMISSION_OR_EXECUTION_REFUSED",
                    "serving_authorized": False,
                }
            )
        )
        return 2
    try:
        save_report(args.report, report)
    except OSError:
        # run_confirmatory returns only after the completed outcome is recorded.
        # A report copy failure must not invite a second run on this sample.
        print(
            json.dumps(
                {
                    "status": "COMPLETED_REPORT_EXPORT_FAILED",
                    "result_recorded_in_ledger": True,
                    "serving_authorized": False,
                }
            )
        )
        return 1
    print(json.dumps({"status": "COMPLETED", "serving_authorized": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
