"""Reproducible harmless color-marker fixtures; never general imagery."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def generate(directory: Path, duration: int) -> Path:
    if type(duration) is not int or not 1 <= duration <= 180:
        raise ValueError("Only bounded harmless fixture durations are supported")
    reviewed = yaml.safe_load((ROOT / "configs/video.yaml").read_bytes())["tools"]["ffmpeg"]
    executable = shutil.which(reviewed["command"])
    if (
        not executable
        or hashlib.sha256(Path(executable).read_bytes()).hexdigest() != reviewed["sha256"]
    ):
        raise ValueError("Fixture generator needs the reviewed FFmpeg binary")
    directory.mkdir(parents=True, exist_ok=True)
    frames = duration * 2
    # Green base, blue middle marker, red final frame. No representational imagery.
    pixels = b"".join(
        bytes((0, 0, 255) if i == frames // 2 else (255, 0, 0) if i == frames - 1 else (0, 255, 0))
        * 32
        * 32
        for i in range(frames)
    )
    output = directory / f"colors-{duration}s.mkv"
    subprocess.run(
        [
            executable,
            "-v",
            "error",
            "-nostdin",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "32x32",
            "-r",
            "2",
            "-i",
            "pipe:0",
            "-map_metadata",
            "-1",
            "-fflags",
            "+bitexact",
            "-flags:v",
            "+bitexact",
            "-c:v",
            "ffv1",
            "-level",
            "3",
            "-threads",
            "1",
            "-f",
            "matroska",
            str(output),
        ],
        input=pixels,
        check=True,
        timeout=10,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW if __import__("os").name == "nt" else 0,
    )
    return output


if __name__ == "__main__":
    destination = ROOT / "tests/fixtures/phase2_video"
    records = []
    for duration in (2, 62):
        path = generate(destination, duration)
        records.append(
            {
                "fixture_path": path.name,
                "media_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "duration": duration,
                "fps": 2,
                "width": 32,
                "height": 32,
                "frames": duration * 2,
                "origin_group": "airlock-color-video-generator-v1",
                "dataset_version": "v1",
                "simulation": True,
            }
        )
    (destination / "inventory.json").write_text(
        json.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf8", newline="\n"
    )
