from __future__ import annotations

import hashlib
import json
import mimetypes
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings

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
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return AgentArtifact(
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
        published_at=str(record.get("published_at") or datetime.fromtimestamp(path.stat().st_mtime).isoformat()),
    )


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
    }
