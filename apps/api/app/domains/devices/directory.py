"""Shared scoped inventory queries and heartbeat-derived category definitions."""

from datetime import UTC, datetime, timedelta
from ipaddress import ip_address

from sqlalchemy import and_, func, or_, select

from app.core.config import get_settings
from app.models.entities import AgentHeartbeat, Device, DeviceAssignment, Employee


def literal_pattern(value):
    return "%" + value.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def inventory_filters(allowed, *, department_id=None, employee_id=None, q=""):
    filters = []
    assignment = [DeviceAssignment.unassigned_at.is_(None)]
    if allowed is not None:
        assignment.append(DeviceAssignment.department_id.in_(allowed))
    if department_id:
        assignment.append(DeviceAssignment.department_id == department_id)
    if employee_id:
        assignment.append(DeviceAssignment.employee_id == employee_id)
    if allowed is not None or department_id or employee_id:
        filters.append(Device.id.in_(select(DeviceAssignment.device_id).where(*assignment)))
    if q.strip():
        pattern = literal_pattern(q)
        # Exact local-IP membership from the latest heartbeat only. JSON text
        # extraction is portable across PostgreSQL and SQLite; quoted matching
        # prevents 10.0.0.1 from matching 10.0.0.10. Never search historical IPs.
        local_address = None
        try:
            local_address = str(ip_address(q.strip()))
        except ValueError:
            pass
        latest = (
            select(AgentHeartbeat.id)
            .where(AgentHeartbeat.device_id == Device.id)
            .order_by(AgentHeartbeat.received_at.desc(), AgentHeartbeat.id.desc())
            .limit(1)
            .correlate(Device)
            .scalar_subquery()
        )
        local_match = (
            (
                select(AgentHeartbeat.id)
                .where(
                    AgentHeartbeat.id == latest,
                    AgentHeartbeat.safe_metadata["local_ip_addresses"]
                    .as_string()
                    .contains(f'"{local_address}"', autoescape=True),
                )
                .correlate(Device)
                .exists()
            )
            if local_address
            else False
        )
        filters.append(
            or_(
                local_match,
                *(
                    column.ilike(pattern, escape="\\")
                    for column in (
                        Device.hostname,
                        Device.device_uid,
                        Device.ip_address,
                        Device.operating_system,
                    )
                ),
                Device.id.in_(
                    select(DeviceAssignment.device_id)
                    .join(Employee)
                    .where(
                        DeviceAssignment.unassigned_at.is_(None),
                        or_(
                            *(
                                column.ilike(pattern, escape="\\")
                                for column in (
                                    Employee.employee_code,
                                    Employee.display_name,
                                    Employee.ec_number,
                                )
                            )
                        ),
                    )
                ),
            )
        )
        # UUID text casts are portable for the API's UUID mapping on both engines.
        import uuid

        try:
            identity = uuid.UUID(q.strip())
        except ValueError:
            pass
        else:
            filters[-1] = or_(filters[-1], Device.id == identity)
    return filters


def category_predicates(now=None):
    now = now or datetime.now(UTC)
    threshold = timedelta(seconds=get_settings().agent_offline_threshold_seconds)
    online = and_(Device.last_seen_at >= now - threshold, Device.last_seen_at <= now + threshold)
    assigned = Device.id.in_(
        select(DeviceAssignment.device_id).where(DeviceAssignment.unassigned_at.is_(None))
    )
    latest = (
        select(AgentHeartbeat.id)
        .where(AgentHeartbeat.device_id == Device.id)
        .order_by(AgentHeartbeat.received_at.desc(), AgentHeartbeat.id.desc())
        .limit(1)
        .correlate(Device)
        .scalar_subquery()
    )
    unhealthy = (
        select(AgentHeartbeat.device_id)
        .where(
            AgentHeartbeat.id == latest,
            or_(
                AgentHeartbeat.safe_metadata["inventory_status"].as_string() == "error",
                and_(
                    AgentHeartbeat.safe_metadata["inventory_status"].as_string().is_not(None),
                    AgentHeartbeat.health_status.in_(["degraded", "error"]),
                ),
            ),
        )
        .correlate(Device)
        .exists()
    )
    return {
        "All Devices": Device.id.is_not(None),
        "Assigned": assigned,
        "Unassigned": ~assigned,
        "Online": online,
        "Offline": or_(Device.last_seen_at.is_(None), ~online),
        "Stale": or_(
            Device.last_seen_at > now + threshold,
            and_(Device.last_seen_at >= now - 2 * threshold, Device.last_seen_at < now - threshold),
        ),
        "Never Connected": Device.last_seen_at.is_(None),
        "Needs Attention": or_(Device.enrollment_status == "needs_attention", unhealthy),
    }


def inventory_counts(db, filters, now=None):
    return {
        name: db.scalar(select(func.count()).select_from(Device).where(*filters, predicate)) or 0
        for name, predicate in category_predicates(now).items()
    }
