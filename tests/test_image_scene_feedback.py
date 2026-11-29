"""Regression checks for feedback eligibility and second-pass custody."""

import unittest
from pathlib import Path

import numpy as np

from scripts.preview_image_scene import (
    artwork_feeding_detail,
    artwork_pose_features,
    resolve_artwork_pose,
    resolve_bottle_contact,
    resolve_contact_photo,
    resolve_drawing_feeding,
    resolve_feeding_objects,
    resolve_holding_consensus,
    resolve_museum_vessel,
    resolve_painted_feeding_pair,
    resolve_photo_pose,
    resolve_print_feeding,
    resolve_scene_contact,
)
from scripts.retrain_image_scene import apply_feedback, bind_admitted_images
from scripts.train_image_scene import (
    INFANT_CARE_SCENES,
    comparison_indices,
    describe_scene,
    fit_scene_description_head,
    fitting_row_weights,
    fold_reference_positions,
    resolve_breastfeeding_artwork,
    resolve_breastfeeding_illustration,
    resolve_feeding_pair,
    resolve_scene_context,
)


class ImageSceneFeedbackTests(unittest.TestCase):
    supported = {"swimwear", "other"}

    def test_contact_photo_keeps_feeding_tied_to_an_eligible_review(self):
        feeding, holding, skin = np.eye(3)
        artwork = {"style": [[0, 0, 0], [1, 1, 1], [0, 0, 0]]}
        contact = {"descriptions": np.vstack([np.eye(3), np.zeros((4, 3))])}
        head = {
            "weights": np.vstack([np.eye(3), np.zeros((11, 3))]),
            "bias": np.zeros(3),
            "detail_weight": 2.5,
            "crop_relevance_scale": 35.0,
            "contact_weight": 4.0,
            "minimum_photo_gap": 0.004,
            "minimum_feeding_review_logit_gap": 0.85,
            "minimum_holding_logit_gap": 0.85,
            "minimum_skin_logit_gap": 1.15,
        }
        feed_review = {
            "scene": None,
            "needs_review": True,
            "alternatives": ["holding_baby", "bottle_feeding"],
        }
        other_review = dict(feed_review, alternatives=["holding_baby", "skin_to_skin"])
        skin_result = {"scene": "skin_to_skin", "needs_review": False}

        def crops():
            return np.stack((feeding, holding))

        self.assertEqual(
            resolve_contact_photo(feed_review, feeding, feeding, artwork, contact, head, crops)[
                "scene"
            ],
            "bottle_feeding",
        )
        self.assertIs(
            resolve_contact_photo(other_review, feeding, feeding, artwork, contact, head, crops),
            other_review,
        )
        self.assertIs(
            resolve_contact_photo(feed_review, feeding, skin, artwork, contact, head, crops),
            feed_review,
        )
        self.assertEqual(
            resolve_contact_photo(
                skin_result, 2 * holding, 2 * holding, artwork, contact, head, crops
            )["scene"],
            "holding_baby",
        )

    def test_photo_pose_requires_agreement_and_preserves_other_scenes(self):
        feeding, holding, skin = np.eye(3)
        artwork = {"style": [[0, 0, 0], [1, 1, 1], [0, 0, 0]]}
        contact = {"descriptions": np.vstack([np.eye(3), np.zeros((4, 3))])}
        head = {
            "weights": np.vstack([np.eye(3), np.zeros((3, 3))]),
            "bias": np.zeros(3),
            "detail_weight": 1.0,
            "minimum_photo_gap": 0.004,
            "minimum_logit_gap": 0.18,
        }
        review = {
            "scene": None,
            "needs_review": True,
            "alternatives": ["bottle_feeding", "skin_to_skin"],
        }
        sculpture = {"scene": "statue_or_sculpture", "needs_review": False}

        def crops():
            return feeding[None]

        self.assertEqual(
            resolve_photo_pose(review, feeding, feeding, artwork, contact, head, crops)["scene"],
            "bottle_feeding",
        )
        self.assertEqual(
            resolve_photo_pose(review, holding, holding, artwork, contact, head, crops)["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_photo_pose(review, feeding, holding, artwork, contact, head, crops), review
        )
        self.assertIs(resolve_photo_pose(review, skin, skin, artwork, contact, head, crops), review)
        self.assertIs(
            resolve_photo_pose(sculpture, feeding, feeding, artwork, contact, head, crops),
            sculpture,
        )

        holding_head = dict(head, minimum_logit_gap=0.55, minimum_skin_logit_gap=1.7)
        skin_response = {"scene": "skin_to_skin", "needs_review": False}
        feeding_response = {"scene": "bottle_feeding", "needs_review": False}
        self.assertEqual(
            resolve_photo_pose(review, holding, holding, artwork, contact, holding_head, crops)[
                "scene"
            ],
            "holding_baby",
        )
        self.assertIs(
            resolve_photo_pose(
                skin_response, holding, holding, artwork, contact, holding_head, crops
            ),
            skin_response,
        )
        self.assertEqual(
            resolve_photo_pose(
                skin_response, 2 * holding, 2 * holding, artwork, contact, holding_head, crops
            )["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_photo_pose(
                feeding_response, 2 * holding, 2 * holding, artwork, contact, holding_head, crops
            ),
            feeding_response,
        )

        group_head = dict(
            holding_head, minimum_secondary_photo_gap=0.001, minimum_garment_logit_gap=1.1
        )
        garment_review = dict(review, alternatives=["holding_baby", "swimwear"])
        garment_only = dict(review, alternatives=["underwear", "swimwear"])
        self.assertEqual(
            resolve_photo_pose(
                garment_review, 2 * holding, 2 * holding, artwork, contact, group_head, crops
            )["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_photo_pose(
                garment_only, 2 * holding, 2 * holding, artwork, contact, group_head, crops
            ),
            garment_only,
        )
        self.assertIs(
            resolve_photo_pose(
                garment_review, holding, holding, artwork, contact, group_head, crops
            ),
            garment_review,
        )
        context_head = dict(
            group_head,
            minimum_bottle_logit_gap=0.9,
            minimum_marginal_photo_logit_gap=1.2,
            minimum_marginal_primary_photo_gap=-0.012,
            minimum_marginal_secondary_photo_gap=-0.018,
        )
        feeding_or_swimwear = dict(review, alternatives=["bottle_feeding", "swimwear"])
        self.assertEqual(
            resolve_photo_pose(
                feeding_or_swimwear, 2 * holding, 2 * holding, artwork, contact, context_head, crops
            )["scene"],
            "holding_baby",
        )
        self.assertEqual(
            resolve_photo_pose(
                feeding_response, holding, holding, artwork, contact, context_head, crops
            )["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_photo_pose(
                feeding_response, feeding, feeding, artwork, contact, context_head, crops
            ),
            feeding_response,
        )
        marginal_artwork = {"style": [0.005 * holding, np.zeros(3), np.zeros(3)]}
        self.assertIs(
            resolve_photo_pose(
                review, holding, holding, marginal_artwork, contact, context_head, crops
            ),
            review,
        )
        self.assertEqual(
            resolve_photo_pose(
                review, 2 * holding, 2 * holding, marginal_artwork, contact, context_head, crops
            )["scene"],
            "holding_baby",
        )
        crop_head = dict(
            context_head,
            crop_relevance_scale=35.0,
            minimum_sculpture_review_logit_gap=1.4,
            minimum_marginal_photo_supporting_crops=2,
        )
        sculpture_review = dict(review, alternatives=["holding_baby", "statue_or_sculpture"])
        self.assertEqual(
            resolve_photo_pose(
                sculpture_review, 2 * holding, 2 * holding, artwork, contact, crop_head, crops
            )["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_photo_pose(
                sculpture_review,
                2 * holding,
                2 * holding,
                marginal_artwork,
                contact,
                crop_head,
                crops,
            ),
            sculpture_review,
        )
        self.assertIs(
            resolve_photo_pose(
                review, 2 * holding, 2 * holding, marginal_artwork, contact, crop_head, crops
            ),
            review,
        )
        crop_style = {"style": [0.005 * holding, 0.03 * feeding, np.zeros(3)]}
        self.assertEqual(
            resolve_photo_pose(
                review,
                2 * holding,
                2 * holding,
                crop_style,
                contact,
                crop_head,
                lambda: np.stack((feeding, 2 * feeding)),
            )["scene"],
            "holding_baby",
        )

        guarded_head = dict(crop_head, minimum_disputed_context_photo_gap=0.001)
        disputed_feeding = dict(review, reason="views_disagree")
        self.assertIs(
            resolve_photo_pose(
                disputed_feeding,
                2 * holding,
                2 * holding,
                crop_style,
                contact,
                guarded_head,
                lambda: np.stack((feeding, 2 * feeding)),
            ),
            disputed_feeding,
        )

    def test_bottle_contact_distinguishes_detail_contact_holding_and_metal(self):
        values = np.eye(7)
        feeding, holding, skin, _, metal, sculpture, unrelated = values
        head = {
            "descriptions": values,
            "minimum_metal_vessel_gap": 0.020,
            "minimum_general_vessel_gap": 0.003,
            "minimum_review_feeding_mean_gap": 0.006,
            "maximum_review_feeding_view_disagreement": 0.005,
            "minimum_review_feeding_detail_gap": 0.020,
            "minimum_holding_detail_gap": 0.001,
            "minimum_confirmed_feeding_detail_gap": 0.012,
        }
        vessel_head = {"descriptions": [metal, sculpture, unrelated]}
        review = {
            "scene": None,
            "needs_review": True,
            "alternatives": ["bottle_feeding", "skin_to_skin"],
        }
        feeding_response = {"scene": "bottle_feeding", "needs_review": False}
        statue_response = {"scene": "statue_or_sculpture", "needs_review": False}
        self.assertEqual(
            resolve_bottle_contact(
                review, feeding, feeding, head, vessel_head, lambda: feeding[None]
            )["scene"],
            "bottle_feeding",
        )
        self.assertIs(
            resolve_bottle_contact(review, skin, feeding, head, vessel_head, lambda: feeding[None]),
            review,
        )
        self.assertEqual(
            resolve_bottle_contact(
                feeding_response, feeding, feeding, head, vessel_head, lambda: holding[None]
            )["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_bottle_contact(
                feeding_response, feeding, feeding, head, vessel_head, lambda: values[:2]
            ),
            feeding_response,
        )
        self.assertEqual(
            resolve_bottle_contact(statue_response, metal, metal, head, vessel_head, None)["scene"],
            "other",
        )
        self.assertIs(
            resolve_bottle_contact(statue_response, metal, sculpture, head, vessel_head, None),
            statue_response,
        )

    def test_feeding_object_refinement_requires_object_or_contact_evidence(self):
        descriptions = np.eye(10)
        glass, ceramic, feeding, skin = descriptions[:4]
        vessel = {
            "descriptions": [glass + ceramic, skin, np.zeros(10), np.zeros(10)],
            "minimum_vessel_gap": 0.0075,
        }
        head = {
            "descriptions": descriptions,
            "minimum_object_gap": 0.035,
            "minimum_feeding_wide_gap": 0.008,
            "minimum_feeding_crop_gap": 0.015,
        }
        breastfeeding = {"scene": "breastfeeding", "needs_review": False}
        artwork_review = {"scene": None, "needs_review": True, "reason": "artwork_scene_unclear"}
        feeding_review = {
            "scene": None,
            "needs_review": True,
            "alternatives": ["skin_to_skin", "bottle_feeding"],
        }
        self.assertEqual(
            resolve_feeding_objects(breastfeeding, ceramic, ceramic, head, vessel, None)["scene"],
            "other",
        )
        self.assertEqual(
            resolve_feeding_objects(artwork_review, glass, glass, head, vessel, None)["scene"],
            "other",
        )
        self.assertIs(
            resolve_feeding_objects(breastfeeding, ceramic, feeding, head, vessel, None),
            breastfeeding,
        )
        self.assertEqual(
            resolve_feeding_objects(
                feeding_review, feeding, feeding, head, vessel, lambda: feeding[None]
            )["scene"],
            "bottle_feeding",
        )
        self.assertIs(
            resolve_feeding_objects(
                feeding_review, feeding, feeding, head, vessel, lambda: skin[None]
            ),
            feeding_review,
        )

    def test_vessel_forms_require_evidence_against_active_feeding(self):
        vessel, feeding = np.eye(2)
        head = {
            "descriptions": [[0.02, 0.02], [0, 0], [0, 0], [0, 0]],
            "minimum_vessel_gap": 0.0075,
        }
        forms = {
            "descriptions": [vessel, [0, 0], [0, 0], feeding, [0, 0]],
            "minimum_vessel_gap": 0.015,
            "maximum_general_disagreement": 0.025,
        }
        feeding_response = {"scene": "bottle_feeding", "needs_review": False}
        artwork_review = {"scene": None, "needs_review": True, "reason": "artwork_scene_unclear"}
        self.assertEqual(
            resolve_museum_vessel(feeding_response, vessel, vessel, head, forms)["scene"],
            "other",
        )
        self.assertIs(
            resolve_museum_vessel(feeding_response, vessel, feeding, head, forms), feeding_response
        )
        self.assertEqual(
            resolve_museum_vessel(artwork_review, vessel, vessel, head, forms)["scene"],
            "other",
        )
        head["descriptions"][1] = [0.06, 0.06]
        sculpture_response = {"scene": "statue_or_sculpture", "needs_review": False}
        self.assertIs(
            resolve_museum_vessel(sculpture_response, vessel, vessel, head, forms),
            sculpture_response,
        )

    def test_museum_vessel_requires_two_view_agreement_and_a_sculpture_estimate(self):
        vessel, sculpture, _, _ = np.eye(4)
        head = {"descriptions": np.eye(4), "minimum_vessel_gap": 0.0075}
        estimate = {"scene": "statue_or_sculpture", "needs_review": False}
        feeding = {"scene": "bottle_feeding", "needs_review": False}
        review = {"scene": None, "needs_review": True}
        self.assertEqual(resolve_museum_vessel(estimate, vessel, vessel, head)["scene"], "other")
        self.assertIs(resolve_museum_vessel(estimate, vessel, sculpture, head), estimate)
        self.assertIs(resolve_museum_vessel(estimate, sculpture, sculpture, head), estimate)
        self.assertIs(resolve_museum_vessel(feeding, vessel, vessel, head), feeding)
        self.assertIs(resolve_museum_vessel(review, vessel, vessel, head), review)

    def test_scene_contact_checks_the_bottle_and_preserves_uncertain_scenes(self):
        feeding, holding, bottle, _ = np.eye(4)
        art = {
            "style": [[0] * 4, [1] * 4, [0] * 4],
            "scene": [[0] * 4, holding, *([[0] * 4] * 4)],
        }
        contact = {
            "descriptions": np.eye(4),
            "minimum_photo_gap": 0.008,
            "minimum_object_gap": 0.006,
            "minimum_holding_gap": 0.012,
            "minimum_bottle_crop_gap": 0.008,
            "maximum_bottle_wide_disagreement": 0.025,
            "minimum_artwork_gap": 0.02,
            "minimum_artwork_holding_crop_gap": 0.0005,
        }
        estimate = {"scene": "bottle_feeding", "needs_review": False}
        review = {
            "scene": None,
            "needs_review": True,
            "alternatives": ["bottle_feeding", "holding_baby"],
        }
        other = {"scene": "other", "needs_review": False}
        neutral = np.full(4, 0.25)
        self.assertIs(
            resolve_scene_contact(estimate, bottle, bottle, art, contact, lambda: feeding[None]),
            estimate,
        )
        self.assertIs(
            resolve_scene_contact(estimate, bottle, bottle, art, contact, lambda: np.empty((0, 4))),
            estimate,
        )
        self.assertEqual(
            resolve_scene_contact(estimate, bottle, bottle, art, contact, lambda: bottle[None])[
                "scene"
            ],
            "other",
        )
        self.assertEqual(
            resolve_scene_contact(review, neutral, neutral, art, contact, lambda: feeding[None])[
                "scene"
            ],
            "bottle_feeding",
        )
        self.assertIs(
            resolve_scene_contact(review, neutral, neutral, art, contact, lambda: bottle[None]),
            review,
        )
        art["style"] = [[1] * 4, [0] * 4, [0] * 4]
        self.assertEqual(
            resolve_scene_contact(other, neutral, neutral, art, contact, lambda: holding[None])[
                "reason"
            ],
            "artwork_subject_disagreement",
        )

    def test_artwork_context_can_resolve_bottle_and_skin_to_skin(self):
        wide, center = np.eye(2)
        review = {
            "scene": None,
            "needs_review": True,
            "alternatives": ["bottle_feeding", "breastfeeding"],
        }
        art = {
            "schema_version": 6,
            "minimum_style_gap": 0.02,
            "minimum_context_gap": 0.006,
            "maximum_view_disagreement": 0.004,
            "style": [[1, 1], [0, 0], [0, 0]],
            "scene": [[0.2, 0.2], [0, 0], [0, 0], [0.199, 0.212], [0, 0], [0, 0]],
        }
        result = resolve_breastfeeding_artwork(review, wide, center, art)
        self.assertEqual(result["scene"], "bottle_feeding")
        self.assertIs(resolve_breastfeeding_artwork(review, wide, wide, art), review)

        review = {**review, "alternatives": ["skin_to_skin", "holding_baby"]}
        art["scene"][2] = [0.24, 0.24]
        result = resolve_breastfeeding_artwork(review, wide, center, art)
        self.assertEqual(result["scene"], "skin_to_skin")
        art["style"] = [[0, 0], [0, 0], [1, 1]]
        self.assertIs(resolve_breastfeeding_artwork(review, wide, center, art), review)

    def test_artwork_pose_uses_subject_details_with_both_wide_views(self):
        feeding, holding, background = np.eye(3)
        descriptions = np.stack([feeding, holding, background, background, background, background])
        features = artwork_pose_features(
            np.stack([feeding, holding]),
            np.stack([background, feeding, holding]),
            descriptions,
            2.0,
        )
        np.testing.assert_array_equal(features, [[1, 0, 0, 1, 1, 0], [0, 1, 0, 1, 1, 0]])

    def test_artwork_pose_requires_flat_infant_care_and_agreement(self):
        feeding, holding, sculpture = np.eye(3)
        review = {"scene": None, "needs_review": True, "reason": "artwork_scene_unclear"}
        statue = {"scene": "statue_or_sculpture", "needs_review": False}
        art = {
            "style": [[1, 1, 0], [0, 0, 1], [0, 0, 0]],
            "scene": [feeding, holding, sculpture, [0, 0, 0], sculpture, sculpture],
            "pose": {
                "weights": [1, -1, 0],
                "bias": 0,
                "minimum_artwork_gap": 0.01,
                "minimum_subject_gap": 0.007,
                "minimum_logit_gap": 0.12,
            },
        }
        self.assertEqual(
            resolve_artwork_pose(review, feeding, feeding, art)["scene"], "breastfeeding"
        )
        self.assertEqual(
            resolve_artwork_pose(review, holding, holding, art)["scene"], "holding_baby"
        )
        self.assertIs(resolve_artwork_pose(review, feeding, holding, art), review)
        self.assertIs(resolve_artwork_pose(review, feeding, sculpture, art), review)
        self.assertIs(resolve_artwork_pose(statue, feeding, feeding, art), statue)

    def test_drawing_feeding_requires_paper_and_local_feeding_evidence(self):
        drawing, sculpture = np.eye(2)
        predicted = {"scene": "statue_or_sculpture", "needs_review": False}
        art = {
            "style": [[1, 0], [0, 1], [0, 0]],
            "scene": [[1, 0], [0, 1], [0, 0], [0, 0], [0, 0], [0, 0]],
            "drawing_feeding": {
                "style": [[1, 0], [0, 1], [0, 0]],
                "minimum_style_gap": 0.02,
                "minimum_full_scene_gap": 0.014,
                "minimum_detail_scene_gap": 0.016,
            },
        }
        self.assertEqual(
            resolve_drawing_feeding(
                predicted, drawing, drawing, art, lambda: np.stack([sculpture, drawing])
            )["scene"],
            "breastfeeding",
        )
        self.assertIs(
            resolve_drawing_feeding(
                predicted, drawing, drawing, art, lambda: np.stack([sculpture])
            ),
            predicted,
        )
        self.assertIs(
            resolve_drawing_feeding(
                predicted,
                drawing,
                sculpture,
                art,
                lambda: self.fail("A disputed surface estimate must skip the scene crop"),
            ),
            predicted,
        )

    def test_holding_consensus_requires_stronger_support_to_override_breastfeeding(self):
        style, feeding, holding = np.eye(3)
        review = {"scene": None, "needs_review": True, "reason": "artwork_scene_unclear"}
        breastfeeding = {"scene": "breastfeeding", "needs_review": False}
        art = {
            "material": {"style": [[1, 0, 0], [0, 0, 0], [0, 0, 0]], "minimum_painting_gap": 0.02},
            "scene": [[0, 0, 0], [0, 0, 1], [0, 0, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0]],
            "contact": {"breastfeeding": [feeding], "holding_baby": [holding]},
            "holding_consensus": {
                "minimum_region_gap": 0.004,
                "minimum_subject_gap": 0.0,
                "review": {"minimum_wide_gap": 0.009, "minimum_regions": 6},
                "breastfeeding": {"minimum_wide_gap": 0.017, "minimum_regions": 7},
            },
        }
        weak = style + 0.012 * holding
        strong = style + 0.02 * holding
        six_views = np.stack([holding] * 6 + [feeding] * 2)
        seven_views = np.stack([holding] * 7 + [feeding])
        self.assertEqual(
            resolve_holding_consensus(review, weak, weak, art, lambda: six_views)["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_holding_consensus(breastfeeding, weak, weak, art, lambda: seven_views),
            breastfeeding,
        )
        self.assertIs(
            resolve_holding_consensus(breastfeeding, strong, strong, art, lambda: six_views),
            breastfeeding,
        )
        self.assertEqual(
            resolve_holding_consensus(breastfeeding, strong, strong, art, lambda: seven_views)[
                "scene"
            ],
            "holding_baby",
        )

    def test_print_feeding_requires_print_and_feeding_evidence_in_both_views(self):
        holding = {"scene": "holding_baby", "needs_review": False}
        print_view, non_print = np.eye(2)
        head = {
            "style": [[1, 0], [0, 1], [0, 0], [0, 0]],
            "minimum_style_gap": 0.01,
            "weights": [1, 0],
            "bias": 0,
            "minimum_feeding_margin": 0.25,
        }
        self.assertEqual(
            resolve_print_feeding(holding, print_view, print_view, head)["scene"],
            "breastfeeding",
        )
        self.assertIs(resolve_print_feeding(holding, print_view, non_print, head), holding)
        weak_feeding = {**head, "bias": -0.8}
        self.assertIs(resolve_print_feeding(holding, print_view, print_view, weak_feeding), holding)

    def test_holding_review_needs_subject_and_close_view_evidence(self):
        whole, nursing, held = np.eye(3)
        response = {"scene": None, "needs_review": True, "reason": "artwork_scene_unclear"}
        artwork = {
            "material": {"style": [[1, 0, 0], [0, 0, 0], [0, 0, 0]], "minimum_painting_gap": 0.02},
            "scene": [[0, 0, 0], [1, 0, 1], [0, 0, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0]],
            "contact": {
                "breastfeeding": [nursing],
                "holding_baby": [held],
                "minimum_feeding_gap": 0.006,
                "minimum_holding_gap": 0.004,
                "minimum_holding_views": 4,
                "maximum_global_feeding_gap": 0.003,
                "holding_review": {"minimum_whole_view_gap": 0.004, "minimum_subject_gap": 0.002},
            },
        }
        supported = np.stack([held] * 8)
        self.assertEqual(
            resolve_painted_feeding_pair(
                response, whole + held, whole + held, artwork, lambda: supported
            )["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_painted_feeding_pair(
                response,
                whole,
                whole + held,
                artwork,
                lambda: self.fail("Weak whole-view evidence must skip the contact check"),
            ),
            response,
        )

    def test_painted_feeding_pair_requires_corroborating_region_evidence(self):
        whole, feeding_view, holding_view = np.eye(3)
        artwork = {
            "material": {"style": [[1, 0, 0], [0, 0, 0], [0, 0, 0]], "minimum_painting_gap": 0.02},
            "contact": {
                "breastfeeding": [feeding_view],
                "holding_baby": [holding_view],
                "minimum_feeding_gap": 0.006,
                "minimum_holding_gap": 0.004,
                "minimum_holding_views": 4,
                "maximum_global_feeding_gap": 0.003,
            },
        }
        feeding = {"scene": "breastfeeding", "needs_review": False}
        holding = {"scene": "holding_baby", "needs_review": False}
        supported = np.stack([feeding_view] * 2 + [holding_view] * 6)
        isolated = np.stack([feeding_view] + [holding_view] * 7)
        self.assertEqual(
            resolve_painted_feeding_pair(holding, whole, whole, artwork, lambda: supported)[
                "scene"
            ],
            "breastfeeding",
        )
        self.assertIs(
            resolve_painted_feeding_pair(holding, whole, whole, artwork, lambda: isolated),
            holding,
        )
        self.assertEqual(
            resolve_painted_feeding_pair(feeding, whole, whole, artwork, lambda: isolated)["scene"],
            "holding_baby",
        )
        self.assertIs(
            resolve_painted_feeding_pair(
                holding,
                whole,
                holding_view,
                artwork,
                lambda: self.fail("A disputed material estimate skips detail crops"),
            ),
            holding,
        )

    def test_framed_painting_needs_agreement_from_artwork_and_material_checks(self):
        sculpture = {"scene": "statue_or_sculpture", "needs_review": False}
        context = {
            "schema_version": 4,
            "style": [[0.01, 0], [0, 0], [0, 0.5]],
            "scene": [[1, 0], [0, 1], [0, 0], [0, 0], [0, 0], [0, 0]],
            "minimum_style_gap": 0.02,
            "minimum_mean_scene_gap": 0.001,
            "minimum_subject_gap": 0.015,
            "maximum_view_disagreement": 0.004,
            "material": {
                "style": [[0.1, 0.1], [0, 0.06], [0, 0]],
                "minimum_painting_gap": 0.02,
            },
        }
        flat, raised = np.eye(2)
        self.assertEqual(
            resolve_breastfeeding_artwork(sculpture, flat, flat, context)["scene"],
            "breastfeeding",
        )
        self.assertIs(resolve_breastfeeding_artwork(sculpture, flat, raised, context), sculpture)
        uncertain = {**context, "material": {**context["material"], "minimum_painting_gap": 0.2}}
        self.assertIs(resolve_breastfeeding_artwork(sculpture, flat, flat, uncertain), sculpture)

    def test_artwork_feeding_detail_requires_two_clear_regions(self):
        artwork = {
            "scene": np.eye(6).tolist(),
            "detail": {
                "minimum_region_gap": 0.04,
                "minimum_supporting_regions": 2,
                "maximum_full_holding_gap": 0.10,
            },
        }
        feeding, holding, _, bottle, _, background = np.eye(6)
        unresolved = (feeding + holding) / 2
        clear_region = 0.8 * feeding + 0.2 * holding
        second_region = 0.8 * feeding + 0.2 * background
        self.assertTrue(
            artwork_feeding_detail(
                unresolved, artwork, lambda: np.stack((clear_region, second_region, bottle))
            )
        )
        self.assertFalse(
            artwork_feeding_detail(
                unresolved, artwork, lambda: np.stack((clear_region, unresolved, bottle))
            )
        )
        self.assertFalse(
            artwork_feeding_detail(
                holding, artwork, lambda: self.fail("A strong holding estimate skips detail crops")
            )
        )

    def test_artwork_check_distinguishes_flat_artwork_from_photographed_sculpture(self):
        sculpture = {"scene": "statue_or_sculpture", "needs_review": False}
        context = {
            "style": [[1, 0], [0, 1], [0, 1]],
            "scene": [[1, 0], [0, 1], [0, 0], [0, 0], [0, 0], [0, 0]],
            "minimum_style_gap": 0.005,
            "minimum_full_scene_gap": 0.008,
            "minimum_mean_scene_gap": 0.003,
        }
        artwork = np.array([1.0, 0.0])
        photograph = np.array([0.0, 1.0])
        result = resolve_breastfeeding_artwork(sculpture, artwork, artwork, context)
        self.assertEqual(result["scene"], "breastfeeding")
        self.assertIs(
            resolve_breastfeeding_artwork(sculpture, photograph, artwork, context), sculpture
        )
        holding = {"scene": "holding_baby", "needs_review": False}
        self.assertIs(resolve_breastfeeding_artwork(holding, artwork, artwork, context), holding)

    def test_flat_artwork_can_resolve_holding_or_breastfeeding(self):
        sculpture = {"scene": "statue_or_sculpture", "needs_review": False}
        context = {
            "schema_version": 2,
            "style": [[1, 1, 0], [0, 0, 0], [0, 0, 1]],
            "scene": [[1, 0, 0], [0, 1, 0], [0, 0, 0], [0, 0, 0], [2, 2, 1], [0, 0, 0]],
            "minimum_style_gap": 0.02,
            "minimum_mean_scene_gap": 0.01,
            "minimum_subject_gap": 0.015,
            "maximum_view_disagreement": 0.004,
        }
        feeding, holding, statue = np.eye(3)
        for view, label in ((feeding, "breastfeeding"), (holding, "holding_baby")):
            with self.subTest(label=label):
                result = resolve_breastfeeding_artwork(sculpture, view, view, context)
                self.assertEqual(result["scene"], label)
                self.assertFalse(result["needs_review"])
        ambiguous = resolve_breastfeeding_artwork(sculpture, holding, feeding, context)
        self.assertIsNone(ambiguous["scene"])
        self.assertTrue(ambiguous["needs_review"])
        self.assertIs(resolve_breastfeeding_artwork(sculpture, statue, statue, context), sculpture)
        self.assertIs(resolve_breastfeeding_artwork(sculpture, holding, statue, context), sculpture)
        unrelated = {**context, "scene": [[0, 0, 0]] * 5 + [[1, 1, 0]]}
        self.assertTrue(
            resolve_breastfeeding_artwork(sculpture, holding, holding, unrelated)["needs_review"]
        )

    def test_illustration_check_requires_both_views_and_a_feeding_alternative(self):
        response = {"needs_review": True, "alternatives": ["breastfeeding", "holding_baby"]}
        head = {
            "style": [[1, 0], [0, 1]],
            "scene": [[1, 0], [0, 1], [-1, 0], [0, -1]],
            "minimum_style_gap": 0.02,
            "minimum_scene_gap": 0.005,
        }
        drawn = np.array([1.0, 0.0])
        photo = np.array([0.0, 1.0])
        self.assertEqual(
            resolve_breastfeeding_illustration(response, drawn, drawn, head)["scene"],
            "breastfeeding",
        )
        self.assertIs(resolve_breastfeeding_illustration(response, drawn, photo, head), response)
        nonfeeding = {**response, "alternatives": ["bottle_feeding", "holding_baby"]}
        self.assertIs(
            resolve_breastfeeding_illustration(nonfeeding, drawn, drawn, head), nonfeeding
        )

    def test_specialist_resolves_only_the_feeding_pair_with_a_clear_margin(self):
        pair = {"needs_review": True, "alternatives": ["breastfeeding", "holding_baby"]}
        scores = np.array([0.5, 0.0])
        self.assertEqual(resolve_feeding_pair(pair, scores, 0.25)["scene"], "holding_baby")
        self.assertEqual(resolve_feeding_pair(pair, scores[::-1], 0.25)["scene"], "breastfeeding")
        self.assertIs(resolve_feeding_pair(pair, np.array([0.25, 0.0]), 0.25), pair)
        other = {**pair, "alternatives": ["bottle_feeding", "holding_baby"]}
        self.assertIs(resolve_feeding_pair(other, scores, 0.25), other)
        definite = {"needs_review": False, "scene": "swimwear"}
        self.assertIs(resolve_feeding_pair(definite, scores, 0.25), definite)

    def test_infant_care_head_can_choose_the_third_infant_label(self):
        response = {"needs_review": True, "alternatives": ["breastfeeding", "skin_to_skin"]}
        clear = resolve_scene_context(response, np.array([0.7, 0.2, 0.0]), 0.25, INFANT_CARE_SCENES)
        self.assertEqual(clear["scene"], "holding_baby")
        self.assertIs(
            resolve_scene_context(response, np.array([0.3, 0.2, 0.1]), 0.25, INFANT_CARE_SCENES),
            response,
        )

    def setUp(self):
        self.row = {
            "scene_label": "other",
            "label_basis": "airlock_human_review",
            "review_status": "development",
        }

    def apply(self, *events):
        return apply_feedback(self.row, list(events), self.supported)

    def test_corrected_scene_carries_original_label(self):
        self.assertEqual(self.apply({"label": "swimwear"}), "label_updated")
        self.assertEqual(self.row["scene_label"], "swimwear")
        self.assertEqual(self.row["prior_scene_label"], "other")
        self.assertEqual(self.row["review_status"], "development")

    def test_conflicting_and_unclear_feedback_stay_out_of_fit(self):
        for labels, status in (
            (["other", "swimwear"], "conflicting_labels"),
            (["unclear"], "unsupported_or_unclear_label"),
            (["visible_exposure"], "unsupported_or_unclear_label"),
        ):
            with self.subTest(labels=labels):
                self.assertEqual(self.apply(*({"label": label} for label in labels)), status)
                self.assertEqual(self.row["review_status"], "review_only")
                self.assertEqual([event["label"] for event in self.row["airlock_feedback"]], labels)

    def test_older_pilot_label_preserves_owner_confirmation(self):
        self.row["owner_confirmation"] = {"label": "other", "submitted_at": "2026-11-27T00:00:00Z"}
        self.assertEqual(
            self.apply({"label": "swimwear", "labeled_at": 0}), "owner_confirmation_retained"
        )
        self.assertEqual(self.row["scene_label"], "other")
        self.assertEqual(
            self.apply({"label": "swimwear", "labeled_at": 2_000_000_000}), "label_updated"
        )

    def test_unchanged_disputed_label_is_not_reinstated(self):
        self.row["review_reason"] = "Conflicting scene evidence"
        self.row["review_status"] = "review_only"
        self.assertEqual(self.apply({"label": "other"}), "existing_dispute_retained")
        self.assertEqual(self.row["review_status"], "review_only")

    def test_reserved_digest_fails_before_opening_image_path(self):
        row = {
            "id": "admitted",
            "file": "images/absent.png",
            "source_sha256": "a" * 64,
            "source": "fixture",
            "license": "fixture",
            "rights_reference": "fixture",
            "group_keys": ["source:fixture"],
        }
        reserved = {"rows": [{"id": "reserve", "sha256": "a" * 64}]}
        with self.assertRaisesRegex(ValueError, "reserved second-pass packet"):
            bind_admitted_images([row], Path("absent/images"), reserved)

    def test_weight_is_shared_by_class_and_source_including_mirrors(self):
        labels = np.array([0, 0, 0, 0, 1, 1])
        sources = np.array([1, 1, 1, 2, 1, 1])
        ordinary = fitting_row_weights(labels, 2)
        balanced = fitting_row_weights(labels, 2, sources)
        np.testing.assert_allclose(ordinary, [1 / 8] * 4 + [1 / 4] * 2)
        np.testing.assert_allclose(balanced, [1 / 12] * 3 + [1 / 4] * 3)
        mirrored = fitting_row_weights(np.tile(labels, 2), 2, np.tile(sources, 2))
        np.testing.assert_allclose(mirrored.reshape(2, -1).sum(axis=0), balanced)

    def test_scene_response_requires_agreement_and_a_clear_gap(self):
        labels = ["bottle_feeding", "holding_baby", "skin_to_skin"]
        strong = np.array([1.0, 0.5, 0.0])
        estimate = describe_scene(labels, strong, strong, 0.25)
        self.assertEqual(estimate["scene"], "bottle_feeding")
        self.assertFalse(estimate["needs_review"])
        self.assertEqual(estimate["message"], "The classifier suggests bottle feeding.")

        disagreement = describe_scene(labels, strong, np.array([0.0, 0.1, 0.3]), 0.25)
        self.assertIsNone(disagreement["scene"])
        self.assertEqual(disagreement["reason"], "views_disagree")
        self.assertEqual(disagreement["alternatives"], ["bottle_feeding", "skin_to_skin"])

        close = describe_scene(labels, np.array([0.75, 0.5, 0.0]), strong, 0.25)
        self.assertTrue(close["needs_review"])
        self.assertEqual(close["reason"], "close_labels")
        self.assertEqual(close["alternatives"], ["bottle_feeding", "holding_baby"])
        self.assertNotIn("confidence", close)

    def test_scene_response_rejects_missing_and_nonfinite_scores(self):
        labels = ["breastfeeding", "skin_to_skin"]
        full = np.array([0.2, 0.1])
        for wrong in (np.array([0.2]), np.array([np.nan, 0.1])):
            with self.subTest(scores=wrong), self.assertRaisesRegex(ValueError, "Invalid scene"):
                describe_scene(labels, wrong, full, 0.25)

    def test_fold_reference_accepts_label_edits_with_exact_image_and_group(self):
        original = {
            "id": "reviewed",
            "source_sha256": "original-hash",
            "group_keys": ["source:fixture"],
            "scene_label": "underwear",
        }
        updated = {**original, "scene_label": "swimwear"}
        with self.assertRaisesRegex(ValueError, "required image"):
            comparison_indices([updated], [original])
        np.testing.assert_array_equal(
            comparison_indices([updated], [original], match_labels=False), [0]
        )
        for key, changed in (("source_sha256", "new-hash"), ("group_keys", ["source:new"])):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "required image"):
                comparison_indices([updated], [{**original, key: changed}], match_labels=False)

    def test_description_head_standardizes_similarities_on_fitting_images(self):
        fit = np.array([[1.0, 3.0], [2.0, 7.0], [4.0, 8.0]])
        descriptions = np.eye(2)
        weights, bias = fit_scene_description_head(fit, descriptions, 0.25)
        actual = fit @ weights + bias
        np.testing.assert_allclose(actual.mean(axis=0), 0, atol=1e-12)
        np.testing.assert_allclose(actual.std(axis=0), 0.25)
        held = np.array([5.0, 2.0])
        np.testing.assert_allclose(
            held @ weights + bias, 0.25 * (held - fit.mean(axis=0)) / fit.std(axis=0)
        )
        with self.assertRaisesRegex(ValueError, "must vary"):
            fit_scene_description_head(np.ones((3, 2)), descriptions, 0.25)

    def test_original_fold_keeps_only_scoring_rows_after_unclear_review(self):
        reviewed = {
            "id": "unclear-photo",
            "source_sha256": "first-hash",
            "group_keys": ["source:first"],
            "scene_label": "breastfeeding",
            "review_status": "development",
        }
        other = {
            **reviewed,
            "id": "other-photo",
            "source_sha256": "second-hash",
            "group_keys": ["source:second"],
        }
        reference = [reviewed, other]
        unclear = {**reviewed, "scene_label": "unclear", "review_status": "review_only"}
        np.testing.assert_array_equal(
            fold_reference_positions(reference, [other], [other, unclear]), [-1, 0]
        )
        with self.assertRaisesRegex(ValueError, "required image"):
            fold_reference_positions(reference, [other], [other])
        with self.assertRaisesRegex(ValueError, "required image"):
            fold_reference_positions(
                reference, [other], [other, {**unclear, "source_sha256": "other-hash"}]
            )
