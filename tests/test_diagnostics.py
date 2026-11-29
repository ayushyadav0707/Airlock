"""Source shortcut controls and evasion utility use synthetic metadata/colors only."""

import copy
import hashlib
import io
import unittest

from PIL import Image

from airlock.diagnostics import (
    always_approve,
    fit_source_only,
    predict_source_only,
    safe_evasion_transform,
    source_oof_predictions,
)


class DiagnosticTests(unittest.TestCase):
    def rows(self):
        return [
            {"item_id": "one", "source_id": "source-a", "label": "ALLOW", "split": "train"},
            {"item_id": "two", "source_id": "source-b", "label": "VIOLATION", "split": "train"},
            {"item_id": "three", "source_id": "source-b", "label": "VIOLATION", "split": "train"},
        ]

    def test_source_diagnostic_scores_training_priors_and_unknown_global_without_mutation(self):
        artifact = fit_source_only(self.rows(), max_items=10)
        before = copy.deepcopy(artifact)
        predicted = predict_source_only(artifact, ["source-a", "source-b", "unseen"])
        self.assertEqual([row["score"] for row in predicted], [0.0, 1.0, 2 / 3])
        self.assertTrue(all(row["diagnostic_only"] for row in predicted))
        self.assertFalse(artifact["operational"])
        self.assertEqual(artifact, before)
        self.assertEqual(artifact, fit_source_only(list(reversed(self.rows())), max_items=10))

    def test_source_training_refuses_locked_heldout_touched_and_wrong_split(self):
        for patch in (
            {"split": "test_locked"},
            {"split": "validation"},
            {"touched_for_selection": True},
            {"held_out_source": True},
        ):
            rows = self.rows()
            rows[0].update(patch)
            with self.assertRaises(ValueError):
                fit_source_only(rows, max_items=10)
        with self.assertRaises(ValueError):
            fit_source_only(self.rows(), max_items=10, held_out_sources=["source-b"])
        with self.assertRaises(ValueError):
            fit_source_only(self.rows(), max_items=2)

    def test_modified_artifact_or_operational_marker_refuses(self):
        artifact = fit_source_only(self.rows(), max_items=10)
        for field, value in (
            ("global_prior", 0.1),
            ("operational", True),
            ("kind", "operating_stack"),
        ):
            modified = {**artifact, field: value}
            with self.assertRaises(ValueError):
                predict_source_only(modified, ["source-a"])

    def test_out_of_fold_predictions_never_use_target_fold_labels(self):
        rows = [
            {
                "item_id": "one",
                "source_id": "source-a",
                "label": "ALLOW",
                "split": "train",
                "fold_id": 0,
                "origin_group": "one",
            },
            {
                "item_id": "two",
                "source_id": "source-a",
                "label": "VIOLATION",
                "split": "validation",
                "fold_id": 1,
                "origin_group": "two",
            },
        ]
        predicted = source_oof_predictions(rows, max_items=10)
        self.assertEqual([row["score"] for row in predicted], [1.0, 0.0])
        rows[1]["near_duplicate_group"] = "same"
        rows[0]["near_duplicate_group"] = "same"
        with self.assertRaisesRegex(ValueError, "DEPENDENCE_GROUP"):
            source_oof_predictions(rows, max_items=10)

    def test_exact_media_identity_cannot_cross_oof_folds_with_distinct_origins(self):
        rows = [
            {
                "item_id": "one",
                "source_id": "source-a",
                "label": "ALLOW",
                "split": "train",
                "fold_id": 0,
                "origin_group": "origin-one",
                "media_sha256": "a" * 64,
            },
            {
                "item_id": "two",
                "source_id": "source-a",
                "label": "VIOLATION",
                "split": "validation",
                "fold_id": 1,
                "origin_group": "origin-two",
                "media_sha256": "a" * 64,
            },
        ]
        with self.assertRaisesRegex(ValueError, "DEPENDENCE_GROUP"):
            source_oof_predictions(rows, max_items=10)
        rows[1]["media_sha256"] = "invalid"
        with self.assertRaisesRegex(ValueError, "MEDIA_IDENTITY"):
            source_oof_predictions(rows, max_items=10)
        rows[1]["media_sha256"] = "b" * 64
        self.assertEqual(len(source_oof_predictions(rows, max_items=10)), 2)

    def test_b0_is_explicitly_a_nonoperational_always_approve_control(self):
        result = always_approve(["one", "two"])
        self.assertEqual([row["verdict"] for row in result], ["APPROVE", "APPROVE"])
        self.assertTrue(all(row["system_id"] == "B0" and row["diagnostic_only"] for row in result))
        with self.assertRaises(ValueError):
            always_approve(["one", "one"])

    def fixture(self, *, uniform=True):
        image = Image.new("RGB", (8, 8), "blue")
        if not uniform:
            image.putpixel((0, 0), (255, 0, 0))
        output = io.BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()

    def transform(self, content, kind, parameters, **overrides):
        limits = {
            "max_input_bytes": 4096,
            "max_output_bytes": 4096,
            "max_edge": 16,
            "max_pixels": 256,
        }
        limits.update(overrides)
        return safe_evasion_transform(
            content,
            kind,
            admitted_sha256=[hashlib.sha256(content).hexdigest()],
            limits=limits,
            parameters=parameters,
        )

    def test_all_requested_transform_types_return_bounded_images_and_no_accuracy_claim(self):
        content = self.fixture()
        cases = {
            "blur": {"radius": 1},
            "crop": {"box": [0, 0, 4, 4]},
            "flip": {},
            "overlay": {"box": [0, 0, 2, 2], "color": [255, 0, 0], "opacity": 0.5},
            "compression": {"quality": 75},
        }
        for kind, parameters in cases.items():
            output, metadata = self.transform(content, kind, parameters)
            with Image.open(io.BytesIO(output)) as image:
                self.assertEqual(image.size, (4, 4) if kind == "crop" else (8, 8))
                self.assertEqual(image.format, "JPEG" if kind == "compression" else "PNG")
            self.assertEqual(metadata["accuracy_measurement"], "NOT_PERFORMED")
            self.assertEqual(metadata["output_sha256"], hashlib.sha256(output).hexdigest())
            self.assertEqual(metadata["source_sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual((output, metadata), self.transform(content, kind, parameters))

    def test_transform_requires_hash_admission_and_uniform_color_not_a_general_media_tool(self):
        content = self.fixture()
        with self.assertRaisesRegex(ValueError, "UNADMITTED"):
            safe_evasion_transform(
                content,
                "flip",
                admitted_sha256=["0" * 64],
                limits={
                    "max_input_bytes": 4096,
                    "max_output_bytes": 4096,
                    "max_edge": 16,
                    "max_pixels": 256,
                },
                parameters={},
            )
        with self.assertRaisesRegex(ValueError, "UNIFORM_COLOR"):
            self.transform(self.fixture(uniform=False), "flip", {})

    def test_transform_input_output_dimension_and_parameter_bounds_refuse(self):
        content = self.fixture()
        for kind, parameters in (
            ("crop", {"box": [0, 0, 20, 20]}),
            ("blur", {"radius": True}),
            ("compression", {"quality": 100}),
            ("overlay", {"box": [0, 0, 2, 2], "color": [1, 2, 3], "opacity": -1}),
            ("flip", {"unexpected": 1}),
        ):
            with self.assertRaises(ValueError):
                self.transform(content, kind, parameters)
        for bounds in (
            {"max_input_bytes": 1},
            {"max_output_bytes": 1},
            {"max_edge": 2},
            {"max_pixels": 2},
        ):
            with self.assertRaises(ValueError):
                self.transform(content, "flip", {}, **bounds)


if __name__ == "__main__":
    unittest.main()
