"""Descriptive E4: finite-grid enumeration/Monte Carlo plus real marker-video checks."""

import argparse
import hashlib
import json
import math
import random
import subprocess
import tempfile
from pathlib import Path

import yaml

from airlock.config import ROOT, StrictLoader, load_video
from airlock.video import sample_indices


def exact_miss(count: int, length: int, samples: list[int]) -> float:
    starts = count - length + 1
    covered = set()
    for sample in samples:
        covered.update(range(max(0, sample - length + 1), min(starts - 1, sample) + 1))
    return 1 - len(covered) / starts


def finite_periodic_miss(count: int, length: int, step: int) -> float:
    """Independent residue-count formula for a periodic grid plus last frame."""
    positions = count - length + 1
    covered = sum(
        (positions - 1 - phase) // step + 1
        for phase in range(min(step, positions))
        if length >= step or phase == 0 or phase > step - length
    )
    final_start = count - length
    phase = final_start % step
    if not (length >= step or phase == 0 or phase > step - length):
        covered += 1
    return 1 - covered / positions


def run() -> dict:
    raw = (ROOT / "configs/sampling_experiment.yaml").read_bytes()
    config = yaml.load(raw, Loader=StrictLoader)
    if config != {
        "seed": 42,
        "trials": 1000,
        "durations": [15, 60, 180],
        "sampling_fps": [0.5, 1, 2],
        "marker_seconds": [0.1, 0.25, 0.5, 1, 2],
        "source_fps": 10,
        "source_edge": 16,
        "max_frames": 200,
        "monte_carlo_tolerance": 0.08,
        "tool_seconds": 10,
    }:
        raise ValueError("Experiment configuration differs from pre-run design")
    rng = random.Random(config["seed"])
    cells = []
    decoded = []
    with tempfile.TemporaryDirectory(prefix="airlock-e4-") as directory:
        video_config = yaml.safe_load((ROOT / "configs/video.yaml").read_bytes())
        video_config["enabled"] = True
        path = Path(directory) / "video.yaml"
        path.write_text(yaml.safe_dump(video_config), encoding="utf8")
        tools = load_video({"AIRLOCK_VIDEO_CONFIG": str(path)}).tools

        def command(name, args, *, input=None):
            return subprocess.run(
                [tools[name], "-v", "error", *args],
                input=input,
                capture_output=True,
                timeout=config["tool_seconds"],
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW if __import__("os").name == "nt" else 0,
            ).stdout

        rate = config["source_fps"]
        edge = config["source_edge"]
        stride = edge * edge * 3
        for duration in config["durations"]:
            count = duration * rate
            for requested in config["marker_seconds"]:
                length = math.ceil(requested * rate)
                start = rng.randrange(count - length + 1)
                green = bytes((0, 255, 0)) * edge * edge
                blue = bytes((0, 0, 255)) * edge * edge
                pixels = b"".join(
                    blue if start <= i < start + length else green for i in range(count)
                )
                clip = Path(directory) / f"marker-{duration}-{length}.mkv"
                command(
                    "ffmpeg",
                    [
                        "-nostdin",
                        "-f",
                        "rawvideo",
                        "-pix_fmt",
                        "rgb24",
                        "-s",
                        f"{edge}x{edge}",
                        "-r",
                        str(rate),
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
                        "-threads",
                        "1",
                        "-f",
                        "matroska",
                        str(clip),
                    ],
                    input=pixels,
                )
                output = command(
                    "ffmpeg",
                    [
                        "-nostdin",
                        "-protocol_whitelist",
                        "file,pipe",
                        "-f",
                        "matroska",
                        "-c:v",
                        "ffv1",
                        "-i",
                        str(clip),
                        "-an",
                        "-sn",
                        "-dn",
                        "-threads",
                        "1",
                        "-pix_fmt",
                        "rgb24",
                        "-frames:v",
                        str(count + 1),
                        "-f",
                        "rawvideo",
                        "pipe:1",
                    ],
                )
                if output != pixels:
                    raise RuntimeError("Decoded marker pixels differ from generated ground truth")
                checks = []
                for fps in config["sampling_fps"]:
                    plan = sample_indices(count, rate, fps, config["max_frames"])
                    uncapped = sample_indices(count, rate, fps, count + 2)
                    exact = exact_miss(count, length, plan)
                    step = int(rate / fps)
                    if uncapped != sorted(set(range(0, count, step)) | {count - 1}):
                        raise RuntimeError("Uncapped sampler differs from periodic grid")
                    formula = finite_periodic_miss(count, length, step)
                    uncapped_exact = exact_miss(count, length, uncapped)
                    if formula != uncapped_exact:
                        raise RuntimeError("Finite periodic formula disagrees with enumeration")
                    continuous = max(0, 1 - length / rate * fps)
                    boundary_bound = (step + 1) / (count - length + 1)
                    if abs(formula - continuous) > boundary_bound:
                        raise RuntimeError("Unexplained continuous/finite-grid discrepancy")
                    missed = 0
                    for _ in range(config["trials"]):
                        position = rng.randrange(count - length + 1)
                        missed += not any(position <= index < position + length for index in plan)
                    observed = missed / config["trials"]
                    hit = any(
                        output[index * stride : index * stride + 3] == bytes((0, 0, 255))
                        for index in plan
                    )
                    expected = any(start <= index < start + length for index in plan)
                    if hit != expected:
                        raise RuntimeError("Marker detector disagrees with timestamps")
                    error = abs(observed - exact)
                    cells.append(
                        {
                            "duration": duration,
                            "fps": fps,
                            "requested_marker_seconds": requested,
                            "realized_marker_seconds": length / rate,
                            "trials": config["trials"],
                            "misses": missed,
                            "observed_grid_miss": observed,
                            "exact_finite_grid_miss": exact,
                            "uncapped_finite_grid_miss": uncapped_exact,
                            "uncapped_residue_formula_miss": formula,
                            "finite_boundary_difference_bound": boundary_bound,
                            "periodic_formula_matches": True,
                            "continuous_uncapped_miss": continuous,
                            "sampling_capped": len(uncapped) > len(plan),
                            "sample_count": len(plan),
                            "absolute_mc_error": error,
                            "diagnostic_within_tolerance": error <= config["monte_carlo_tolerance"],
                        }
                    )
                    checks.append({"fps": fps, "marker_detected": hit, "timestamp_agreement": True})
                decoded.append(
                    {
                        "duration": duration,
                        "marker_frames": length,
                        "marker_start_frame": start,
                        "video_sha256": hashlib.sha256(clip.read_bytes()).hexdigest(),
                        "decoded_frames": count,
                        "checks": checks,
                    }
                )
    result = {
        "label": "harmless temporal coverage experiment, not ML benefit evidence",
        "date": "2026-11-21",
        "config_sha256": hashlib.sha256(raw).hexdigest(),
        "seed": config["seed"],
        "config": config,
        "cells": cells,
        "decoded_representatives": decoded,
        "all_diagnostics_pass": all(c["diagnostic_within_tolerance"] for c in cells),
        "interpretation": [
            "Monte Carlo trials simulate frame plans; each duration/length cell also has one real FFmpeg encode/decode representative",
            "Continuous 1-L/T assumes uncapped periodic sampling and uniform phase; source-grid quantization, finite-clip starts, endpoint inclusion and frame caps change coverage",
            "Exact finite-grid enumeration is the implementation oracle; requested and realized marker lengths are separate",
            "Marker detection checks temporal coverage only; no content-classifier recall or confirmatory gate was evaluated",
        ],
        "claim_level": 3,
        "ml_result_state": "Untested",
        "policy_version": "mock-routing-v1",
        "model_version": "mock-detector-v1",
        "dataset_version": "airlock-color-markers-v1; temporary generated nonrepresentational clips",
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        raise SystemExit("Refuse overwrite of experiment record")
    result = run()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf8", newline="\n"
    )
    print(
        json.dumps(
            {
                "cells": len(result["cells"]),
                "decoded_representatives": len(result["decoded_representatives"]),
                "all_diagnostics_pass": result["all_diagnostics_pass"],
                "report": str(args.report),
            },
            indent=2,
        )
    )
