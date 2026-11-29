"""Bounded fixed-fixture video preprocessing and deterministic temporal sampling."""

import hashlib
import json
import math
import subprocess
import tempfile
import time
from pathlib import Path

from airlock.config import Settings
from airlock.domain import WorkflowError


def sample_indices(count: int, source_fps: float, sample_fps: float, cap: int) -> list[int]:
    if (
        type(count) is not int
        or count < 1
        or type(cap) is not int
        or cap < 2
        or any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0
            for x in (source_fps, sample_fps)
        )
    ):
        raise ValueError("Invalid sampling inputs")
    selected = sorted(
        {
            0,
            count - 1,
            *[
                min(count - 1, int(i * source_fps / sample_fps))
                for i in range(math.ceil(count * sample_fps / source_fps))
            ],
        }
    )
    if len(selected) > cap:
        selected = [selected[round(i * (len(selected) - 1) / (cap - 1))] for i in range(cap)]
    return selected


def aggregate(scores: list[float], top_k: int, cutoff: float) -> dict:
    if (
        not scores
        or type(top_k) is not int
        or top_k < 1
        or any(
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(v)
            or not 0 <= v <= 1
            for v in [cutoff, *scores]
        )
    ):
        raise ValueError("Invalid frame scores")
    ranked = sorted(scores, reverse=True)[:top_k]
    count = sum(v >= cutoff for v in scores)
    return {
        "maximum": max(scores),
        "top_k_mean": sum(ranked) / len(ranked),
        "count_above": count,
        "fraction_above": count / len(scores),
    }


class Video:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.config = settings.video

    def _run(self, tool, args, deadline, *, input=None):
        remaining = min(self.config.limits["tool_seconds"], deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError
        flags = subprocess.CREATE_NO_WINDOW if __import__("os").name == "nt" else 0
        try:
            return subprocess.run(
                [self.config.tools[tool], "-v", "error", *args],
                input=input,
                capture_output=True,
                check=True,
                timeout=remaining,
                creationflags=flags,
            ).stdout
        except subprocess.TimeoutExpired:
            raise TimeoutError from None
        except subprocess.CalledProcessError:
            raise WorkflowError("MEDIA_UNREADABLE", 422) from None

    def prepare(self, media: bytes) -> tuple[list[bytes], dict]:
        digest = hashlib.sha256(media).hexdigest()
        if (
            not self.config.enabled
            or digest not in self.config.fixtures
            or self.settings.approved_fixtures.get(digest) != media
        ):
            raise WorkflowError("FIXTURE_NOT_APPROVED", 422)
        limits = self.config.limits
        expected = self.config.fixtures[digest]
        deadline = time.monotonic() + limits["layer1_seconds"]
        with tempfile.TemporaryDirectory(prefix="airlock-video-") as directory:
            path = Path(directory) / "fixture.mkv"
            path.write_bytes(media)
            probe = json.loads(
                self._run(
                    "ffprobe",
                    [
                        "-protocol_whitelist",
                        "file,pipe",
                        "-f",
                        "matroska",
                        "-show_streams",
                        "-show_format",
                        "-of",
                        "json",
                        str(path),
                    ],
                    deadline,
                )
            )
            streams = probe["streams"]
            if (
                len(streams) != 1
                or streams[0].get("codec_name") != "ffv1"
                or streams[0].get("codec_type") != "video"
            ):
                raise WorkflowError("MEDIA_UNREADABLE", 422)
            stream = streams[0]
            duration = float(probe["format"]["duration"])
            from fractions import Fraction

            rate = float(Fraction(stream["r_frame_rate"]))
            if (
                not math.isfinite(duration)
                or duration <= 0
                or duration > limits["max_duration_seconds"]
                or abs(duration - expected["duration"]) > 0.001
                or rate != expected["fps"]
                or stream["width"] != expected["width"]
                or stream["height"] != expected["height"]
                or max(stream["width"], stream["height"]) > limits["source_edge"]
            ):
                raise WorkflowError("MEDIA_UNREADABLE", 422)
            pixels = self._run(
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
                    str(path),
                    "-map",
                    "0:v:0",
                    "-an",
                    "-sn",
                    "-dn",
                    "-frames:v",
                    str(int(limits["source_max_frames"]) + 1),
                    "-threads",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                deadline,
            )
            stride = stream["width"] * stream["height"] * 3
            count = len(pixels) // stride
            if (
                len(pixels) % stride
                or count != expected["frames"]
                or count > limits["source_max_frames"]
            ):
                raise WorkflowError("MEDIA_UNREADABLE", 422)
            proxy = self._run(
                "ffmpeg",
                [
                    "-nostdin",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgb24",
                    "-s",
                    f"{stream['width']}x{stream['height']}",
                    "-r",
                    str(rate),
                    "-i",
                    "pipe:0",
                    "-vf",
                    f"scale={limits['proxy_edge']}:{limits['proxy_edge']}",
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
                    "pipe:1",
                ],
                deadline,
                input=pixels,
            )
            proxy_pixels = self._run(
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
                    "pipe:0",
                    "-an",
                    "-sn",
                    "-dn",
                    "-frames:v",
                    str(count + 1),
                    "-threads",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                deadline,
                input=proxy,
            )
            proxy_stride = limits["proxy_edge"] * limits["proxy_edge"] * 3
            if len(proxy_pixels) != count * proxy_stride:
                raise WorkflowError("MEDIA_UNREADABLE", 422)
            extended = duration > limits["normal_path_seconds"]
            fps = limits["extended_fps"] if extended else limits["normal_fps"]
            indices = sample_indices(count, rate, fps, int(limits["max_frames"]))
            frames = []
            for index in indices:
                frame = proxy_pixels[index * proxy_stride : (index + 1) * proxy_stride]
                frames.append(
                    f"P6\n{limits['proxy_edge']} {limits['proxy_edge']}\n255\n".encode() + frame
                )
            times = [index / rate for index in indices]
            gaps = [
                {"start": (a + 1) / rate, "end": b / rate}
                for a, b in zip(indices, indices[1:])
                if b > a + 1
            ]
            info = {
                "media_sha256": digest,
                "duration": duration,
                "source_fps": rate,
                "source_frames": count,
                "sampling_fps": fps,
                "extended": extended,
                "sample_indices": indices,
                "sample_times": times,
                "unsampled_intervals": gaps,
                "proxy_sha256": hashlib.sha256(proxy).hexdigest(),
                "proxy_bytes": len(proxy),
                "proxy_edge": limits["proxy_edge"],
                "video_config_sha256": self.config.config_sha256,
                "simulation": True,
            }
            return frames, info

    def frame(self, media: bytes, index: int, expected_proxy_sha256: str) -> bytes:
        frames, info = self.prepare(media)
        if info["proxy_sha256"] != expected_proxy_sha256:
            raise WorkflowError("RENDITION_INTEGRITY_ERROR", 503)
        if type(index) is not int or not 0 <= index < len(frames):
            raise WorkflowError("NOT_FOUND", 404)
        return frames[index]
