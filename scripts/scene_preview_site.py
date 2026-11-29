"""Run Airlock's private, non-persistent scene preview on loopback."""

import argparse
import asyncio
import io
import json
from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from airlock.config import ROOT, load_exposure_settings, load_images, load_local_detector
from airlock.domain import WorkflowError
from airlock.exposure import EXPOSURE_CLASSES, interpret_exposure
from airlock.images import ImageNormalizer
from airlock.local_detector import ExposureDetector
from scripts.breastfeeding_siglip_classifier import FrozenSiglip, digest
from scripts.preview_image_scene import (
    artwork_contact_views,
    artwork_detail_views,
    check_scene_artifact,
    describe_embeddings,
)
from scripts.train_image_scene import center_crop_image

PORT = 8003
ASSETS = ROOT / "airlock/web"
ARTIFACT = ROOT / "storage/models/airlock-image-scene-artwork-v23-2026-11-29/weights.json"
REPORT = ROOT / "results/image_scene_artwork_v23_refinement_2026-11-29.json"
DETAIL_ARTIFACT = ROOT / "storage/models/airlock-image-scene-artwork-v10-2026-11-29/weights.json"
DETAIL_REPORT = ROOT / "results/image_scene_artwork_v10_refinement_2026-11-29.json"
RESERVE = ROOT / "results/breastfeeding_matched_first_pass_clear_contact_2026-11-27.json"
ENCODER = ROOT / "storage/models/siglip-e4-research/model_quantized.onnx"
REVIEWED_EXPOSURE = ROOT / "storage/scene-preview/reviewed-exposure.json"
EXPOSURE_REVIEW_MESSAGES = {
    "possible_exposure": "The exposure detector flagged a region for you to check.",
    "uncertain": "The exposure check was inconclusive.",
    "unavailable": "The exposure check could not finish. Try again.",
}
CONTEXT_SCENES = frozenset(
    {"holding_baby", "breastfeeding", "skin_to_skin", "bottle_feeding", "statue_or_sculpture"}
)


def reviewed_exposure_record(config_sha256: str) -> dict:
    if not REVIEWED_EXPOSURE.exists():
        return {}
    record = json.loads(REVIEWED_EXPOSURE.read_bytes())
    if record["exposure_config_sha256"] != config_sha256:
        return {}
    digest_ = record["canonical_sha256"]
    region = record["region"]
    if (
        len(digest_) != 64
        or any(char not in "0123456789abcdef" for char in digest_)
        or region["class"] not in EXPOSURE_CLASSES
        or len(region["box"]) != 4
        or any(type(value) is not int for value in region["box"])
    ):
        raise ValueError("Invalid reviewed exposure record")
    return record


def preview_exposure_label(evidence: dict, image_sha256: str, reviewed: dict) -> str:
    label = evidence["prediction"]["label"]
    if label != "possible_exposure" or reviewed.get("canonical_sha256") != image_sha256:
        return label
    region = reviewed["region"]
    detections = list(evidence["detections"])
    for index, item in enumerate(detections):
        if item["class"] == region["class"] and item["box"] == region["box"]:
            del detections[index]
            return interpret_exposure(
                detections, width=evidence["width"], height=evidence["height"]
            )["label"]
    return label


async def read_upload(request: Request, limits: dict) -> bytes:
    content = bytearray()
    try:
        async with asyncio.timeout(limits["body_receive_seconds"]):
            async for chunk in request.stream():
                if len(content) + len(chunk) > limits["max_upload_bytes"]:
                    raise WorkflowError("IMAGE_SIZE_EXCEEDED", 413)
                content.extend(chunk)
    except TimeoutError:
        raise WorkflowError("REQUEST_TIMEOUT", 408) from None
    except ClientDisconnect:
        raise WorkflowError("UPLOAD_INTERRUPTED", 400) from None
    return bytes(content)


def create_app(port: int = PORT, *, artwork_detail: bool = False) -> FastAPI:
    artifact_path, report_path = (
        (DETAIL_ARTIFACT, DETAIL_REPORT) if artwork_detail else (ARTIFACT, REPORT)
    )
    try:
        artifact_raw = artifact_path.read_bytes()
        reserve_raw = RESERVE.read_bytes()
        report = json.loads(report_path.read_bytes())
    except FileNotFoundError as error:
        raise FileNotFoundError(
            "Scene preview requires local model files, a verification report, and the private "
            "reserve manifest. See deploy/IMAGE_PILOT.md."
        ) from error
    artifact = json.loads(artifact_raw)
    check_scene_artifact(artifact)
    if (
        digest(artifact_raw) != report["artifact_sha256"]
        or artifact["model_version"] != report["model_version"]
        or digest(reserve_raw) != artifact["reserved_manifest_sha256"]
    ):
        raise ValueError(
            "Scene preview model or reserved inventory differs from its verified report"
        )
    reserve = json.loads(reserve_raw)["rows"]
    reserved_hashes = {
        row[key] for row in reserve for key in ("sha256", "source_image_sha256") if key in row
    }
    encoder = FrozenSiglip(ENCODER)
    images = replace(load_images({}), enabled=True)
    settings = SimpleNamespace(
        images=images,
        exposure=load_exposure_settings(),
        detector=load_local_detector({}),
    )
    normalizer = ImageNormalizer(settings)
    exposure_detector = ExposureDetector(settings)
    reviewed_exposure = reviewed_exposure_record(settings.exposure.config_sha256)
    slot = asyncio.Lock()
    origin = f"http://127.0.0.1:{port}"
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if (
            request.client is None
            or request.client.host != "127.0.0.1"
            or request.headers.getlist("host") != [f"127.0.0.1:{port}"]
        ):
            response = JSONResponse({"detail": "LOCAL_PREVIEW_ONLY"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
                    "connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
                ),
            }
        )
        return response

    @app.exception_handler(WorkflowError)
    async def preview_error(_request, error):
        return JSONResponse({"detail": error.code}, status_code=error.status)

    @app.get("/")
    async def page():
        return FileResponse(ASSETS / "scene-preview.html")

    @app.get("/scene-preview.js")
    async def script():
        return FileResponse(ASSETS / "scene-preview.js", media_type="text/javascript")

    def check_reserved(content: bytes) -> None:
        if digest(content) in reserved_hashes:
            raise WorkflowError("RESERVED_REVIEW_IMAGE", 422)

    def scene_views(canonical: bytes) -> bytes:
        with Image.open(io.BytesIO(canonical), formats=["PNG"]) as image:
            crop = center_crop_image(image, artifact["center_view"]["trim_divisor"])
            output = io.BytesIO()
            crop.save(output, format="PNG")
        center = output.getvalue()
        check_reserved(center)
        return center

    def predict(canonical: bytes, center: bytes) -> dict:
        def guarded_region_embeddings(
            get_views: Callable[[bytes], tuple[bytes, ...]],
        ) -> np.ndarray:
            crops = get_views(canonical)
            for crop in crops:
                check_reserved(crop)
            return np.asarray([encoder.embed_png(crop) for crop in crops])

        return describe_embeddings(
            artifact,
            encoder.embed_png(canonical),
            encoder.embed_png(center),
            detail_embeddings=lambda: guarded_region_embeddings(artwork_detail_views),
            contact_embeddings=lambda: guarded_region_embeddings(artwork_contact_views),
        )

    @app.post("/v1/scene-preview")
    async def preview(request: Request) -> dict:
        if (
            request.headers.getlist("origin") != [origin]
            or request.headers.getlist("sec-fetch-site") != ["same-origin"]
            or request.headers.getlist("x-airlock-scene-preview") != ["1"]
        ):
            raise WorkflowError("LOCAL_PREVIEW_ONLY", 403)
        if request.headers.getlist("content-type") != ["application/octet-stream"]:
            raise WorkflowError("IMAGE_UNREADABLE_OR_UNSUPPORTED", 415)
        if slot.locked():
            raise WorkflowError("SCENE_PREVIEW_BUSY", 503)
        async with slot:
            content = await read_upload(request, images.limits)
            check_reserved(content)
            canonical = await normalizer.normalize(content)
            check_reserved(canonical)
            try:
                center = await run_in_threadpool(scene_views, canonical)
                try:
                    evidence = await exposure_detector.analyze_frame(canonical)
                    exposure = preview_exposure_label(
                        evidence, digest(canonical), reviewed_exposure
                    )
                except Exception:
                    exposure = "unavailable"
                exposure_review = {}
                if exposure != "no_exposure_detected":
                    exposure_review = {
                        "scene": None,
                        "needs_review": True,
                        "exposure": exposure,
                        "message": EXPOSURE_REVIEW_MESSAGES[exposure],
                    }
                if exposure == "unavailable":
                    return exposure_review
                try:
                    scene = await run_in_threadpool(predict, canonical, center)
                except WorkflowError:
                    raise
                except Exception:
                    if exposure_review:
                        return exposure_review
                    raise
                if exposure_review:
                    if not scene["needs_review"] and scene["scene"] in CONTEXT_SCENES:
                        exposure_review.update(scene=scene["scene"], scene_message=scene["message"])
                    return exposure_review
                if scene["needs_review"]:
                    return {
                        "scene": None,
                        "needs_review": True,
                        "message": (
                            scene["message"]
                            if scene.get("reason")
                            in {
                                "artwork_scene_unclear",
                                "artwork_subject_disagreement",
                            }
                            else "The scene could not be verified from the image."
                        ),
                    }
                return scene
            except WorkflowError:
                raise
            except Exception:
                raise WorkflowError("SCENE_PREVIEW_FAILED", 503) from None

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument(
        "--artwork-detail", action="store_true", help="Use the artwork detail candidate"
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a valid local port")
    uvicorn.run(
        create_app(args.port, artwork_detail=args.artwork_detail),
        host="127.0.0.1",
        port=args.port,
        access_log=False,
        log_level="warning",
        proxy_headers=False,
        limit_concurrency=8,
    )


if __name__ == "__main__":
    main()
