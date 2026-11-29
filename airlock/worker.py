"""Lease-aware worker for mocked, score-only, and private exposure scans."""

from __future__ import annotations

import asyncio
import math
import sqlite3
import threading
import time
from dataclasses import replace
from typing import Callable, Protocol, TypedDict

from airlock.config import Settings
from airlock.domain import Outcome, Scenario, State, WorkflowError, mock_decision
from airlock.store import Claim, Store


class DetectorResult(TypedDict):
    detector_id: str
    scores: dict[str, float]
    latency_ms: float
    error: str | None


class Detector(Protocol):
    id: str

    async def score(self, frame: bytes) -> DetectorResult: ...


class MockDetector:
    id = "mock_detector"

    def __init__(self, scenario: Scenario, settings: Settings) -> None:
        self.scenario, self.settings = scenario, settings

    async def score(self, frame: bytes) -> DetectorResult:
        started = time.perf_counter()
        scores: dict[str, float] = {}
        error = None
        try:
            if self.scenario == Scenario.ERROR:
                raise ValueError("mock failure")
            if self.scenario == Scenario.TIMEOUT:
                await asyncio.sleep(self.settings.detector_seconds * 2)
            if self.scenario == Scenario.ESCALATE:
                scores = {"mock_escalation_signal": 1.0}
            else:
                name = {Scenario.REJECT: "reject_score", Scenario.HOLD: "hold_score"}.get(
                    self.scenario, "approve_score"
                )
                scores = {"mock_violation_signal": self.settings.simulation[name]}
        except Exception:
            error = "MOCK_DETECTOR_ERROR"
        return {
            "detector_id": self.id,
            "scores": scores,
            "latency_ms": (time.perf_counter() - started) * 1000,
            "error": error,
        }


class Worker:
    def __init__(
        self,
        store: Store,
        detector_factory: Callable[[Scenario, Settings], Detector] = MockDetector,
    ) -> None:
        self.store, self.settings, self.detector_factory = store, store.settings, detector_factory
        self._detector_thread: threading.Thread | None = None
        self._scan_lock = asyncio.Lock()
        self._video_slot = threading.Lock()
        self._local = None
        from airlock.observability import Monitor

        self.monitor = Monitor(self.settings)
        if self.settings.detector.enabled:
            from airlock.local_detector import ExposureDetector, LocalDetector

            self._local = (
                ExposureDetector(self.settings)
                if self.settings.exposure
                else LocalDetector(self.settings)
            )

    async def _call_detector(self, claim: Claim) -> tuple[str, DetectorResult]:
        # One daemon slot per worker. Blocking calls cannot block the worker loop,
        # accumulate threads, or return an accepted result after the deadline.
        async with self._scan_lock:
            if self._detector_thread is not None and self._detector_thread.is_alive():
                raise TimeoutError
            done = threading.Event()
            result = []

            def invoke() -> None:
                try:
                    detector = self.detector_factory(claim.scenario, self.settings)

                    async def execute() -> DetectorResult:
                        return await asyncio.wait_for(
                            detector.score(claim.media),
                            min(self.settings.detector_seconds, self.settings.layer1_seconds),
                        )

                    result.append((detector.id, asyncio.run(execute())))
                except BaseException:
                    pass
                finally:
                    done.set()

            deadline = time.monotonic() + min(
                self.settings.detector_seconds, self.settings.layer1_seconds
            )
            self._detector_thread = threading.Thread(target=invoke, daemon=True)
            self._detector_thread.start()
            while not done.is_set():
                if time.monotonic() >= deadline:
                    raise TimeoutError
                await asyncio.sleep(min(0.005, max(0, deadline - time.monotonic())))
            if time.monotonic() >= deadline:
                raise TimeoutError
            if not result:
                if time.monotonic() >= deadline - 0.005:
                    raise TimeoutError
                raise ValueError("Detector failed")
            return result[0]

    async def scan(self, claim: Claim) -> Outcome:
        if claim.config_sha256 != self.settings.config_sha256:
            return Outcome(State.HELD, "CONFIG_MISMATCH")
        if not self.store.admitted(claim.media, claim.media_sha256):
            return Outcome(State.HELD, "STORAGE_INTEGRITY_ERROR")
        if self._local is not None:
            return await self._local.scan(claim)
        if claim.media_sha256 in self.settings.video.fixtures:
            return await self.scan_video(claim)
        return await self.score_frame(claim)

    async def scan_video(self, claim: Claim) -> Outcome:
        from airlock.video import Video, aggregate

        if not self._video_slot.acquire(blocking=False):
            return Outcome(State.HELD, "SCAN_TIMEOUT")

        try:
            preprocessing = asyncio.get_running_loop().run_in_executor(
                None, Video(self.settings).prepare, claim.media
            )
        except Exception:
            self._video_slot.release()
            return Outcome(State.HELD, "MEDIA_PREPROCESSING_ERROR")

        def release_slot(operation):
            self._video_slot.release()
            if not operation.cancelled():
                operation.exception()

        preprocessing.add_done_callback(release_slot)

        try:
            async with asyncio.timeout(self.settings.video.limits["layer1_seconds"]):
                # Wait deadlines must not cancel queued work before slot cleanup.
                frames, evidence = await asyncio.shield(preprocessing)
                evidence["frames"] = [
                    {"id": str(i), "source_index": index, "time": timestamp, "processed": False}
                    for i, (index, timestamp) in enumerate(
                        zip(evidence["sample_indices"], evidence["sample_times"])
                    )
                ]
                scores = []
                for position, frame in enumerate(frames):
                    outcome = await self.score_frame(replace(claim, media=frame))
                    evidence["frames"][position].update(
                        processed=True, score=outcome.simulated_score, reason=outcome.reason
                    )
                    if outcome.state == State.ESCALATED or outcome.reason in (
                        "DETECTOR_ERROR",
                        "SCAN_TIMEOUT",
                        "CONFIG_ERROR",
                    ):
                        return replace(outcome, evidence=evidence)
                    scores.append(outcome.simulated_score)
                evidence["features"] = aggregate(
                    scores,
                    int(self.settings.video.limits["top_k"]),
                    self.settings.video.limits["feature_cutoff"],
                )
                outcome = mock_decision(
                    evidence["features"]["maximum"],
                    self.settings.simulation["approve_max"],
                    self.settings.simulation["reject_min"],
                )
                return replace(outcome, evidence=evidence)
        except TimeoutError:
            return Outcome(State.HELD, "SCAN_TIMEOUT")
        except Exception:
            return Outcome(State.HELD, "MEDIA_PREPROCESSING_ERROR")

    async def score_frame(self, claim: Claim) -> Outcome:
        try:
            detector_id, result = await self._call_detector(claim)
            if set(result) != {"detector_id", "scores", "latency_ms", "error"}:
                raise ValueError("malformed detector response")
            if result["detector_id"] != detector_id or not isinstance(result["scores"], dict):
                raise ValueError("malformed detector response")
            latency = result["latency_ms"]
            values = [latency, *result["scores"].values()]
            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
                for value in values
            ):
                raise ValueError("invalid detector values")
            if any(value > 1 for value in result["scores"].values()):
                raise ValueError("invalid detector scores")
            if result["error"] is not None:
                return Outcome(State.HELD, "DETECTOR_ERROR")
            if result["scores"].get("mock_escalation_signal") == 1:
                return Outcome(State.ESCALATED, "SEVERE_CATEGORY_ESCALATION")
            return mock_decision(
                result["scores"].get("mock_violation_signal"),
                self.settings.simulation["approve_max"],
                self.settings.simulation["reject_min"],
            )
        except TimeoutError:
            return Outcome(State.HELD, "SCAN_TIMEOUT")
        except Exception:
            # Do not store exception strings, which might contain media or credentials.
            return Outcome(State.HELD, "DETECTOR_ERROR")

    async def run_once(self) -> bool:
        self.store.recover_expired()
        if not self.settings.exposure:
            self.store.publish_ready()
        # A timed-out background operation may still be finishing. Do not claim
        # another job merely to permanently HOLD it because this slot is busy.
        if self._video_slot.locked() or (
            self._detector_thread is not None and self._detector_thread.is_alive()
        ):
            self.monitor.publish("blocked")
            return False
        claim = self.store.claim()
        if claim is None:
            self.monitor.publish()
            return False
        outcome = await self.scan(claim)
        if (
            self.store.complete(claim, outcome)
            and outcome.state == State.APPROVED
            and not self.settings.exposure
        ):
            self.store.publish(claim.submission_id)
        self.monitor.publish()
        return True

    async def run(self) -> None:
        while True:
            try:
                worked = await self.run_once()
            except (sqlite3.Error, WorkflowError):
                # Retry storage failures without assuming any decision was committed.
                worked = False
                self.monitor.publish("storage_error")
            if not worked:
                await asyncio.sleep(self.settings.poll_seconds)
