"""Check local facial landmarks only, with no face identity or approval outputs."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

MODEL_SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
FACE_SCORE = 0.6
ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "images", "references", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        raise ValueError("Use a new report path")
    sha = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731
    if args.model.stat().st_size != 232_589 or sha(args.model.read_bytes()) != MODEL_SHA:
        raise ValueError("Unexpected YuNet asset")
    raw_references = args.references.read_bytes()
    references = json.loads(raw_references)
    model = cv2.FaceDetectorYN.create(str(args.model), "", (640, 640), FACE_SCORE, 0.3, 5000)
    results = []
    seen = set()
    for case in references["cases"]:
        name = Path(case["fixture"])
        if name.name != case["fixture"]:
            raise ValueError("Unexpected fixture path")
        path = args.images / name
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Oversized normalized fixture")
        media = path.read_bytes()
        digest = sha(media)
        if digest != case["fixture_sha256"] or digest in seen:
            raise ValueError("Fixture identity mismatch")
        seen.add(digest)
        original = cv2.imdecode(np.frombuffer(media, dtype=np.uint8), cv2.IMREAD_COLOR)
        if original is None:
            raise ValueError("Unreadable canonical image")
        height, width = original.shape[:2]
        scale = 640 / max(height, width)
        image = cv2.resize(original, (round(width * scale), round(height * scale)))
        height, width = image.shape[:2]
        model.setInputSize((width, height))
        _, faces = model.detect(image)
        points = []
        if faces is not None:
            for face in faces:
                # OpenCV's columns 10–13 are the visible-face mouth-corner estimates.
                x = float((face[10] + face[12]) / (2 * width))
                y = float((face[11] + face[13]) / (2 * height))
                if 0 <= x <= 1 and 0 <= y <= 1:
                    points.append([x, y])
        results.append({"fixture": name.name, "fixture_sha256": digest, "all_face_mouths": points})
    result = {
        "date": references["date"],
        "scope": "Local mouth localization upper bound across all faces, independent of infant selection.",
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "model": "OpenCV Zoo YuNet 2023mar",
        "model_sha256": MODEL_SHA,
        "policy_version": "airlock-content-policy-v0.3, exception E4",
        "dataset_version": references["dataset_version"],
        "references_sha256": sha(raw_references),
        "config_sha256": sha(Path(__file__).read_bytes()),
        "runtime": {"opencv": cv2.__version__, "provider": "OpenCV CPU"},
        "face_score": FACE_SCORE,
        "seed": None,
        "context_gate": "Untested: No suitable confirmatory evaluation was run.",
        "cases": results,
    }
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
