"""Tests of the exposure rule using mocked detection payloads only."""

from unittest import TestCase

from airlock.exposure import interpret_exposure


def detection(category, score=0.9, box=None):
    return {"class": category, "score": score, "box": [10, 10, 20, 20] if box is None else box}


def predict(*detections):
    return interpret_exposure(list(detections), width=100, height=100)


class ExposureTests(TestCase):
    def test_absence_and_harmless_classes_are_no_detected_exposure(self):
        expected = {"label": "no_exposure_detected", "score": None}
        self.assertEqual(predict(), expected)
        self.assertEqual(
            predict(
                detection("FEMALE_GENITALIA_COVERED"),
                detection("ANUS_COVERED"),
                detection("FEMALE_BREAST_COVERED"),
                detection("MALE_BREAST_EXPOSED"),
                detection("BELLY_EXPOSED"),
                detection("BUTTOCKS_COVERED"),
                detection("FACE_FEMALE"),
            ),
            expected,
        )

    def test_exact_exposed_classes_trigger_with_raw_detector_score(self):
        for category in (
            "FEMALE_GENITALIA_EXPOSED",
            "MALE_GENITALIA_EXPOSED",
            "ANUS_EXPOSED",
            "FEMALE_BREAST_EXPOSED",
            "BUTTOCKS_EXPOSED",
        ):
            with self.subTest(category=category):
                self.assertEqual(
                    predict(detection(category, 0.37)),
                    {"label": "possible_exposure", "score": 0.37},
                )

    def test_overlapping_matching_covered_signal_is_uncertain(self):
        for exposed, covered in (
            ("FEMALE_GENITALIA_EXPOSED", "FEMALE_GENITALIA_COVERED"),
            ("MALE_GENITALIA_EXPOSED", "FEMALE_GENITALIA_COVERED"),
            ("ANUS_EXPOSED", "ANUS_COVERED"),
            ("FEMALE_BREAST_EXPOSED", "FEMALE_BREAST_COVERED"),
            ("BUTTOCKS_EXPOSED", "BUTTOCKS_COVERED"),
        ):
            with self.subTest(exposed=exposed):
                self.assertEqual(
                    predict(detection(exposed), detection(covered, 0.3, [12, 12, 25, 25])),
                    {"label": "uncertain", "score": None},
                )

    def test_unrelated_coverage_does_not_hide_a_separate_exposed_region(self):
        self.assertEqual(
            predict(
                detection("FEMALE_GENITALIA_EXPOSED", 0.92),
                detection("FEMALE_GENITALIA_COVERED"),
                detection("FEMALE_GENITALIA_EXPOSED", 0.61, [68, 68, 5, 5]),
                detection("ANUS_COVERED", 0.99, [68, 68, 5, 5]),
            ),
            {"label": "possible_exposure", "score": 0.61},
        )

    def test_malformed_detections_raise_instead_of_suggesting_no_exposure(self):
        for invalid in (
            {},
            detection("UNRECOGNIZED"),
            detection("BELLY_EXPOSED", True),
            detection("BELLY_EXPOSED", float("nan")),
            detection("BELLY_EXPOSED", 1.01),
            detection("BELLY_EXPOSED", box=[99, 10, 2, 20]),
            detection("BELLY_EXPOSED", box=[0, 0, 0, 0]),
            detection("BELLY_EXPOSED", box=[10, 0, 5.0, 10]),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                predict(detection("ANUS_EXPOSED"), invalid)
        with self.assertRaises(ValueError):
            interpret_exposure([], width=True, height=100)
