"""Bounded fixture-load planning and idempotency assertions refuse unsafe inputs."""

import math
import tempfile
import unittest
from pathlib import Path

import yaml

from airlock.config import ROOT
from scripts.load_acceptance import (
    EXPECTED,
    AcceptanceError,
    percentile,
    read_config,
    unique_uploads,
)


class LoadAcceptanceTests(unittest.TestCase):
    def test_nearest_rank_percentiles_use_actual_denominator(self):
        self.assertEqual(percentile([9, 1, 3, 7], 0.5), 3)
        self.assertEqual(percentile([9, 1, 3, 7], 0.95), 9)
        self.assertEqual(percentile([2], 0.95), 2)
        for values, fraction in (
            ([], 0.5),
            ([1], 0),
            ([1], math.nan),
            ([math.inf], 0.5),
            ([-1], 0.5),
            ([True], 0.5),
            (["not-numeric"], 0.5),
            ([1], True),
        ):
            with self.assertRaises(ValueError):
                percentile(values, fraction)

    def test_config_refuses_unbounded_work_and_duplicate_keys(self):
        original = yaml.safe_load((ROOT / "configs/load_acceptance.yaml").read_bytes())
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "load.yaml"
            for field, value in (
                ("concurrency", 1000),
                ("copies_per_upload", True),
                ("drain_timeout_seconds", math.inf),
                ("authors", 3),
                ("scenarios", ["approve"]),
            ):
                path.write_text(yaml.safe_dump({**original, field: value}), encoding="utf8")
                with self.assertRaises(ValueError):
                    read_config(path)
            path.write_text("schema_version: 1\nschema_version: 1\n", encoding="utf8")
            with self.assertRaises(ValueError):
                read_config(path)

    def rows(self):
        return [
            (author, scenario, f"{author}-{scenario}", 202)
            for author in range(2)
            for scenario in EXPECTED
            for _ in range(3)
        ]

    def test_duplicate_identity_and_owner_collisions_are_detected(self):
        self.assertEqual(len(unique_uploads(self.rows(), 3)), 10)
        rows = self.rows()
        rows[0] = (0, "approve", "wrong-duplicate-id", 202)
        with self.assertRaisesRegex(AcceptanceError, "DUPLICATE_SUBMISSION_CREATED"):
            unique_uploads(rows, 3)
        rows = [(a, s, s, status) for a, s, _, status in self.rows()]
        with self.assertRaisesRegex(AcceptanceError, "AUTHOR_OR_SCENARIO_ID_COLLISION"):
            unique_uploads(rows, 3)
        with self.assertRaises(AcceptanceError):
            unique_uploads(self.rows()[:-1], 3)

    def test_failed_upload_cannot_be_hidden_by_successful_retries(self):
        rows = self.rows()
        rows[0] = (0, "approve", "", 503)
        with self.assertRaisesRegex(AcceptanceError, "UPLOAD_REQUEST_FAILED"):
            unique_uploads(rows, 3)


if __name__ == "__main__":
    unittest.main()
