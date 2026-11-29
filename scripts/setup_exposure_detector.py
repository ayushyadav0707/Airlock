"""Verify the installed wheel pins and stage the bundled 320n model locally."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from importlib import metadata
from pathlib import Path

import yaml

from airlock.config import ROOT, StrictLoader

MODEL_MEMBER = "nudenet/320n.onnx"
CACHE_PATH = Path("storage/models/nudenet/320n.onnx")


def verified_distribution(name: str, version: str) -> metadata.Distribution:
    """Check provenance recorded by pip after the optional hashed wheel install."""
    dist = metadata.distribution(name)
    if dist.version != version:
        raise ValueError(f"{name} differs from its pinned package version")
    expected = []
    for line in (ROOT / "requirements-exposure.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name} @ "):
            url, digest = line.removeprefix(f"{name} @ ").split(" --hash=sha256:", 1)
            expected.append((url, digest))
    if len(expected) != 1:
        raise ValueError(f"{name} is missing a unique wheel pin")
    provenance = json.loads(dist.read_text("direct_url.json") or "{}")
    if (
        provenance.get("url"),
        provenance.get("archive_info", {}).get("hashes", {}).get("sha256"),
    ) != expected[0]:
        raise ValueError(f"{name} must be installed from requirements-exposure.txt with hashes")
    return dist


def check_plain_path(path: Path) -> None:
    """Refuse model-cache paths redirected through links or reparse points."""
    for candidate in (path, *path.parents):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        expected_type = stat.S_ISREG if candidate == path else stat.S_ISDIR
        if not expected_type(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
        ):
            raise ValueError("Model path must be a regular file in ordinary directories")


def checked_bytes(path: Path, size: int, digest: str) -> bytes:
    check_plain_path(path)
    with path.open("rb") as stream:
        content = stream.read(size + 1)
    if len(content) != size or hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("Model file differs from the pinned 320n artifact")
    return content


def setup() -> dict:
    config = yaml.load((ROOT / "configs/exposure_detector.yaml").read_bytes(), Loader=StrictLoader)
    if config["model_path"] != CACHE_PATH.as_posix():
        raise ValueError("Model destination differs from the dedicated cache location")
    nude = verified_distribution("nudenet", config["package_version"])
    verified_distribution("opencv-python-headless", config["opencv_version"])
    local = yaml.load((ROOT / "configs/local_detector.yaml").read_bytes(), Loader=StrictLoader)
    for name, key in (("onnxruntime", "runtime_version"), ("numpy", "numpy_version")):
        if metadata.version(name) != local[key]:
            raise ValueError(f"{name} differs from the pinned detector runtime")

    size, digest = config["model_bytes"], config["model_sha256"]
    members = [file for file in nude.files or () if file.as_posix() == MODEL_MEMBER]
    if len(members) != 1:
        raise ValueError("Pinned wheel must contain exactly one 320n model member")
    source = Path(nude.locate_file(members[0])).absolute()
    content = checked_bytes(source, size, digest)
    target = ROOT / CACHE_PATH
    check_plain_path(target)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        check_plain_path(target)
        # Publish complete verified bytes without overwriting another setup's file.
        with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(content)
            except BaseException:
                stream.close()
                temporary.unlink()
                raise
        try:
            if os.name == "nt":
                # On Windows rename refuses an existing destination.
                temporary.rename(target)
            else:
                os.link(temporary, target)
        except FileExistsError:
            pass
        finally:
            temporary.unlink(missing_ok=True)
    checked_bytes(target, size, digest)
    return {
        "package_version": config["package_version"],
        "opencv_version": config["opencv_version"],
        "model_path": CACHE_PATH.as_posix(),
        "model_sha256": digest,
        "model_bytes": size,
        "model_origin": "bundled in the hash-pinned NudeNet wheel",
    }


if __name__ == "__main__":
    print(json.dumps(setup(), indent=2))
