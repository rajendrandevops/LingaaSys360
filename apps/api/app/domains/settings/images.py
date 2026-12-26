"""Bounded static logo decoding; no persistence or global Pillow policy changes."""

import io
import struct
import threading
import warnings
import zlib
from contextlib import contextmanager

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_LOGOS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
MAX_LOGO_BYTES = 5 * 1024 * 1024
MAX_LOGO_SIDE = 4096
MAX_LOGO_PIXELS = 4_000_000
MAX_METADATA_BYTES = 64 * 1024
_slots = threading.BoundedSemaphore(2)


def fail(code="logo_content_invalid", message="The image content is invalid.", status=422):
    raise HTTPException(status, {"code": code, "message": message})


@contextmanager
def processing_slot():
    if not _slots.acquire(blocking=False):
        raise HTTPException(
            503,
            {
                "code": "logo_processing_busy",
                "message": "Logo validation is busy. Try again shortly.",
            },
            headers={"Retry-After": "2"},
        )
    try:
        yield
    finally:
        _slots.release()


def dimensions(width, height):
    if (
        not (0 < width <= MAX_LOGO_SIDE and 0 < height <= MAX_LOGO_SIDE)
        or width * height > MAX_LOGO_PIXELS
    ):
        fail(
            "logo_dimensions_invalid",
            "Use an image up to 4096 pixels per side and four million pixels total.",
            413,
        )


def inflate_metadata(data):
    decoder = zlib.decompressobj()
    result = decoder.decompress(data, MAX_METADATA_BYTES + 1)
    if len(result) > MAX_METADATA_BYTES or decoder.unconsumed_tail:
        fail("logo_size_invalid", "Image metadata exceeds the permitted size.", 413)
    if not decoder.eof or decoder.unused_data:
        fail()
    return len(result)


def png_limits(content):
    """Strict complete chunk framing/CRC and metadata budgets before Pillow parses it."""
    view = memoryview(content)
    offset, count, metadata, idat = 8, 0, 0, False
    while offset < len(content):
        count += 1
        if count > 1024 or offset + 12 > len(content):
            fail()
        size = struct.unpack_from(">I", view, offset)[0]
        end = offset + 12 + size
        if end > len(content):
            fail()
        kind = bytes(view[offset + 4 : offset + 8])
        data = view[offset + 8 : offset + 8 + size]
        if not all(65 <= byte <= 90 or 97 <= byte <= 122 for byte in kind):
            fail()
        if not kind[0] & 32 and kind not in {b"IHDR", b"PLTE", b"IDAT", b"IEND"}:
            fail()
        if (
            zlib.crc32(view[offset + 4 : offset + 8 + size])
            != struct.unpack_from(">I", view, end - 4)[0]
        ):
            fail()
        if count == 1:
            if kind != b"IHDR" or size != 13:
                fail()
            dimensions(*struct.unpack_from(">II", data))
        elif kind == b"IHDR":
            fail()
        if kind == b"IDAT":
            idat = True
        elif kind == b"IEND":
            if size or end != len(content) or not idat:
                fail()
            return
        elif kind not in {b"IHDR", b"PLTE", b"tRNS"}:
            metadata += size
            if metadata > MAX_METADATA_BYTES:
                fail("logo_size_invalid", "Image metadata exceeds the permitted size.", 413)
            if kind in {b"zTXt", b"iCCP"}:
                raw = bytes(data)
                split = raw.find(b"\0")
                if not 1 <= split <= 79 or raw[split + 1 : split + 2] != b"\0":
                    fail()
                metadata += inflate_metadata(raw[split + 2 :])
            elif kind == b"iTXt":
                raw = bytes(data)
                split = raw.find(b"\0")
                if not 1 <= split <= 79 or len(raw) < split + 3:
                    fail()
                flag, method = raw[split + 1 : split + 3]
                if flag not in (0, 1) or method != 0:
                    fail()
                pieces = raw[split + 3 :].split(b"\0", 2)
                if len(pieces) != 3:
                    fail()
                if flag:
                    metadata += inflate_metadata(pieces[2])
            if metadata > MAX_METADATA_BYTES:
                fail("logo_size_invalid", "Image metadata exceeds the permitted size.", 413)
        offset = end
    fail()


def webp_limits(content):
    """Bound the canvas before Pillow creates libwebp's animation decoder."""
    if (
        len(content) < 20
        or content[8:12] != b"WEBP"
        or struct.unpack_from("<I", content, 4)[0] + 8 != len(content)
    ):
        fail()
    kind = content[12:16]
    size = struct.unpack_from("<I", content, 16)[0]
    if 20 + size + (size & 1) > len(content):
        fail()
    data = content[20 : 20 + min(size, 10)]
    if kind == b"VP8X" and size == 10:
        if data[0] & 2:
            fail(message="Use a static, single-frame logo.")
        width = 1 + int.from_bytes(data[4:7], "little")
        height = 1 + int.from_bytes(data[7:10], "little")
    elif kind == b"VP8 " and size >= 10 and data[3:6] == b"\x9d\x01\x2a":
        width, height = struct.unpack_from("<HH", data, 6)
        width, height = width & 0x3FFF, height & 0x3FFF
    elif kind == b"VP8L" and size >= 5 and data[0] == 0x2F:
        packed = int.from_bytes(data[1:5], "little")
        width, height = 1 + (packed & 0x3FFF), 1 + ((packed >> 14) & 0x3FFF)
    else:
        fail()
    dimensions(width, height)


class BoundedOutput(io.BytesIO):
    def write(self, data):
        if self.tell() + len(data) > MAX_LOGO_BYTES:
            fail("logo_size_invalid", "Normalized logo exceeds 5 MiB. Choose a smaller image.", 413)
        return super().write(data)


def normalize_logo(content, content_type):
    if content_type not in ALLOWED_LOGOS:
        fail("logo_type_invalid", "Use a PNG, JPEG, or WEBP image.", 415)
    if not content or len(content) > MAX_LOGO_BYTES:
        fail("logo_size_invalid", "Choose a non-empty image no larger than 5 MiB.", 413)
    try:
        if content.startswith(b"\x89PNG\r\n\x1a\n"):
            png_limits(content)
        elif content.startswith(b"\xff\xd8") and not content.endswith(b"\xff\xd9"):
            fail()
        elif content.startswith(b"RIFF"):
            webp_limits(content)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content), formats=list(ALLOWED_LOGOS.values())) as probe:
                if probe.format != ALLOWED_LOGOS[content_type]:
                    fail(message="File content does not match its declared image format.")
                dimensions(*probe.size)
                if getattr(probe, "n_frames", 1) != 1:
                    fail(message="Use a static, single-frame logo.")
                probe.verify()
            with Image.open(io.BytesIO(content), formats=list(ALLOWED_LOGOS.values())) as image:
                image.load()
                with ImageOps.exif_transpose(image) as oriented:
                    mode = (
                        "RGBA"
                        if "A" in oriented.getbands() or "transparency" in oriented.info
                        else "RGB"
                    )
                    with oriented.convert(mode) as pixels, Image.new(mode, oriented.size) as clean:
                        clean.paste(pixels)
                        # Copy pixels only; never forward EXIF, ICC, text, filenames or timestamps.
                        output = BoundedOutput()
                        clean.save(output, format="PNG")
                        return output.getvalue()
    except HTTPException:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        fail("logo_dimensions_invalid", "The image exceeds the permitted resource limits.", 413)
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        TypeError,
        OverflowError,
        SyntaxError,
        EOFError,
        zlib.error,
        struct.error,
    ):
        fail()
