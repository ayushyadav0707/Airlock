"""Short-lived, stdin/stdout-only JPEG/PNG normalization worker. No credentials."""

import io
import json
import struct
import sys
import warnings
import zlib

from PIL import Image, ImageOps, PngImagePlugin

PNG = b"\x89PNG\r\n\x1a\n"


def canonical_shape(content, limits):
    if not content.startswith(PNG) or len(content) > limits["max_normalized_bytes"]:
        raise ValueError("Invalid canonical image")
    offset, dimensions, ended, seen_data = len(PNG), None, False, False
    while offset < len(content):
        size = int.from_bytes(content[offset : offset + 4], "big")
        chunk = content[offset + 4 : offset + 8]
        data = content[offset + 8 : offset + 8 + size]
        end = offset + 12 + size
        if end > len(content) or size != len(data):
            raise ValueError("Truncated canonical image")
        crc = int.from_bytes(content[end - 4 : end], "big")
        if zlib.crc32(chunk + data) & 0xFFFFFFFF != crc:
            raise ValueError("Invalid canonical checksum")
        if chunk == b"IHDR" and offset == len(PNG) and size == 13:
            w, h, depth, color, compression, filter_, interlace = struct.unpack(">IIBBBBB", data)
            if not (
                0 < w <= limits["normalized_edge"]
                and 0 < h <= limits["normalized_edge"]
                and (depth, color, compression, filter_, interlace) == (8, 2, 0, 0, 0)
            ):
                raise ValueError("Invalid canonical dimensions/format")
            dimensions = (w, h)
        elif chunk == b"IDAT" and dimensions and not ended:
            seen_data = True
        elif chunk == b"IEND" and size == 0 and seen_data and end == len(content):
            ended = True
        else:
            raise ValueError("Unexpected canonical chunk")
        offset = end
    if not ended:
        raise ValueError("Incomplete canonical image")
    return dimensions


def normalize(content, limits):
    if not content or len(content) > limits["max_upload_bytes"]:
        raise ValueError("Upload bound")
    Image.MAX_IMAGE_PIXELS = limits["max_pixels"]
    PngImagePlugin.MAX_TEXT_CHUNK = limits["max_text_bytes"]
    PngImagePlugin.MAX_TEXT_MEMORY = limits["max_text_bytes"]
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(content), formats=["JPEG", "PNG"]) as check:
            if (
                max(check.size) > limits["max_dimension"]
                or check.width * check.height > limits["max_pixels"]
                or getattr(check, "n_frames", 1) != 1
            ):
                raise ValueError("Dimensions or animation")
            check.verify()
        with Image.open(io.BytesIO(content), formats=["JPEG", "PNG"]) as source:
            source.load()
            image = ImageOps.exif_transpose(source)
            image.thumbnail(
                (limits["normalized_edge"], limits["normalized_edge"]), Image.Resampling.LANCZOS
            )
            rgba = image.convert("RGBA")
            clean = Image.new("RGB", rgba.size, "white")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            # A fresh image has no EXIF/ICC/text metadata from the upload.
            output = io.BytesIO()
            clean.save(output, format="PNG")
            result = output.getvalue()
    canonical_shape(result, limits)
    return result


if __name__ == "__main__":
    try:
        limits = json.loads(sys.argv[1])
        content = sys.stdin.buffer.read(limits["max_upload_bytes"] + 1)
        sys.stdout.buffer.write(normalize(content, limits))
    except Exception:
        # Never print original bytes, metadata, paths or decoder exception text.
        sys.exit(2)
