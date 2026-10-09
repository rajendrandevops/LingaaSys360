"""Root-account-only security surfaces.

USB Events is a sensitive LingaaSys360 security feature. Current product policy
is that only the root Super Admin account may reach it. The `usb_events:*`
catalog keys stay in the permission catalog for future policy evolution, but
they must never be sufficient on their own.

No USB Events backend endpoint exists yet. These tests pin the contract so that
when one is added it must depend on `require_super_admin`, and any ordinary
role holding `usb_events:view` / `usb_events:export` must still be denied.
"""

import uuid

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.domains.auth.dependencies import require_super_admin
from app.domains.auth.service import BASE_PERMISSIONS, user_permissions
from app.models.entities import Permission, Role, User

USB_PERMISSIONS = {"usb_events:view", "usb_events:export"}


def create_user_with_permissions(db, *, username, keys):
    existing = {item.key: item for item in db.scalars(select(Permission)).all()}
    for key in keys:
        if key not in existing:
            existing[key] = Permission(key=key, description=BASE_PERMISSIONS[key])
            db.add(existing[key])
    permissions = [existing[key] for key in keys]
    role = Role(name=f"{username} role", permissions=permissions)
    user = User(
        username=username,
        display_name=username.title(),
        email=f"{username}@example.com",
        password_hash=hash_password("Unique!Passphrase5481"),
        roles=[role],
    )
    db.add(user)
    db.commit()
    return user


def test_usb_events_permissions_remain_in_catalog():
    """The keys are retained for future policy work, not deleted."""
    assert USB_PERMISSIONS.issubset(BASE_PERMISSIONS)


def test_require_super_admin_denies_role_holding_usb_permissions(api):
    """A non-root user holding every USB key is still rejected with 403."""
    _, session_factory = api
    with session_factory() as db:
        user = create_user_with_permissions(
            db, username="usb-monitor", keys=USB_PERMISSIONS
        )
    assert USB_PERMISSIONS.issubset(user_permissions(user))
    with pytest.raises(Exception) as exc_info:
        require_super_admin(user)
    assert getattr(exc_info.value, "status_code", None) == 403


def test_require_super_admin_denies_monitoring_manager_pattern(authenticated):
    """Roles such as Monitoring Manager do carry the USB keys by default.

    The guard must therefore key off `is_super_admin`, not off role membership.
    """
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    monitoring_manager = next(item for item in roles if item["name"] == "Monitoring Manager")
    held = set(monitoring_manager["permission_keys"])
    assert USB_PERMISSIONS.issubset(held)
    with session_factory() as db:
        role = db.get(Role, uuid.UUID(monitoring_manager["id"]))
        user = User(
            username="monitoring-manager",
            display_name="Monitoring Manager",
            email="monitoring-manager@example.com",
            password_hash=hash_password("Unique!Passphrase5481"),
            roles=[role],
        )
        db.add(user)
        db.commit()
        user_id = user.id
    with session_factory() as db:
        user = db.get(User, user_id)
        assert USB_PERMISSIONS.issubset(user_permissions(user))
        with pytest.raises(Exception) as exc_info:
            require_super_admin(user)
    assert getattr(exc_info.value, "status_code", None) == 403


def test_require_super_admin_accepts_root_account(authenticated):
    """The root account is authorized by flag, never by name or role string."""
    _, session_factory, _ = authenticated
    with session_factory() as db:
        root = db.scalar(select(User).where(User.is_super_admin.is_(True)))
    assert root is not None
    assert require_super_admin(root).id == root.id


def test_super_admin_retains_usb_permission_catalog(authenticated):
    """The root account keeps full catalog access, including the USB keys."""
    client, _, headers = authenticated
    catalog = {
        item["key"]
        for item in client.get("/api/v1/admin/permissions", headers=headers).json()["data"]
    }
    assert USB_PERMISSIONS.issubset(catalog)
