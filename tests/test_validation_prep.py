"""Preparation integrity checks with metadata and explicitly synthetic outcomes only."""

import copy
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.validation_prep import (
    ROOT,
    configuration,
    load_json,
    prepare,
    synthetic_summary,
    write_packet,
)
from tests.test_phase0 import row


class ValidationPreparationTests(unittest.TestCase):
    def setUp(self):
        self.config = configuration()
        self.rows = [row("one"), row("two"), row("three")]

    def outcomes(
        self, labels=("ALLOW", "VIOLATION", None), verdicts=("APPROVE", "HOLD", "APPROVE")
    ):
        return [
            {"item_id": r["item_id"], "synthetic_label": label, "verdict": verdict}
            for r, label, verdict in zip(self.rows, labels, verdicts)
        ]

    def summary(self, outcomes=None, rows=None, complete=None, held=None):
        return synthetic_summary(
            rows or self.rows,
            complete or self.rows,
            held or set(),
            outcomes if outcomes is not None else self.outcomes(),
            self.config,
        )

    def test_blank_packets_are_score_free_and_deterministic(self):
        before = copy.deepcopy(self.rows)
        packet = prepare(self.rows, self.rows, set(), self.config)
        self.assertEqual(packet, prepare(self.rows, self.rows, set(), self.config))
        self.assertEqual(self.rows, before)
        for number in (1, 2):
            rows = packet[f"blank-pass-{number}.json"]
            self.assertEqual({r["item_id"] for r in rows}, {r["item_id"] for r in self.rows})
            for record in rows:
                self.assertEqual(set(record), {"item_id", "label", "skipped", "viewing_complete"})
                self.assertIsNone(record["label"])
                self.assertFalse(record["viewing_complete"])
        self.assertFalse(packet["preparation.json"]["real_labeling_or_confirmation_authorized"])

    def test_no_media_is_opened_to_prepare_templates(self):
        rows = [row("one", fixture_path="not-an-opened-image.ppm")]
        with patch.object(Path, "open", side_effect=AssertionError("No media reads")):
            self.assertIn("blank-pass-1.json", prepare(rows, rows, set(), self.config))

    def test_scores_prior_labels_and_unknown_inventory_columns_refused(self):
        for field in ("score", "model_result", "initial_labels", "caption", "label", "unknown"):
            rows = [row("one", **{field: "not allowed"})]
            with self.subTest(field=field), self.assertRaises(ValueError):
                prepare(rows, rows, set(), self.config)

    def test_locked_subset_refused_entirely_before_outcome_join(self):
        rows = [row("one"), row("two", "test_locked")]
        with self.assertRaisesRegex(ValueError, "Locked"):
            synthetic_summary(rows, rows, set(), [], self.config)

    def test_complete_inventory_and_declared_sources_required(self):
        complete = self.rows + [row("held", "test_locked", source_id="reserved")]
        packet = prepare(self.rows, complete, {"reserved"}, self.config)
        self.assertEqual(len(packet["blank-pass-1.json"]), 3)
        with self.assertRaises(ValueError):
            prepare(self.rows, self.rows, {"reserved"}, self.config)
        changed = copy.deepcopy(self.rows)
        changed[0]["dataset_version"] = "different"
        with self.assertRaises(ValueError):
            prepare(changed, complete, {"reserved"}, self.config)
        with self.assertRaises(ValueError):
            prepare(self.rows, [], set(), self.config)

    def test_cluster_cross_split_and_whole_inventory_leakage_refused(self):
        rows = [row("a", origin_group="shared"), row("b", "validation", origin_group="shared")]
        with self.assertRaisesRegex(ValueError, "crosses"):
            prepare(rows, rows, set(), self.config)

    def test_outcomes_must_cover_every_item_without_duplicates(self):
        original = self.outcomes()
        for outcomes in (
            original[:-1],
            original + [original[0]],
            original + [{"item_id": "other", "synthetic_label": "ALLOW", "verdict": "HOLD"}],
        ):
            with self.subTest(outcomes=outcomes), self.assertRaises(ValueError):
                self.summary(outcomes)

    def test_unknown_labels_rejection_and_score_fields_fail_closed(self):
        for key, value in (
            ("verdict", "REJECT"),
            ("verdict", "APPROVED"),
            ("synthetic_label", True),
            ("synthetic_label", "unknown"),
            ("score", 0.5),
        ):
            outcomes = self.outcomes()
            outcomes[0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.summary(outcomes)

    def test_unresolved_is_retained_and_no_confidence_or_gate_claim(self):
        result = self.summary()
        self.assertEqual(result["unresolved_retained"], 1)
        self.assertEqual(
            result["census_identification_bounds_only"]["approved_contamination_upper"]["value"],
            0.5,
        )
        self.assertIsNone(result["confidence_intervals"])
        self.assertFalse(result["real_study_can_run"])
        self.assertFalse(result["automatic_rejection_enabled"])
        self.assertEqual(result["ml_result_state"], "Untested")

    def test_missing_class_and_no_approval_are_unavailable_not_zero(self):
        result = self.summary(self.outcomes(labels=("ALLOW",) * 3, verdicts=("HOLD",) * 3))
        self.assertTrue(result["missing_resolved_class"])
        bounds = result["census_identification_bounds_only"]
        self.assertIsNone(bounds["approved_contamination_upper"]["value"])
        self.assertIsNone(bounds["missed_violation_rate_upper"]["value"])

    def test_census_bound_matches_exhaustive_unresolved_assignments(self):
        # Expected worst numerator comes from every feasible labeling, not helper code.
        for verdicts in itertools.product(("APPROVE", "HOLD"), repeat=3):
            result = self.summary(self.outcomes(labels=(None,) * 3, verdicts=verdicts))
            approved = verdicts.count("APPROVE")
            fractions = []
            misses = []
            for labels in itertools.product(("ALLOW", "VIOLATION"), repeat=3):
                wrong = sum(y == "VIOLATION" and v == "APPROVE" for y, v in zip(labels, verdicts))
                if approved:
                    fractions.append(wrong / approved)
                misses.append(1000000 * wrong / 3)
            bounds = result["census_identification_bounds_only"]
            if fractions:
                self.assertEqual(bounds["approved_contamination_upper"]["value"], max(fractions))
            else:
                self.assertIsNone(bounds["approved_contamination_upper"]["value"])
            self.assertAlmostEqual(
                bounds["misses_per_million_total_items_upper"]["value"], max(misses)
            )

    def test_strict_json_bounds_duplicates_and_nonfinite_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.json"
            for content in (
                b'{"id":1,"id":2}',
                b'{"value":NaN}',
                b'{"value":1e999}',
                b"not json",
                b"\xff",
            ):
                path.write_bytes(content)
                with self.subTest(content=content), self.assertRaises(ValueError):
                    load_json(path, 65536)
            path.write_bytes(b"x" * 20)
            with self.assertRaisesRegex(ValueError, "size"):
                load_json(path, 10)

    def test_row_caps_and_configuration_mode_cannot_be_widened(self):
        with self.assertRaises(ValueError):
            prepare(self.rows, self.rows, set(), {**self.config, "max_rows": 1})
        for key, value in (
            ("mode", "confirmatory"),
            ("max_rows", 257),
            ("seed", True),
            ("max_metadata_bytes", 65537),
        ):
            config = {k: v for k, v in self.config.items() if k != "configuration_sha256"}
            config[key] = value
            with (
                self.subTest(key=key),
                patch.object(Path, "read_bytes", return_value=json.dumps(config).encode()),
                self.assertRaises(ValueError),
            ):
                configuration()

    def test_exclusive_packet_writer_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "packet"
            packet = prepare(self.rows, self.rows, set(), self.config)
            write_packet(path, packet)
            before = {p.name: p.read_bytes() for p in path.iterdir()}
            with self.assertRaises(FileExistsError):
                write_packet(path, packet)
            self.assertEqual({p.name: p.read_bytes() for p in path.iterdir()}, before)
            manifest = json.loads((path / "packet-manifest.json").read_bytes())
            self.assertEqual(set(manifest["files"]), set(packet))

    def test_reparse_output_path_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            original = Path.lstat

            def reparse(path, *args, **kwargs):
                value = original(path, *args, **kwargs)
                return (
                    SimpleNamespace(st_file_attributes=1024, st_mode=value.st_mode)
                    if path == parent
                    else value
                )

            with (
                patch.object(Path, "lstat", reparse),
                self.assertRaisesRegex(ValueError, "reparse"),
            ):
                write_packet(parent / "packet", {"safe.json": {}})
            self.assertEqual(list(parent.iterdir()), [])

    def test_real_cli_rehearsal_and_locked_refusal_without_output(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            output = parent / "packet"
            command = [sys.executable, "-m", "scripts.validation_prep"]
            good = subprocess.run(
                command + ["rehearse", "--output", str(output)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(good.returncode, 0, good.stderr)
            result = json.loads((output / "synthetic-report.json").read_bytes())
            self.assertFalse(result["real_study_can_run"])
            metadata = parent / "locked.json"
            metadata.write_text(json.dumps([row("one", "test_locked")]), encoding="utf8")
            bad = subprocess.run(
                command
                + [
                    "blank-packet",
                    str(metadata),
                    "--complete-inventory",
                    str(metadata),
                    "--output",
                    str(parent / "denied"),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad.returncode, 2)
            self.assertNotIn("test_locked", bad.stderr)
            self.assertFalse((parent / "denied").exists())

    def test_bad_output_names_and_nonfinite_output_refuse_before_directory_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "packet"
            for packet in (
                {"../outside.json": {}},
                {"packet-manifest.json": {}},
                {"safe.json": float("nan")},
                {},
            ):
                with self.assertRaises(ValueError):
                    write_packet(destination, packet)
                self.assertFalse(destination.exists())
