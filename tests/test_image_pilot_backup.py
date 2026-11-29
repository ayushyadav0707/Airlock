"""Recover a reviewed image pilot record into a fresh, profile-bound store."""

import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from airlock.config import Actor, load_settings
from airlock.credentials import initialize
from airlock.domain import Outcome, Scenario, State
from airlock.exposure import interpret_exposure
from airlock.local_detector import exposure_identity, exposure_workflow_decision
from airlock.reviews import Reviews
from airlock.schema import image_pilot_history_schema, image_pilot_routing_schema_ready
from airlock.store import Store
from scripts.image_pilot_backup import backup, main, restore, sha256, validate_snapshot
from scripts.staging_service import prepare_auto_exposure_store


class ImagePilotBackupTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        registry = self.root / "revocations.json"
        initialize(registry)
        self.environment = {
            "AIRLOCK_IMAGE_PILOT": "1",
            "AIRLOCK_DATA_DIR": str(self.root / "data"),
            "AIRLOCK_REVOCATIONS_FILE": str(registry),
            "AIRLOCK_HEARTBEAT_FILE": str(self.root / "worker.json"),
            "AIRLOCK_AUTHOR_TOKEN": "a" * 40,
            "AIRLOCK_OPERATOR_TOKEN": "o" * 40,
            "AIRLOCK_REVIEWER_ONE_TOKEN": "r" * 40,
        }
        self.settings = load_settings(env=self.environment)

    def test_command_refuses_using_snapshot_path_as_runtime_or_revocation_lock(self):
        Store(self.settings)
        environment = {k: v for k, v in os.environ.items() if not k.startswith("AIRLOCK_")}
        with (
            patch.dict(os.environ, {**environment, **self.environment}, clear=True),
            patch("builtins.print"),
        ):
            for name in ("worker.json", "worker.json.supervisor.lock", "revocations.json.lock"):
                file = self.root / name
                self.assertEqual(main(["backup", "--file", str(file)]), 1)
                self.assertFalse(file.exists())

    def test_snapshot_restores_media_and_review_history_without_overwrite(self):
        store = Store(self.settings)
        stream = io.BytesIO()
        Image.new("RGB", (32, 32), "blue").save(stream, format="PNG")
        media = stream.getvalue()
        identifier = store.submit_image("author", media, Scenario.HOLD, "upload")
        claim = store.claim()
        outcome = Outcome(
            State.HELD,
            "LOCAL_SCORES_UNVALIDATED",
            evidence={
                **exposure_identity(self.settings, hashlib.sha256(media).hexdigest()),
                "width": 32,
                "height": 32,
                "detections": [],
                "prediction": {"label": "no_exposure_detected", "score": None},
            },
        )
        self.assertTrue(store.complete(claim, outcome))
        reviewer = Actor("reviewer-one", "reviewer")
        reviews = Reviews(store)
        (task,) = reviews.queue(reviewer)["items"]
        capability = "a" * 64
        acquired = reviews.claim(reviewer, task["id"], task["generation"], capability, "claim")
        reviews.rendition(reviewer, task["id"], capability, "reveal", "label-reveal", rendered=True)
        result = reviews.resolve(
            reviewer,
            task["id"],
            capability,
            "decision",
            {
                "generation": acquired["generation"],
                "revision": acquired["revision"],
                "base_decision_id": acquired["base_decision_id"],
                "verdict": "APPROVE",
                "reason": "HUMAN_DECISION",
                "training_label": "other",
            },
        )
        self.assertEqual(result["state"], "APPROVED")
        self.assertEqual(result["training_label"], "other")
        file = self.root / "snapshot.sqlite3"
        digest = backup(self.settings, file)
        self.assertEqual(digest, sha256(file))
        with self.assertRaises(ValueError):
            backup(self.settings, file)
        restored_settings = replace(self.settings, data_dir=self.root / "restored")
        with self.assertRaisesRegex(ValueError, "checksum"):
            restore(restored_settings, file, "0" * 64)
        self.assertFalse(restored_settings.data_dir.exists())
        self.assertEqual(restore(restored_settings, file, digest), digest)
        restored = Store(restored_settings)
        with store.connection() as source, restored.connection() as destination:
            self.assertEqual(list(source.iterdump()), list(destination.iterdump()))
            self.assertEqual(bytes(restored._row(destination, identifier)["media"]), media)
        with self.assertRaises(ValueError):
            restore(restored_settings, file, digest)
        self.assertEqual(digest, sha256(file))

    def test_mixed_policy_snapshot_refuses_missing_or_inconsistent_detector_evidence(self):
        stream = io.BytesIO()
        Image.new("RGB", (32, 32), "blue").save(stream, format="PNG")
        media = stream.getvalue()
        media_hash = hashlib.sha256(media).hexdigest()

        def evidence(settings, detections):
            return {
                **exposure_identity(settings, media_hash),
                "width": 32,
                "height": 32,
                "detections": detections,
                "prediction": interpret_exposure(detections, width=32, height=32),
            }

        def scan(store, key, expected):
            identifier = store.submit_image("author", media, Scenario.HOLD, key)
            payload = evidence(store.settings, [])
            outcome = exposure_workflow_decision(payload, store.settings)
            self.assertEqual(outcome, expected)
            self.assertTrue(store.complete(store.claim(), Outcome(*outcome, evidence=payload)))
            return identifier

        legacy = scan(Store(self.settings), "legacy", (State.HELD, "LOCAL_SCORES_UNVALIDATED"))
        auto_settings = load_settings(
            env={**self.environment, "AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE": "1"}
        )
        prepare_auto_exposure_store(auto_settings)
        automatic = scan(
            Store(auto_settings), "automatic", (State.APPROVED, "EXPOSURE_NOT_DETECTED")
        )
        reviewer = Actor("reviewer-one", "reviewer")
        reviews = Reviews(Store(auto_settings))
        self.assertEqual(reviews.approved_training_media(reviewer, automatic), media)
        reviews.record_approved_training_reveal(reviewer, automatic)
        self.assertEqual(
            reviews.label_approved_training_sample(reviewer, automatic, "other")["training_label"],
            "other",
        )
        file = self.root / "mixed.sqlite3"
        digest = backup(auto_settings, file)
        restored_settings = replace(self.settings, data_dir=self.root / "mixed-restored")
        self.assertEqual(restore(restored_settings, file, digest), digest)
        restored = Store(restored_settings)
        saved_labels = [
            entry for entry in restored.audit(automatic) if entry["event"] == "TRAINING_LABEL"
        ]
        self.assertEqual([entry["reason_codes"] for entry in saved_labels], [["other"]])
        with restored.connection() as connection:
            self.assertEqual(restored._row(connection, legacy)["state"], State.HELD)
            self.assertEqual(restored._row(connection, automatic)["state"], State.APPROVED)

        for identifier in (legacy, automatic):
            with self.subTest(missing_evidence=identifier):
                corrupt = self.root / f"missing-{identifier}.sqlite3"
                shutil.copyfile(file, corrupt)
                with closing(sqlite3.connect(corrupt)) as data, data:
                    data.execute("DROP TRIGGER evidence_no_delete")
                    data.execute(
                        """DELETE FROM scan_evidence WHERE decision_id IN (
                               SELECT id FROM decision_history WHERE submission_id=?
                           )""",
                        (identifier,),
                    )
                with self.assertRaises(ValueError):
                    validate_snapshot(corrupt, auto_settings)

        corrupt = self.root / "incorrect-approval.sqlite3"
        shutil.copyfile(file, corrupt)
        incompatible = evidence(
            auto_settings, [{"class": "BUTTOCKS_EXPOSED", "score": 0.99, "box": [1, 1, 20, 20]}]
        )
        with closing(sqlite3.connect(corrupt)) as data, data:
            data.execute("DROP TRIGGER evidence_no_update")
            data.execute(
                """UPDATE scan_evidence SET payload=? WHERE decision_id IN (
                       SELECT id FROM decision_history WHERE submission_id=?
                   )""",
                (json.dumps(incompatible), automatic),
            )
        with self.assertRaisesRegex(ValueError, "does not match detector evidence"):
            validate_snapshot(corrupt, auto_settings)

    def test_low_score_approval_upgrades_and_backs_up_previous_automatic_schema(self):
        current = load_settings(env={**self.environment, "AIRLOCK_IMAGE_PILOT_AUTO_EXPOSURE": "1"})
        (historical_hash,) = (
            config_hash
            for config_hash, routing in current.image_pilot_auto_profiles.items()
            if routing.reject_min_score == 0.35 and routing.approve_below_score is None
        )
        historical = current.image_pilot_profile(historical_hash)
        prior_schema = image_pilot_history_schema().replace(
            " OR (target='APPROVED' AND reason='EXPOSURE_BELOW_REVIEW_THRESHOLD')", ""
        )
        self.assertNotEqual(prior_schema, image_pilot_history_schema())
        with (
            patch("airlock.schema.image_pilot_history_schema", return_value=prior_schema),
            patch("airlock.store.image_pilot_history_schema", return_value=prior_schema),
        ):
            original = Store(historical)
        with original.connection() as connection:
            self.assertFalse(image_pilot_routing_schema_ready(connection))

        stream = io.BytesIO()
        Image.new("RGB", (32, 32), "blue").save(stream, format="PNG")
        media = stream.getvalue()

        def scan(store, key, score, expected):
            identifier = store.submit_image("author", media, Scenario.HOLD, key)
            claim = store.claim()
            self.assertIsNotNone(claim)
            detections = [
                {"class": "MALE_GENITALIA_EXPOSED", "box": [1, 1, 20, 20], "score": score}
            ]
            payload = {
                **exposure_identity(store.settings, claim.media_sha256),
                "width": 32,
                "height": 32,
                "detections": detections,
                "prediction": interpret_exposure(detections, width=32, height=32),
            }
            outcome = exposure_workflow_decision(payload, store.settings)
            self.assertEqual(outcome, expected)
            self.assertTrue(store.complete(claim, Outcome(*outcome, evidence=payload)))
            return identifier

        held = scan(original, "old-hold", 0.286, (State.HELD, "LOCAL_SCORES_UNVALIDATED"))
        rejected = scan(original, "old-reject", 0.590, (State.REJECTED, "EXPOSURE_DETECTED"))
        old_records = {
            sid: (original.get(sid, "author"), original.audit(sid)) for sid in (held, rejected)
        }

        prepare_auto_exposure_store(current)
        prepare_auto_exposure_store(current)
        (prior_snapshot,) = self.root.glob("before-exposure-routing-*.sqlite3")
        validate_snapshot(prior_snapshot, self.settings)
        upgraded = Store(current)
        with upgraded.connection() as connection:
            self.assertTrue(image_pilot_routing_schema_ready(connection))
        for sid, (status, audit) in old_records.items():
            self.assertEqual(upgraded.get(sid, "author"), status)
            self.assertEqual(upgraded.audit(sid), audit)

        approved = scan(
            upgraded, "new-approve", 0.286, (State.APPROVED, "EXPOSURE_BELOW_REVIEW_THRESHOLD")
        )
        file = self.root / "weak-approval.sqlite3"
        digest = backup(current, file)
        restored_settings = replace(current, data_dir=self.root / "weak-approval-restored")
        self.assertEqual(restore(restored_settings, file, digest), digest)
        restored = Store(restored_settings)
        status = restored.get(approved, "author")
        self.assertEqual(status, upgraded.get(approved, "author"))
        self.assertEqual(status["reason_codes"], ["EXPOSURE_BELOW_REVIEW_THRESHOLD"])
        self.assertEqual(
            status["detector_prediction"], {"label": "possible_exposure", "score": 0.286}
        )
        with restored.connection() as connection:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "image pilot media stays private"):
                connection.execute(
                    "UPDATE submissions SET state='PUBLISHED' WHERE id=?", (approved,)
                )
