from __future__ import annotations

import hashlib
import json
import mimetypes
import re
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.domains.agent_artifacts.release_policy import approved_release

SAFE_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")
ALLOWED_PLATFORMS = {"windows"}
ALLOWED_ARCHITECTURES = {"x64", "arm64"}


@dataclass(frozen=True)
class AgentArtifact:
    id: str
    platform: str
    architecture: str
    version: str
    filename: str
    size: int
    sha256: str
    status: str
    content_type: str
    created_at: str | None = None
    published_at: str | None = None
    release_approved: bool = False


def manifest_path() -> Path:
    return Path(get_settings().agent_artifact_manifest_path).expanduser().resolve()


def storage_root() -> Path:
    return Path(get_settings().agent_artifact_storage_root).expanduser().resolve()


def read_manifest() -> list[dict[str, Any]]:
    path = manifest_path()
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return []
    records = data.get("artifacts", [])
    return records if isinstance(records, list) else []


def safe_child_path(root: Path, filename: str) -> Path | None:
    if not SAFE_FILENAME.fullmatch(filename):
        return None
    candidate = (root / filename).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def calculate_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_record(record: dict[str, Any], root: Path) -> AgentArtifact | None:
    if not isinstance(record, dict):
        return None
    artifact_id = str(record.get("id") or "").strip()
    platform = str(record.get("platform") or "").strip().lower()
    architecture = str(record.get("architecture") or "").strip().lower()
    version = str(record.get("version") or "").strip()
    filename = str(record.get("filename") or "").strip()
    status = str(record.get("status") or "").strip().lower()
    if (
        not artifact_id
        or platform not in ALLOWED_PLATFORMS
        or architecture not in ALLOWED_ARCHITECTURES
        or not version
        or status != "published"
    ):
        return None
    path = safe_child_path(root, filename)
    if not path or not path.is_file():
        return None
    size = path.stat().st_size
    sha256 = calculate_sha256(path)
    # A supplied release digest is a pin, not a hint to silently recompute.
    expected = record.get("sha256")
    if expected is not None and (
        not isinstance(expected, str)
        or not re.fullmatch(r"[0-9a-fA-F]{64}", expected)
        or sha256 != expected.lower()
    ):
        return None
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    artifact = AgentArtifact(
        id=artifact_id,
        platform=platform,
        architecture=architecture,
        version=version,
        filename=filename,
        size=size,
        sha256=sha256,
        status=status,
        content_type=content_type,
        created_at=str(record.get("created_at") or "") or None,
        published_at=str(
            record.get("published_at") or datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        ),
    )
    return replace(artifact, release_approved=approved_release(record, artifact))


def list_published_artifacts() -> list[AgentArtifact]:
    root = storage_root()
    return [artifact for record in read_manifest() if (artifact := normalize_record(record, root))]


def get_published_artifact(artifact_id: str) -> AgentArtifact | None:
    return next((item for item in list_published_artifacts() if item.id == artifact_id), None)


def artifact_file_path(artifact: AgentArtifact) -> Path:
    path = safe_child_path(storage_root(), artifact.filename)
    if not path or not path.is_file():
        raise FileNotFoundError("Published artifact file was not found")
    return path


def read_artifact_bytes(artifact: AgentArtifact) -> bytes:
    """Validate the bytes actually sent, including a change after catalog lookup.

    The publication store must remain read-only to the API. This detects drift;
    it does not attest signing, approval or native installer qualification.
    """
    content = artifact_file_path(artifact).read_bytes()
    if len(content) != artifact.size or hashlib.sha256(content).hexdigest() != artifact.sha256:
        raise FileNotFoundError("Published artifact integrity check failed")
    return content


def serialize_artifact(artifact: AgentArtifact) -> dict[str, Any]:
    return {
        "id": artifact.id,
        "platform": artifact.platform,
        "architecture": artifact.architecture,
        "version": artifact.version,
        "filename": artifact.filename,
        "size": artifact.size,
        "sha256": artifact.sha256,
        "status": artifact.status,
        "created_at": artifact.created_at,
        "published_at": artifact.published_at,
        "release_approved": artifact.release_approved,
    }
