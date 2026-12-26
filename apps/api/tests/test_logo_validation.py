"""Synthetic image upload security; no operational branding or image access."""

import hashlib
import io
import os
import struct
import zlib
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image, PngImagePlugin
from sqlalchemy import func, select

from app.models.entities import AuditLog, AuthSession, OrganizationProfile

PATH = "/api/v1/settings/organization/logo"
PUBLIC = "/api/v1/public/organization/logo"


def image_bytes(fmt="PNG", size=(24, 16), metadata=False):
    output = io.BytesIO()
    image = Image.new("RGB", size, (20, 80, 140))
    extra = {}
    if metadata and fmt == "PNG":
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "SYNTHETIC PRIVATE METADATA")
        extra["pnginfo"] = info
    elif metadata:
        exif = Image.Exif()
        exif[270] = "SYNTHETIC PRIVATE METADATA"
        extra["exif"] = exif
    image.save(output, format=fmt, **extra)
    return output.getvalue()


def upload(client, headers, data, mime="image/png"):
    return client.post(PATH, headers=headers, files={"image": ("synthetic.png", data, mime)})


def snapshot(sessions):
    with sessions() as db:
        row = db.scalar(select(OrganizationProfile))
        return (
            (
                row.id,
                row.name,
                row.logo_content,
                row.logo_content_type,
                row.logo_sha256,
                row.updated_at,
            )
            if row
            else None,
            db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "settings.branding_updated")
            ),
        )


def test_truncated_png_is_denied_without_replacing_existing_logo(authenticated):
    client, sessions, headers = authenticated
    assert upload(client, headers, image_bytes()).status_code == 200
    before = snapshot(sessions)
    result = upload(client, headers, b"\x89PNG\r\n\x1a\nNOT_AN_IMAGE")
    assert result.status_code == 422
    assert result.json()["error"]["code"] == "logo_content_invalid"
    assert snapshot(sessions) == before
    assert client.get(PUBLIC).content == before[0][2]


@pytest.mark.parametrize(
    "fmt,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")]
)
def test_valid_formats_are_normalized_and_retrieved_safely(authenticated, fmt, mime):
    client, sessions, headers = authenticated
    response = upload(client, headers, image_bytes(fmt, metadata=True), mime)
    assert response.status_code == 200
    assert response.json()["data"]["logo_content_type"] == "image/png"
    fetched = client.get(PUBLIC)
    assert fetched.headers["content-type"] == "image/png"
    assert fetched.headers["x-content-type-options"] == "nosniff"
    assert fetched.headers["content-disposition"].startswith("inline;")
    with Image.open(io.BytesIO(fetched.content)) as decoded:
        decoded.load()
        assert decoded.format == "PNG" and decoded.size == (24, 16)
        assert "Comment" not in decoded.info and "exif" not in decoded.info
        assert decoded.mode in {"RGB", "RGBA"}
    assert snapshot(sessions)[1] == 1
    with sessions() as db:
        row = db.scalar(select(OrganizationProfile))
        assert row.logo_content == fetched.content
        assert row.logo_sha256 == hashlib.sha256(fetched.content).hexdigest()
        assert row.logo_sha256 == fetched.headers["etag"]


@pytest.mark.parametrize(
    "case",
    [
        "empty",
        "oversize",
        "invalid_header",
        "crc",
        "truncated_tail",
        "jpeg_truncated",
        "webp_truncated",
        "mime_mismatch",
        "unsupported",
    ],
)
def test_invalid_uploads_preserve_all_persisted_branding(authenticated, case):
    client, sessions, headers = authenticated
    assert upload(client, headers, image_bytes()).status_code == 200
    before = snapshot(sessions)
    data, mime, expected = image_bytes(), "image/png", 422
    if case == "empty":
        data, expected = b"", 413
    elif case == "oversize":
        data, expected = b"X" * (5 * 1024 * 1024 + 1), 413
    elif case == "invalid_header":
        data = b"not an image"
    elif case == "crc":
        data = data[:29] + bytes([data[29] ^ 1]) + data[30:]
    elif case == "truncated_tail":
        data = data[:-1]
    elif case == "jpeg_truncated":
        data, mime = image_bytes("JPEG")[:-12], "image/jpeg"
    elif case == "webp_truncated":
        data, mime = image_bytes("WEBP")[:-2], "image/webp"
    elif case == "mime_mismatch":
        mime = "image/jpeg"
    else:
        data, mime, expected = image_bytes("GIF"), "image/gif", 415
    result = upload(client, headers, data, mime)
    assert result.status_code == expected
    assert snapshot(sessions) == before
    assert "Traceback" not in result.text and "synthetic.png" not in result.text


def chunk(kind, payload):
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload))
    )


@pytest.mark.parametrize("size", [(4097, 1), (2048, 2048), (100000, 100000)])
def test_dimensions_pixel_limits_and_bomb_headers_are_denied_before_allocation(authenticated, size):
    client, sessions, headers = authenticated
    before = snapshot(sessions)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", *size, 8, 2, 0, 0, 0))
        + chunk(b"IEND", b"")
    )
    result = upload(client, headers, data)
    assert result.status_code == 413
    assert snapshot(sessions) == before


def test_compressed_metadata_bomb_is_denied(authenticated):
    client, sessions, headers = authenticated
    base = image_bytes()
    payload = b"Comment\0\0" + zlib.compress(b"X" * (128 * 1024))
    data = base[:33] + chunk(b"zTXt", payload) + base[33:]
    before = snapshot(sessions)
    assert upload(client, headers, data).status_code == 413
    assert snapshot(sessions) == before


def test_anonymous_and_stale_mfa_cannot_upload(authenticated):
    client, sessions, headers = authenticated
    before = snapshot(sessions)
    assert upload(client, {}, image_bytes()).status_code == 401
    with sessions() as db:
        db.scalar(select(AuthSession)).created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    assert upload(client, headers, image_bytes()).status_code == 403
    assert snapshot(sessions) == before


def test_new_profile_is_not_created_on_failure(authenticated):
    client, sessions, headers = authenticated
    assert snapshot(sessions)[0] is None
    assert upload(client, headers, b"broken").status_code == 422
    assert snapshot(sessions)[0] is None


def test_transparency_and_exif_orientation_are_preserved_as_pixels(authenticated):
    client, _, headers = authenticated
    rgba = io.BytesIO()
    Image.new("RGBA", (12, 8), (20, 40, 60, 100)).save(rgba, format="PNG")
    assert upload(client, headers, rgba.getvalue()).status_code == 200
    with Image.open(io.BytesIO(client.get(PUBLIC).content)) as image:
        assert image.getpixel((0, 0)) == (20, 40, 60, 100)
    jpeg = io.BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (12, 8)).save(jpeg, format="JPEG", exif=exif)
    assert upload(client, headers, jpeg.getvalue(), "image/jpeg").status_code == 200
    with Image.open(io.BytesIO(client.get(PUBLIC).content)) as image:
        assert image.size == (8, 12) and not image.getexif()


def test_animated_input_is_rejected(authenticated):
    client, sessions, headers = authenticated
    encoded = io.BytesIO()
    first, second = Image.new("RGB", (8, 8)), Image.new("RGB", (8, 8), "red")
    first.save(encoded, format="WEBP", save_all=True, append_images=[second], duration=100)
    before = snapshot(sessions)
    assert upload(client, headers, encoded.getvalue(), "image/webp").status_code == 422
    assert snapshot(sessions) == before


def test_normalized_output_budget_is_enforced(authenticated):
    client, sessions, headers = authenticated
    encoded = io.BytesIO()
    Image.frombytes("RGB", (2000, 2000), os.urandom(12_000_000)).save(encoded, format="JPEG")
    assert len(encoded.getvalue()) < 5 * 1024 * 1024
    before = snapshot(sessions)
    assert upload(client, headers, encoded.getvalue(), "image/jpeg").status_code == 413
    assert snapshot(sessions) == before


def test_processing_slots_fail_fast_and_release_after_errors(authenticated):
    from app.domains.settings.images import processing_slot

    client, sessions, headers = authenticated
    before = snapshot(sessions)
    with processing_slot(), processing_slot():
        denied = upload(client, headers, image_bytes())
    assert denied.status_code == 503 and denied.headers["retry-after"] == "2"
    assert snapshot(sessions) == before
    assert upload(client, headers, b"broken").status_code == 422
    assert upload(client, headers, image_bytes()).status_code == 200


def test_multipart_body_budget_rejects_before_parsing(authenticated):
    client, sessions, headers = authenticated
    before = snapshot(sessions)
    denied = client.post(PATH, headers=headers, content=b"X" * (5 * 1024 * 1024 + 64 * 1024 + 1))
    assert denied.status_code == 413
    assert snapshot(sessions) == before


@pytest.mark.parametrize("kind", [b"VP8X", b"VP8 ", b"VP8L"])
def test_webp_dimensions_are_bounded_before_native_decoder(monkeypatch, kind):
    from fastapi import HTTPException

    from app.domains.settings.images import normalize_logo

    width, height = 5000, 16
    if kind == b"VP8X":
        data = b"\0" * 4 + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    elif kind == b"VP8 ":
        data = b"\0" * 3 + b"\x9d\x01\x2a" + struct.pack("<HH", width, height)
    else:
        data = b"\x2f" + ((width - 1) | ((height - 1) << 14)).to_bytes(4, "little")
    chunk = kind + struct.pack("<I", len(data)) + data + (b"\0" if len(data) & 1 else b"")
    content = b"RIFF" + struct.pack("<I", len(chunk) + 4) + b"WEBP" + chunk

    def forbidden(*args, **kwargs):
        raise AssertionError("oversized WebP reached the native decoder")

    monkeypatch.setattr(Image, "open", forbidden)
    with pytest.raises(HTTPException) as error:
        normalize_logo(content, "image/webp")
    assert error.value.status_code == 413
    assert error.value.detail["code"] == "logo_dimensions_invalid"


@pytest.mark.parametrize("lossless", [False, True])
def test_transparent_webp_variants_remain_supported(authenticated, lossless):
    client, sessions, headers = authenticated
    output = io.BytesIO()
    Image.new("RGBA", (16, 12), (20, 80, 140, 100)).save(output, format="WEBP", lossless=lossless)
    assert upload(client, headers, output.getvalue(), "image/webp").status_code == 200
    with Image.open(io.BytesIO(client.get(PUBLIC).content)) as image:
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 100
