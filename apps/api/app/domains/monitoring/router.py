from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domains.auth.dependencies import require_permissions
from app.models.entities import Alert, Device, UsageObservation, User

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.get("/summary")
def summary(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("dashboard:view")),
):
    device_total = db.scalar(select(func.count(Device.id))) or 0
    online = (
        db.scalar(select(func.count(Device.id)).where(Device.connection_status == "online")) or 0
    )
    open_alerts = db.scalar(select(func.count(Alert.id)).where(Alert.status == "open")) or 0
    observations = db.scalar(select(func.count(UsageObservation.id))) or 0
    return {
        "data": {
            "managed_devices": device_total,
            "online_devices": online,
            "offline_devices": max(device_total - online, 0),
            "open_alerts": open_alerts,
            "usage_observations": observations,
            "telemetry_available": observations > 0,
            "agent_collection": "not_implemented",
        }
    }


@router.get("/usage")
def usage_contract(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("apps_urls:view")),
):
    records = db.scalars(
        select(UsageObservation).order_by(UsageObservation.started_at.desc()).limit(100)
    ).all()
    return {
        "data": {
            "records": [],
            "total": len(records),
            "classification_model": {
                "resolution_order": ["department_explicit", "organization_default", "neutral"],
                "optional_context_metadata": True,
                "page_content_collection": False,
            },
        }
    }
