"""Disposable fixture ledger recovery drill; simulated time/responses, never study data."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from airlock.labeling import LabelError, LabelStore, fixture_context, settings
from scripts.labeling_rehearsal import safe_path
from scripts.phase3_readiness import write_report
from scripts.validation_prep import ROOT, encoded

SCOPE = "synthetic fixture ledger recovery only; no real labels, custody or elapsed-time evidence"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(store):
    with store.connect() as connection:
        state, events = store.load(connection)
    return {
        "phase": state["phase"],
        "event_count": len(events),
        "ledger_head_sha256": digest(encoded(events[-1])),
        "context_sha256": digest(encoded(store.context)),
        "seals": {name: value["seal_sha256"] for name, value in state["seals"].items()},
    }


def owned_path(path, owned):
    safe_path(path)
    if path.absolute().parent != owned or path.resolve() != path.absolute():
        raise ValueError("Drill path must be directly inside its owned temporary directory")


def snapshot(store, path, owned):
    owned_path(path, owned)
    with path.open("xb"):
        pass
    with (
        closing(sqlite3.connect(store.path.as_uri() + "?mode=ro", uri=True)) as source,
        closing(sqlite3.connect(path)) as destination,
    ):
        source.backup(destination)
    raw = bounded_database(path)
    return {
        "scope": SCOPE,
        "bytes": len(raw),
        "sha256": digest(raw),
        "fingerprint": fingerprint(store),
    }


def bounded_database(path):
    safe_path(path)
    maximum = settings()["max_database_bytes"]
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if not raw or len(raw) > maximum:
        raise ValueError("Snapshot byte bound")
    return raw


def restore(path, manifest, target, owned, clock):
    owned_path(path, owned)
    owned_path(target, owned)
    if not isinstance(manifest, dict) or set(manifest) != {
        "scope",
        "bytes",
        "sha256",
        "fingerprint",
    }:
        raise ValueError("Invalid drill manifest")
    raw = bounded_database(path)
    current = fixture_context(settings())[0]
    if (
        manifest["scope"] != SCOPE
        or type(manifest["bytes"]) is not int
        or len(raw) != manifest["bytes"]
        or digest(raw) != manifest["sha256"]
        or not isinstance(manifest["fingerprint"], dict)
        or manifest["fingerprint"].get("context_sha256") != digest(encoded(current))
    ):
        raise ValueError("Snapshot identity or context mismatch")
    target.mkdir(mode=0o700)  # Never overwrite/adopt an existing destination.
    with (target / "labels.sqlite3").open("xb") as handle:
        handle.write(raw)
    restored = LabelStore(target, clock=clock)
    if fingerprint(restored) != manifest["fingerprint"]:
        raise ValueError("Restored ledger identity mismatch")
    return restored


def refuses(action, exception):
    try:
        action()
    except exception:
        return True
    raise RuntimeError("Expected refusal did not occur")


def check():
    parent = ROOT / "tmp"
    parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="label-recovery-", dir=parent) as folder:
        owned = Path(folder).resolve(strict=True)
        if owned.parent != parent.resolve(strict=True):
            raise ValueError("Unexpected temporary root")
        now = [datetime(2000, 1, 1, tzinfo=timezone.utc)]

        def clock():
            return now[0]

        store = LabelStore(owned / "source", clock=clock)
        serial = 0

        def act(instance, kind, payload=None):
            nonlocal serial
            serial += 1
            return instance.perform(kind, payload or {}, f"{serial:032x}")

        def pass_records(instance):
            while identifier := instance.status()["item_id"]:
                nonlocal serial
                serial += 1
                instance.render(identifier, reveal=True, command_id=f"{serial:032x}")
                act(
                    instance,
                    "record",
                    {
                        "item_id": identifier,
                        "label": "ALLOW",
                        "policy_rule": ["4"],
                        "ambiguous": False,
                        "skipped": False,
                        "viewing_complete": True,
                    },
                )

        cases = {}
        # Keep one connection open so committed WAL pages exist at backup time.
        with closing(sqlite3.connect(store.path)) as keeper:
            if keeper.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise RuntimeError("WAL setup failed")
            keeper.execute("BEGIN")
            keeper.execute("SELECT count(*) FROM events").fetchone()
            act(store, "start")
            pass_records(store)
            act(store, "seal")
            if not store.path.with_name("labels.sqlite3-wal").exists():
                raise RuntimeError("WAL was not exercised")
            first_at = now[0].isoformat()
            backup = owned / "pass1.sqlite3"
            manifest = snapshot(store, backup, owned)
            copied = restore(backup, manifest, owned / "restored", owned, clock)
            cases["committed_wal_snapshot_and_replay_restore"] = fingerprint(copied) == fingerprint(
                store
            )
            cases["snapshot_overwrite_refused"] = refuses(
                lambda: snapshot(store, backup, owned), FileExistsError
            )
            cases["restore_existing_destination_refused"] = refuses(
                lambda: restore(backup, manifest, copied.directory, owned, clock), FileExistsError
            )
            cases["restored_pass2_gap_still_enforced"] = refuses(
                lambda: act(copied, "start"), LabelError
            )
            cases["premature_final_export_refused"] = refuses(copied.export, LabelError)

            before = fingerprint(store)

            class Interrupted(Exception):
                pass

            try:
                with store.connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    connection.execute(
                        "INSERT INTO events VALUES(?,?,?)", (999, b"uncommitted", "0" * 64)
                    )
                    raise Interrupted
            except Interrupted:
                pass
            cases["interrupted_transaction_rolls_back"] = fingerprint(store) == before

        damaged = owned / "damaged.sqlite3"
        damaged.write_bytes(bounded_database(backup)[:-1])
        cases["damaged_snapshot_refused_before_destination_creation"] = (
            refuses(
                lambda: restore(damaged, manifest, owned / "damaged-target", owned, clock),
                ValueError,
            )
            and not (owned / "damaged-target").exists()
        )
        bad_context = {
            **manifest,
            "fingerprint": {**manifest["fingerprint"], "context_sha256": "0" * 64},
        }
        cases["changed_instruction_context_refused"] = (
            refuses(
                lambda: restore(backup, bad_context, owned / "context-target", owned, clock),
                ValueError,
            )
            and not (owned / "context-target").exists()
        )
        tampered = owned / "tampered.sqlite3"
        tampered.write_bytes(bounded_database(backup))
        with closing(sqlite3.connect(tampered)) as connection:
            connection.execute("DROP TRIGGER no_event_update")
            connection.commit()
        changed = {
            **manifest,
            "bytes": len(bounded_database(tampered)),
            "sha256": digest(bounded_database(tampered)),
        }
        cases["rehashed_but_missing_ledger_guard_refused"] = refuses(
            lambda: restore(tampered, changed, owned / "tampered-target", owned, clock), LabelError
        )

        now[0] += timedelta(days=store.config["minimum_gap_days"])
        act(copied, "start")
        view = copied.status()
        cases["restored_pass2_has_no_prior_labels"] = (
            "human_passes" not in view and "records" not in view
        )
        pass_records(copied)
        act(copied, "seal")
        while identifier := copied.status()["item_id"]:
            serial += 1
            copied.render(identifier, reveal=True, command_id=f"{serial:032x}")
            act(
                copied,
                "adjudicate",
                {
                    "item_id": identifier,
                    "label": "ALLOW",
                    "policy_rule": ["4"],
                    "viewing_complete": True,
                },
            )
        act(copied, "seal")
        final = copied.export()
        final_backup = owned / "final.sqlite3"
        final_manifest = snapshot(copied, final_backup, owned)
        final_copy = restore(final_backup, final_manifest, owned / "final-copy", owned, clock)
        cases["final_seals_export_and_ledger_survive_restore"] = encoded(
            final_copy.export()
        ) == encoded(final)
        now[0] += timedelta(seconds=1)
        exposed = final["effective_records"][0]["item_id"]
        act(final_copy, "exposure", {"item_id": exposed, "occurred_at": first_at})
        invalidated = final_copy.export()
        incident_backup = owned / "incident.sqlite3"
        incident_manifest = snapshot(final_copy, incident_backup, owned)
        incident_copy = restore(
            incident_backup, incident_manifest, owned / "incident-copy", owned, clock
        )
        exported = incident_copy.export()
        row = next(r for r in exported["effective_records"] if r["item_id"] == exposed)
        cases["exposure_invalidation_denominator_and_old_seals_survive_restore"] = (
            encoded(exported) == encoded(invalidated)
            and row["label"] is None
            and row["validity_status"] == "pending_unexposed_remediation"
            and exported["fixed_denominator"] == final["fixed_denominator"]
            and exported["seals"] == final["seals"]
        )
        if not all(cases.values()):
            raise RuntimeError(
                "Recovery drill failed: " + ", ".join(k for k, v in cases.items() if not v)
            )
        result = {
            "date": "2026-11-23",
            "scope": SCOPE,
            "status": "PASSED",
            "cases": cases,
            "timeline": "private simulated UTC clock in year 2000; no real gap or human evidence",
            "responses": "agent-generated fixture workflow responses, not owner answers or study labels",
            "actual_human_attestation": False,
            "study_authorized": False,
            "policy_version": "0.2 fixture instructions only",
            "model_version": "not_used",
            "dataset_versions": ["airlock-harmless-colors:v1"],
            "seed": store.config["seed"],
            "config_sha256": store.config["sha256"],
            "instructions": store.context["instructions"],
            "final_ledger_head_sha256": exported["ledger_head_sha256"],
            "user_practice_store_used": False,
            "browser_used": False,
            "ml_result_state": "Untested",
            "ml_wording": "No suitable confirmatory evaluation was run.",
            "limits": "Self-controlled stopped writers. Local hashes are not independent custody or rollback protection. No real-study backup/import command implemented.",
        }
    result["owned_temporary_directory_removed"] = not owned.exists()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = check()
    if args.report:
        write_report(result, args.report)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
