import hashlib
import re
import smtplib
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import get_db
from app.core.security import protect_secret
from app.domains.auth.dependencies import get_current_session, request_ip, require_permissions
from app.domains.auth.freshness import require_recent_mfa_for_mutation
from app.domains.auth.service import session_expiry_for, session_timeout_minutes
from app.domains.notifications.service import (
    EffectiveSmtpConfiguration,
    get_effective_smtp_configuration,
    send_smtp_message,
    server_smtp_configuration,
)
from app.domains.settings.schemas import (
    EmailConfigurationUpdate,
    EmailTestRequest,
    OrganizationUpdate,
    PrivacyUpdate,
    SecuritySettingsUpdate,
)
from app.models.entities import (
    AuthSession,
    NotificationConfiguration,
    OrganizationProfile,
    SystemSetting,
    User,
)

router = APIRouter(tags=["settings"], dependencies=[Depends(require_recent_mfa_for_mutation)])
ALLOWED_LOGOS = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),
}
MAX_LOGO_BYTES = 5 * 1024 * 1024


def organization(db: Session, *, create: bool = False) -> OrganizationProfile:
    profile = db.scalar(select(OrganizationProfile).limit(1))
    if not profile:
        profile = OrganizationProfile(name="LingaaSys360", timezone="Asia/Kolkata")
        if create:
            db.add(profile)
            db.flush()
    return profile


def serialize_organization(profile: OrganizationProfile) -> dict:
    return {
        "id": profile.id,
        "name": profile.name,
        "contact_email": profile.contact_email,
        "timezone": profile.timezone,
        "logo_url": "/api/v1/public/organization/logo" if profile.logo_content else None,
        "logo_content_type": profile.logo_content_type,
        "updated_at": profile.updated_at,
    }


@router.get("/public/organization")
def public_organization(db: Session = Depends(get_db)):
    return {"data": serialize_organization(organization(db))}


@router.get("/public/organization/logo")
def public_logo(db: Session = Depends(get_db)):
    profile = organization(db)
    if not profile.logo_content or not profile.logo_content_type:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Logo not configured")
    return Response(
        profile.logo_content,
        media_type=profile.logo_content_type,
        headers={"Cache-Control": "public, max-age=300", "ETag": profile.logo_sha256 or ""},
    )


@router.get("/settings/organization")
def get_organization(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("organization_settings:view")),
):
    return {"data": serialize_organization(organization(db))}


@router.put("/settings/organization")
def update_organization(
    payload: OrganizationUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("organization_settings:configure")),
):
    profile = organization(db, create=True)
    profile.name = payload.name.strip()
    profile.contact_email = str(payload.contact_email).lower() if payload.contact_email else None
    profile.timezone = payload.timezone.strip()
    record_audit(
        db,
        action="settings.organization_updated",
        actor=user,
        target_type="organization_profile",
        target_id=str(profile.id),
        source_ip=request_ip(request),
    )
    db.commit()
    db.refresh(profile)
    return {"data": serialize_organization(profile)}


@router.post("/settings/organization/logo")
async def upload_logo(
    request: Request,
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("organization_settings:configure")),
):
    if not user.is_super_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Super Admin can change branding")
    content_type = (image.content_type or "").lower()
    if content_type not in ALLOWED_LOGOS:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            {"code": "logo_type_invalid", "message": "Use a PNG, JPEG, or WEBP image."},
        )
    content = await image.read(MAX_LOGO_BYTES + 1)
    if not content or len(content) > MAX_LOGO_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            {"code": "logo_size_invalid", "message": "Logo must be no larger than 5 MB."},
        )
    if content_type == "image/webp":
        valid = content.startswith(b"RIFF") and content[8:12] == b"WEBP"
    else:
        valid = any(content.startswith(signature) for signature in ALLOWED_LOGOS[content_type])
    if not valid:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "logo_content_invalid", "message": "The image content is invalid."},
        )
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", image.filename or "logo")[:180]
    profile = organization(db, create=True)
    profile.logo_content = content
    profile.logo_content_type = content_type
    profile.logo_filename = filename
    profile.logo_sha256 = hashlib.sha256(content).hexdigest()
    record_audit(
        db,
        action="settings.branding_updated",
        actor=user,
        target_type="organization_profile",
        target_id=str(profile.id),
        source_ip=request_ip(request),
        metadata={"content_type": content_type, "size_bytes": len(content)},
    )
    db.commit()
    db.refresh(profile)
    return {"data": serialize_organization(profile)}


@router.delete("/settings/organization/logo", status_code=status.HTTP_204_NO_CONTENT)
def delete_logo(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("organization_settings:configure")),
):
    if not user.is_super_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Super Admin can change branding")
    profile = organization(db, create=True)
    profile.logo_content = None
    profile.logo_content_type = None
    profile.logo_filename = None
    profile.logo_sha256 = None
    record_audit(
        db,
        action="settings.branding_removed",
        actor=user,
        target_type="organization_profile",
        target_id=str(profile.id),
        source_ip=request_ip(request),
    )
    db.commit()


def email_configuration(db: Session) -> NotificationConfiguration | None:
    return db.scalar(
        select(NotificationConfiguration)
        .where(NotificationConfiguration.provider == "smtp")
        .order_by(NotificationConfiguration.created_at)
    )


def active_email_otp_user_count(db: Session) -> int:
    return (
        db.scalar(
            select(func.count(User.id)).where(
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                User.two_factor_required.is_(True),
                User.two_factor_method == "email",
            )
        )
        or 0
    )


def reject_if_email_otp_users_depend_on_smtp(
    db: Session,
    *,
    config: NotificationConfiguration | None,
    transport_changed: bool,
    requested_enabled: bool,
    actor: User,
    request: Request,
) -> None:
    if (
        not config
        or not config.is_enabled
        or config.test_status != "passed"
        or active_email_otp_user_count(db) == 0
    ):
        return
    disabling = not requested_enabled
    invalidating_tested_transport = transport_changed
    if not disabling and not invalidating_tested_transport:
        return
    record_audit(
        db,
        action="settings.notification_update_rejected",
        actor=actor,
        target_type="notification_configuration",
        target_id=str(config.id),
        source_ip=request_ip(request),
        metadata={"provider": "smtp", "reason": "active_email_otp_users"},
    )
    db.commit()
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        {
            "code": "active_email_otp_users",
            "message": "Active Email OTP users depend on SMTP. Move those users to Authenticator/TOTP or reset their two-factor authentication before disabling or changing tested SMTP settings.",
        },
    )


def serialize_email(config: EffectiveSmtpConfiguration | None) -> dict:
    if not config:
        return {
            "configured": False,
            "source": "database",
            "host": "",
            "port": 587,
            "security_mode": "starttls",
            "sender_address": "",
            "sender_display_name": "LingaaSys360",
            "authentication_configured": False,
            "password_configured": False,
            "test_recipient": None,
            "timeout_seconds": 10,
            "is_enabled": False,
            "test_status": "not_tested",
            "last_tested_at": None,
        }
    return {
        "configured": True,
        "source": config.source,
        "host": config.host,
        "port": config.port,
        "security_mode": config.security_mode,
        "sender_address": config.sender_address,
        "sender_display_name": config.sender_display_name,
        "authentication_configured": bool(config.auth_username),
        "password_configured": config.password_configured,
        "test_recipient": config.test_recipient,
        "timeout_seconds": config.timeout_seconds,
        "is_enabled": config.is_enabled,
        "test_status": config.test_status,
        "last_tested_at": config.last_tested_at,
    }


@router.get("/settings/notifications/email")
def get_email_configuration(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("notification_settings:view")),
):
    return {"data": serialize_email(get_effective_smtp_configuration(db))}


@router.put("/settings/notifications/email")
def save_email_configuration(
    payload: EmailConfigurationUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("notification_settings:configure")),
):
    if server_smtp_configuration():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "server_smtp_authoritative",
                "message": "SMTP is managed by server environment variables. Database SMTP settings cannot override it.",
            },
        )
    config = email_configuration(db)
    if not config:
        config = NotificationConfiguration(
            host=payload.host.strip(),
            port=payload.port,
            security_mode=payload.security_mode,
            sender_address=str(payload.sender_address).lower(),
        )
        db.add(config)
    transport_changed = (
        config.host != payload.host.strip()
        or config.port != payload.port
        or config.security_mode != payload.security_mode
        or config.sender_address != str(payload.sender_address).lower()
        or config.auth_username
        != (payload.auth_username.strip() if payload.auth_username else None)
        or bool(payload.password)
    )
    reject_if_email_otp_users_depend_on_smtp(
        db,
        config=config,
        transport_changed=transport_changed,
        requested_enabled=payload.is_enabled,
        actor=user,
        request=request,
    )
    config.host = payload.host.strip()
    config.port = payload.port
    config.security_mode = payload.security_mode
    config.sender_address = str(payload.sender_address).lower()
    config.sender_display_name = payload.sender_display_name.strip()
    config.auth_username = payload.auth_username.strip() if payload.auth_username else None
    if payload.password:
        config.password_ciphertext = protect_secret(payload.password)
    if transport_changed:
        config.test_status = "not_tested"
        config.is_enabled = False
    config.test_recipient = str(payload.test_recipient).lower() if payload.test_recipient else None
    config.timeout_seconds = payload.timeout_seconds
    config.is_enabled = payload.is_enabled and config.test_status == "passed"
    record_audit(
        db,
        action="settings.notification_updated",
        actor=user,
        target_type="notification_configuration",
        target_id=str(config.id),
        source_ip=request_ip(request),
        metadata={"provider": "smtp", "enabled": config.is_enabled},
    )
    db.commit()
    db.refresh(config)
    return {"data": serialize_email(get_effective_smtp_configuration(db))}


@router.post("/settings/notifications/email/test")
def test_email_configuration(
    request: Request,
    payload: EmailTestRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("notification_settings:configure")),
):
    config = get_effective_smtp_configuration(db)
    recipient = str(payload.test_recipient).lower() if payload and payload.test_recipient else None
    if not config:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "smtp_incomplete", "message": "Configure SMTP before testing email."},
        )
    if config.source == "database" and not recipient:
        recipient = config.test_recipient
    if not recipient:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "smtp_incomplete", "message": "Enter a test recipient before testing email."},
        )
    try:
        send_smtp_message(
            config,
            recipient=recipient,
            subject="LingaaSys360 email configuration test",
            body="Your LingaaSys360 server-side SMTP configuration is working.",
        )
    except (OSError, RuntimeError, smtplib.SMTPException) as exc:
        db_config = email_configuration(db) if config.source == "database" else None
        if db_config:
            db_config.test_status = "failed"
            db_config.last_tested_at = datetime.now(UTC)
            db.commit()
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "smtp_test_failed", "message": "The email server test did not succeed."},
        ) from exc
    db_config = email_configuration(db) if config.source == "database" else None
    if db_config:
        db_config.test_status = "passed"
        db_config.last_tested_at = datetime.now(UTC)
    record_audit(
        db,
        action="settings.notification_tested",
        actor=user,
        target_type="notification_configuration",
        target_id=str(db_config.id) if db_config else "server",
        source_ip=request_ip(request),
        metadata={"provider": "smtp", "result": "passed", "source": config.source},
    )
    db.commit()
    return {"data": serialize_email(get_effective_smtp_configuration(db))}


@router.get("/settings/privacy")
def get_privacy(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("organization_settings:view")),
):
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "monitoring_privacy"))
    return {"data": setting.value_json if setting else PrivacyUpdate().model_dump()}


@router.put("/settings/privacy")
def save_privacy(
    payload: PrivacyUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("organization_settings:configure")),
):
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "monitoring_privacy"))
    if not setting:
        setting = SystemSetting(key="monitoring_privacy")
        db.add(setting)
    setting.value_json = payload.model_dump()
    record_audit(
        db,
        action="settings.privacy_updated",
        actor=user,
        target_type="system_setting",
        target_id="monitoring_privacy",
        source_ip=request_ip(request),
        metadata={"retention_days": payload.retention_days},
    )
    db.commit()
    return {"data": setting.value_json}


@router.get("/settings/security")
def get_security_settings(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("security_settings:view")),
):
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
    saved = dict(setting.value_json if setting else {})
    saved.pop("allow_email_otp", None)
    return {
        "data": {"password_expiry_days": 90}
        | saved
        | {"session_timeout_minutes": session_timeout_minutes(db)}
    }


@router.put("/settings/security")
def save_security_settings(
    payload: SecuritySettingsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("security_settings:configure")),
    current: tuple[User, AuthSession] = Depends(get_current_session),
):
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
    if not setting:
        setting = SystemSetting(key="security")
        db.add(setting)
    setting.value_json = payload.model_dump()
    for account in db.scalars(select(User).where(User.password_never_expires.is_(False))).all():
        account.password_expires_at = account.password_changed_at + timedelta(
            days=payload.password_expiry_days
        )
    # Saving policy is explicit activity. Renew atomically using the saved value,
    # so shortening the timeout cannot expire the saving session mid-update.
    db.flush()
    current[1].last_activity_at = datetime.now(UTC)
    current[1].expires_at = session_expiry_for(db)
    record_audit(
        db,
        action="settings.security_updated",
        actor=user,
        target_type="system_setting",
        target_id="security",
        source_ip=request_ip(request),
        metadata={
            "session_timeout_minutes": payload.session_timeout_minutes,
            "password_expiry_days": payload.password_expiry_days,
        },
    )
    db.commit()
    return {"data": setting.value_json}
