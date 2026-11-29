"""Stage A idle closure and retention deadlines."""

import unittest

from scripts.stage_a_retention import plan_retention

DEFAULTS = {"last_activity_at": "2026-11-24T12:00:00Z", "idle_days": 30, "retention_days": 90}


class StageARetentionTests(unittest.TestCase):
    def test_earlier_recorded_closure_starts_retention(self) -> None:
        self.assertEqual(
            plan_retention(**DEFAULTS, closure_at="2026-12-01T12:00:00Z"),
            {
                "idle_closure_due_at": "2026-12-24T12:00:00Z",
                "retention_anchor_at": "2026-12-01T12:00:00Z",
                "retention_due_at": "2027-03-01T12:00:00Z",
            },
        )

    def test_absent_boundary_or_late_closure_uses_idle_deadline(self) -> None:
        for closure in (None, "2026-12-24T12:00:00Z", "2026-12-24T12:00:01Z"):
            with self.subTest(closure=closure):
                self.assertEqual(
                    plan_retention(**DEFAULTS, closure_at=closure),
                    {
                        "idle_closure_due_at": "2026-12-24T12:00:00Z",
                        "retention_anchor_at": "2026-12-24T12:00:00Z",
                        "retention_due_at": "2027-03-24T12:00:00Z",
                    },
                )

    def test_impossible_or_noncanonical_times_refuse(self) -> None:
        for override in (
            {"last_activity_at": "2026-11-24T12:00:00"},
            {"last_activity_at": "2026-11-24T12:00:00+05:30"},
            {"last_activity_at": "2026-11-24T12:00:00+00:00"},
            {"last_activity_at": "2026-02-29T12:00:00Z"},
            {"last_activity_at": None},
            {"last_activity_at": "9999-12-24T12:00:00Z"},
            {"closure_at": ""},
            {"closure_at": "2026-11-24T11:59:59Z"},
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                plan_retention(**(DEFAULTS | override))

    def test_nonpositive_or_nonnumeric_periods_refuse(self) -> None:
        for field in ("idle_days", "retention_days"):
            for invalid in (True, 0, -1, 1.5, "30"):
                with self.subTest(field=field, invalid=invalid), self.assertRaises(ValueError):
                    plan_retention(**(DEFAULTS | {field: invalid}))
