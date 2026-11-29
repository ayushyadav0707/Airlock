"""Interpret localized detector evidence for the visible exposure check."""

from typing import Literal, TypedDict

from airlock.detectors import NUDENET_CATEGORIES

_COVERED_CLASS = {
    "FEMALE_BREAST_EXPOSED": "FEMALE_BREAST_COVERED",
    "BUTTOCKS_EXPOSED": "BUTTOCKS_COVERED",
    "FEMALE_GENITALIA_EXPOSED": "FEMALE_GENITALIA_COVERED",
    "MALE_GENITALIA_EXPOSED": "FEMALE_GENITALIA_COVERED",
    "ANUS_EXPOSED": "ANUS_COVERED",
}
_COVERED_CLASSES = frozenset(_COVERED_CLASS.values())
EXPOSURE_CLASSES = frozenset(_COVERED_CLASS)


class ExposurePrediction(TypedDict):
    label: Literal["possible_exposure", "no_exposure_detected", "uncertain"]
    score: float | None


def interpret_exposure(detections: object, *, width: int, height: int) -> ExposurePrediction:
    """Use only localized intimate-area detections and the model's own filtering.

    Treat a covered detection as contradictory when it contains the exposed
    box's center in the same anatomical region. The covered genital class can
    conflict with either exposed genital class because there is no separate
    covered male class. Independent exposed regions still count. The score is
    the maximum nonconflicting raw detection score, not a calibrated probability.
    """
    if type(width) is not int or type(height) is not int or width < 1 or height < 1:
        raise ValueError("INVALID_FRAME_DIMENSIONS")
    if not isinstance(detections, list):
        raise ValueError("INVALID_EXPOSURE_DETECTIONS")

    covered: dict[str, list[list[int]]] = {name: [] for name in _COVERED_CLASSES}
    exposed: list[tuple[str, float, list[int]]] = []
    for detection in detections:
        if not isinstance(detection, dict) or detection.keys() != {"class", "score", "box"}:
            raise ValueError("INVALID_EXPOSURE_DETECTION")
        category, score, box = detection["class"], detection["score"], detection["box"]
        if not isinstance(category, str) or category not in NUDENET_CATEGORIES:
            raise ValueError("INVALID_EXPOSURE_CLASS")
        if type(score) not in (int, float) or not 0 < score <= 1:
            raise ValueError("INVALID_EXPOSURE_SCORE")
        if not isinstance(box, list) or len(box) != 4 or any(type(n) is not int for n in box):
            raise ValueError("INVALID_EXPOSURE_BOX")
        x, y, w, h = box
        if not (0 <= x < x + w <= width and 0 <= y < y + h <= height):
            raise ValueError("INVALID_EXPOSURE_BOX")
        if category in _COVERED_CLASS:
            exposed.append((category, float(score), box))
        elif category in covered:
            covered[category].append(box)

    scores = []
    for category, score, (x, y, w, h) in exposed:
        center_x, center_y = x + w / 2, y + h / 2
        conflict = any(
            c_x <= center_x < c_x + c_w and c_y <= center_y < c_y + c_h
            for c_x, c_y, c_w, c_h in covered[_COVERED_CLASS[category]]
        )
        if not conflict:
            scores.append(score)

    if scores:
        return {"label": "possible_exposure", "score": max(scores)}
    if exposed:
        return {"label": "uncertain", "score": None}
    return {"label": "no_exposure_detected", "score": None}
