"""Adversarial checks of synthetic custody controls; no media or real labels."""

import copy
import json
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import yaml

from scripts.labeling_rehearsal import (
    ROOT,
    build,
    chain_event,
    configuration,
    digest,
    effective_label,
    rehearse,
    timestamp,
    validate_ledger,
    validate_packets,
    validate_records,
    verify,
)
from scripts.validation_prep import encoded


@contextmanager
def workspace():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        try:
            yield root / "packet"
        finally:
            # Windows TemporaryDirectory cannot unlink read-only sealed files.
            for path in root.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    path.chmod(stat.S_IREAD | stat.S_IWRITE)


def replace_json(path, value):
    path.chmod(stat.S_IREAD | stat.S_IWRITE)
    path.write_bytes(encoded(value))
    path.chmod(stat.S_IREAD)


class LabelingRehearsalTests(unittest.TestCase):
    def setUp(self):
        self.config = configuration()
        self.packets = build(self.config)
        self.seals = {
            p: digest(self.packets[f"{p}.seal.json"]) for p in ("pass1", "pass2", "adjudication")
        }

    def ledger(self, changes=None, extra=None):
        events = []
        for i, old in enumerate(self.packets["custody.events.json"]):
            new = {**old, **(changes or {}).get(i, {})}
            chain_event(events, new["kind"], new["at"], new["seal_sha256"])
        if extra:
            chain_event(events, *extra)
        return events

    def test_deterministic_rehearsal_and_explicit_limitations(self):
        self.assertEqual(build(self.config), self.packets)
        validate_packets(self.packets, self.config)
        report = self.packets["rehearsal.report.json"]
        self.assertFalse(report["annotation_authorized"])
        self.assertFalse(report["real_elapsed_gap_verified"])
        self.assertFalse(report["real_blind_access_enforced"])
        self.assertEqual(report["human_labels_created"], 0)
        self.assertEqual(report["fixed_denominator"], len(self.packets["inventory.json"]))
        self.assertNotEqual(self.packets["context.json"]["actor"], "owner-solo")

    def test_config_refuses_real_mode_short_gap_boolean_and_unknown_limits(self):
        base = {k: v for k, v in self.config.items() if k != "configuration_sha256"}
        for changes in (
            {"mode": "real_annotation"},
            {"minimum_gap_days": 13},
            {"minimum_gap_days": True},
            {"max_artifact_bytes": 65537},
            {"max_events": 0},
            {"unknown": 1},
        ):
            raw = yaml.safe_dump({**base, **changes}).encode()
            with self.subTest(changes=changes), patch.object(Path, "read_bytes", return_value=raw):
                with self.assertRaises(ValueError):
                    configuration()

    def test_build_never_opens_media_or_detector_weights(self):
        original = Path.open

        def metadata_only(path, *args, **kwargs):
            self.assertIn(path.suffix, (".json", ".yaml", ".md"))
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", metadata_only):
            self.assertEqual(build(self.config), self.packets)

    def test_second_pass_blank_packet_contains_no_prior_answers(self):
        for row in self.packets["pass2.blank.json"]:
            self.assertIsNone(row["label"])
            self.assertFalse(row["ambiguous"])
            self.assertFalse(row["viewing_complete"])
            self.assertEqual(row["policy_rule"], [])
            self.assertEqual(
                set(row),
                {"item_id", "label", "ambiguous", "skipped", "viewing_complete", "policy_rule"},
            )
        self.assertEqual(
            [r["item_id"] for r in self.packets["pass2.blank.json"]],
            self.packets["pass2.order.json"],
        )

    def test_records_refuse_scores_prior_labels_and_descriptions(self):
        for key in ("score", "model_output", "prior_label", "caption", "unknown"):
            records = copy.deepcopy(self.packets["pass1.records.json"])
            records[0][key] = "forbidden"
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_records(records, self.packets["pass1.order.json"])

    def test_missing_duplicate_extra_and_reordered_ids_refused(self):
        original = self.packets["pass1.records.json"]
        cases = [
            original[:-1],
            original + [original[0]],
            original[::-1],
            [original[0]] * len(original),
        ]
        for records in cases:
            with self.subTest(records=records), self.assertRaises(ValueError):
                validate_records(records, self.packets["pass1.order.json"])

    def test_ambiguity_skip_and_complete_label_are_distinct(self):
        records = self.packets["pass1.records.json"]
        by_state = {
            "ambiguous": next(r for r in records if r["ambiguous"]),
            "skipped": next(r for r in records if r["skipped"]),
        }
        self.assertIsNone(by_state["ambiguous"]["label"])
        self.assertTrue(by_state["ambiguous"]["viewing_complete"])
        self.assertFalse(by_state["ambiguous"]["skipped"])
        for changes in (
            {"ambiguous": True, "skipped": True},
            {"ambiguous": True, "viewing_complete": False},
            {"label": "ALLOW", "policy_rule": []},
            {"label": "HOLD"},
            {"ambiguous": 1},
        ):
            modified = copy.deepcopy(records)
            modified[0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_records(modified, self.packets["pass1.order.json"])

    def test_null_missing_or_conflicting_passes_never_become_agreement(self):
        at = "2000-01-15T00:04:00Z"
        for labels in ((None, None), (None, "ALLOW"), ("ALLOW", "VIOLATION")):
            result = effective_label(labels, at)
            self.assertIsNone(result["adjudicated_label"])
            self.assertEqual(result["adjudication_status"], "unresolved")
        self.assertIsNone(effective_label((None, None), at)["initial_disagreement"])
        self.assertTrue(effective_label(("ALLOW", "VIOLATION"), at)["initial_disagreement"])

    def test_exposure_before_or_at_final_seal_invalidates_but_later_access_does_not(self):
        final = "2000-01-15T00:04:00Z"
        for exposure in ("2000-01-01T00:00:00Z", "2000-01-15T00:03:59Z", final):
            result = effective_label(("ALLOW", "ALLOW"), final, exposure)
            self.assertEqual(result["validity_status"], "pending_unexposed_remediation")
            self.assertIsNone(result["adjudicated_label"])
        result = effective_label(("ALLOW", "ALLOW"), final, "2000-01-15T00:04:01Z")
        self.assertEqual(result["validity_status"], "valid")
        self.assertEqual(result["adjudicated_label"], "ALLOW")

    def test_all_invalid_statuses_remain_null_despite_matching_labels(self):
        for status in (
            "pending_unexposed_remediation",
            "development_only_exposed",
            "exposure_history_unknown",
            "safety_suspended",
        ):
            result = effective_label(("ALLOW", "ALLOW"), "2000-01-15T00:04:00Z", status=status)
            self.assertIsNone(result["adjudicated_label"])
            self.assertEqual(result["policy_rule"], [])
        with self.assertRaises(ValueError):
            effective_label(("ALLOW", "ALLOW"), "2000-01-15T00:04:00Z", status="ignore")

    def test_rehashed_ledger_still_refuses_one_second_early_pass_two(self):
        events = self.ledger({2: {"at": "2000-01-15T00:00:59Z"}})
        with self.assertRaisesRegex(ValueError, "minimum gap"):
            validate_ledger(events, self.seals, self.config)
        validate_ledger(self.packets["custody.events.json"], self.seals, self.config)

    def test_inverted_non_utc_and_impossible_timestamps_refused(self):
        with self.assertRaisesRegex(ValueError, "backwards"):
            validate_ledger(
                self.ledger({3: {"at": "2000-01-01T00:00:00Z"}}), self.seals, self.config
            )
        for value in ("2000-01-15T00:04:00+01:00", "2000-02-30T00:00:00Z", "2000-1-01T00:00:00Z"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                timestamp(value)

    def test_hash_chain_sequence_and_seal_linkage_refused(self):
        for changes in (
            {"previous_event_sha256": "0" * 64},
            {"sequence": True},
            {"actor": "owner-solo"},
            {"seal_sha256": "0" * 64},
        ):
            events = copy.deepcopy(self.packets["custody.events.json"])
            events[1].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_ledger(events, self.seals, self.config)

    def test_final_seal_required_before_score_access(self):
        for events in (
            self.ledger({6: {"at": "2000-01-15T00:04:00Z"}}),
            self.ledger({4: {"kind": "score_access"}}),
            self.ledger()[:-1],
        ):
            with self.assertRaises(ValueError):
                validate_ledger(events, self.seals, self.config)

    def test_pass_one_reopening_after_pass_two_starts_refused_even_with_valid_chain(self):
        events = self.ledger({3: {"kind": "pass1_superseded"}})
        with self.assertRaisesRegex(ValueError, "cannot change"):
            validate_ledger(events, self.seals, self.config)
        with self.assertRaises(ValueError):
            validate_ledger(
                self.ledger(extra=("pass1_started", "2000-01-16T00:00:00Z")),
                self.seals,
                self.config,
            )

    def test_sealed_payload_changes_refused(self):
        packets = copy.deepcopy(self.packets)
        packets["pass1.records.json"][0]["label"] = "VIOLATION"
        with self.assertRaisesRegex(ValueError, "payload changed"):
            validate_packets(packets, self.config)

    def test_self_consistent_rewrite_is_not_an_accepted_synthetic_fixture(self):
        packets = copy.deepcopy(self.packets)
        packets["pass1.records.json"][0]["label"] = "VIOLATION"
        seal = packets["pass1.seal.json"]
        raw = encoded(packets["pass1.records.json"])
        seal["payloads"]["pass1.records.json"] = {
            "sha256": digest(packets["pass1.records.json"]),
            "bytes": len(raw),
        }
        with self.assertRaisesRegex(ValueError, "synthetic seal"):
            validate_packets(packets, self.config)

    def test_actual_export_verification_readonly_and_no_overwrite(self):
        with workspace() as output:
            result = rehearse(output, self.config)
            self.assertEqual(result, verify(output, self.config))
            before = {p.name: p.read_bytes() for p in output.iterdir()}
            with self.assertRaises(FileExistsError):
                rehearse(output, self.config)
            self.assertEqual(before, {p.name: p.read_bytes() for p in output.iterdir()})
            for path in output.iterdir():
                self.assertFalse(path.stat().st_mode & stat.S_IWUSR)

    def test_actual_tamper_even_with_rewritten_completion_manifest_refused(self):
        with workspace() as output:
            rehearse(output, self.config)
            name = "pass1.records.json"
            value = json.loads((output / name).read_bytes())
            value[0]["label"] = "VIOLATION"
            replace_json(output / name, value)
            manifest = json.loads((output / "packet-manifest.json").read_bytes())
            manifest["files"][name] = digest(value)
            replace_json(output / "packet-manifest.json", manifest)
            with self.assertRaises(ValueError):
                verify(output, self.config)

    def test_partial_unknown_writable_and_duplicate_json_artifacts_refused(self):
        for mutation in ("partial", "extra", "writable", "duplicate"):
            with self.subTest(mutation=mutation), workspace() as output:
                rehearse(output, self.config)
                if mutation == "partial":
                    (output / "packet-manifest.json").chmod(stat.S_IWRITE)
                    (output / "packet-manifest.json").unlink()
                elif mutation == "extra":
                    (output / "unexpected.json").write_text("{}", encoding="utf8")
                elif mutation == "writable":
                    (output / "context.json").chmod(stat.S_IREAD | stat.S_IWRITE)
                else:
                    p = output / "context.json"
                    p.chmod(stat.S_IWRITE)
                    p.write_bytes(b'{"label":1,"label":2}\n')
                    p.chmod(stat.S_IREAD)
                with self.assertRaises(ValueError):
                    verify(output, self.config)

    def test_oversized_input_artifact_refused(self):
        with workspace() as output:
            rehearse(output, self.config)
            path = output / "context.json"
            path.chmod(stat.S_IWRITE)
            path.write_bytes(b" " * (self.config["max_artifact_bytes"] + 1))
            path.chmod(stat.S_IREAD)
            with self.assertRaisesRegex(ValueError, "size limit"):
                verify(output, self.config)

    def test_reparse_parent_refused_before_export(self):
        with workspace() as output:
            original = Path.lstat

            def reparse(path):
                info = original(path)
                if path == output.parent:
                    from types import SimpleNamespace

                    return SimpleNamespace(st_file_attributes=1024, st_mode=info.st_mode)
                return info

            with patch.object(Path, "lstat", reparse), self.assertRaises(ValueError):
                rehearse(output, self.config)
            self.assertFalse(output.exists())

    def test_cli_rehearsal_verify_and_invalid_input_fail_closed(self):
        with workspace() as output:
            command = [sys.executable, "-m", "scripts.labeling_rehearsal"]
            for args in (["rehearse", "--output", str(output)], ["verify", str(output)]):
                result = subprocess.run(command + args, cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(json.loads(result.stdout)["real_study_can_run"])
            result = subprocess.run(
                command + ["verify", str(output.parent)], cwd=ROOT, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
