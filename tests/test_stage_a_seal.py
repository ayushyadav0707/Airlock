"""Exercise the proposed scoring preflight on disposable labeling fixtures."""

import tempfile
import unittest
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock

from airlock.labeling import LabelError, LabelStore, sha
from scripts.validation_prep import encoded
from tests.labeling_recovery_smoke import restore, snapshot
from tests.test_labeling_workspace import Clock


def seal_binding(export: dict) -> dict[str, str]:
    return {
        "context_sha256": sha(encoded(export["context"])),
        "final_seal_sha256": export["seals"]["final"]["seal_sha256"],
        "ledger_head_sha256": export["ledger_head_sha256"],
    }


def fixture_scoring_preflight(
    store: LabelStore, expected: dict[str, str], after_preflight: Callable[[], None]
) -> None:
    # Export replays the current event history and validates the final seal.
    export = store.export()
    context = export["context"]
    if (
        context["mode"] != "admitted_fixture_practice_only"
        or export["study_authorized"] is not False
    ):
        raise LabelError("PRACTICE_ONLY")
    inventory = context["inventory"]
    records = export["effective_records"]
    enrolled = export["fixed_denominator"]
    inventory_ids = {row["item_id"] for row in inventory}
    record_ids = {row["item_id"] for row in records}
    if not (
        enrolled > 0
        and len(inventory) == len(records) == len(inventory_ids) == enrolled
        and inventory_ids == record_ids
    ):
        raise LabelError("ENROLLMENT_MISMATCH")
    if any(row["validity_status"] != "valid" for row in records):
        raise LabelError("EXPOSURE_REQUIRES_REVIEW")
    if seal_binding(export) != expected:
        raise LabelError("SEAL_BINDING_MISMATCH")
    if 10 * sum(row["label"] is None for row in records) > enrolled:
        raise LabelError("NULL_LABEL_LIMIT_EXCEEDED")
    after_preflight()


class StageASealTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve(strict=True)
        self.clock = Clock()
        self.practice = LabelStore(self.directory / "practice", clock=self.clock)
        self.sequence = 0
        self.scoring = Mock()

    def event(self, kind: str, **payload: object) -> None:
        self.sequence += 1
        self.practice.perform(kind, payload, f"{self.sequence:032x}")

    def record_pass(self, skip: str | None = None) -> None:
        while item := self.practice.status()["item_id"]:
            skipped = item == skip
            if not skipped:
                self.event("reveal", item_id=item)
            self.event(
                "record",
                item_id=item,
                label=None if skipped else "ALLOW",
                policy_rule=[] if skipped else ["4"],
                ambiguous=False,
                skipped=skipped,
                viewing_complete=not skipped,
            )
        self.event("seal")

    def adjudicate(self, skip: str | None = None) -> None:
        while item := self.practice.status()["item_id"]:
            skipped = item == skip
            if not skipped:
                self.event("reveal", item_id=item)
            self.event(
                "adjudicate",
                item_id=item,
                label=None if skipped else "ALLOW",
                policy_rule=[] if skipped else ["4"],
                viewing_complete=not skipped,
            )

    def start_second_pass(self) -> None:
        self.clock.at += timedelta(days=self.practice.config["minimum_gap_days"])
        self.event("start")

    def finish(self, skip: str | None = None) -> dict:
        self.event("start")
        self.record_pass(skip)
        self.start_second_pass()
        self.record_pass(skip)
        self.adjudicate(skip)
        self.event("seal")
        return self.practice.export()

    def assert_refused(self, reason: str, expected: dict[str, str]) -> None:
        with self.assertRaisesRegex(LabelError, f"^{reason}$"):
            fixture_scoring_preflight(self.practice, expected, self.scoring)
        self.scoring.assert_not_called()

    def test_missing_final_seal_refuses_even_after_all_adjudication_answers(self) -> None:
        self.assert_refused("FINAL_SEAL_REQUIRED", {})
        self.event("start")
        self.assert_refused("FINAL_SEAL_REQUIRED", {})
        self.record_pass()
        self.assert_refused("FINAL_SEAL_REQUIRED", {})
        self.start_second_pass()
        self.record_pass()
        self.assert_refused("FINAL_SEAL_REQUIRED", {})
        self.adjudicate()
        self.assert_refused("FINAL_SEAL_REQUIRED", {})
        self.event("seal")
        fixture_scoring_preflight(self.practice, seal_binding(self.practice.export()), self.scoring)
        self.scoring.assert_called_once_with()

    def test_changed_binding_refuses_before_callback(self) -> None:
        expected = seal_binding(self.finish())
        for field in expected:
            with self.subTest(field=field):
                self.assert_refused("SEAL_BINDING_MISMATCH", {**expected, field: "0" * 64})

    def test_new_ledger_head_requires_a_current_binding(self) -> None:
        before = self.finish()
        self.clock.at += timedelta(seconds=1)
        self.event(
            "exposure",
            item_id=before["effective_records"][0]["item_id"],
            occurred_at=self.clock().isoformat(),
        )
        after = self.practice.export()
        self.assertEqual(before["seals"], after["seals"])
        self.assert_refused("SEAL_BINDING_MISMATCH", seal_binding(before))
        fixture_scoring_preflight(self.practice, seal_binding(after), self.scoring)
        self.scoring.assert_called_once_with()

    def test_discovered_prior_exposure_refuses_even_with_a_current_binding(self) -> None:
        before = self.finish()
        self.event(
            "exposure",
            item_id=before["effective_records"][0]["item_id"],
            occurred_at=before["seals"]["pass1"]["manifest"]["sealed_at"],
        )
        after = self.practice.export()
        self.assertEqual(before["seals"], after["seals"])
        self.assertEqual(before["fixed_denominator"], after["fixed_denominator"])
        self.assertIsNone(after["effective_records"][0]["label"])
        self.assert_refused("EXPOSURE_REQUIRES_REVIEW", seal_binding(after))

    def test_retained_skip_triggers_pause_on_fixed_enrollment(self) -> None:
        first = self.practice.context["inventory"][0]["item_id"]
        export = self.finish(skip=first)
        self.assertEqual(export["fixed_denominator"], len(export["context"]["inventory"]))
        self.assertEqual(len(export["effective_records"]), export["fixed_denominator"])
        self.assertEqual(sum(row["label"] is None for row in export["effective_records"]), 1)
        self.assert_refused("NULL_LABEL_LIMIT_EXCEEDED", seal_binding(export))

    def test_restoring_older_backup_does_not_bypass_a_recorded_exposure(self) -> None:
        original = self.finish()
        earlier_path = self.directory / "earlier.sqlite3"
        earlier_manifest = snapshot(self.practice, earlier_path, self.directory)
        earlier_copy = restore(
            earlier_path, earlier_manifest, self.directory / "earlier", self.directory, self.clock
        )
        fixture_scoring_preflight(earlier_copy, seal_binding(original), self.scoring)
        self.scoring.assert_called_once_with()
        self.scoring.reset_mock()

        item = original["effective_records"][0]["item_id"]
        self.clock.at += timedelta(seconds=1)
        self.event(
            "exposure",
            item_id=item,
            occurred_at=original["seals"]["pass1"]["manifest"]["sealed_at"],
        )
        current = self.practice.export()
        expected = seal_binding(current)
        with self.assertRaisesRegex(LabelError, "^SEAL_BINDING_MISMATCH$"):
            fixture_scoring_preflight(earlier_copy, expected, self.scoring)
        self.scoring.assert_not_called()

        latest_path = self.directory / "latest.sqlite3"
        latest_manifest = snapshot(self.practice, latest_path, self.directory)
        latest_copy = restore(
            latest_path, latest_manifest, self.directory / "latest", self.directory, self.clock
        )
        recovered = latest_copy.export()
        self.assertEqual(recovered["seals"], original["seals"])
        self.assertEqual(recovered["fixed_denominator"], original["fixed_denominator"])
        effective = next(row for row in recovered["effective_records"] if row["item_id"] == item)
        self.assertIsNone(effective["label"])
        with self.assertRaisesRegex(LabelError, "^EXPOSURE_REQUIRES_REVIEW$"):
            fixture_scoring_preflight(latest_copy, expected, self.scoring)
        self.scoring.assert_not_called()
