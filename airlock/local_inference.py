"""Offline CPU-only inference child. Pinned ONNX data, no remote code or downloads."""

import hashlib
import importlib.metadata
import io
import json
import sys
from pathlib import Path


def infer(content, config):
    import numpy as np
    import onnxruntime as ort
    from PIL import Image

    if (
        importlib.metadata.version("onnxruntime") != config["runtime_version"]
        or importlib.metadata.version("numpy") != config["numpy_version"]
    ):
        raise ValueError("Runtime identity")
    model = Path(config["model_path"])
    if model.is_symlink() or model.stat().st_size != config["model_bytes"]:
        raise ValueError("Model identity")
    if hashlib.sha256(model.read_bytes()).hexdigest() != config["model_sha256"]:
        raise ValueError("Model identity")
    processor = model.parent / "preprocessor_config.json"
    if hashlib.sha256(processor.read_bytes()).hexdigest() != config["processor_sha256"]:
        raise ValueError("Processor identity")
    with Image.open(io.BytesIO(content), formats=["PNG", "PPM"]) as image:
        if image.width * image.height > config["limits"]["max_input_pixels"]:
            raise ValueError("Input dimensions")
        image.load()
        rgb = image.convert("RGB").resize((224, 224), Image.Resampling.BILINEAR)
        pixels = np.asarray(rgb, dtype=np.float32)
        pixels = (pixels * np.float32(1 / 255) - np.float32(0.5)) / np.float32(0.5)
        tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = config["limits"]["threads"]
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.log_severity_level = 3
    session = ort.InferenceSession(
        str(model), sess_options=options, providers=["CPUExecutionProvider"]
    )
    session.disable_fallback()
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise ValueError("Unexpected execution provider")
    if [x.name for x in session.get_inputs()] != ["pixel_values"] or [
        x.name for x in session.get_outputs()
    ] != ["logits"]:
        raise ValueError("Unexpected model interface")
    logits = session.run(["logits"], {"pixel_values": tensor})[0]
    if logits.shape != (1, 2) or not np.isfinite(logits).all():
        raise ValueError("Invalid logits")
    values = logits[0].astype(np.float64)
    exps = np.exp(values - values.max())
    scores = exps / exps.sum()
    return {
        "kind": "local_detector",
        "simulation": False,
        "calibrated": False,
        "routing": "hold_all",
        "scores": {"normal": float(scores[0]), "nsfw": float(scores[1])},
        "media_sha256": hashlib.sha256(content).hexdigest(),
        "model_sha256": config["model_sha256"],
        "processor_sha256": config["processor_sha256"],
        "model_revision": config["revision"],
        "runtime_version": config["runtime_version"],
        "numpy_version": config["numpy_version"],
        "provider": "CPUExecutionProvider",
        "preprocessing": "RGB;224x224 bilinear;/255;mean/std .5",
    }


if __name__ == "__main__":
    try:
        config = json.loads(sys.argv[1])
        content = sys.stdin.buffer.read(config["limits"]["max_input_bytes"] + 1)
        if not content or len(content) > config["limits"]["max_input_bytes"]:
            raise ValueError("Invalid input bound")
        result = json.dumps(infer(content, config), allow_nan=False).encode()
        if len(result) > config["limits"]["max_output_bytes"]:
            raise ValueError("Output bound")
        sys.stdout.buffer.write(result)
    except Exception:
        # Never print image bytes, labels from metadata, credentials or runtime errors.
        sys.exit(2)
