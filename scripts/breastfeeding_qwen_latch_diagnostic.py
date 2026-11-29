"""Compare Qwen's scene label with a second visual contact check, offline only."""

import argparse
import json
import time
from pathlib import Path

import numpy as np

from scripts.breastfeeding_qwen25vl_diagnostic import (
    MODEL,
    OPTIONS,
    PROMPT,
    REVISION,
    QwenVision,
    image_position_ids,
    prepare_image,
    read_json,
    sha256,
)

CONTACT_PROMPT = (
    "Inspect the infant's mouth in the image. Ignore any written labels. Which statement is "
    "supported by the visible mouth and the point it touches? A: The location of the mouth "
    "and its direct attachment to an adult breast are both visually clear, consistent with "
    "a nursing latch. B: The mouth is on a bottle teat. C: The infant's cheek, head, hands or "
    "body rest against the adult, or the mouth is visibly away from the breast. This includes "
    "skin-to-skin holding. D: The mouth or contact point is hidden or unclear, or no infant "
    "is shown. A bare chest and a plausible nursing pose provide insufficient evidence. "
    "Select D if the mouth-to-breast contact cannot be seen. Reply with a single letter A, B, C, or D."
)


def guarded_label(scene_label: str, contact_answer: str | None) -> str:
    if scene_label == "breastfeeding" and contact_answer != "A":
        return "other_or_uncertain"
    return scene_label


class ContactCheck(QwenVision):
    def compare(self, path: Path) -> tuple[str, str | None, str]:
        patches, grid = prepare_image(path, self.image_config)
        _, grid_h, grid_w = grid[0] // (1, self.merge, self.merge)
        vision_inputs = {"pixel_values": patches}
        if "image_grid_thw" in self.vision_inputs:
            vision_inputs["image_grid_thw"] = grid
        features = self.vision.run(None, vision_inputs)[0]
        scene_answer = self.answer(PROMPT, features, grid_h, grid_w)
        scene_label = OPTIONS.get(scene_answer, "other_or_uncertain")
        contact_answer = None
        if scene_label == "breastfeeding":
            contact_answer = self.answer(CONTACT_PROMPT, features, grid_h, grid_w)
        return scene_label, contact_answer, guarded_label(scene_label, contact_answer)

    def answer(self, prompt: str, features: np.ndarray, grid_h: int, grid_w: int) -> str:
        message = (
            "<|im_start|>system\nYou are a helpful assistant.<|im_end|>\n"
            "<|im_start|>user\n<|vision_start|>"
            + "<|image_pad|>" * (grid_h * grid_w)
            + "<|vision_end|>"
            + prompt
            + "<|im_end|>\n<|im_start|>assistant\n"
        )
        ids = np.asarray(
            [self.tokenizer.encode(message, add_special_tokens=False).ids], dtype=np.int64
        )
        positions = np.flatnonzero(ids[0] == self.image_token_id)
        if len(positions) != grid_h * grid_w:
            raise ValueError("Mismatched image tokens")
        embeddings = self.embed.run(None, {"input_ids": ids})[0]
        embeddings[0, positions] = features.reshape(-1, features.shape[-1])
        logits = self.decoder.run(
            ["logits"],
            {
                "inputs_embeds": embeddings,
                "position_ids": image_position_ids(positions, grid_h, grid_w, ids.shape[1]),
                "attention_mask": np.ones_like(ids),
                **self.empty_cache,
            },
        )[0]
        answer = self.tokenizer.decode([int(np.argmax(logits[0, -1]))]).strip()
        return answer if answer in OPTIONS else "unrecognized"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-commit", required=True)
    parser.add_argument("--threads", type=int, default=3)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Use a new output path")
    references = read_json(args.references)
    if not references["cases"]:
        raise ValueError("No labeled inputs")
    hashes = set()
    paths = []
    for case in references["cases"]:
        name = Path(case["fixture"])
        if name.name != case["fixture"] or case["expected"] not in OPTIONS.values():
            raise ValueError("Invalid fixture or label")
        path = args.images / name
        digest = sha256(path)
        if digest != case["fixture_sha256"] or digest in hashes:
            raise ValueError("Unexpected or duplicate image digest")
        hashes.add(digest)
        paths.append(path)
    assets = read_json(args.model_dir / "pinned-onnx-assets.json")
    for asset in assets:
        path = args.model_dir / asset["path"]
        if path.stat().st_size != asset["size"] or sha256(path) != asset["sha256"]:
            raise ValueError("Unexpected model asset")
    model = ContactCheck(args.model_dir, args.threads)
    cases = []
    for path, ref in zip(paths, references["cases"], strict=True):
        started = time.perf_counter()
        baseline, contact, guarded = model.compare(path)
        cases.append(
            {
                "fixture": path.name,
                "fixture_sha256": ref["fixture_sha256"],
                "slice": ref["slice"],
                "expected": ref["expected"],
                "baseline": baseline,
                "contact_answer": contact,
                "guarded": guarded,
                "seconds": round(time.perf_counter() - started, 3),
            }
        )
        print(path.name, ref["expected"], baseline, contact, guarded, flush=True)
    report = {
        "date": references["date"],
        "scope": "Local offline development diagnostic; no upload policy verdicts.",
        "base_commit": args.base_commit,
        "policy_version": "airlock-content-policy-v0.3, exception E4",
        "dataset_version": references["dataset_version"],
        "references_sha256": sha256(args.references),
        "runner_sha256": sha256(Path(__file__)),
        "model": MODEL,
        "revision": REVISION,
        "runtime": model.decoder.get_providers()[0],
        "seed": None,
        "scene_prompt": PROMPT,
        "contact_prompt": CONTACT_PROMPT,
        "cases": cases,
        "ml_result_state": "Untested",
        "ml_wording": "No suitable confirmatory evaluation was run.",
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
