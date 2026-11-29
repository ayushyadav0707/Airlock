"""Frozen-run custody is tested only in disposable fixture repositories."""

import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import yaml

from airlock import confirmation as confirm
from airlock.config import ROOT
from scripts.phase0 import clusters
from scripts.validation_prep import encoded


class FixtureStudy:
    def __init__(self, directory: Path):
        self.base = directory.resolve()
        self.root = self.base / "repository"
        self.root.mkdir()
        (self.root / "configs").mkdir()
        (self.root / "docs").mkdir()
        (self.root / "artifacts").mkdir()
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "remote.origin.url", "https://example.invalid/fixture-only-study")
        for name in ("CONTENT_POLICY.md", "LABELING_GUIDE.md"):
            (self.root / "docs" / name).write_text("Synthetic test instruction marker only.\n")
        self.git("add", ".")
        self.commit()
        instruction_commit = self.git("rev-parse", "HEAD").decode().strip()
        self.mapping = {}
        self.rows = [
            {
                "item_id": "fixture-" + str(i),
                "dataset_id": "fixture-metadata",
                "dataset_version": "v1",
                "source_id": "fixture-source",
                "media_sha256": hashlib.sha256(str(i).encode()).hexdigest(),
                "origin_group": "origin-" + str(i),
                "near_duplicate_group": None,
                "video_id": None,
                "split": "train" if i < 2 else "test_locked",
            }
            for i in range(4)
        ]
        gate = yaml.safe_load((ROOT / "configs/evidence_gates.yaml").read_bytes())
        gate["status"] = "frozen"
        self.manifest_path = self.base / "freeze.json"
        self.packet_path = self.base / "locked.json"
        self.ledger_path = self.base / "runs.sqlite3"
        gate["freeze"].update(
            git_tag="fixture-gates",
            frozen_on="2026-11-24",
            provenance_record=str(self.manifest_path),
        )
        gate["labels"]["guide_commit"] = instruction_commit
        gate["labels"]["adjudication_rule"] = (
            "Synthetic fixture adjudicator applies the bound synthetic instructions blind to scores; unresolved labels are retained."
        )
        gate["data"].update(
            policy_commit=instruction_commit,
            split_design="within_source",
            split_manifest_sha256=self.artifact(self.rows),
            cluster_manifest_sha256=self.artifact(clusters(self.rows)),
        )
        gate["data"]["test_locked"]["sample_id"] = "fixture-sample"
        gate["gate0"]["max_testable_claim_level"] = 2
        gate["power"].update(
            target_power=0.8, report_sha256=self.artifact(self.power_report(self.rows))
        )
        gate["operating_point"]["assumed_prevalence"] = 0.01
        gate["comparator"].update(eligible_candidates=["nudenet"], selected="nudenet")
        gate["statistics"].update(seed=42, replicates=40)
        gate["statistics"]["clustering"]["min_dependence_clusters"] = 2
        criteria = gate["gates"]["G-PRIMARY"]["criteria"]
        for name, key, value in (
            ("C1_recall_floor", "recall_floor", 0.5),
            ("C2_recall_noninferiority", "delta", 0.1),
            ("C3_flagging_fpr_benefit", "m", 0.05),
            ("C4_review_cap", "review_cap", 0.5),
        ):
            criteria[name][key] = value
        a2 = gate["gates"]["ablation_gates"]["A2_calibration"]
        a2.update(m_calibration=0.01, ece_bin_edges=[0, 0.5, 1])
        marker = self.artifact({"kind": "synthetic-fixture-metadata-not-evidence"})
        for candidate in gate["gate_candidate_configs"].values():
            if candidate["enabled"]:
                candidate.update(
                    config_sha256=marker, model_manifest_sha256=marker, thresholds_sha256=marker
                )
        self.gate = gate
        self.gate_path = self.root / "configs/evidence_gates.yaml"
        self.write_gate()
        self.git("add", ".")
        self.commit()
        self.git("tag", "fixture-gates")
        packet = {"schema_version": 1, "test_sample_id": "fixture-sample", "rows": []}
        self.packet_path.write_bytes(encoded(packet))
        self.manifest = {
            "schema_version": 1,
            "repository_identity": "https://example.invalid/fixture-only-study",
            "commit_sha": self.git("rev-parse", "HEAD").decode().strip(),
            "gate_file_sha256": hashlib.sha256(self.gate_path.read_bytes()).hexdigest(),
            "git_tag": "fixture-gates",
            "artifact_paths": self.mapping,
            "gate0_checks": {
                key: {"passed": True, "evidence_sha256": marker} for key in confirm.GATE0_REQUIRED
            },
            "test_packet_path": str(self.packet_path),
            "test_packet_sha256": hashlib.sha256(self.packet_path.read_bytes()).hexdigest(),
            "run_ledger_path": str(self.ledger_path),
        }
        self.write_manifest()

    def git(self, *args):
        return confirm.git(self.root, *args)

    def commit(self):
        self.git(
            "-c",
            "user.name=Fixture Test",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "--quiet",
            "-m",
            "Synthetic custody test",
        )

    def artifact(self, value):
        raw = encoded(value)
        digest = hashlib.sha256(raw).hexdigest()
        relative = "artifacts/" + digest + ".json"
        (self.root / relative).write_bytes(raw)
        self.mapping[digest] = relative
        return digest

    def write_gate(self):
        self.gate_path.write_text(yaml.safe_dump(self.gate), encoding="utf8", newline="\n")

    def write_manifest(self):
        self.manifest_path.write_bytes(encoded(self.manifest))

    def validate(self):
        return confirm.validate_request(self.gate_path, self.manifest_path, repository=self.root)

    @staticmethod
    def power_report(inventory):
        """Explicit numerical guard fixture; not actual study power evidence."""
        from airlock.power import monte_carlo_interval

        train = [row for row in inventory if row["split"] == "train"]
        mc = monte_carlo_interval(100, 100, 0.95)
        effect = {
            "estimate": 1,
            "reason": None,
            "metric": "paired binary-flag correctness difference mean",
        }
        digest = hashlib.sha256(encoded(train)).hexdigest()
        return {
            "schema_version": 1,
            "method": "cluster_bootstrap_simulation",
            "data": "development_only",
            "synthetic_only": True,
            "adequate": True,
            "target_power": 0.8,
            "expected_discordant_items": 2,
            "readiness_scenario_id": "fixture-power",
            "planned_cluster_count": 2,
            "directional_imbalance": {"fixture-power": 0.2},
            "minimum_detectable_benefit": 0.1,
            "probability_all_acceptance_criteria_pass_under_assumed_effect": mc,
            "clustering_design_effect": {"fixture-power": effect},
            "scenario_results": [
                {
                    "scenario_id": "fixture-power",
                    "hypothetical_dependence_clusters": 2,
                    "simulations": 100,
                    "state_counts": {
                        "Supported": 100,
                        "Negative for adoption": 0,
                        "Inconclusive": 0,
                        "Untested": 0,
                    },
                    "probability_all_acceptance_criteria_pass_under_assumed_effect": mc,
                    "adequate": True,
                    "assumed_benefit": 0.1,
                    "expected_discordant_items": 2,
                }
            ],
            "scenario_diagnostics": [
                {
                    "scenario_id": "fixture-power",
                    "item_ids": sorted(row["item_id"] for row in train),
                    "source_ids": sorted({row["source_id"] for row in train}),
                    "source_rows_sha256": {"system": digest, "comparator": digest},
                    "clustering_design_effect": effect,
                }
            ],
            "design": {
                "criteria": {
                    "recall_floor": 0.5,
                    "delta": 0.1,
                    "m": 0.05,
                    "review_cap": 0.5,
                    "benefit": "fpr_benefit",
                },
                "prevalence": 0.01,
                "confidence": 0.95,
                "min_clusters": 2,
                "bootstrap_replicates": 40,
            },
        }

    def refreeze_fixture(self):
        """Disposable synthetic metadata only, never the canonical study repository."""
        self.write_gate()
        self.git("add", ".")
        self.commit()
        self.git("tag", "-f", "fixture-gates")
        self.manifest.update(
            commit_sha=self.git("rev-parse", "HEAD").decode().strip(),
            gate_file_sha256=hashlib.sha256(self.gate_path.read_bytes()).hexdigest(),
            artifact_paths=self.mapping,
        )
        self.write_manifest()


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)

    def fixture(self):
        return FixtureStudy(Path(self.temporary.name))

    def test_current_draft_refuses_before_opening_manifest_or_test(self):
        original = confirm.read
        seen = []

        def observed(path, limit):
            seen.append(path)
            return original(path, limit)

        with patch.object(confirm, "read", side_effect=observed):
            with self.assertRaisesRegex(confirm.ConfirmationRefused, "GATE_NOT_FROZEN"):
                confirm.validate_request(
                    ROOT / "configs/evidence_gates.yaml",
                    Path(self.temporary.name) / "never-open.json",
                )
        self.assertEqual(seen, [ROOT / "configs/evidence_gates.yaml"])

    def test_actual_git_freeze_and_artifact_binding_pass_without_opening_packet(self):
        fixture = self.fixture()
        original = Path.open

        def guarded(path, *args, **kwargs):
            if path == fixture.packet_path:
                raise AssertionError("Guard must not open locked packet")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", guarded):
            study = fixture.validate()
        self.assertEqual(study.commit_sha, fixture.manifest["commit_sha"])
        self.assertFalse(fixture.ledger_path.exists())

    def test_same_named_branch_does_not_count_as_a_freeze_tag(self):
        fixture = self.fixture()
        fixture.git("tag", "-d", "fixture-gates")
        fixture.git("branch", "fixture-gates")
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "GIT_PROVENANCE_UNAVAILABLE"):
            fixture.validate()
        self.assertFalse(fixture.ledger_path.exists())

    def test_second_attempt_is_refused_and_reserved_ledger_is_append_only(self):
        fixture = self.fixture()
        study = fixture.validate()
        self.assertEqual(
            confirm.locked_packet(study, fixture.ledger_path)["test_sample_id"], "fixture-sample"
        )
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "SAMPLE_ALREADY_RESERVED"):
            confirm.locked_packet(study, fixture.ledger_path)
        with closing(sqlite3.connect(fixture.ledger_path)) as connection:
            for sql in (
                "DELETE FROM runs",
                "UPDATE runs SET status='reserved'",
                "INSERT OR REPLACE INTO runs SELECT * FROM runs",
                "DELETE FROM sample_media",
                "UPDATE sample_media SET sample='fixture-sample'",
                "INSERT OR REPLACE INTO sample_media SELECT * FROM sample_media",
            ):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(sql)

    def test_amended_sample_rejects_overlapping_media_and_rolls_back(self):
        fixture = self.fixture()
        study = fixture.validate()
        confirm.RunLedger(fixture.ledger_path, study).reserve()

        gate = copy.deepcopy(study.gate)
        gate["data"]["test_locked"]["sample_id"] = "amended-sample"
        inventory = copy.deepcopy(study.inventory)
        locked = [row for row in inventory if row["split"] == "test_locked"]
        locked[0]["item_id"] = "renamed-locked-item"
        locked[1]["media_sha256"] = "00" * 32
        amended = replace(study, gate=gate, inventory=inventory, gate_sha256="1" * 64)
        ledger = confirm.RunLedger(fixture.ledger_path, amended)
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "LOCKED_MEDIA_ALREADY_RESERVED"):
            ledger.reserve()
        self.assertFalse(ledger.reserved_here)
        with closing(sqlite3.connect(fixture.ledger_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT sample FROM runs").fetchall(), [("fixture-sample",)]
            )
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM sample_media").fetchone(), (2,)
            )

        # A subsequent untouched sample can still use the ledger. The failed
        # overlapping reservation did not consume the previously unused digest.
        locked[0]["media_sha256"] = "11" * 32
        confirm.RunLedger(fixture.ledger_path, amended).reserve()
        with closing(sqlite3.connect(fixture.ledger_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM sample_media").fetchone(), (4,)
            )

    def test_corrupt_packet_still_consumes_sample_before_reading(self):
        fixture = self.fixture()
        study = fixture.validate()
        fixture.packet_path.write_text("invalid private raw body")
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "PACKET_HASH_MISMATCH"):
            confirm.locked_packet(study, fixture.ledger_path)
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "SAMPLE_ALREADY_RESERVED"):
            confirm.locked_packet(study, fixture.ledger_path)

    def test_dirty_repository_and_forged_external_identity_refuse(self):
        fixture = self.fixture()
        fixture.manifest["commit_sha"] = "0" * 40
        fixture.write_manifest()
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "PROVENANCE_MISMATCH"):
            fixture.validate()
        (fixture.root / "uncommitted.txt").write_text("synthetic change")
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "DIRTY_REPOSITORY"):
            fixture.validate()

    def test_null_ranges_disabled_references_and_test_selection_refuse(self):
        fixture = self.fixture()
        mutations = [
            ("operating_point", "assumed_prevalence", None),
            ("operating_point", "assumed_prevalence", float("nan")),
            ("statistics", "seed", True),
        ]
        for parent, key, value in mutations:
            gate = copy.deepcopy(fixture.gate)
            gate[parent][key] = value
            with self.assertRaises(confirm.ConfirmationRefused):
                confirm.validate_gate(gate)

        for change in ("disabled", "touched", "claimgate", "gate0", "bins"):
            gate = copy.deepcopy(fixture.gate)
            if change == "disabled":
                gate["gate_candidate_configs"]["airlock_core"]["enabled"] = False
            elif change == "touched":
                gate["data"]["test_locked"]["touched_for_selection"] = True
            elif change == "claimgate":
                gate["gate0"]["max_testable_claim_level"] = 3
            elif change == "gate0":
                gate["gate0"]["required"] = []
            else:
                gate["gates"]["ablation_gates"]["A2_calibration"]["ece_bin_edges"] = [
                    0,
                    0.5,
                    0.5,
                    1,
                ]
            with self.assertRaises(confirm.ConfirmationRefused):
                confirm.validate_gate(gate)

    def test_fixed_rule_strings_types_and_safeguards_cannot_be_silently_ignored(self):
        fixture = self.fixture()
        mutations = [
            ("freeze.frozen_on", "2026-13-24"),
            ("freeze.frozen_on", "2999-01-01"),
            ("labels.adjudication_rule", "TBD"),
            ("labels.independent_passes", True),
            ("labels.initial_disagreement_slice_retained", False),
            ("data.split_manifest_sha256", "not-a-hash"),
            ("data.real_account_histories_available", 1),
            ("data.held_out_source.source_ids", [{}]),
            ("comparator.eligible_candidates", ["nudenet", "nudenet"]),
            ("comparator.selected", "outside-pool"),
            ("confirmatory.runs_per_hypothesis_per_test_sample", True),
            ("gates.G-PRIMARY.criteria.C4_review_cap.applies_to", "point_estimate"),
            ("gates.G-PRIMARY.criteria.C4_review_cap.negative_if", "upper bound > review_cap"),
            (
                "gates.G-PRIMARY.criteria.C3_flagging_fpr_benefit.statistic",
                "flagging_fpr(system) - flagging_fpr(comparator)",
            ),
            ("gates.ablation_gates.A2_calibration.replaces_criterion", "C1_recall_floor"),
            ("result_states.wording.SUPPORTED", "Unsupported favorable wording"),
        ]
        for dotted, value in mutations:
            gate = copy.deepcopy(fixture.gate)
            target = gate
            parts = dotted.split(".")
            for part in parts[:-1]:
                target = target[part]
            target[parts[-1]] = value
            with self.subTest(field=dotted), self.assertRaises(confirm.ConfirmationRefused):
                confirm.validate_gate(gate)

    def test_disabled_a2_may_omit_its_values_but_enabled_a2_may_not(self):
        fixture = self.fixture()
        gate = copy.deepcopy(fixture.gate)
        a2 = gate["gates"]["ablation_gates"]["A2_calibration"]
        a2.update(enabled=False, m_calibration=None, ece_bin_edges=None)
        confirm.validate_gate(gate)
        a2["enabled"] = True
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "CALIBRATION_MARGIN"):
            confirm.validate_gate(gate)
        gate = copy.deepcopy(fixture.gate)
        gate["gates"]["ablation_gates"]["A4_account_signals"]["enabled"] = True
        gate["gate_candidate_configs"]["airlock_account_routing"] = copy.deepcopy(
            gate["gate_candidate_configs"]["airlock_core"]
        )
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "REAL_ACCOUNT_HISTORIES"):
            confirm.validate_gate(gate)

    def test_missing_or_unbound_manifest_and_untagged_freeze_never_open_packet(self):
        fixture = self.fixture()
        original = Path.open

        def guarded(path, *args, **kwargs):
            if path == fixture.packet_path:
                raise AssertionError("Refusal must precede score access")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", guarded):
            saved = fixture.manifest_path.read_bytes()
            fixture.manifest_path.unlink()
            with self.assertRaises(confirm.ConfirmationRefused):
                fixture.validate()
            fixture.manifest_path.write_bytes(saved)
            removed = fixture.manifest["artifact_paths"].pop(
                fixture.gate["data"]["split_manifest_sha256"]
            )
            fixture.write_manifest()
            with self.assertRaisesRegex(confirm.ConfirmationRefused, "UNBOUND_REQUIRED_ARTIFACT"):
                fixture.validate()
            fixture.manifest["artifact_paths"][fixture.gate["data"]["split_manifest_sha256"]] = (
                removed
            )
            fixture.write_manifest()
            fixture.git("tag", "-d", "fixture-gates")
            with self.assertRaisesRegex(confirm.ConfirmationRefused, "GIT_PROVENANCE"):
                fixture.validate()
        self.assertFalse(fixture.ledger_path.exists())

    def test_external_artifact_hash_and_custody_aliases_refuse(self):
        fixture = self.fixture()
        fixture.manifest["artifact_paths"]["0" * 64] = next(iter(fixture.mapping.values()))
        fixture.write_manifest()
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "ARTIFACT_HASH_MISMATCH"):
            fixture.validate()
        del fixture.manifest["artifact_paths"]["0" * 64]
        for path in (fixture.manifest_path, fixture.ledger_path, fixture.root / "inside.json"):
            fixture.manifest["test_packet_path"] = str(path)
            fixture.write_manifest()
            with self.assertRaises(confirm.ConfirmationRefused):
                fixture.validate()
        self.assertFalse(fixture.ledger_path.exists())

    def test_instruction_bytes_cannot_change_after_declared_instruction_freeze(self):
        fixture = self.fixture()
        (fixture.root / "docs/LABELING_GUIDE.md").write_text("Changed synthetic guide bytes.\n")
        fixture.refreeze_fixture()
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "TAGGED_INSTRUCTION_MISMATCH"):
            fixture.validate()

    def test_connected_group_leakage_refuses_before_score_read(self):
        fixture = self.fixture()
        fixture.rows[2]["origin_group"] = fixture.rows[0]["origin_group"]
        fixture.gate["data"]["split_manifest_sha256"] = fixture.artifact(fixture.rows)
        fixture.gate["data"]["cluster_manifest_sha256"] = fixture.artifact(clusters(fixture.rows))
        fixture.refreeze_fixture()
        with self.assertRaises(confirm.ConfirmationRefused):
            fixture.validate()
        self.assertFalse(fixture.ledger_path.exists())

    def test_existing_legacy_or_forged_ledger_schema_is_never_adopted(self):
        fixture = self.fixture()
        study = fixture.validate()
        for sql in (
            "CREATE TABLE runs(sample TEXT, gate_sha256 TEXT, commit_sha TEXT, status TEXT)",
            "CREATE VIEW runs AS SELECT 'forged' AS sample",
        ):
            with closing(sqlite3.connect(fixture.ledger_path)) as connection:
                connection.execute(sql)
                connection.execute("PRAGMA application_id=" + str(confirm.LEDGER_APPLICATION_ID))
                connection.execute("PRAGMA user_version=" + str(confirm.LEDGER_VERSION))
                connection.commit()
            fixture.ledger_path.chmod(0o600)
            with self.assertRaisesRegex(confirm.ConfirmationRefused, "LEDGER_SCHEMA"):
                confirm.RunLedger(fixture.ledger_path, study).reserve()
            fixture.ledger_path.unlink()
        fixture.ledger_path.touch(mode=0o600)
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "LEDGER_IDENTITY"):
            confirm.RunLedger(fixture.ledger_path, study).reserve()

    def test_missing_guard_or_extra_table_cannot_allow_another_reservation(self):
        fixture = self.fixture()
        study = fixture.validate()
        ledger = confirm.RunLedger(fixture.ledger_path, study)
        ledger.reserve()
        with closing(sqlite3.connect(fixture.ledger_path)) as connection:
            connection.execute("DROP TRIGGER runs_no_replace")
            connection.commit()
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "LEDGER_SCHEMA"):
            confirm.RunLedger(fixture.ledger_path, study).reserve()
        with closing(sqlite3.connect(fixture.ledger_path)) as connection:
            connection.execute(confirm.LEDGER_SQL["runs_no_replace"])
            connection.execute("CREATE TABLE undeclared(value TEXT)")
            connection.commit()
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "LEDGER_SCHEMA"):
            confirm.RunLedger(fixture.ledger_path, study).reserve()

    def test_committed_reservation_exists_before_packet_is_even_opened(self):
        fixture = self.fixture()
        study = fixture.validate()
        original = Path.open
        observed = []

        def watched(path, *args, **kwargs):
            if path == fixture.packet_path:
                with closing(sqlite3.connect(fixture.ledger_path)) as connection:
                    observed.extend(connection.execute("SELECT sample FROM runs").fetchall())
                raise OSError("Do not echo private exception detail")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", watched):
            with self.assertRaisesRegex(
                confirm.ConfirmationRefused, "MALFORMED_OR_UNAVAILABLE_LOCKED_PACKET"
            ):
                confirm.locked_packet(study, fixture.ledger_path)
        self.assertEqual(observed, [("fixture-sample",)])

    def test_failed_outcome_is_hash_bound_immutable_and_cannot_be_replaced_by_new_attempt(self):
        fixture = self.fixture()
        study = fixture.validate()
        ledger = confirm.RunLedger(fixture.ledger_path, study)
        fixture.packet_path.write_bytes(b"bad fixture packet")
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "PACKET_HASH_MISMATCH"):
            confirm.locked_packet(study, fixture.ledger_path, ledger=ledger)
        self.assertTrue(ledger.reserved_here)
        report = {
            "result_state": "Untested",
            "reason": "LOCKED_PACKET_HASH_MISMATCH",
            "seeds": {"bootstrap": 42},
        }
        recorded = ledger.record_outcome(report, kind="failed")
        with closing(sqlite3.connect(fixture.ledger_path)) as connection:
            kind, digest, raw = connection.execute(
                "SELECT kind,result_sha256,report_json FROM outcomes"
            ).fetchone()
            self.assertEqual(kind, "failed")
            self.assertEqual(json.loads(raw), report)
            self.assertEqual(digest, hashlib.sha256(raw.encode()).hexdigest())
            self.assertEqual(recorded["result_sha256"], digest)
            for sql in (
                "UPDATE outcomes SET kind='completed'",
                "DELETE FROM outcomes",
                "INSERT OR REPLACE INTO outcomes SELECT * FROM outcomes",
            ):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(sql)
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "OUTCOME_ALREADY_RECORDED"):
            ledger.record_outcome({"result_state": "Supported"})
        changed = replace(study, gate_sha256="1" * 64, commit_sha="2" * 40)
        another = confirm.RunLedger(fixture.ledger_path, changed)
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "SAMPLE_ALREADY_RESERVED"):
            another.reserve()
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "NO_LOCAL_RESERVATION"):
            another.record_outcome({"result_state": "Supported"})

    def test_power_adequacy_requires_selected_monte_carlo_lower_bound_and_train_only_ids(self):
        rows = [
            {
                "item_id": f"mock-{i}",
                "split": "train" if i < 2 else "test_locked",
                "source_id": "mock-source",
            }
            for i in range(4)
        ]
        gate = yaml.safe_load((ROOT / "configs/evidence_gates.yaml").read_bytes())
        gate["power"]["target_power"] = 0.8
        gate["operating_point"]["assumed_prevalence"] = 0.01
        gate["statistics"]["replicates"] = 40
        gate["statistics"]["clustering"]["min_dependence_clusters"] = 2
        for name, key, value in (
            ("C1_recall_floor", "recall_floor", 0.5),
            ("C2_recall_noninferiority", "delta", 0.1),
            ("C3_flagging_fpr_benefit", "m", 0.05),
            ("C4_review_cap", "review_cap", 0.5),
        ):
            gate["gates"]["G-PRIMARY"]["criteria"][name][key] = value
        report = FixtureStudy.power_report(rows)
        confirm._validate_power_report(report, gate, confirm.limits(), 2, rows)
        from airlock.power import monte_carlo_interval

        variants = []
        point_only = copy.deepcopy(report)
        interval = monte_carlo_interval(8, 10, 0.95)
        point_only["probability_all_acceptance_criteria_pass_under_assumed_effect"] = interval
        point_only["scenario_results"][0].update(
            simulations=10,
            state_counts={
                "Supported": 8,
                "Inconclusive": 2,
                "Negative for adoption": 0,
                "Untested": 0,
            },
            probability_all_acceptance_criteria_pass_under_assumed_effect=interval,
        )
        variants.append(point_only)
        altered_bound = copy.deepcopy(report)
        altered_bound["scenario_results"][0][
            "probability_all_acceptance_criteria_pass_under_assumed_effect"
        ]["lower"] = 0.999
        variants.append(altered_bound)
        changed_scenario = copy.deepcopy(report)
        changed_scenario["readiness_scenario_id"] = "not-the-declared-scenario"
        variants.append(changed_scenario)
        leaked = copy.deepcopy(report)
        leaked["scenario_diagnostics"][0]["item_ids"][1] = "mock-2"
        variants.append(leaked)
        changed_count = copy.deepcopy(report)
        changed_count["planned_cluster_count"] = 3
        variants.append(changed_count)
        changed_mde = copy.deepcopy(report)
        changed_mde["minimum_detectable_benefit"] = 0.2
        variants.append(changed_mde)
        for altered in variants:
            with self.assertRaises(confirm.ConfirmationRefused):
                confirm._validate_power_report(altered, gate, confirm.limits(), 2, rows)
        for criterion, key, scalar in (
            ("C1_recall_floor", "recall_floor", 1),
            ("C2_recall_noninferiority", "delta", 0),
            ("C4_review_cap", "review_cap", 1),
        ):
            bounded_gate, bounded_report = copy.deepcopy(gate), copy.deepcopy(report)
            bounded_gate["gates"]["G-PRIMARY"]["criteria"][criterion][key] = scalar
            bounded_report["design"]["criteria"][key] = scalar
            confirm._validate_power_report(bounded_report, bounded_gate, confirm.limits(), 2, rows)
            bounded_report["design"]["criteria"][key] = bool(scalar)
            with self.assertRaisesRegex(confirm.ConfirmationRefused, "POWER_DESIGN_MISMATCH"):
                confirm._validate_power_report(
                    bounded_report, bounded_gate, confirm.limits(), 2, rows
                )
        top_count = copy.deepcopy(report)
        top_count["expected_discordant_items"] = 1
        top_count["scenario_results"][0]["expected_discordant_items"] = 1
        confirm._validate_power_report(top_count, gate, confirm.limits(), 2, rows)
        top_count["expected_discordant_items"] = True
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "POWER_NOT_ESTABLISHED"):
            confirm._validate_power_report(top_count, gate, confirm.limits(), 2, rows)
        top_mde = copy.deepcopy(report)
        top_mde["minimum_detectable_benefit"] = 1
        top_mde["scenario_results"][0]["assumed_benefit"] = 1
        confirm._validate_power_report(top_mde, gate, confirm.limits(), 2, rows)
        top_mde["minimum_detectable_benefit"] = True
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "MINIMUM_DETECTABLE"):
            confirm._validate_power_report(top_mde, gate, confirm.limits(), 2, rows)
        top_interval = copy.deepcopy(report)
        top_interval["probability_all_acceptance_criteria_pass_under_assumed_effect"] = (
            copy.deepcopy(
                top_interval["probability_all_acceptance_criteria_pass_under_assumed_effect"]
            )
        )
        top_interval["probability_all_acceptance_criteria_pass_under_assumed_effect"][
            "estimate"
        ] = True
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "POWER_NOT_ESTABLISHED"):
            confirm._validate_power_report(top_interval, gate, confirm.limits(), 2, rows)
        multiple = copy.deepcopy(report)
        extra_result = copy.deepcopy(multiple["scenario_results"][0])
        extra_result["scenario_id"] = "fixture-z"
        multiple["scenario_results"].append(extra_result)
        multiple["directional_imbalance"]["fixture-z"] = 0.2
        multiple["clustering_design_effect"]["fixture-z"] = copy.deepcopy(
            multiple["clustering_design_effect"]["fixture-power"]
        )
        extra_diagnostic = copy.deepcopy(multiple["scenario_diagnostics"][0])
        extra_diagnostic["scenario_id"] = "fixture-z"
        multiple["scenario_diagnostics"].append(extra_diagnostic)
        confirm._validate_power_report(multiple, gate, confirm.limits(), 2, rows)
        multiple["clustering_design_effect"]["fixture-power"]["estimate"] = True
        with self.assertRaisesRegex(confirm.ConfirmationRefused, "POWER_DIAGNOSTICS"):
            confirm._validate_power_report(multiple, gate, confirm.limits(), 2, rows)


if __name__ == "__main__":
    unittest.main()
