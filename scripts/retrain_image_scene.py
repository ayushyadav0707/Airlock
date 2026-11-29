"""Refresh admitted image labels from private Airlock review feedback and refit offline."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path

import yaml

from airlock.config import ROOT
from airlock.image_decode import normalize
from airlock.schema import CURRENT_SCHEMA, _validate_review_training_labels
from scripts.breastfeeding_siglip_classifier import digest, write_record
from scripts.train_image_scene import development_rows, train_scene, valid_trim_divisor

RESERVED_MANIFEST = ROOT / "results/breastfeeding_matched_first_pass_clear_contact_2026-11-27.json"


def read_feedback(database: Path) -> dict[str, list[dict]]:
    path = database.resolve(strict=True)

    def snapshot(immutable: bool) -> list[dict]:
        uri = path.as_uri() + ("?mode=ro&immutable=1" if immutable else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only=ON")
            connection.execute("BEGIN")
            if connection.execute("PRAGMA user_version").fetchone()[0] != CURRENT_SCHEMA or not (
                connection.execute(
                    "SELECT 1 FROM image_pilot_identity WHERE singleton=1"
                ).fetchone()
            ):
                raise ValueError("Expected a current private image pilot database")
            _validate_review_training_labels(connection)
            return [
                dict(row)
                for row in connection.execute(
                    """SELECT s.media_sha256, a.submission_id, a.actor,
                              json_extract(a.reason_codes, '$[0]') AS label,
                              a.created_at AS labeled_at, a.id AS event_order,
                              'approved_label' AS source
                       FROM audit_log a JOIN submissions s ON s.id=a.submission_id
                       WHERE a.event='TRAINING_LABEL'
                       UNION ALL
                       SELECT s.media_sha256, s.id, c.actor,
                              json_extract(c.result, '$.training_label'),
                              d.created_at, d.sequence, 'review_decision'
                       FROM review_commands c
                       JOIN review_tasks t ON t.id=c.task_id
                       JOIN submissions s ON s.id=t.submission_id
                       JOIN decision_history d ON d.id=json_extract(c.result, '$.decision_id')
                       WHERE c.kind='decision' AND json_type(c.result, '$.training_label')='text'
                       ORDER BY labeled_at, source DESC, event_order, submission_id, actor"""
                )
            ]

    def sidecars_present() -> bool:
        return any(
            path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")
        )

    try:
        events = snapshot(immutable=False)
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode != sqlite3.SQLITE_CANTOPEN or sidecars_present():
            raise
        before = path.stat()
        events = snapshot(immutable=True)
        after = path.stat()
        fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
        if sidecars_present() or any(getattr(after, key) != getattr(before, key) for key in fields):
            raise ValueError(
                "The pilot database changed during offline feedback capture"
            ) from error

    latest = {(event["submission_id"], event["actor"]): event for event in events}
    feedback = defaultdict(list)
    for event in latest.values():
        media_sha256 = event.pop("media_sha256")
        feedback[media_sha256].append(event)
    return dict(feedback)


def bind_admitted_images(rows: list[dict], image_dir: Path, reserved: dict) -> dict[str, dict]:
    reserved_ids = {row["id"] for row in reserved["rows"]}
    reserved_hashes = {
        row[key]
        for row in reserved["rows"]
        for key in ("sha256", "source_image_sha256")
        if key in row
    }
    limits = yaml.safe_load((ROOT / "configs/images.yaml").read_bytes())["limits"]
    admitted = {}
    identities = set()
    for row in rows:
        if not all(
            row.get(key) for key in ("id", "source", "license", "rights_reference", "group_keys")
        ):
            raise ValueError("An admitted image is missing rights or grouping metadata")
        if row["id"] in identities:
            raise ValueError("Repeated admitted image ID")
        identities.add(row["id"])
        raw_hash = row["source_sha256"]
        stored_hash = row.get("normalized_pilot_sha256")
        if row["id"] in reserved_ids or reserved_hashes.intersection((raw_hash, stored_hash)):
            raise ValueError("An admitted item overlaps the reserved second-pass packet")
        path = (image_dir.parent / row["file"]).resolve(strict=True)
        if path.parent != image_dir or path.stat().st_size > limits["max_upload_bytes"]:
            raise ValueError("An admitted image is outside the image directory or size limit")
        content = path.read_bytes()
        if digest(content) != raw_hash:
            raise ValueError("An admitted image differs from its documented hash")
        canonical_hash = digest(normalize(content, limits))
        if canonical_hash in reserved_hashes or canonical_hash in admitted:
            raise ValueError(
                "A canonical image overlaps the reserved packet or another admitted item"
            )
        if stored_hash is not None and stored_hash != canonical_hash:
            raise ValueError("The admitted copy differs from its documented pilot image")
        admitted[canonical_hash] = row
    return admitted


def apply_feedback(row: dict, events: list[dict], labels: set[str]) -> str:
    row["airlock_feedback"] = events
    confirmed_at = row.get("owner_confirmation", {}).get("submitted_at")
    if confirmed_at is not None:
        cutoff = datetime.fromisoformat(confirmed_at).timestamp()
        events = [event for event in events if event["labeled_at"] > cutoff]
    if not events:
        return "owner_confirmation_retained"

    current_labels = {event["label"] for event in events}
    if len(current_labels) != 1:
        row["review_status"] = "review_only"
        return "conflicting_labels"
    label = next(iter(current_labels))
    if label not in labels:
        row["review_status"] = "review_only"
        return "unsupported_or_unclear_label"
    if row.get("review_reason") and row["scene_label"] == label:
        row["review_status"] = "review_only"
        return "existing_dispute_retained"
    if row["scene_label"] == label and row["review_status"] == "development":
        return "existing_label_confirmed"
    row["prior_scene_label"] = row["scene_label"]
    row["prior_label_basis"] = row["label_basis"]
    row["scene_label"] = label
    row["label_basis"] = "airlock_human_review"
    row["review_status"] = "development"
    return "label_updated"


def feedback_manifest(baseline_path: Path, database: Path) -> Path:
    baseline_raw = baseline_path.read_bytes()
    manifest = json.loads(baseline_raw)
    reserved_raw = RESERVED_MANIFEST.read_bytes()
    reserved = json.loads(reserved_raw)
    labels = yaml.safe_load((ROOT / "configs/image_scene_development.yaml").read_bytes())["labels"]
    development_rows(manifest, labels, reserved)
    admitted = bind_admitted_images(
        manifest["items"], baseline_path.resolve().parent / "images", reserved
    )
    feedback = read_feedback(database)
    dispositions = Counter()
    matched = admitted.keys() & feedback.keys()
    for row_hash in sorted(matched):
        row = admitted[row_hash]
        status = apply_feedback(row, feedback[row_hash], set(labels))
        row["airlock_feedback_disposition"] = status
        dispositions[status] += 1

    fit = [row for row in manifest["items"] if row["review_status"] == "development"]
    fit_counts = Counter(row["scene_label"] for row in fit)
    all_counts = Counter(row["scene_label"] for row in manifest["items"])
    manifest["development_count_by_scene"] = {label: fit_counts[label] for label in labels}
    manifest["count_by_scene"] = {label: all_counts[label] for label in manifest["count_by_scene"]}
    manifest["count_by_label_basis"] = dict(
        Counter(row["label_basis"] for row in manifest["items"])
    )
    manifest["review_only_count"] = len(manifest["items"]) - len(fit)
    snapshot = {
        "base_manifest_sha256": digest(baseline_raw),
        "reserved_manifest_sha256": digest(reserved_raw),
        "exporter_sha256": digest(Path(__file__).read_bytes()),
        "pilot_images_with_feedback": len(feedback),
        "feedback_matched_to_admitted_images": len(matched),
        "pilot_feedback_without_admitted_image": len(feedback.keys() - admitted.keys()),
        "dispositions": dict(dispositions),
        "fit_images": len(fit),
        "review_only_images": manifest["review_only_count"],
    }
    fingerprint = json.dumps(
        {"summary": snapshot, "admitted_items": manifest["items"]}, sort_keys=True, allow_nan=False
    ).encode()
    snapshot["sha256"] = digest(fingerprint)
    manifest["feedback_snapshot"] = snapshot
    manifest["dataset_version"] += "-feedback-" + snapshot["sha256"][:12]
    development_rows(manifest, labels, reserved)
    destination = (
        baseline_path.resolve().parent / f"manifest-feedback-{snapshot['sha256'][:12]}.json"
    )
    try:
        write_record(destination, manifest)
    except FileExistsError:
        if json.loads(destination.read_bytes()) != manifest:
            raise ValueError("The existing feedback snapshot differs")
    print(
        f"Matched {len(matched)} pilot feedback images. "
        f"{snapshot['pilot_feedback_without_admitted_image']} lacked an admitted copy. "
        f"{len(fit)} images eligible for fitting.",
        flush=True,
    )
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "pilot-db", "encoder", "artifact", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument(
        "--center-crop", action="store_true", help="Fit the center-crop scene model"
    )
    parser.add_argument(
        "--center-trim-divisor",
        type=int,
        help="With --center-crop, remove 1/divisor from each side",
    )
    args = parser.parse_args()
    if args.center_trim_divisor is not None and (
        not args.center_crop or not valid_trim_divisor(args.center_trim_divisor)
    ):
        parser.error("A trim divisor of at least 3 requires --center-crop")
    if args.artifact.resolve() == args.report.resolve() or any(
        path.exists() for path in (args.artifact, args.report)
    ):
        parser.error("Choose distinct new artifact and report paths")
    snapshot = feedback_manifest(args.manifest, args.pilot_db)
    train_scene(
        snapshot,
        RESERVED_MANIFEST,
        args.encoder,
        args.artifact,
        args.report,
        center_crop=args.center_crop,
        center_trim_divisor=args.center_trim_divisor,
    )


if __name__ == "__main__":
    main()
