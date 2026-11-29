"""Frozen feature declarations are structural fixtures, never actual permissions."""

import copy
import unittest

from airlock.feature_provenance import ADAPTERS, provenance_hash, validate_feature_provenance


def fixture():
    marker = {"schema_version": 1, "operation": "mock_preprocess", "version": "fixture-v1"}
    permission = {
        "schema_version": 1,
        "use_status": "approved",
        "scope": "synthetic_fixture",
        "license_reviewed": True,
        "content_use_reviewed": True,
        "provider_terms_reviewed": True,
        "reviewed_on": "2024-01-01",
    }
    marker_sha, permission_sha = provenance_hash(marker), provenance_hash(permission)
    manifest = {
        "schema_version": 1,
        "data_kind": "synthetic_mock_scores",
        "policy_version": "fixture-policy-v1",
        "preprocessing_sha256": marker_sha,
        "sampling_sha256": marker_sha,
        "detectors": {
            feature: {
                "adapter_id": adapter,
                "model_revision": "omni-moderation-2024-09-26"
                if adapter == "openai_moderation"
                else "fixture-v1",
                "configuration_sha256": marker_sha,
                "permission_record_sha256": permission_sha,
                "weights_sha256": None if adapter == "openai_moderation" else "a" * 64,
            }
            for feature, adapter in ADAPTERS.items()
        },
    }
    return manifest, {marker_sha: marker, permission_sha: permission}


class FeatureProvenanceTests(unittest.TestCase):
    def validate(self, manifest, artifacts):
        return validate_feature_provenance(manifest, features=list(ADAPTERS), artifacts=artifacts)

    def test_synthetic_fixture_is_explicitly_marked_and_input_not_mutated(self):
        manifest, artifacts = fixture()
        before = copy.deepcopy((manifest, artifacts))
        result = self.validate(manifest, artifacts)
        self.assertTrue(result["synthetic_fixture"])
        self.assertEqual((manifest, artifacts), before)
        result["detectors"]["nudenet_explicit"]["model_revision"] = "different"
        self.assertEqual(manifest["detectors"]["nudenet_explicit"]["model_revision"], "fixture-v1")

    def test_unbound_or_changed_artifact_identity_refuses(self):
        manifest, artifacts = fixture()
        artifacts[manifest["preprocessing_sha256"]]["operation"] = "different"
        with self.assertRaisesRegex(ValueError, "identity"):
            self.validate(manifest, artifacts)
        manifest, artifacts = fixture()
        del artifacts[manifest["preprocessing_sha256"]]
        with self.assertRaisesRegex(ValueError, "unbound"):
            self.validate(manifest, artifacts)

    def test_wrong_feature_adapter_and_extra_raw_key_fields_refuse(self):
        for change in ("feature", "adapter", "api_key"):
            manifest, artifacts = fixture()
            if change == "feature":
                manifest["detectors"]["unknown"] = manifest["detectors"].pop("nudenet_explicit")
            elif change == "adapter":
                manifest["detectors"]["nudenet_explicit"]["adapter_id"] = "openai_moderation"
            else:
                manifest["detectors"]["nudenet_explicit"]["api_key"] = "never-a-real-key"
            with self.assertRaises(ValueError):
                self.validate(manifest, artifacts)

    def test_aliases_paths_urls_and_undated_hosted_model_refuse(self):
        for revision in (
            "main",
            "latest",
            "model-latest",
            "TBD",
            "https://example.invalid/model",
            "C:\\private\\weights",
            "omni-moderation-latest",
        ):
            manifest, artifacts = fixture()
            manifest["detectors"]["openai_sexual"]["model_revision"] = revision
            with self.assertRaises(ValueError):
                self.validate(manifest, artifacts)
        for weights in (None, "missing", "g" * 64):
            manifest, artifacts = fixture()
            manifest["detectors"]["nudenet_explicit"]["weights_sha256"] = weights
            with self.assertRaises(ValueError):
                self.validate(manifest, artifacts)

    def test_incomplete_license_content_or_provider_permission_refuses(self):
        for field in (
            "license_reviewed",
            "content_use_reviewed",
            "provider_terms_reviewed",
            "use_status",
            "scope",
            "reviewed_on",
        ):
            manifest, artifacts = fixture()
            old = manifest["detectors"]["openai_sexual"]["permission_record_sha256"]
            permission = copy.deepcopy(artifacts[old])
            permission[field] = False if field.endswith("reviewed") else "missing"
            new = provenance_hash(permission)
            artifacts[new] = permission
            manifest["detectors"]["openai_sexual"]["permission_record_sha256"] = new
            with self.assertRaises(ValueError):
                self.validate(manifest, artifacts)

    def test_descriptor_placeholders_and_secret_parameters_refuse(self):
        for descriptor in (
            {"schema_version": 1, "operation": "TBD", "version": "v1"},
            {
                "schema_version": 1,
                "operation": "mock",
                "version": "v1",
                "parameters": {"model_path": "private"},
            },
            {
                "schema_version": 1,
                "operation": "mock",
                "version": "v1",
                "parameters": {"format": "https://example.invalid"},
            },
        ):
            manifest, artifacts = fixture()
            pointer = provenance_hash(descriptor)
            artifacts[pointer] = descriptor
            manifest["sampling_sha256"] = pointer
            with self.assertRaises(ValueError):
                self.validate(manifest, artifacts)

    def test_synthetic_marker_cannot_be_reclassified_as_real_scores(self):
        manifest, artifacts = fixture()
        manifest["data_kind"] = "admitted_detector_scores"
        with self.assertRaises(ValueError):
            self.validate(manifest, artifacts)

    def test_well_formed_admitted_declaration_is_still_only_structural(self):
        manifest, artifacts = fixture()
        manifest.update(data_kind="admitted_detector_scores", policy_version="image-policy-v2")
        descriptor = {
            "schema_version": 1,
            "operation": "canonical-rgb-png",
            "version": "v1",
            "parameters": {"edge": 224, "strip_metadata": True},
        }
        permission = {
            "schema_version": 1,
            "use_status": "approved",
            "scope": "admitted_evaluation",
            "license_reviewed": True,
            "content_use_reviewed": True,
            "provider_terms_reviewed": True,
            "reviewed_on": "2024-01-01",
        }
        descriptor_sha, permission_sha = provenance_hash(descriptor), provenance_hash(permission)
        artifacts.update({descriptor_sha: descriptor, permission_sha: permission})
        manifest.update(preprocessing_sha256=descriptor_sha, sampling_sha256=descriptor_sha)
        for record in manifest["detectors"].values():
            record.update(
                configuration_sha256=descriptor_sha, permission_record_sha256=permission_sha
            )
            if record["adapter_id"] != "openai_moderation":
                record["model_revision"] = "v1.2.3"
        self.assertFalse(self.validate(manifest, artifacts)["synthetic_fixture"])


if __name__ == "__main__":
    unittest.main()
