"""Windows-only managed-backup refusal through real, disposable NTFS junctions."""

import argparse
import hashlib
import json
import os
import platform
import stat
import subprocess
import tempfile
from pathlib import Path

from airlock import maintenance
from airlock.config import ROOT, load_settings
from airlock.domain import Scenario
from airlock.store import Store


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check():
    if os.name != "nt":
        return {"status": "SKIPPED", "reason": "Requires native Windows junction support"}
    import _winapi

    checks = []
    temporary_parent = ROOT / "tmp"
    temporary_parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="junction-smoke-", dir=temporary_parent) as folder:
        owned = Path(folder).resolve(strict=True)
        assert owned.parent == temporary_parent.resolve(strict=True)
        settings = load_settings(
            env={
                "AIRLOCK_DATA_DIR": str(owned / "data"),
                "AIRLOCK_AUTHOR_TOKEN": "a" * 32,
                "AIRLOCK_OPERATOR_TOKEN": "c" * 32,
            }
        )
        store = Store(settings)
        media = next(iter(settings.approved_fixtures.values()))
        sid = store.submit("author", media, Scenario.HOLD, "junction-test")
        identity = maintenance.register(settings)["instance_id"]
        original = maintenance.backup(settings, owned / "original")
        source = Path(original["directory"]) / maintenance.DB
        source_hash = sha(source)
        for operation in ("backup", "adoption"):
            for placement in ("new-root-ancestor", "instance-directory"):
                case = owned / (operation + "-" + placement)
                case.mkdir()
                outside = case / "outside"
                outside.mkdir()
                sentinel = outside / "sentinel.txt"
                sentinel.write_bytes(b"owned harmless target; must remain unchanged")
                sentinel_hash = sha(sentinel)
                base = case / "managed"
                base.mkdir()
                link = base / ("link" if placement == "new-root-ancestor" else identity)
                _winapi.CreateJunction(str(outside), str(link))
                try:
                    assert link.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    assert link.resolve(strict=True) == outside.resolve(strict=True)
                    target = link / "new" if placement == "new-root-ancestor" else base
                    try:
                        if operation == "backup":
                            maintenance.backup(settings, target)
                        else:
                            maintenance.adopt_backup(settings, source, identity, target)
                    except ValueError as error:
                        assert "reparse" in str(error), str(error)
                    else:
                        raise AssertionError("Managed write followed a real junction")
                    assert sorted(p.name for p in outside.iterdir()) == ["sentinel.txt"]
                    assert sha(sentinel) == sentinel_hash
                    assert sha(source) == source_hash
                    assert store.get(sid)["state"] == "QUARANTINED"
                    assert not (settings.data_dir / maintenance.LOCK).exists()
                    checks.append(
                        {
                            "operation": operation,
                            "placement": placement,
                            "real_reparse_attribute_verified": True,
                            "junction_target_verified": True,
                            "refused_before_target_creation": True,
                            "target_and_original_backup_unchanged": True,
                            "source_submission_unchanged": True,
                        }
                    )
                finally:
                    # Remove only our verified junction, never recurse through it.
                    assert link.parent.resolve().is_relative_to(owned)
                    assert link.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    assert link.resolve(strict=True) == outside.resolve(strict=True)
                    os.rmdir(link)
                    assert not link.exists()
        assert sha(source) == source_hash
    assert not owned.exists()
    return {
        "status": "PASSED",
        "date": "2026-11-23",
        "platform": platform.platform(),
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "working_tree": "uncommitted local source",
        "scope": "Native Windows junction refusal for managed backup and adoption",
        "policy_version": settings.policy_version,
        "model_version": settings.model_version,
        "config_sha256": settings.config_sha256,
        "dataset_versions": ["airlock-harmless-colors:v1"],
        "seed": "not applicable; no sampling",
        "cases": checks,
        "owned_junctions_removed_nonrecursively": True,
        "owned_temporary_parent_removed": True,
        "user_browser_used": False,
        "user_labeling_store_used": False,
        "independent_review_completed": False,
        "phase2_exit": "OPEN",
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
        "source_sha256": {
            p: sha(ROOT / p)
            for p in ("airlock/maintenance.py", "tests/maintenance_junction_smoke.py")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Report already exists; use an unused path")
    result = check()
    with args.report.open("x", encoding="utf8", newline="\n") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
