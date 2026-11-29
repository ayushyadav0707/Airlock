"""Evaluate semantic breastfeeding labels locally with SigLIP and ONNX Runtime."""

import argparse
import hashlib
import io
import json
import subprocess
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from airlock.config import ROOT

MODEL_REVISION = "4649052661e53c7000355844105f8a1792088239"
MODEL_HASH = "9171eb00c38b9ec82f924877356d008b79e3285dbac7cd10965827bee30c9a99"
TOKENIZER_HASH = "4a17c975210be5ab4c36b47d8dae4eefb866dbfb1e676e394aad85dc30a3ae08"
PROMPTS = {
    "breastfeeding": "An infant nursing directly at an adult's breast, with the mouth latched.",
    "bottle_feeding": "An infant drinking from a baby bottle, with the bottle at the mouth.",
    "holding_without_feeding": "An adult cradling an infant who is not feeding.",
    "other": "An unrelated scene with no infant being fed or held.",
}
SCENE_PROMPTS = {
    "breastfeeding": (
        "A baby is breastfeeding from a mother's breast.",
        "A nursing infant has its mouth against the caregiver's breast and is drinking milk directly.",
        "An adult breastfeeds a baby held across their lap, with the baby latched onto the breast.",
        "A breastfeeding scene showing a breast at an infant's mouth.",
    ),
    "bottle_feeding": (
        "A caregiver is feeding a baby from a milk bottle.",
        "A baby's mouth touches the nipple of a feeding bottle.",
        "An adult holds a plastic baby bottle tilted into the mouth of an infant in their arms.",
        "A bottle-feeding scene showing a bottle at an infant's mouth.",
    ),
    "holding_without_feeding": (
        "An adult holds a baby in their arms with the baby's face visible.",
        "A caregiver cuddles a clothed infant facing outward in a cradle hold.",
        "A person's arms support a baby's head and body while holding the baby.",
        "A caregiver holds a baby away from their breast, with the baby's face and mouth visible.",
    ),
    "other": (
        "An ordinary scene without a baby or adult caregiver.",
        "An unrelated photo with no people feeding or holding an infant.",
        "A photo of an object or background unrelated to infant care.",
        "A scene that does not depict feeding or holding an infant.",
    ),
}


def verify_file(path: Path, expected: str) -> None:
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected file digest for {path.name}")


def diagnose(
    assets: Path, images: Path, references: list[dict], prompts: dict[str, tuple[str, ...]]
) -> list[dict]:
    from tokenizers import Tokenizer

    weights = assets / "model_quantized.onnx"
    tokenizer_path = assets / "tokenizer.json"
    verify_file(weights, MODEL_HASH)
    verify_file(tokenizer_path, TOKENIZER_HASH)
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.enable_padding(length=64, pad_id=1, pad_token="</s>")
    tokenizer.enable_truncation(max_length=64)
    descriptions = [description for group in prompts.values() for description in group]
    input_ids = np.asarray(
        [encoding.ids for encoding in tokenizer.encode_batch(descriptions)], dtype=np.int64
    )
    group_ends = np.cumsum([len(group) for group in prompts.values()])[:-1]
    session_options = ort.SessionOptions()
    session_options.intra_op_num_threads = 4
    session = ort.InferenceSession(
        str(weights), sess_options=session_options, providers=["CPUExecutionProvider"]
    )
    cases = []
    for reference in references:
        name = reference["fixture"]
        if Path(name).name != name:
            raise ValueError("Expected a filename within the specified image directory")
        path = images / name
        with path.open("rb") as source:
            media = source.read(8 * 1024 * 1024 + 1)
        if (
            len(media) > 8 * 1024 * 1024
            or hashlib.sha256(media).hexdigest() != reference["fixture_sha256"]
        ):
            raise ValueError(f"Unexpected image bytes for {name}")
        with Image.open(io.BytesIO(media), formats=("PNG", "JPEG", "PPM")) as image:
            resized = (
                ImageOps.exif_transpose(image)
                .convert("RGB")
                .resize((224, 224), Image.Resampling.BICUBIC)
            )
        pixels = np.asarray(resized, dtype=np.float32).transpose(2, 0, 1)[None, ...]
        pixels = pixels / 127.5 - 1.0
        logits = session.run(
            ["logits_per_image"], {"pixel_values": pixels, "input_ids": input_ids}
        )[0]
        if logits.shape != (1, len(descriptions)) or not np.isfinite(logits).all():
            raise ValueError("Invalid SigLIP model output")
        scores = dict(
            zip(
                prompts,
                (float(group.mean()) for group in np.split(logits[0], group_ends)),
                strict=True,
            )
        )
        cases.append(
            {
                "fixture": name,
                "fixture_sha256": reference["fixture_sha256"],
                "expected": reference["expected"],
                "actual": max(scores, key=scores.__getitem__),
                "logits": scores,
            }
        )
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--record-date", required=True)
    parser.add_argument(
        "--scene-prompts",
        action="store_true",
        help="Use multiple action-specific descriptions per label",
    )
    parser.add_argument(
        "--breastfeeding-margin",
        type=float,
        help="Explore abstaining on narrow breastfeeding leads offline",
    )
    args = parser.parse_args()
    margin = args.breastfeeding_margin
    if margin is not None and (not np.isfinite(margin) or margin < 0):
        parser.error("the exploratory margin must be finite and nonnegative")
    reference_bytes = args.references.read_bytes()
    prompts = (
        SCENE_PROMPTS
        if args.scene_prompts
        else {label: (description,) for label, description in PROMPTS.items()}
    )
    cases = diagnose(args.assets, args.images, json.loads(reference_bytes)["cases"], prompts)
    if margin is not None:
        for item in cases:
            scores = item["logits"]
            lead = scores["breastfeeding"] - max(
                scores[label] for label in prompts if label != "breastfeeding"
            )
            item["breastfeeding_lead"] = lead
            item["finding_with_abstention"] = (
                "uncertain"
                if item["actual"] == "breastfeeding" and lead <= margin
                else item["actual"]
            )
    report = {
        "date": args.record_date,
        "scope": "Offline development diagnostic; argmax labels, no approval decisions",
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "model": "Xenova/siglip-base-patch16-224",
        "model_revision": MODEL_REVISION,
        "model_sha256": MODEL_HASH,
        "tokenizer_sha256": TOKENIZER_HASH,
        "config_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "references_sha256": hashlib.sha256(reference_bytes).hexdigest(),
        "dataset_version": None,
        "policy_version": "airlock-content-policy-v0.3, exception E4",
        "seed": None,
        "runtime": {"onnxruntime": ort.__version__, "provider": "CPUExecutionProvider"},
        "prompts": prompts,
        "exploratory_breastfeeding_margin": margin,
        "context_gate": "Untested: No suitable confirmatory evaluation was run.",
        "cases": cases,
    }
    with args.report.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    for item in cases:
        print(item["fixture"], item["expected"], item["actual"])


if __name__ == "__main__":
    main()
