from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response

from app.domains.agent_artifacts import service
from app.domains.auth.dependencies import require_permissions
from app.models.entities import User

router = APIRouter(prefix="/agent-artifacts", tags=["agent-artifacts"])


@router.get("")
def list_artifacts(_: User = Depends(require_permissions("agents:view"))):
    return {
        "data": [service.serialize_artifact(item) for item in service.list_published_artifacts()]
    }


@router.get("/{artifact_id}/download")
def download_artifact(
    artifact_id: str,
    _: User = Depends(require_permissions("agents:view")),
):
    artifact = service.get_published_artifact(artifact_id)
    if not artifact or not artifact.release_approved:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "artifact_not_found", "message": "Agent artifact was not found"},
        )
    try:
        content = service.read_artifact_bytes(artifact)
    except FileNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "artifact_not_found", "message": "Agent artifact was not found"},
        ) from exc
    disposition = f"attachment; filename*=UTF-8''{quote(artifact.filename)}"
    return Response(
        content=content,
        media_type=artifact.content_type,
        headers={
            "Content-Disposition": disposition,
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-LingaaSys360-Agent-Version": artifact.version,
            "X-LingaaSys360-Agent-SHA256": artifact.sha256,
        },
    )
