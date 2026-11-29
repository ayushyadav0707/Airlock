"""Evidence-integrity tests on harmless metadata only."""

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.phase0 import (
    blind_packet,
    clusters,
    development_only,
    fixtures,
    held_out_sources_from_gate,
    validate,
    write_json,
)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/phase0.py"


def row(item: str, split: str = "train", **changes: object) -> dict:
    value = {
        "item_id": item,
        "dataset_id": "safe",
        "dataset_version": "v1",
        "source_id": "source",
        "media_sha256": hashlib.sha256(item.encode()).hexdigest(),
        "origin_group": None,
        "near_duplicate_group": None,
        "video_id": None,
        "split": split,
    }
    value.update(changes)
    return value


class Phase0Tests(unittest.TestCase):
    def run_cli(self, *arguments: object, cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *(str(arg) for arg in arguments)],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_transitive_dependency_cannot_cross_splits(self) -> None:
        rows = [
            row("a", origin_group="creator"),
            row("b", origin_group="creator", video_id="video"),
            row("c", "validation", video_id="video"),
        ]
        self.assertEqual(clusters(rows), [["a", "b", "c"]])
        with self.assertRaisesRegex(ValueError, "crosses"):
            validate(rows)

    def test_missing_groups_do_not_join_unrelated_items(self) -> None:
        self.assertEqual(validate([row("a"), row("b", "validation")]), [["a"], ["b"]])

    def test_identical_file_hashes_cannot_cross_splits(self) -> None:
        rows = [row("a"), row("b", "calibration", media_sha256=row("a")["media_sha256"])]
        with self.assertRaisesRegex(ValueError, "crosses"):
            validate(rows)

    def test_source_isolation_and_locked_development_refusal(self) -> None:
        with self.assertRaisesRegex(ValueError, "Held-out"):
            validate([row("a")], held_out_sources={"source"})
        with self.assertRaisesRegex(ValueError, "Locked"):
            development_only([row("a", "test_locked")], held_out_sources=set())

    def test_score_and_prior_label_inputs_rejected(self) -> None:
        for field in ("score", "model_output", "initial_labels", "caption", "unknown"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "columns"):
                blind_packet([row("a", **{field: "secret"})])
        self.assertEqual(blind_packet([row("a")]), [{"item_id": "a"}])

    def test_inventory_identity_and_split_fail_closed(self) -> None:
        invalid = [
            [row("a"), row("a")],
            [row("a", "typo")],
            [row("a", media_sha256="fake")],
            [],
            [row("a", source_id="")],
            ["invalid"],
            {"not": "an inventory"},
        ]
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                validate(copy.deepcopy(rows))

    def test_fixture_reproduction_and_no_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory) / "a", Path(directory) / "b"
            fixtures(first)
            fixtures(second)
            self.assertEqual(
                {p.name: p.read_bytes() for p in first.iterdir()},
                {p.name: p.read_bytes() for p in second.iterdir()},
            )
            with self.assertRaises(FileExistsError):
                fixtures(first)

    def test_declared_source_typo_rejected_for_complete_inventory(self) -> None:
        with self.assertRaisesRegex(ValueError, "absent"):
            validate([row("a")], held_out_sources={"typo"})

    def test_development_subset_excludes_declared_sources(self) -> None:
        complete = [row("a"), row("held", "test_locked", source_id="held-out")]
        development_only([row("a")], held_out_sources={"held-out"}, complete_inventory=complete)
        with self.assertRaisesRegex(ValueError, "Held-out"):
            development_only([row("a", source_id="held-out")], held_out_sources={"held-out"})

    def test_non_string_split_has_explicit_error(self) -> None:
        for value in ([], {}, None, 1):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Unknown split"):
                validate([row("a", split=value)])

    def test_identifiers_reject_noncanonical_or_placeholder_values(self) -> None:
        for field in ("item_id", "source_id", "origin_group", "near_duplicate_group", "video_id"):
            for value in (" padded", "padded ", "MixedCase", "unknown", "", 1):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    validate([row("a", **{field: value})])

    def test_shared_dependency_connects_across_sources(self) -> None:
        with self.assertRaisesRegex(ValueError, "crosses"):
            validate(
                [
                    row("a", origin_group="shared", source_id="one"),
                    row("b", "validation", origin_group="shared", source_id="two"),
                ]
            )

    def test_fixture_path_is_filename_only(self) -> None:
        for value in ("../../etc/passwd", "../a.ppm", "a/b.ppm", r"a\b.ppm", "C:a.ppm", None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "fixture_path"):
                validate([row("a", fixture_path=value)])

    def test_packet_syntax_check_does_not_promise_semantic_opacity(self) -> None:
        self.assertEqual(blind_packet([row("score-0.93")]), [{"item_id": "score-0.93"}])

    def test_json_bytes_are_lf_on_every_platform(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            write_json(path, {"a": [1]})
            self.assertEqual(path.read_bytes(), b'{\n  "a": [\n    1\n  ]\n}\n')
            generated = Path(directory) / "fixtures"
            fixtures(generated)
            for fixture in generated.glob("*.json"):
                self.assertNotIn(b"\r", fixture.read_bytes())

    def test_partial_generation_is_cleaned_up(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "fixtures"
            original_write = write_json
            calls = 0

            def fail_second(path: Path, data: object) -> None:
                nonlocal calls
                calls += 1
                if calls == 2:
                    path.write_bytes(b"partial")
                    raise OSError("simulated disk failure")
                original_write(path, data)

            with patch("scripts.phase0.write_json", side_effect=fail_second):
                with self.assertRaisesRegex(OSError, "simulated"):
                    fixtures(output)
            self.assertFalse(output.exists())
            fixtures(output)

    def test_checked_in_fixtures_match_generated_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            generated = Path(directory) / "fixtures"
            fixtures(generated)
            checked_in = ROOT / "tests/fixtures/phase0_colors"
            self.assertEqual(
                {path.name: path.read_bytes() for path in generated.iterdir()},
                {path.name: path.read_bytes() for path in checked_in.iterdir()},
            )

    def test_gate_source_declarations_and_cli_override(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            inventory = folder / "inventory.json"
            inventory.write_text(json.dumps([row("a")]), encoding="utf-8")
            gate = folder / "sources.yaml"
            gate.write_text(
                "data:\n  held_out_source:\n    available: true\n    source_ids: [held-out]\n",
                encoding="utf-8",
            )
            self.assertEqual(held_out_sources_from_gate(gate), {"held-out"})
            complete = folder / "complete.json"
            write_json(complete, [row("a"), row("held", "test_locked", source_id="held-out")])
            good = self.run_cli(
                "check",
                inventory,
                "--gate-file",
                gate,
                "--development-only",
                "--complete-inventory",
                complete,
                cwd=folder,
            )
            self.assertEqual(good.returncode, 0, good.stderr)
            bad = self.run_cli(
                "check",
                inventory,
                "--gate-file",
                gate,
                "--held-out-source",
                "typo",
                "--development-only",
                cwd=folder,
            )
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("exactly match", bad.stderr)
            self.assertNotIn("Traceback", bad.stderr)

    def test_development_subset_requires_complete_inventory_with_held_out_sources(self) -> None:
        with self.assertRaisesRegex(ValueError, "require a complete inventory"):
            development_only([row("a")], held_out_sources={"held-out"})

    def test_omitted_held_out_dependency_cannot_hide_in_development(self) -> None:
        dev = row("a", origin_group="shared-origin")
        held = row("held", "test_locked", source_id="held-out", origin_group="shared-origin")
        with self.assertRaisesRegex(ValueError, "crosses"):
            development_only([dev], held_out_sources={"held-out"}, complete_inventory=[dev, held])
        independent = row("a", origin_group="independent")
        with self.assertRaisesRegex(ValueError, "match"):
            development_only(
                [dev], held_out_sources={"held-out"}, complete_inventory=[independent, held]
            )

    def test_duplicate_yaml_keys_and_gate_ids_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            gate = Path(directory) / "sources.yaml"
            cases = (
                "data:\n  held_out_source: {source_ids: [held-out]}\n  held_out_source: {source_ids: []}\n",
                "data: {held_out_source: {source_ids: [held-out], source_ids: []}}",
                "data: {held_out_source: {source_ids: [held-out, held-out]}}",
                "data: {held_out_source: {available: true, source_ids: []}}",
            )
            for text in cases:
                gate.write_text(text, encoding="utf-8")
                with self.subTest(text=text), self.assertRaises(ValueError):
                    held_out_sources_from_gate(gate)
            gate.write_text(
                "data: {held_out_source: {available: false, source_ids: [held-out]}}",
                encoding="utf-8",
            )
            self.assertEqual(held_out_sources_from_gate(gate), {"held-out"})

    def test_cli_complete_inventory_absent_declared_source_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            inventory, gate = folder / "inventory.json", folder / "sources.yaml"
            write_json(inventory, [row("a")])
            gate.write_text("data: {held_out_source: {source_ids: [held-out]}}", encoding="utf-8")
            result = self.run_cli("check", inventory, "--gate-file", gate, cwd=folder)
            self.assertEqual(result.returncode, 1)
            self.assertIn("absent", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_cleanup_failure_preserves_foreign_files_and_notes_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "fixtures"

            def fail_with_foreign_file(path: Path, data: object) -> None:
                (path.parent / "foreign.txt").write_bytes(b"preserve")
                raise OSError("simulated failure")

            with patch("scripts.phase0.write_json", side_effect=fail_with_foreign_file):
                with self.assertRaises(OSError) as caught:
                    fixtures(output)
            self.assertEqual((output / "foreign.txt").read_bytes(), b"preserve")
            self.assertTrue(
                any("cleanup incomplete" in note for note in caught.exception.__notes__)
            )

    def test_fixtures_need_no_site_packages(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, "-S", str(SCRIPT), "fixtures", str(Path(directory) / "fixtures")],
                cwd=directory,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_malformed_gate_declarations_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            gate = Path(directory) / "sources.yaml"
            for text in (
                "[]",
                "data: null",
                "data: {held_out_source: []}",
                "data: {held_out_source: {source_ids: source}}",
                "data: [",
            ):
                gate.write_text(text, encoding="utf-8")
                with self.subTest(text=text), self.assertRaises(ValueError):
                    held_out_sources_from_gate(gate)

    def test_cli_from_other_directory_and_malformed_json(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            output = folder / "fixtures"
            generated = self.run_cli("fixtures", output, cwd=folder)
            self.assertEqual(generated.returncode, 0, generated.stderr)
            checked = self.run_cli(
                "check", output / "inventory.json", "--development-only", cwd=folder
            )
            self.assertEqual(checked.returncode, 0, checked.stderr)
            bad_json = folder / "bad.json"
            for text in ('{"unfinished":', '[{"split": []}]', "null"):
                bad_json.write_text(text, encoding="utf-8")
                refused = self.run_cli("check", bad_json, cwd=folder)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn("Refused:", refused.stderr)
                self.assertNotIn("Traceback", refused.stderr)


if __name__ == "__main__":
    unittest.main()
