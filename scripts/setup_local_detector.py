"""Explicit one-time download of pinned public model artifacts. No images sent."""

import hashlib
import json
import stat

import httpx
import yaml

from airlock.config import ROOT


def setup():
    data = yaml.safe_load((ROOT / "configs/local_detector.yaml").read_bytes())
    target = ROOT / data["model_path"]
    base = target.parent
    if not base.resolve().is_relative_to((ROOT / "storage/models").resolve()):
        raise ValueError("Model cache escaped its dedicated root")
    for p in (base, *base.parents):
        if p.exists() and (
            p.is_symlink()
            or getattr(p.lstat(), "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
        ):
            raise ValueError("Refused reparse model cache")
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    artifacts = {
        "onnx/model_quantized.onnx": (target, data["model_sha256"], data["model_bytes"]),
        "config.json": (
            base / "config.json",
            "0e01783cf842a0acaa6b3b6594b941bee4d39a1918756b27d23f503878889696",
            764,
        ),
        "preprocessor_config.json": (
            base / "preprocessor_config.json",
            data["processor_sha256"],
            353,
        ),
    }
    outcomes = {}
    with httpx.Client(follow_redirects=True, timeout=60, trust_env=False) as client:
        for source, (path, expected, size) in artifacts.items():
            if path.exists():
                if (
                    path.stat().st_size != size
                    or hashlib.sha256(path.read_bytes()).hexdigest() != expected
                ):
                    raise ValueError(
                        "Existing artifact differs from pinned bytes; preserve it for diagnosis"
                    )
            else:
                url = f"https://huggingface.co/{data['repository']}/resolve/{data['revision']}/{source}"
                temporary = path.with_name(path.name + ".download")
                created = False
                try:
                    with temporary.open("xb") as stream, client.stream("GET", url) as response:
                        created = True
                        response.raise_for_status()
                        digest = hashlib.sha256()
                        count = 0
                        for chunk in response.iter_bytes():
                            count += len(chunk)
                            if count > size:
                                raise ValueError("Artifact exceeded pinned size")
                            digest.update(chunk)
                            stream.write(chunk)
                    if count != size or digest.hexdigest() != expected:
                        raise ValueError("Artifact identity mismatch")
                    temporary.rename(path)
                except BaseException:
                    if created:
                        temporary.unlink(missing_ok=True)
                    raise
            outcomes[source] = {"bytes": size, "sha256": expected}
    return {
        "repository": data["repository"],
        "revision": data["revision"],
        "artifacts": outcomes,
        "image_uploads": False,
        "inference_downloads": False,
    }


if __name__ == "__main__":
    print(json.dumps(setup(), indent=2))
